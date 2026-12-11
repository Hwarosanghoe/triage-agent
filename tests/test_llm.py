"""llm.py 창구 테스트. 실제 API는 부르지 않고 가짜 client를 씁니다."""
import json
from types import SimpleNamespace

import pytest

from agent.llm import LLM, DailyLimitReached
from agent.safety import MaskedText, UnmaskedInputError


class FakeModels:
    def __init__(self, fail_first=0):
        self.generate_calls = []
        self.embed_calls = []
        self.fail_first = fail_first

    def generate_content(self, model, contents, config):
        if self.fail_first:
            self.fail_first -= 1
            raise SimpleNamespace_error(429)
        self.generate_calls.append(contents)
        return SimpleNamespace(text=json.dumps({"category": "spam", "clause": "P1.4"}))

    def embed_content(self, model, contents):
        self.embed_calls.append(list(contents))
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[float(len(t)), 1.0]) for t in contents])


class SimpleNamespace_error(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.code = code


def make(tmp_path, **kwargs):
    models = FakeModels(kwargs.pop("fail_first", 0))
    llm = LLM(client=SimpleNamespace(models=models), cache_dir=tmp_path, rpm=6000, sleep=lambda s: None, **kwargs)
    return llm, models


def test_마스킹_안_된_문자열은_생성과_임베딩_모두_거부(tmp_path):
    llm, models = make(tmp_path)
    with pytest.raises(UnmaskedInputError):
        llm.generate_json("분류", ["plain text"])
    with pytest.raises(UnmaskedInputError):
        llm.embed(["plain text"])
    assert models.generate_calls == [] and models.embed_calls == []


def test_MaskedText라도_원문_연락처가_남아_있으면_거부(tmp_path):
    llm, models = make(tmp_path)
    with pytest.raises(UnmaskedInputError):
        llm.embed([MaskedText("call me at 010-1234-5678")])
    with pytest.raises(UnmaskedInputError):
        llm.generate_json("분류", [MaskedText("mail kim@example.com now")])
    assert models.embed_calls == [] and models.generate_calls == []


def test_공식_고객센터_주소는_허용(tmp_path):
    llm, _ = make(tmp_path)
    llm.embed([MaskedText("I emailed help@hwaro.example yesterday")])


def test_생성_응답은_캐시되어_두_번째는_호출하지_않는다(tmp_path):
    llm, models = make(tmp_path)
    text = MaskedText("buy now [연락처#a3f9c2]")
    first = llm.generate_json("분류", [text], purpose="classify")
    second = llm.generate_json("분류", [text], purpose="classify")
    assert first == second == {"category": "spam", "clause": "P1.4"}
    assert len(models.generate_calls) == 1
    assert llm.usage_today() == 1
    assert "<<<TICKET_DATA" in models.generate_calls[0]


def test_임베딩은_텍스트별_파일_캐시(tmp_path):
    llm, models = make(tmp_path)
    a, b = MaskedText("login fails ERR-50213"), MaskedText("upload fails")
    llm.embed([a, b])
    again = LLM(client=SimpleNamespace(models=models), cache_dir=tmp_path, rpm=6000, sleep=lambda s: None)
    vectors = again.embed([b, a, MaskedText("new one")])
    assert models.embed_calls == [[a, b], ["new one"]]
    assert vectors[1] == [float(len(a)), 1.0]


def test_429는_재시도(tmp_path):
    llm, models = make(tmp_path, fail_first=2)
    assert llm.generate_json("분류", [MaskedText("hello")]) == {"category": "spam", "clause": "P1.4"}
    assert len(models.generate_calls) == 1


def test_하루_상한에_닿으면_새_호출을_막고_캐시는_쓴다(tmp_path):
    llm, models = make(tmp_path, daily_limit=1)
    cached = MaskedText("first")
    llm.generate_json("분류", [cached])
    with pytest.raises(DailyLimitReached):
        llm.generate_json("분류", [MaskedText("second")])
    assert llm.generate_json("분류", [cached]) == {"category": "spam", "clause": "P1.4"}
    assert len(models.generate_calls) == 1


def test_임베딩은_분당_건수를_넘지_않게_나눠_보낸다(tmp_path):
    now = [0.0]
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    models = FakeModels()
    llm = LLM(client=SimpleNamespace(models=models), cache_dir=tmp_path, rpm=6000, sleep=sleep, clock=lambda: now[0])
    llm.embed([MaskedText(f"text {i}") for i in range(135)])
    assert [len(c) for c in models.embed_calls] == [50, 50, 35]
    assert len(waits) >= 1 and sum(waits) >= 59     # 두 번째 50건은 1분 창이 비워진 뒤에 보냄


def test_하루_상한은_판단_호출만_센다(tmp_path):
    llm, models = make(tmp_path, daily_limit=1)
    llm.embed([MaskedText("a"), MaskedText("b")])
    assert llm.usage_today() == 0
    llm.generate_json("분류", [MaskedText("first")])
    assert llm.usage_today() == 1
