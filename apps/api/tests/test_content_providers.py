import socket

import pytest

from app.modules.content_schemas import ResearchInput
from app.providers.content import (
    GroundedScriptProvider,
    ScriptInput,
    _validate_seed_url,
    extract_claim_candidates,
)


def test_extracts_only_verbatim_claim_candidates() -> None:
    text = (
        "Dinh dưỡng cân bằng hỗ trợ sức khỏe của mẹ và bé. "
        "WHO khuyến nghị gia đình trao đổi với nhân viên y tế."
    )
    assert extract_claim_candidates(text) == [
        "Dinh dưỡng cân bằng hỗ trợ sức khỏe của mẹ và bé.",
        "WHO khuyến nghị gia đình trao đổi với nhân viên y tế.",
    ]


def test_research_url_must_use_approved_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))],
    )
    assert _validate_seed_url("https://www.who.int/health") == (
        "https://www.who.int/health",
        "www.who.int",
        "who",
    )
    with pytest.raises(ValueError, match="not allowlisted"):
        _validate_seed_url("https://example.org/health")


def test_research_url_rejects_private_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValueError, match="public addresses"):
        _validate_seed_url("https://who.int/health")


def test_grounded_script_requires_60_to_90_seconds_of_cited_claims() -> None:
    claims = [
        ScriptInput(text=f"claim-{index} " + "evidence " * 39, claim_id=str(index))
        for index in range(6)
    ]
    scenes = GroundedScriptProvider().generate(claims, 60)
    assert len(scenes) == 6
    assert all(scene.claim_ids for scene in scenes)
    assert sum(scene.duration_ms for scene in scenes) in range(60_000, 90_001)
    with pytest.raises(ValueError, match="6–10"):
        GroundedScriptProvider().generate(claims[:5], 60)
    with pytest.raises(ValueError, match="target"):
        GroundedScriptProvider().generate(claims, 90)


def test_research_input_rejects_blank_and_oversized_urls() -> None:
    with pytest.raises(ValueError):
        ResearchInput(urls=["   "])
    with pytest.raises(ValueError):
        ResearchInput(urls=["https://who.int/" + ("x" * 2050)])
