"""Gemini 호출 창구. 생성과 임베딩 호출은 모두 이 파일을 거칩니다.

- 마스킹 검사: 본문 자리에 MaskedText만 받고, 보내기 직전 원문처럼 보이는 값을 한 번 더 찾습니다.
- 응답 캐시: 같은 입력이면 다시 부르지 않습니다 (생성은 요청 단위, 임베딩은 텍스트 단위 파일 캐시).
- 호출 제한: 분당 호출 수(LLM_RPM), 하루 호출 상한(LLM_DAILY_LIMIT), 429·5xx 재시도.
- 사용량 기록: .cache/llm/usage.jsonl 에 실제로 보낸 요청만 남깁니다.

테스트에서는 실제 API 대신 가짜 client를 넣습니다.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

from agent.rules import load_allowlist
from agent.safety import MaskedText, assert_masked

DEFAULT_LLM_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
DEFAULT_CACHE_DIR = Path(".cache/llm")
RETRY_CODES = {429, 500, 503}
RETRY_DELAYS = (2, 5, 15, 30, 60)   # 503(서버 혼잡)은 수십 초 이어질 때가 있어 길게 기다림
EMBED_BATCH = 50
# 임베딩은 텍스트 1건이 요청 1건으로 세어집니다 (무료 등급 분당 100건). 여유를 두고 분당 90건까지만 보냅니다.
EMBED_TEXTS_PER_MINUTE = 90
# Google의 하루 한도는 미국 태평양 시간 자정에 초기화됩니다. 12월은 표준시(UTC-8)라 고정값으로 둡니다
# (Windows에는 tzdata가 없어 zoneinfo를 쓰지 않음, 서머타임 기간에는 1시간 어긋날 수 있음).
QUOTA_TZ = dt.timezone(dt.timedelta(hours=-8))


def quota_day() -> str:
    return dt.datetime.now(QUOTA_TZ).date().isoformat()

# 프롬프트에서 본문을 감싸는 구분자. 본문 속 지시문은 따르지 않도록 프롬프트에 명시합니다.
DATA_OPEN = "<<<TICKET_DATA"
DATA_CLOSE = "TICKET_DATA>>>"


class DailyLimitReached(RuntimeError):
    """하루 호출 상한에 닿았을 때 납니다. 캐시된 응답은 계속 쓸 수 있습니다."""


def _sha(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()


def _error_code(error: Exception) -> int | None:
    for attr in ("code", "status_code"):
        value = getattr(error, attr, None)
        if isinstance(value, int):
            return value
    return None


class LLM:
    def __init__(
        self,
        client: Any = None,
        model: str | None = None,
        embed_model: str | None = None,
        cache_dir: Path | str | None = None,
        rpm: int | None = None,
        daily_limit: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], str] = quota_day,
    ):
        self.model = model or os.environ.get("LLM_MODEL") or DEFAULT_LLM_MODEL
        self.embed_model = embed_model or os.environ.get("EMBED_MODEL") or DEFAULT_EMBED_MODEL
        self.cache_dir = Path(cache_dir or os.environ.get("LLM_CACHE_DIR") or DEFAULT_CACHE_DIR)
        self.min_interval = 60.0 / (rpm or int(os.environ.get("LLM_RPM", "10")))
        limit = daily_limit if daily_limit is not None else os.environ.get("LLM_DAILY_LIMIT")
        self.daily_limit = int(limit) if limit not in (None, "") else None
        self._client = client
        self._sleep, self._clock, self._today = sleep, clock, today
        self._last_call: float | None = None
        self._embed_sent: list[tuple[float, int]] = []   # (보낸 시각, 텍스트 수): 임베딩 분당 건수 제한용
        allow = load_allowlist()
        self._allowed = frozenset(allow.contacts | allow.domains)

    # ── 공개 함수 ──
    def generate_json(self, instruction: str, data: list[MaskedText], schema: dict | None = None, purpose: str = "",
                      cache_tag: str = "") -> dict:
        """instruction은 prompts.py의 고정 문구, data는 마스킹된 본문입니다. JSON 응답을 dict로 돌려줍니다.
        cache_tag는 캐시 키에 더할 값입니다 (예: 분류는 정책 버전)."""
        checked = [assert_masked(part, self._allowed) for part in data]
        contents = "\n".join(f"{DATA_OPEN}\n{part}\n{DATA_CLOSE}" for part in checked)
        key = _sha("gen", self.model, instruction, contents, json.dumps(schema, sort_keys=True, ensure_ascii=False),
                   *([cache_tag] if cache_tag else []))   # 태그가 없으면 예전 키와 같게 (기존 캐시 유지)
        path = self.cache_dir / "gen" / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["response"]

        def call():
            from google.genai import types
            config = types.GenerateContentConfig(
                system_instruction=instruction, temperature=0,
                response_mime_type="application/json", response_schema=schema,
            )
            return self.client.models.generate_content(model=self.model, contents=contents, config=config)

        result = self._send(call, kind="generate", model=self.model, purpose=purpose)
        response = json.loads(result.text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": self.model, "purpose": purpose, "response": response}, ensure_ascii=False), encoding="utf-8")
        return response

    def embed(self, texts: list[MaskedText], purpose: str = "") -> list[list[float]]:
        """마스킹된 텍스트들의 임베딩. 텍스트마다 파일 캐시를 쓰고, 없는 것만 묶어서 보냅니다."""
        checked = [assert_masked(text, self._allowed) for text in texts]
        store = self.cache_dir / "embed" / f"{self.embed_model}.jsonl"
        cache = self._load_embeddings(store)
        keys = [_sha("embed", self.embed_model, text) for text in checked]
        missing = list(dict.fromkeys(key for key in keys if key not in cache))
        text_of = dict(zip(keys, checked))
        for start in range(0, len(missing), EMBED_BATCH):
            batch = missing[start:start + EMBED_BATCH]
            self._wait_embed_quota(len(batch))
            result = self._send(
                lambda: self.client.models.embed_content(model=self.embed_model, contents=[text_of[k] for k in batch]),
                kind="embed", model=self.embed_model, purpose=purpose, count=len(batch),
            )
            store.parent.mkdir(parents=True, exist_ok=True)
            with store.open("a", encoding="utf-8") as file:
                for key, item in zip(batch, result.embeddings):
                    cache[key] = list(item.values)
                    file.write(json.dumps({"key": key, "values": cache[key]}) + "\n")
        return [cache[key] for key in keys]

    def usage_today(self) -> int:
        path = self.cache_dir / "usage.jsonl"
        if not path.exists():
            return 0
        today = self._today()
        # 하루 상한은 판단(생성) 호출만 셉니다. 임베딩은 한도가 따로 있고 캐시되므로 세지 않습니다.
        return sum(1 for line in path.read_text(encoding="utf-8").splitlines()
                   if (row := json.loads(line))["date"] == today and row.get("kind", "generate") == "generate")

    # ── 내부 ──
    @property
    def client(self):
        if self._client is None:
            from google import genai
            key = os.environ.get("GEMINI_API_KEY")
            if not key:
                raise RuntimeError("GEMINI_API_KEY가 없습니다. .env를 확인해 주세요.")
            self._client = genai.Client(api_key=key)
        return self._client

    def _send(self, call: Callable[[], Any], kind: str, model: str, purpose: str, count: int = 1):
        if kind == "generate" and self.daily_limit is not None and self.usage_today() >= self.daily_limit:
            raise DailyLimitReached(f"오늘 호출 상한({self.daily_limit}회)에 닿았습니다. 캐시된 결과만 쓸 수 있습니다.")
        for attempt, delay in enumerate((0, *RETRY_DELAYS)):
            if delay:
                self._sleep(delay)
            self._wait_turn()
            try:
                result = call()
            except Exception as error:  # noqa: BLE001 - SDK 오류 형식이 버전마다 달라 코드로 판단
                if _error_code(error) in RETRY_CODES and attempt < len(RETRY_DELAYS):
                    continue
                raise
            self._log(kind, model, purpose, count)
            return result
        raise RuntimeError("재시도 횟수를 넘었습니다")  # pragma: no cover

    def _wait_embed_quota(self, count: int):
        """최근 60초 안에 보낸 임베딩 텍스트 수 + 이번 건수가 분당 상한을 넘지 않을 때까지 기다립니다."""
        while True:
            now = self._clock()
            self._embed_sent = [(at, n) for at, n in self._embed_sent if now - at < 60]
            used = sum(n for _, n in self._embed_sent)
            if not self._embed_sent or used + count <= EMBED_TEXTS_PER_MINUTE:
                break
            self._sleep(60 - (now - self._embed_sent[0][0]) + 0.5)
        self._embed_sent.append((self._clock(), count))

    def _wait_turn(self):
        now = self._clock()
        if self._last_call is not None and now - self._last_call < self.min_interval:
            self._sleep(self.min_interval - (now - self._last_call))
        self._last_call = self._clock()

    def _log(self, kind: str, model: str, purpose: str, count: int):
        path = self.cache_dir / "usage.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"date": self._today(), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "kind": kind, "model": model, "purpose": purpose, "texts": count}, ensure_ascii=False) + "\n")

    @staticmethod
    def _load_embeddings(path: Path) -> dict[str, list[float]]:
        if not path.exists():
            return {}
        cache = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            item = json.loads(line)
            cache[item["key"]] = item["values"]
        return cache
