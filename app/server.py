"""묶음 검토 화면 서버 (Python 표준 라이브러리만 사용).

    python -m app.server                                       # 저장소에 든 시연용 결과(logs/samples/)로 바로 열기
    python -m app.server --run logs/runs/handmade-dev-gemini.json [--port 8000] [--reset]
    HOST=0.0.0.0 PORT=10000 python -m app.server               # 배포(Render 등): 환경 변수로 주소·포트

- API 키 없이 돌아갑니다. AI를 부르지 않고, 이미 만든 실행 결과 JSON만 읽습니다.
- "직접 넣어 보기"(/api/try)는 입력한 글을 같은 파이프라인에 **규칙 모드**로 돌립니다(AI 없음).
  가명 키는 서버를 켤 때마다 새로 만드는 임시 키를 씁니다. 우리 .env의 PSEUDONYM_KEY는 쓰지 않습니다.
  입력 원문은 저장·로그하지 않고, 응답에는 마스킹·가명 처리된 결과만 담습니다.

- 에이전트 실행 결과를 tracker(SQLite)에 불러와, 묶음 단위로 검토·승인·되돌리기 합니다.
- 승인 규칙은 tracker가 검사합니다. 화면은 결과를 보여 주기만 합니다.
- 화면에 보내는 가명은 앞 6자리만 씁니다(저장·비교용 16자리는 보내지 않음).
- 이 서버는 실제 제재·발송·삭제를 하지 않습니다. 승인 기록만 남깁니다.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import secrets
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent.markers import KIND_LABELS
from agent.rules import BIG_CLUSTER, PSEUDONYM_SHOW_LEN, RANDOM_CHECKS
from tracker.store import DEFAULT_DB, ReviewError, Tracker

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).with_name("static")
RUNS = ROOT / "logs" / "runs"            # 직접 돌린 실행 결과 (git 제외)
SAMPLES = ROOT / "logs" / "samples"      # 저장소에 넣은 시연용 실행 결과
RUN_DIRS = {"samples": SAMPLES, "runs": RUNS}
DEFAULT_RUN = SAMPLES / "demo-ko-gemini.json"
MAX_BODY = 64 * 1024
TRY_MAX_TICKETS = 6        # 직접 넣어 보기: 한 번에 넣을 수 있는 글 수
TRY_MAX_CHARS = 1500       # 직접 넣어 보기: 글 하나(제목+본문) 최대 글자 수

TYPE_KO = {"incident": "장애 묶음", "abuse_campaign": "어뷰징 캠페인 묶음", "repeat": "반복 문의 묶음"}
CATEGORY_KO = {"incident": "장애·버그", "request": "일반 문의·요청", "spam": "스팸·어뷰징",
               "billing": "결제·계정", "security": "보안(피싱·사칭)"}
ROUTE_KO = {"cluster": "묶음 처리", "security_review": "보안 확인", "single_review": "결제·계정 개별 검토",
            "review_queue": "검토 큐"}
_EVIDENCE_MARKER = re.compile(r"^([a-z_]+):([0-9a-f]+)$")


def marker_label(value: str) -> str:
    """근거의 `종류:16자리 가명`을 화면용 `[종류#6자리]`로 줄입니다. 가명이 아닌 값은 그대로 둡니다."""
    m = _EVIDENCE_MARKER.match(value)
    if not m or m.group(1) not in KIND_LABELS:
        return value
    return f"[{KIND_LABELS[m.group(1)]}#{m.group(2)[:PSEUDONYM_SHOW_LEN]}]"


def _view_evidence(items: list[dict]) -> list[dict]:
    return [{**e, "markers": [marker_label(x) for x in e.get("markers", [])]} for e in items or []]


def view_cluster(c: dict) -> dict:
    return {**c, "type_ko": TYPE_KO.get(c["type"], c["type"]), "big": bool(c["random_checks"]),
            "evidence": _view_evidence(c.get("evidence")),
            "unreported_evidence": _view_evidence(c.get("unreported_evidence"))}


def view_ticket(t: dict) -> dict:
    log = [{**j, "evidence_markers": [marker_label(x) for x in j.get("evidence_markers", [])]}
           for j in t.get("judge_log", [])]
    return {**t, "judge_log": log, "category_ko": CATEGORY_KO.get(t.get("category"), t.get("category")),
            "route_ko": ROUTE_KO.get(t.get("route"), t.get("route"))}


def view_state(state: dict) -> dict:
    return {**state, "tickets": [view_ticket(t) for t in state["tickets"]],
            "clusters": [view_cluster(c) for c in state["clusters"]],
            "limits": {"bigCluster": BIG_CLUSTER, "randomChecks": RANDOM_CHECKS, "pseudonymShow": PSEUDONYM_SHOW_LEN}}


def brief(state: dict) -> str:
    """아침 브리핑: 지금 검토 상태 기준(처리한 것은 처리 표시)."""
    meta = state["meta"]
    clusters, tickets = state["clusters"], state["tickets"]
    singles = [t for t in tickets if not t["cluster_id"]]
    routes = Counter(t["route"] for t in singles)
    pending = [c for c in clusters if c["status"] == "pending"] + [t for t in singles if t["status"] == "pending"]
    order = {"high": 0, "medium": 1, "low": 2}
    lines = [f"아침 묶음 브리핑 · {meta.get('name')} ({meta.get('mode')} 모드, 정책 버전 {meta.get('policy_version', '-')})", "",
             f"밤사이 들어온 {len(tickets)}건 → 묶음 {len(clusters)}개 + 개별 {len(singles)}건", ""]
    for c in sorted(clusters, key=lambda c: (order.get(c["priority"], 3), -c["size"])):
        extra = f" (+ 미신고 {len(c['unreported'])}건)" if c["unreported"] else ""
        done = "" if c["status"] == "pending" else f" · {'승인됨' if c['status'] == 'approved' else '반려됨'}"
        lines.append(f"- [{c['priority']}] {TYPE_KO.get(c['type'], c['type'])} {c['id']} · {len(c['members'])}건{extra} → {c['action']}{done}")
    lines += ["",
              f"- 보안 확인 {routes['security_review']}건 → 묶지 않고 한 건씩 확인",
              f"- 결제·계정 {routes['single_review']}건 → 묶음에서 분리, 개별 검토",
              f"- 검토 큐 {routes['review_queue']}건 (조항 확인 실패, 확신도 낮음 등)",
              f"- 묶이지 않은 단독 건 {routes['cluster']}건", "",
              f"오늘 승인할 결정: {len(pending)}번"]
    return "\n".join(lines)


def try_tickets(items: list, key: str) -> dict:
    """직접 넣어 보기: 입력한 글 몇 건을 규칙 모드(AI 없음)로 파이프라인에 돌려, 마스킹된 결과만 돌려줍니다."""
    if not isinstance(items, list) or not items:
        raise ReviewError("글을 한 건 이상 넣어 주세요.")
    if len(items) > TRY_MAX_TICKETS:
        raise ReviewError(f"한 번에 {TRY_MAX_TICKETS}건까지 넣을 수 있습니다.")
    start = datetime.now(timezone.utc).replace(microsecond=0)
    tickets = []
    for i, item in enumerate(items):
        item = item if isinstance(item, dict) else {}
        subject, body = str(item.get("subject") or "").strip(), str(item.get("body") or "").strip()
        if not subject and not body:
            continue
        if len(subject) + len(body) > TRY_MAX_CHARS:
            raise ReviewError(f"글 하나는 제목과 본문을 합쳐 {TRY_MAX_CHARS}자까지 넣을 수 있습니다.")
        tickets.append({"ticket_id": f"TRY-{len(tickets) + 1:02d}", "channel": "queue", "subject": subject,
                        "body": body, "created_at": (start + timedelta(minutes=5 * i)).isoformat().replace("+00:00", "Z")})
    if not tickets:
        raise ReviewError("제목이나 본문을 입력해 주세요.")
    from agent.judges import RuleJudge       # langgraph는 이 기능에서만 필요하므로 여기서 불러옵니다
    from agent.run import run_batch, to_json
    batch = run_batch(tickets, [], key, RuleJudge())
    result = to_json(batch, {"name": "직접 넣어 보기", "mode": "rule"})
    keep = ("ticket_id", "subject", "body", "markers", "category", "policy_clause", "classify_reason", "route",
            "reasons", "cluster_id", "priority", "queue", "action", "approval", "billing", "security_rule",
            "billing_rule", "injection", "masked", "related_cluster_id")
    view = []
    for t in result["tickets"]:
        t = view_ticket({k: t[k] for k in keep if k in t})
        view.append(t)
    clusters = [{k: c[k] for k in ("id", "type", "members", "priority", "action", "approval")} |
                {"type_ko": TYPE_KO.get(c["type"], c["type"]), "evidence": _view_evidence(c["evidence"])}
                for c in result["clusters"]]
    return {"tickets": view, "clusters": clusters}


class App:
    def __init__(self, tracker: Tracker, run: str):
        self.tracker = tracker
        self.run = run
        self.lock = threading.Lock()  # SQLite 연결 하나를 여러 요청 스레드가 나눠 쓰므로 한 번에 하나씩
        self.try_key = secrets.token_hex(32)  # 직접 넣어 보기 전용 임시 가명 키 (서버를 켤 때마다 새로)

    def handle(self, method: str, path: str, payload: dict) -> tuple[int, dict]:
        with self.lock:
            return self._handle(method, path, payload)

    def _handle(self, method: str, path: str, payload: dict) -> tuple[int, dict]:
        t, run = self.tracker, self.run
        if method == "GET" and path == "/api/state":
            return 200, view_state(t.state(run))
        if method == "GET" and path == "/api/brief":
            return 200, {"text": brief(t.state(run))}
        if method == "GET" and path == "/api/runs":
            files = [f"{name}/{p.name}" for name, folder in RUN_DIRS.items() if folder.exists()
                     for p in sorted(folder.glob("*.json"))]
            source = Path(next((r["source"] for r in t.runs() if r["id"] == run), ""))
            return 200, {"current": f"{source.parent.name}/{source.name}", "files": files}
        if method == "POST" and path == "/api/load":
            name = str(payload.get("file", ""))
            # "samples/파일.json" 또는 "runs/파일.json"만 받습니다(경로 이동 방지).
            match = re.fullmatch(r"(samples|runs)/([\w.-]+\.json)", name)
            if not match or not (RUN_DIRS[match[1]] / match[2]).is_file():
                raise ReviewError("logs/samples/ 또는 logs/runs/ 안의 실행 결과 파일만 불러올 수 있습니다.")
            self.run = t.load_run(RUN_DIRS[match[1]] / match[2], reset=bool(payload.get("reset")))
            return 200, view_state(t.state(self.run))
        if method == "POST" and path == "/api/reset":
            # 지금 보고 있는 실행 결과의 검토 기록을 지우고 처음 상태로 되돌립니다(체험용).
            source = next((r["source"] for r in t.runs() if r["id"] == run), None)
            if not source:
                raise ReviewError("지금 불러온 실행 결과를 찾을 수 없습니다.")
            self.run = t.load_run(Path(source), reset=True)
            return 200, view_state(t.state(self.run))
        if method == "POST" and path == "/api/try":
            return 200, try_tickets(payload.get("tickets"), self.try_key)
        if method == "POST" and path == "/api/open":
            t.open_item(run, str(payload.get("cluster")), str(payload.get("item")))
            return 200, {"cluster": view_cluster(t.cluster(run, str(payload.get("cluster"))))}
        m = re.fullmatch(r"/api/(clusters|tickets)/([\w-]+)/review", path)
        if method == "POST" and m:
            kind, target = m.groups()
            action, note = str(payload.get("action", "")), str(payload.get("note") or "")[:300]
            if kind == "clusters":
                draft = payload.get("draft")
                t.review_cluster(run, target, action, note=note, confirmed=payload.get("confirmed") is True,
                                 excluded=[str(x) for x in payload.get("excluded") or []],
                                 ticket_id=payload.get("ticketId"),
                                 draft=str(draft)[:5000] if isinstance(draft, str) else None)
            else:
                t.review_ticket(run, target, action, note=note)
            return 200, {**view_state(t.state(run)), "done": action}
        return 404, {"error": "없는 경로입니다."}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # 요청 로그에 본문이 남지 않도록 경로만 찍습니다.
            print(f"{self.command} {self.path.split('?')[0]} {args[1] if len(args) > 1 else ''}")

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _api(self, method: str) -> None:
            payload = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._json(413, {"error": "요청이 너무 큽니다."})
                try:
                    payload = json.loads(self.rfile.read(length) or b"{}")
                except json.JSONDecodeError:
                    return self._json(400, {"error": "JSON 형식이 아닙니다."})
                if not isinstance(payload, dict):
                    return self._json(400, {"error": "JSON 객체를 보내 주세요."})
            try:
                status, data = app.handle(method, self.path.split("?")[0], payload)
            except ReviewError as e:
                status, data = 400, {"error": str(e)}
            except Exception as e:  # 예상 못 한 오류: 입력 내용은 남기지 않고 종류만 알립니다
                print(f"오류 {type(e).__name__} ({self.path.split('?')[0]})")
                status, data = 500, {"error": "처리 중 오류가 났습니다. 다른 입력으로 다시 시도해 주세요."}
            self._json(status, data)

        def do_GET(self) -> None:
            path = self.path.split("?")[0]
            if path.startswith("/api/"):
                return self._api("GET")
            name = "index.html" if path in ("", "/") else path.lstrip("/")
            file = (STATIC / name).resolve()
            if STATIC.resolve() not in file.parents or not file.is_file():
                return self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
            ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, file.read_bytes(), ctype)

        def do_POST(self) -> None:
            self._api("POST")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="묶음 검토 화면")
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN,
                        help="에이전트 실행 결과 JSON (기본: 저장소에 든 시연용 logs/samples/demo-ko-gemini.json)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--reset", action="store_true", help="이 실행 결과의 검토 기록을 지우고 처음 상태로")
    args = parser.parse_args()
    tracker = Tracker(args.db)
    app = App(tracker, tracker.load_run(args.run, reset=args.reset))
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    print(f"묶음 검토 화면: http://{args.host}:{args.port}  (실행 결과 {args.run}, 기록 {args.db})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
