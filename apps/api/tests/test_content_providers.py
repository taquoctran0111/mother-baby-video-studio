import socket
from collections.abc import AsyncIterator

import httpx
import pytest

from app.modules.content_schemas import ResearchInput
from app.providers.content import (
    AllowlistResearchProvider,
    ClaimPipelineOutputModel,
    ClaimRelationModel,
    GroundedScriptProvider,
    KeyPointModel,
    OrderedClaimModel,
    ResearchDocument,
    ScriptInput,
    ThesisModel,
    _fallback_pipeline_plan,
    _validate_seed_url,
    extract_claim_candidates,
    key_point_evidence_in_paragraphs,
    normalize_paragraph_id,
    quote_in_paragraph,
    run_claim_pipeline,
    select_claims_for_target,
)


def test_extracts_only_verbatim_claim_candidates() -> None:
    text = (
        "Dinh dưỡng cân bằng hỗ trợ sức khỏe của mẹ và bé. "
        "Viện Dinh dưỡng khuyến nghị gia đình trao đổi với nhân viên y tế."
    )
    assert extract_claim_candidates(text) == [
        "Dinh dưỡng cân bằng hỗ trợ sức khỏe của mẹ và bé.",
        "Viện Dinh dưỡng khuyến nghị gia đình trao đổi với nhân viên y tế.",
    ]


def test_claim_pipeline_output_uses_camel_case_aliases() -> None:
    point = KeyPointModel(
        id="kp1",
        text="Trẻ cần được theo dõi.",
        paragraph_ids=["p1"],
        evidence="Trẻ cần được theo dõi.",
    )
    claim = OrderedClaimModel(
        id="c1",
        text="Trẻ cần được theo dõi.",
        key_point_id="kp1",
        role="evidence",
        quote="Trẻ cần được theo dõi.",
        paragraph_id="p1",
        needs_verification=False,
        relation=ClaimRelationModel(),
    )
    output = ClaimPipelineOutputModel(
        thesis="Cha mẹ cần biết khi nào trẻ cần được theo dõi.",
        audience_question="Khi nào trẻ cần được theo dõi?",
        key_points=[point],
        claims=[claim],
        rejected=[],
    )
    dumped = output.model_dump(by_alias=True)
    assert "keyPoints" in dumped
    assert "key_points" not in dumped
    assert dumped["keyPoints"][0]["paragraphIds"] == ["p1"]
    assert dumped["claims"][0]["keyPointId"] == "kp1"
    assert dumped["claims"][0]["paragraphId"] == "p1"


def test_quote_verification_normalizes_whitespace_and_unicode() -> None:
    paragraphs = [
        {"id": "p1", "text": "Tre\u0309 em   cần được theo dõi sức khỏe."},
        {"id": "p2", "text": "Khuyến nghị thay đổi dinh dưỡng."},
    ]
    assert quote_in_paragraph("Trẻ em cần được theo dõi sức khỏe.", paragraphs, "p1")
    assert not quote_in_paragraph(
        "Trẻ em cần được theo dõi sức khỏe.",
        paragraphs,
        "p2",
    )


def test_key_point_evidence_supports_numeric_and_multi_paragraph_ids() -> None:
    paragraphs = [
        {"id": "p7", "text": "Trẻ giảm hoặc mất cảm giác thèm ăn dẫn tới ăn không đủ lượng."},
        {"id": "p10", "text": "Trẻ không hợp tác khi ăn, khóc không chịu ăn."},
    ]
    evidence = (
        "Trẻ giảm hoặc mất cảm giác thèm ăn dẫn tới ăn không đủ lượng. "
        "+ Trẻ không hợp tác khi ăn, khóc không chịu ăn."
    )
    assert normalize_paragraph_id("10") == "p10"
    assert key_point_evidence_in_paragraphs(
        evidence,
        ["7", "10"],
        paragraphs,
    ) == ["p7", "p10"]


def test_ordered_claim_accepts_relation_override() -> None:
    claim_values = {
        "id": "c1",
        "text": "Trẻ sơ sinh cần được theo dõi sức khỏe.",
        "key_point_id": "kp1",
        "role": "evidence",
        "quote": "Trẻ sơ sinh cần được theo dõi sức khỏe.",
        "paragraph_id": "p1",
        "needs_verification": True,
        "relation": ClaimRelationModel(),
    }
    claim_values["relation"] = ClaimRelationModel(
        previous_claim_id="c0",
        type="cu_the_la",
    )
    claim = OrderedClaimModel.model_validate(claim_values)
    assert claim.relation.previous_claim_id == "c0"


@pytest.mark.asyncio
async def test_claim_pipeline_reports_too_few_key_points() -> None:
    class TwoKeyPointProvider:
        async def create_thesis(
            self,
            article_title: str,
            paragraphs: list[dict[str, str]],
        ) -> ThesisModel:
            del article_title
            return ThesisModel(
                thesis="Nguồn giải thích cách chăm sóc và theo dõi trẻ.",
                audience_question="Cha mẹ cần biết điều gì?",
                key_points=[
                    KeyPointModel(
                        id="kp1",
                        text="Trẻ cần được theo dõi.",
                        paragraph_ids=["p1"],
                        evidence=paragraphs[0]["text"],
                    ),
                    KeyPointModel(
                        id="kp2",
                        text="Cha mẹ nên trao đổi với nhân viên y tế.",
                        paragraph_ids=["p2"],
                        evidence=paragraphs[1]["text"],
                    ),
                ],
            )

    document = ResearchDocument(
        url="https://viendinhduong.vn/test",
        title="Chăm sóc trẻ",
        publisher="viendinhduong.vn",
        source_type="association",
        credibility="trusted",
        excerpt="Trẻ cần được theo dõi.",
        paragraphs=(
            {"id": "p1", "text": "Trẻ cần được theo dõi."},
            {"id": "p2", "text": "Cha mẹ nên trao đổi với nhân viên y tế."},
        ),
    )
    result = await run_claim_pipeline([document], TwoKeyPointProvider())

    validation = result["thesisValidation"]
    assert isinstance(validation, dict)
    assert validation["passed"] is False
    assert "tối thiểu 3" in str(validation["reason"])


def test_research_url_must_use_approved_domain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))],
    )
    assert _validate_seed_url("https://viendinhduong.vn/health") == (
        "https://viendinhduong.vn/health",
        "viendinhduong.vn",
        "association",
    )
    assert _validate_seed_url("https://www.unicef.org/vietnam/vi")[2] == "unicef"
    assert _validate_seed_url("https://www.who.int/vietnam/vi")[2] == "who"
    assert _validate_seed_url("https://benhviennhitrunguong.gov.vn/")[2] == "hospital"
    with pytest.raises(ValueError, match="not allowlisted"):
        _validate_seed_url("https://example.org/health")


def test_research_url_rejects_private_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValueError, match="public addresses"):
        _validate_seed_url("https://unicef.org/health")


def test_grounded_script_creates_draft_below_final_duration_limit() -> None:
    claims = [
        ScriptInput(text=f"claim-{index} evidence", claim_id=str(index))
        for index in range(5)
    ]
    scenes = GroundedScriptProvider().generate(claims, 60)
    assert len(scenes) == 5
    assert all(scene.claim_ids for scene in scenes)
    assert all(scene.on_screen_text == scene.narration for scene in scenes)
    assert sum(scene.duration_ms for scene in scenes) < 60_000


def test_research_input_rejects_blank_and_oversized_urls() -> None:
    with pytest.raises(ValueError):
        ResearchInput(urls=["   "])
    with pytest.raises(ValueError):
        ResearchInput(urls=["https://www.who.int/vietnam/" + ("x" * 2050)])


def test_claim_selection_targets_requested_duration() -> None:
    claims = [
        ScriptInput(text=" ".join(["evidence"] * word_count), claim_id=str(index))
        for index, word_count in enumerate((10, 20, 60, 40, 30, 25, 35, 15, 22, 18))
    ]

    selected = select_claims_for_target(claims, 75)
    duration_ms = sum(len(claim.text.split()) * 250 for claim in selected)

    assert 6 <= len(selected) <= 10
    assert abs(duration_ms - 75_000) <= 15_000


def test_fallback_pipeline_plan_uses_channel_topic_and_target() -> None:
    plan = _fallback_pipeline_plan(
        "Mother & Baby",
        "Pregnant women",
        "dinh dưỡng thai kỳ",
        75,
    )

    assert "dinh dưỡng thai kỳ" in plan.topic.lower()
    assert "75" in plan.idea
    assert plan.source_urls
    assert all(url.startswith("https://") for url in plan.source_urls)


def test_fallback_pipeline_plan_derives_topic_and_idea_from_research() -> None:
    from app.providers.content import ResearchDocument

    document = ResearchDocument(
        url="https://viendinhduong.vn/viem-hong-tre-em",
        title="Cách nhận biết và chăm sóc trẻ bị viêm họng",
        publisher="viendinhduong.vn",
        source_type="association",
        credibility="trusted",
        excerpt="Trẻ viêm họng có thể sốt, đau nuốt và cần được theo dõi.",
    )
    plan = _fallback_pipeline_plan(
        "Mother & Baby",
        "Phụ huynh có con nhỏ",
        None,
        75,
        [document],
    )

    assert "viêm họng" in plan.topic.lower()
    assert "viêm họng" in plan.title.lower()
    assert "viêm họng" in plan.idea.lower()
    assert "Trẻ viêm họng" in plan.idea


@pytest.mark.asyncio
async def test_research_skips_failed_source_and_keeps_valid_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))],
    )

    class FakeResponse:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code
            self.headers = {"content-type": "text/html"}
            self.encoding = "utf-8"

        async def aiter_bytes(self) -> AsyncIterator[bytes]:
            yield (
                b"<title>Cham soc so sinh theo WHO Viet Nam</title>"
                b"<p>WHO Viet Nam khuyen nghi theo doi suc khoe dinh ky "
                b"cho tre so sinh va gia dinh.</p>"
            )

    class FakeStream:
        def __init__(self, status_code: int) -> None:
            self.response = FakeResponse(status_code)

        async def __aenter__(self) -> FakeResponse:
            return self.response

        async def __aexit__(self, *args: object) -> None:
            return None

    class FakeClient:
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        def stream(self, *_args: object, **_kwargs: object) -> FakeStream:
            url = _args[1]
            status_code = 500 if "missing" in url else 200
            return FakeStream(status_code)

    monkeypatch.setattr(httpx, "AsyncClient", lambda *args, **kwargs: FakeClient())

    documents = await AllowlistResearchProvider().search(
        "newborn care",
        [
            "https://www.who.int/vietnam/vi/missing",
            "https://www.who.int/vietnam/vi",
        ],
    )

    assert len(documents) == 1
    assert documents[0].publisher == "www.who.int"
