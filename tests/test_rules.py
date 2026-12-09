"""규칙 묶기 범위와 허용 목록 테스트 (AI 호출 없음)."""
import pytest

from agent.rules import (
    RULE_BUNDLE_KINDS, Marker, cluster_priority, load_allowlist, rule_bundle_keys, shares_rule_marker,
)


def test_규칙_묶기는_contact_referral_link만_쓴다():
    assert RULE_BUNDLE_KINDS == {"contact", "referral_code", "link"}
    markers = [
        Marker("contact", pid="a" * 16), Marker("referral_code", pid="b" * 16), Marker("link", pid="c" * 16),
        Marker("order_no", pid="d" * 16), Marker("uncertain", pid="e" * 16),
        Marker("error_code", value="ERR-50213"), Marker("official", value="help@hwaro.example"),
    ]
    assert rule_bundle_keys(markers) == {"contact:" + "a" * 16, "referral_code:" + "b" * 16, "link:" + "c" * 16}


def test_uncertain만_같으면_규칙으로_묶지_않는다():
    a = [Marker("uncertain", pid="f" * 16)]
    b = [Marker("uncertain", pid="f" * 16)]
    assert shares_rule_marker(a, b) == set()


def test_공식_고객센터_주소를_쓴_정상_문의_여러_건은_규칙으로_묶이지_않는다():
    official = load_allowlist()
    assert official.is_official_contact("help@hwaro.example")
    assert official.is_official_contact("1588 0000")
    assert official.is_official_domain("https://support.hwaro.example/faq")
    assert not official.is_official_domain("bit.ly/vip-crypto")
    tickets = [
        [Marker("official", value="help@hwaro.example")],
        [Marker("official", value="help@hwaro.example"), Marker("official", value="support.hwaro.example")],
        [Marker("official", value="1588-0000"), Marker("official", value="help@hwaro.example")],
    ]
    for i in range(len(tickets)):
        for j in range(i + 1, len(tickets)):
            assert shares_rule_marker(tickets[i], tickets[j]) == set()


def test_흔적은_종류에_맞는_값만_가진다():
    with pytest.raises(ValueError):
        Marker("contact", value="010-1234-5678")  # 원래 값을 담으면 안 됨
    with pytest.raises(ValueError):
        Marker("unknown", pid="x" * 16)


def test_우선순위_규칙():
    assert cluster_priority("incident", 10) == "high"
    assert cluster_priority("incident", 9) == "medium"
    assert cluster_priority("campaign", 11) == "high"
    assert cluster_priority("repeat", 50) == "low"
