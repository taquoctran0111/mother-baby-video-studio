import asyncio
import ipaddress
import json
import re
import socket
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.core.config import settings

TRUSTED_DOMAINS = (
    "viendinhduong.vn",
    "unicef.org",
    "who.int",
    "benhviennhitrunguong.gov.vn",
)


@dataclass(frozen=True)
class ResearchDocument:
    url: str
    title: str
    publisher: str
    source_type: str
    credibility: str
    excerpt: str
    paragraphs: tuple[dict[str, str], ...] = ()
    cleaned_article: dict[str, object] | None = None


@dataclass(frozen=True)
class ScriptInput:
    text: str
    claim_id: str


@dataclass(frozen=True)
class GeneratedScene:
    narration: str
    on_screen_text: str
    visual_brief: str
    duration_ms: int
    claim_ids: list[str]


@dataclass(frozen=True)
class PipelinePlan:
    title: str
    topic: str
    idea: str
    source_urls: list[str]


class PipelineContentModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        alias_generator=to_camel,
        populate_by_name=True,
    )


class KeyPointModel(PipelineContentModel):
    id: str = Field(pattern=r"^kp[1-9][0-9]*$")
    text: str = Field(min_length=10, max_length=1000)
    paragraph_ids: list[str] = Field(min_length=1)
    evidence: str = Field(min_length=10, max_length=3000)


class ThesisModel(PipelineContentModel):
    thesis: str = Field(min_length=10, max_length=2000)
    audience_question: str = Field(min_length=10, max_length=1000)
    key_points: list[KeyPointModel] = Field(min_length=1, max_length=5)


class ClaimModel(PipelineContentModel):
    id: str = Field(pattern=r"^c[1-9][0-9]*$")
    text: str = Field(min_length=10, max_length=2000)
    key_point_id: str = Field(pattern=r"^kp[1-9][0-9]*$")
    role: Literal["hook", "context", "evidence", "explanation", "conclusion"]
    quote: str = Field(min_length=10, max_length=5000)
    paragraph_id: str = Field(pattern=r"^p[1-9][0-9]*$")
    needs_verification: bool


class ClaimReviewModel(PipelineContentModel):
    claim_id: str = Field(pattern=r"^c[1-9][0-9]*$")
    decision: Literal["keep", "rewrite", "drop"]
    reason: str = Field(min_length=10, max_length=2000)


class ClaimReviewBatchModel(PipelineContentModel):
    reviews: list[ClaimReviewModel]


class RejectedClaimModel(PipelineContentModel):
    claim_id: str
    reason: str = Field(min_length=10, max_length=2000)


class ClaimRelationModel(PipelineContentModel):
    previous_claim_id: str | None = None
    type: Literal["vi_vay", "nhung", "cu_the_la"] | None = None


class OrderedClaimModel(ClaimModel):
    relation: ClaimRelationModel = ClaimRelationModel()


class ClaimPipelineOutputModel(PipelineContentModel):
    thesis: str
    audience_question: str
    key_points: list[KeyPointModel]
    claims: list[OrderedClaimModel]
    rejected: list[RejectedClaimModel]


class ResearchProvider(Protocol):
    async def search(self, topic: str, seed_urls: Sequence[str]) -> list[ResearchDocument]: ...


class ScriptProvider(Protocol):
    def generate(
        self, claims: Sequence[ScriptInput], target_duration_sec: int
    ) -> list[GeneratedScene]: ...


class PipelineIdeaProvider(Protocol):
    async def generate(
        self,
        channel_name: str,
        audience: str,
        tone: str,
        topic: str | None,
        target_duration_sec: int,
        research_documents: Sequence["ResearchDocument"] = (),
    ) -> PipelinePlan: ...


class ClaimPipelineProvider(Protocol):
    async def create_thesis(
        self,
        article_title: str,
        paragraphs: Sequence[dict[str, str]],
    ) -> ThesisModel: ...

    async def create_claims(
        self,
        thesis: ThesisModel,
        paragraphs: Sequence[dict[str, str]],
    ) -> list[ClaimModel]: ...

    async def review_claims(
        self,
        thesis: ThesisModel,
        claims: Sequence[ClaimModel],
        paragraphs: Sequence[dict[str, str]],
    ) -> ClaimReviewBatchModel: ...

    async def rewrite_claim(
        self,
        thesis: ThesisModel,
        claim: ClaimModel,
        review_reason: str,
        paragraphs: Sequence[dict[str, str]],
    ) -> ClaimModel: ...


def research_provider() -> ResearchProvider:
    return AllowlistResearchProvider()


def script_provider() -> ScriptProvider:
    return GroundedScriptProvider()


CURATED_PIPELINE_URLS = (
    "https://viendinhduong.vn/",
    "https://www.unicef.org/vietnam/vi",
    "https://www.who.int/vietnam/vi",
    "https://benhviennhitrunguong.gov.vn/",
)


def _fallback_pipeline_plan(
    channel_name: str,
    audience: str,
    topic: str | None,
    target_duration_sec: int,
    research_documents: Sequence[ResearchDocument] = (),
) -> PipelinePlan:
    del channel_name
    subject = topic.strip() if topic and topic.strip() else ""
    source_subject = ""
    if not subject and research_documents:
        source_subject = " ".join(research_documents[0].title.split())[:180].strip(" .:-")
        if source_subject:
            subject = source_subject
    if not subject:
        subject = "sức khỏe mẹ và bé"

    title = (
        subject
        if subject.lower().startswith(("hướng dẫn", "cách", "tìm hiểu"))
        else f"Hướng dẫn {subject}"
    )
    publishers = list(dict.fromkeys(document.publisher for document in research_documents))
    source_names = ", ".join(publishers[:4])
    idea = (
        f"Video giáo dục khoảng {target_duration_sec} giây về {subject}, "
        f"dành cho {audience or 'gia đình mẹ và bé'}, tập trung vào thông tin có thể "
        f"xác minh từ các nguồn Việt Nam."
    )
    if source_names:
        idea += f" Nguồn nghiên cứu: {source_names}."
    if research_documents:
        highlights = []
        for document in research_documents[:4]:
            excerpt = " ".join(document.excerpt.split())
            if excerpt:
                highlights.append(f"{document.title}: {excerpt[:700]}")
        if highlights:
            idea += " Tóm tắt nghiên cứu: " + " ".join(highlights)
    return PipelinePlan(
        title=title[:240],
        topic=subject[:4000],
        idea=idea[:10000],
        source_urls=list(CURATED_PIPELINE_URLS),
    )


class OpenAIPipelineIdeaProvider:
    async def generate(
        self,
        channel_name: str,
        audience: str,
        tone: str,
        topic: str | None,
        target_duration_sec: int,
        research_documents: Sequence[ResearchDocument] = (),
    ) -> PipelinePlan:
        api_key = settings.openai_api_key.get_secret_value()
        if not api_key:
            return _fallback_pipeline_plan(
                channel_name, audience, topic, target_duration_sec, research_documents
            )

        research_context = []
        for document in research_documents[:6]:
            excerpt = " ".join(document.excerpt.split())[:1200]
            research_context.append(
                f"- Tiêu đề: {document.title}\n"
                f"  Nguồn: {document.publisher}\n"
                f"  Nội dung: {excerpt}"
            )
        research_block = "\n".join(research_context)
        subject_instruction = (
            f"Chủ đề do người dùng yêu cầu: {topic}. "
            "Tiêu đề, topic và idea bắt buộc phản ánh đúng chủ đề này."
            if topic
            else "Người dùng không cung cấp chủ đề. "
            "Xác định một chủ đề cụ thể từ tiêu đề và nội dung nghiên cứu; "
            "không được dùng tiêu đề chung 'Sức khỏe mẹ và bé' hoặc 'Dinh dưỡng mẹ và bé'."
        )

        prompt = (
            "Tạo một kế hoạch nội dung mẹ và bé bằng tiếng Việt. "
            "Chỉ trả JSON với title, topic, idea và sourceUrls. "
            "sourceUrls phải là URL HTTPS cụ thể thuộc 4 nguồn Việt Nam: "
            "Viện Dinh dưỡng (viendinhduong.vn), UNICEF Việt Nam (unicef.org/vietnam), "
            "WHO Việt Nam (who.int/vietnam) hoặc Bệnh viện Nhi Trung ương "
            "(benhviennhitrunguong.gov.vn). "
            "Không tự bịa dẫn chứng y tế. "
            f"Kênh: {channel_name}; đối tượng: {audience}; giọng: {tone}; "
            f"{subject_instruction} "
            f"thời lượng: {target_duration_sec} giây."
            "\nDữ liệu research thực tế:\n"
            f"{research_block or '- Chưa có nội dung research.'}"
            "\nYêu cầu nội dung: "
            "title là tiêu đề hấp dẫn nhưng bám sát chủ đề đã nghiên cứu; "
            "topic là một cụm chủ đề cụ thể, không dùng cụm chung chung; "
            "idea phải mô tả góc tiếp cận, nội dung cốt lõi, đối tượng và nguồn "
            "đã nghiên cứu, không chỉ nêu một câu khẩu hiệu."
        )
        try:
            async with httpx.AsyncClient(
                timeout=30, follow_redirects=False, trust_env=False
            ) as client:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": settings.openai_text_model,
                        "temperature": 0.2,
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                response.raise_for_status()
                payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            plan = json.loads(content)
            supplied_topic = topic.strip() if topic and topic.strip() else ""
            if supplied_topic:
                generated_topic = supplied_topic
            else:
                generated_topic = str(plan.get("topic") or "").strip()
                generic_topics = {
                    "sức khỏe mẹ và bé",
                    "dinh dưỡng mẹ và bé",
                    "hướng dẫn sức khỏe mẹ và bé",
                }
                if not generated_topic or generated_topic.lower() in generic_topics:
                    generated_topic = _derive_research_topic(research_documents)
            source_urls = [
                str(url).strip()
                for url in plan.get("sourceUrls", [])
                if isinstance(url, str) and str(url).strip()
            ]
            if not source_urls:
                source_urls = list(CURATED_PIPELINE_URLS)

            generated_title = str(plan.get("title") or "").strip()
            generic_titles = {
                "hướng dẫn sức khỏe mẹ và bé",
                "hướng dẫn sức khỏe mẹ và bé an toàn",
                "sức khỏe mẹ và bé",
            }
            if not generated_title or generated_title.lower() in generic_titles:
                generated_title = (
                    generated_topic
                    if generated_topic.lower().startswith(("hướng dẫn", "cách", "tìm hiểu"))
                    else f"Hướng dẫn {generated_topic}"
                )
            generated_idea = str(
                plan.get("idea")
                or f"Video giáo dục về {generated_topic} dành cho gia đình mẹ và bé."
            ).strip()
            if generated_topic.lower() not in generated_idea.lower():
                generated_idea = f"Chủ đề: {generated_topic}. " + generated_idea
            publishers = list(dict.fromkeys(document.publisher for document in research_documents))
            if publishers:
                source_label = ", ".join(publishers[:4])
                if source_label not in generated_idea:
                    generated_idea += f" Nguồn nghiên cứu: {source_label}."
            return PipelinePlan(
                title=generated_title[:240],
                topic=generated_topic[:4000],
                idea=generated_idea[:10000],
                source_urls=source_urls[:10],
            )
        except (httpx.HTTPError, KeyError, TypeError, ValueError, json.JSONDecodeError):
            return _fallback_pipeline_plan(channel_name, audience, topic, target_duration_sec)


def pipeline_idea_provider() -> PipelineIdeaProvider:
    return OpenAIPipelineIdeaProvider()


def normalize_claim_text(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def quote_in_paragraph(quote: str, paragraphs: Sequence[dict[str, str]], paragraph_id: str) -> bool:
    normalized_id = normalize_paragraph_id(paragraph_id)
    paragraph = next(
        (
            item["text"]
            for item in paragraphs
            if normalize_paragraph_id(item["id"]) == normalized_id
        ),
        None,
    )
    return paragraph is not None and normalize_claim_text(quote) in normalize_claim_text(paragraph)


def normalize_paragraph_id(value: str) -> str:
    text = value.strip().lower()
    if text.isdigit():
        return f"p{text}"
    if re.fullmatch(r"p[1-9][0-9]*", text):
        return text
    return text


def key_point_evidence_in_paragraphs(
    evidence: str,
    paragraph_ids: Sequence[str],
    paragraphs: Sequence[dict[str, str]],
) -> list[str]:
    normalized_evidence = normalize_claim_text(evidence)
    matched_ids: list[str] = []
    selected_ids = {
        normalize_paragraph_id(value)
        for value in paragraph_ids
    }
    selected_paragraphs = [
        item
        for item in paragraphs
        if normalize_paragraph_id(item["id"]) in selected_ids
    ]

    for paragraph in selected_paragraphs:
        normalized_id = normalize_paragraph_id(paragraph["id"])
        normalized_paragraph = normalize_claim_text(paragraph["text"])
        if normalized_evidence and normalized_evidence in normalized_paragraph:
            matched_ids.append(normalized_id)
            continue
        for fragment in re.split(r"\s+[+•]\s+|(?<=[.!?])\s+", evidence):
            normalized_fragment = normalize_claim_text(fragment)
            if len(normalized_fragment) >= 25 and normalized_fragment in normalized_paragraph:
                matched_ids.append(normalized_id)
                break

    if matched_ids:
        return matched_ids

    matched_across_selected = [
        normalize_claim_text(
            item["text"]
        )
        for item in paragraphs
        if normalize_paragraph_id(item["id"])
        in {normalize_paragraph_id(value) for value in paragraph_ids}
    ]
    if matched_across_selected:
        combined = " ".join(matched_across_selected)
        if normalized_evidence in combined:
            return [
                normalize_paragraph_id(value)
                for value in paragraph_ids
                if normalize_paragraph_id(value) in {
                    normalize_paragraph_id(item["id"]) for item in paragraphs
                }
            ]

    return []


def claim_pipeline_provider() -> ClaimPipelineProvider:
    return OpenAIClaimPipelineProvider()


class OpenAIClaimPipelineProvider:
    async def _call_json(
        self,
        prompt: str,
    ) -> dict[str, object]:
        api_key = settings.openai_api_key.get_secret_value()
        if not api_key:
            raise ValueError("OpenAI API key is not configured")
        async with httpx.AsyncClient(
            timeout=60,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.openai_text_model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            response.raise_for_status()
            payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError("LLM claim pipeline returned invalid JSON")
        return parsed

    async def create_thesis(
        self,
        article_title: str,
        paragraphs: Sequence[dict[str, str]],
    ) -> ThesisModel:
        prompt = (
            "Bạn là biên tập viên nghiên cứu y tế. Chỉ trả JSON.\n"
            "Nhiệm vụ: tìm thesis, câu hỏi mà bài trả lời cho độc giả, và 3–5 key_points.\n"
            "Không tạo claim ở bước này. Mỗi key_point phải có bằng chứng nguyên văn "
            "trong evidence và paragraph_ids chỉ đoạn chứa bằng chứng đó.\n"
            'JSON: {"thesis":"...", "audienceQuestion":"...", "keyPoints":[{"id":"kp1",'
            '"text":"...", "paragraphIds":["p2"], "evidence":"..."}]}\n'
            f"Tiêu đề: {article_title}\n"
            "Các đoạn đã đánh số:\n"
            + "\n".join(f'{item["id"]}: {item["text"]}' for item in paragraphs)
        )
        payload = await self._call_json(prompt)
        key_point_items = payload.get("keyPoints")
        key_point_items = key_point_items if isinstance(key_point_items, list) else []
        normalized_key_points: list[dict[str, object]] = []
        for item in key_point_items:
            if not isinstance(item, dict):
                continue
            raw_ids = item.get("paragraphIds")
            paragraph_ids = (
                [
                    normalize_paragraph_id(str(paragraph_id))
                    for paragraph_id in raw_ids
                ]
                if isinstance(raw_ids, list)
                else []
            )
            normalized_key_points.append(
                {
                    "id": item.get("id"),
                    "text": item.get("text"),
                    "paragraph_ids": paragraph_ids,
                    "evidence": item.get("evidence"),
                }
            )
        return ThesisModel.model_validate(
            {
                "thesis": payload.get("thesis"),
                "audience_question": payload.get("audienceQuestion"),
                "key_points": normalized_key_points,
            }
        )

    async def create_claims(
        self,
        thesis: ThesisModel,
        paragraphs: Sequence[dict[str, str]],
    ) -> list[ClaimModel]:
        prompt = (
            "Chỉ trả JSON. Trích claim theo từng key_point, tối đa 2 claim/mỗi key_point.\n"
            "Claim phải phục vụ thesis và mỗi claim text không nói hơn quote. "
            "Claim phải đọc độc lập, không dùng đại từ mơ hồ như 'nó', 'điều này'.\n"
            "role chỉ nhận hook, context, evidence, explanation hoặc conclusion.\n"
            'JSON: {"claims":[{"id":"c1","text":"...","keyPointId":"kp1",'
            '"role":"evidence","quote":"nguyên văn","paragraphId":"p2",'
            '"needsVerification":false}]}\n'
            f"Thesis: {thesis.thesis}\n"
            "Key points:\n"
            + "\n".join(
                f"{point.id}: {point.text}; evidence={point.evidence}; "
                f"paragraphs={point.paragraph_ids}"
                for point in thesis.key_points
            )
            + "\nCác đoạn:\n"
            + "\n".join(f'{item["id"]}: {item["text"]}' for item in paragraphs)
        )
        payload = await self._call_json(prompt)
        claims: list[ClaimModel] = []
        claim_items = payload.get("claims")
        for item in claim_items if isinstance(claim_items, list) else []:
            if not isinstance(item, dict):
                continue
            claims.append(
                ClaimModel.model_validate(
                    {
                        "id": item.get("id"),
                        "text": item.get("text"),
                        "key_point_id": item.get("keyPointId"),
                        "role": item.get("role"),
                        "quote": item.get("quote"),
                        "paragraph_id": item.get("paragraphId"),
                        "needs_verification": item.get("needsVerification"),
                    }
                )
            )
        return claims

    async def review_claims(
        self,
        thesis: ThesisModel,
        claims: Sequence[ClaimModel],
        paragraphs: Sequence[dict[str, str]],
    ) -> ClaimReviewBatchModel:
        del paragraphs
        prompt = (
            "Chỉ trả JSON. Dùng một lượt đánh giá riêng cho toàn bộ claims.\n"
            "Với mỗi claim kiểm tra: có phục vụ thesis, text đúng quote không nói quá/không thêm "
            "thông tin, đọc riêng có hiểu không, có trùng claim khác không.\n"
            'JSON: {"reviews":[{"claimId":"c1","decision":"keep|rewrite|drop","reason":"..."}]}\n'
            f"Thesis: {thesis.thesis}\n"
            "Claims:\n"
            + "\n".join(
                f'{claim.id}: text="{claim.text}"; quote="{claim.quote}"; role={claim.role}'
                for claim in claims
            )
        )
        payload = await self._call_json(prompt)
        reviews: list[ClaimReviewModel] = []
        review_items = payload.get("reviews")
        for item in review_items if isinstance(review_items, list) else []:
            if not isinstance(item, dict):
                continue
            reviews.append(
                ClaimReviewModel.model_validate(
                    {
                        "claim_id": item.get("claimId"),
                        "decision": item.get("decision"),
                        "reason": item.get("reason"),
                    }
                )
            )
        return ClaimReviewBatchModel(reviews=reviews)

    async def rewrite_claim(
        self,
        thesis: ThesisModel,
        claim: ClaimModel,
        review_reason: str,
        paragraphs: Sequence[dict[str, str]],
    ) -> ClaimModel:
        prompt = (
            "Chỉ trả JSON. Sửa claim rewrite để bám chính xác quote, không nói quá, đọc độc lập "
            "và không lặp claim khác. Quote giữ nguyên văn; không thay paragraphId.\n"
            'JSON: {"id":"c1","text":"...","keyPointId":"kp1","role":"evidence",'
            '"quote":"nguyên văn","paragraphId":"p2","needsVerification":false}\n'
            f"Thesis: {thesis.thesis}\n"
            f"Lý do rewrite: {review_reason}\n"
            f"Claim hiện tại: {claim.model_dump_json(by_alias=True)}\n"
            "Các đoạn:\n"
            + "\n".join(f'{item["id"]}: {item["text"]}' for item in paragraphs)
        )
        payload = await self._call_json(prompt)
        return ClaimModel.model_validate(
            {
                "id": payload.get("id"),
                "text": payload.get("text"),
                "key_point_id": payload.get("keyPointId"),
                "role": payload.get("role"),
                "quote": payload.get("quote"),
                "paragraph_id": payload.get("paragraphId"),
                "needs_verification": payload.get("needsVerification"),
            }
        )


async def run_claim_pipeline(
    documents: Sequence[ResearchDocument],
    provider: ClaimPipelineProvider,
    checkpoint: Callable[[str, dict[str, object]], Awaitable[None]] | None = None,
) -> dict[str, object]:
    final_thesis = ""
    final_audience_question = ""
    final_key_points: list[KeyPointModel] = []
    final_claims: list[OrderedClaimModel] = []
    rejected: list[RejectedClaimModel] = []
    thesis_validation: dict[str, object] = {}

    async def save_step(step: str, payload: dict[str, object]) -> None:
        nonlocal thesis_validation
        if step == "thesisValidation":
            thesis_validation = payload
        if checkpoint is not None:
            await checkpoint(step, payload)

    for document in documents:
        paragraphs = list(document.paragraphs)
        if not paragraphs:
            await save_step(
                "thesisValidation",
                {
                    "passed": False,
                    "reason": "Không tìm thấy đoạn thân bài sau khi làm sạch.",
                    "thesisFound": False,
                    "keyPointCount": 0,
                    "evidencedKeyPointCount": 0,
                },
            )
            continue
        await save_step(
            "cleaned",
            {
                "url": document.url,
                "title": document.title,
                "paragraphs": [*paragraphs],
            },
        )

        try:
            thesis = await provider.create_thesis(document.title, paragraphs)
        except (httpx.HTTPError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            await save_step(
                "thesisValidation",
                {
                    "passed": False,
                    "reason": "LLM không trả thesis/key_points hợp lệ.",
                    "detail": str(exc)[:2000],
                    "thesisFound": False,
                    "keyPointCount": 0,
                    "evidencedKeyPointCount": 0,
                },
            )
            rejected.append(
                RejectedClaimModel(
                    claim_id="article",
                    reason="Không thể xác định thesis hoặc key_points có bằng chứng.",
                )
            )
            continue

        evidenced_points: list[KeyPointModel] = []
        evidence_failures: list[dict[str, str]] = []
        for point in thesis.key_points:
            paragraph_ids = key_point_evidence_in_paragraphs(
                point.evidence,
                point.paragraph_ids,
                paragraphs,
            )
            if paragraph_ids:
                evidenced_points.append(
                    KeyPointModel(
                        id=point.id,
                        text=point.text,
                        paragraph_ids=paragraph_ids,
                        evidence=point.evidence,
                    )
                )
            else:
                evidence_failures.append(
                    {
                        "keyPointId": point.id,
                        "reason": "Evidence không khớp nguyên văn trong paragraph_ids.",
                    }
                )
        if not thesis.thesis or len(evidenced_points) < 3:
            if not thesis.thesis:
                reason = "Không tìm thấy thesis hợp lệ."
            elif len(thesis.key_points) < 3:
                reason = (
                    f"Chỉ tìm được {len(thesis.key_points)} key_point "
                    "trong khi cần tối thiểu 3."
                )
            else:
                reason = (
                    f"Chỉ có {len(evidenced_points)}/{len(thesis.key_points)} key_point "
                    "có evidence khớp đúng đoạn nguồn."
                )
            await save_step(
                "thesisValidation",
                {
                    "passed": False,
                    "reason": reason,
                    "thesisFound": bool(thesis.thesis),
                    "keyPointCount": len(thesis.key_points),
                    "evidencedKeyPointCount": len(evidenced_points),
                    "evidenceFailures": evidence_failures,
                },
            )
            rejected.append(
                RejectedClaimModel(
                    claim_id="article",
                    reason="Bài không có thesis hoặc còn dưới 3 key_point có bằng chứng.",
                )
            )
            continue

        await save_step(
            "thesisValidation",
            {
                "passed": True,
                "reason": "Đạt thesis và 3 key_point có evidence khớp nguồn.",
                "thesisFound": True,
                "keyPointCount": len(thesis.key_points),
                "evidencedKeyPointCount": len(evidenced_points),
                "evidenceFailures": evidence_failures,
            },
        )
        thesis = ThesisModel(
            thesis=thesis.thesis,
            audience_question=thesis.audience_question,
            key_points=evidenced_points[:5],
        )
        await save_step(
            "thesis",
            {
                "thesis": thesis.thesis,
                "audienceQuestion": thesis.audience_question,
                "keyPoints": [point.model_dump(by_alias=True) for point in thesis.key_points],
            },
        )
        claims = await provider.create_claims(thesis, paragraphs)
        await save_step(
            "claimDraft",
            {
                "claims": [claim.model_dump(by_alias=True) for claim in claims],
            },
        )

        valid_claims: list[ClaimModel] = []
        key_point_counts: dict[str, int] = {}
        seen_text: set[str] = set()
        for claim in claims:
            if not quote_in_paragraph(claim.quote, paragraphs, claim.paragraph_id):
                rejected.append(
                    RejectedClaimModel(
                        claim_id=claim.id,
                        reason="Quote không nằm trong đúng đoạn paragraph_id.",
                    )
                )
                continue
            if claim.key_point_id not in {point.id for point in thesis.key_points}:
                rejected.append(
                    RejectedClaimModel(
                        claim_id=claim.id,
                        reason="Claim không thuộc key_point có bằng chứng.",
                    )
                )
                continue
            if key_point_counts.get(claim.key_point_id, 0) >= 2:
                rejected.append(
                    RejectedClaimModel(
                        claim_id=claim.id,
                        reason="Key_point đã đạt tối đa 2 claim.",
                    )
                )
                continue
            normalized = normalize_claim_text(claim.text)
            if normalized in seen_text:
                rejected.append(
                    RejectedClaimModel(
                        claim_id=claim.id,
                        reason="Claim trùng một claim đã giữ.",
                    )
                )
                continue
            seen_text.add(normalized)
            key_point_counts[claim.key_point_id] = key_point_counts.get(claim.key_point_id, 0) + 1
            valid_claims.append(claim)

        for review_round in range(2):
            if not valid_claims:
                break
            batch = await provider.review_claims(thesis, valid_claims, paragraphs)
            await save_step(
                f"claimReviewRound{review_round + 1}",
                {
                    "reviews": [review.model_dump(by_alias=True) for review in batch.reviews],
                },
            )
            review_by_id = {review.claim_id: review for review in batch.reviews}
            survivors: list[ClaimModel] = []
            rewrite_requests: list[tuple[ClaimModel, ClaimReviewModel]] = []
            for claim in valid_claims:
                review = review_by_id.get(claim.id)
                if review is None or review.decision == "drop":
                    rejected.append(
                        RejectedClaimModel(
                            claim_id=claim.id,
                            reason=review.reason if review else "LLM không trả đánh giá cho claim.",
                        )
                    )
                elif review.decision == "rewrite":
                    rewrite_requests.append((claim, review))
                else:
                    survivors.append(claim)

            rewritten: list[ClaimModel] = []
            for claim, review in rewrite_requests:
                try:
                    rewritten_claim = await provider.rewrite_claim(
                        thesis,
                        claim,
                        review.reason,
                        paragraphs,
                    )
                except (httpx.HTTPError, KeyError, TypeError, ValueError, json.JSONDecodeError):
                    rejected.append(
                        RejectedClaimModel(
                            claim_id=claim.id,
                            reason="Không rewrite được claim và đã bị loại.",
                        )
                    )
                    continue
                if not quote_in_paragraph(
                    rewritten_claim.quote,
                    paragraphs,
                    rewritten_claim.paragraph_id,
                ):
                    rejected.append(
                        RejectedClaimModel(
                            claim_id=claim.id,
                            reason="Claim rewrite có quote không nằm trong đúng đoạn.",
                        )
                    )
                else:
                    rewritten.append(rewritten_claim)

            if rewritten:
                await save_step(
                    f"claimRewriteRound{review_round + 1}",
                    {
                        "claims": [claim.model_dump(by_alias=True) for claim in rewritten],
                    },
                )
            valid_claims = [*survivors, *rewritten]
            if rewritten:
                continue
            break

        kept = valid_claims
        final_review = await provider.review_claims(thesis, kept, paragraphs)
        review_by_id = {review.claim_id: review for review in final_review.reviews}
        kept = [
            claim
            for claim in kept
            if review_by_id.get(claim.id) is not None
            and review_by_id[claim.id].decision == "keep"
        ]

        for claim in kept:
            final_claim = OrderedClaimModel(
                id=claim.id,
                text=claim.text,
                key_point_id=claim.key_point_id,
                role=claim.role,
                quote=claim.quote,
                paragraph_id=claim.paragraph_id,
                needs_verification=claim.needs_verification,
                relation=ClaimRelationModel(),
            )
            if any(
                existing.id == final_claim.id
                or normalize_claim_text(existing.text) == normalize_claim_text(final_claim.text)
                for existing in final_claims
            ):
                continue
            final_claims.append(final_claim)

        if not final_thesis:
            final_thesis = thesis.thesis
            final_audience_question = thesis.audience_question
            final_key_points = thesis.key_points

    role_order = {
        "hook": 0,
        "context": 1,
        "evidence": 2,
        "explanation": 3,
        "conclusion": 4,
    }
    final_claims.sort(key=lambda claim: role_order[claim.role])

    previous_id: str | None = None
    previous_claim: OrderedClaimModel | None = None
    ordered: list[OrderedClaimModel] = []
    for claim in final_claims:
        relation_type: Literal["vi_vay", "nhung", "cu_the_la"] | None = None
        if previous_claim is not None:
            if claim.role == "conclusion":
                relation_type = "vi_vay"
            elif claim.role == "evidence" and claim.key_point_id == previous_claim.key_point_id:
                relation_type = "cu_the_la"
        claim_values = claim.model_dump(by_alias=True)
        claim_values["relation"] = ClaimRelationModel(
            previous_claim_id=previous_id,
            type=relation_type,
        )
        claim_with_relation = OrderedClaimModel.model_validate(claim_values)
        ordered.append(claim_with_relation)
        previous_id = claim.id
        previous_claim = claim

    output = ClaimPipelineOutputModel(
        thesis=final_thesis,
        audience_question=final_audience_question,
        key_points=final_key_points,
        claims=ordered,
        rejected=rejected,
    )
    result = output.model_dump(by_alias=True)
    result["thesisValidation"] = thesis_validation
    await save_step("final", result)
    return result


def _derive_research_topic(research_documents: Sequence[ResearchDocument]) -> str:
    if not research_documents:
        return "sức khỏe mẹ và bé"
    title = " ".join(research_documents[0].title.split()).strip(" .:-")
    return title[:4000] if title else "sức khỏe mẹ và bé"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = False
        self.skip_depth = 0
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self.skip_depth += 1
        if tag == "title":
            self.title = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self.skip_depth:
            self.skip_depth -= 1
        if tag == "title":
            self.title = False

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if not text or self.skip_depth:
            return
        if self.title:
            self.title_parts.append(text)
        elif len(text) > 30:
            self.text_parts.append(text)


async def extract_readability_article(
    html: str,
    url: str,
    title: str = "",
) -> dict[str, object]:
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "extract_readability.mjs"
    payload = json.dumps({"html": html, "url": url, "title": title}, ensure_ascii=False)
    process = await asyncio.create_subprocess_exec(
        "node",
        str(script_path),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate(payload.encode("utf-8"))
    if process.returncode != 0:
        raise ValueError(
            "Readability extraction failed: "
            + stderr.decode("utf-8", errors="replace").strip()[:500]
        )
    parsed = json.loads(stdout.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Readability extraction returned invalid JSON")
    return parsed


def _classify_host(host: str) -> tuple[str, str] | None:
    normalized = host.lower().rstrip(".")
    for domain, source_type in (
        ("who.int", "who"),
        ("unicef.org", "unicef"),
        ("viendinhduong.vn", "association"),
        ("benhviennhitrunguong.gov.vn", "hospital"),
    ):
        if normalized == domain or normalized.endswith(f".{domain}"):
            return source_type, domain
    return None


def _validate_seed_url(value: str) -> tuple[str, str, str]:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Research URLs must be HTTPS URLs on approved domains without query strings"
        )
    classification = _classify_host(parsed.hostname)
    if classification is None:
        raise ValueError("Research URL domain is not allowlisted")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Research URL host could not be resolved") from exc
    if not addresses or any(
        not ipaddress.ip_address(address[4][0]).is_global for address in addresses
    ):
        raise ValueError("Research URL host must resolve only to public addresses")
    return value, parsed.hostname, classification[0]


class AllowlistResearchProvider:
    async def search(self, topic: str, seed_urls: Sequence[str]) -> list[ResearchDocument]:
        del topic
        documents: list[ResearchDocument] = []
        async with httpx.AsyncClient(
            timeout=10, follow_redirects=False, trust_env=False, max_redirects=0
        ) as client:
            for seed_url in seed_urls:
                try:
                    url, host, source_type = _validate_seed_url(seed_url)
                    content = bytearray()
                    async with client.stream(
                        "GET", url, headers={"Accept": "text/html,application/xhtml+xml"}
                    ) as response:
                        if response.status_code != 200:
                            raise ValueError(
                                f"Research source returned HTTP {response.status_code}: {url}"
                            )
                        if "text/html" not in response.headers.get("content-type", "").lower():
                            raise ValueError(
                                f"Research source is not an HTML page: {url}"
                            )
                        async for chunk in response.aiter_bytes():
                            if len(content) + len(chunk) > 1_000_000:
                                raise ValueError(
                                    f"Research source exceeds the 1 MB limit: {url}"
                                )
                            content.extend(chunk)
                        encoding = response.encoding or "utf-8"
                    parser = _TextExtractor()
                    parser.feed(content.decode(encoding, errors="replace"))
                    title = " ".join(parser.title_parts).strip()
                    html_text = content.decode(encoding, errors="replace")
                    cleaned = await extract_readability_article(html_text, url, title)
                    cleaned_items = cleaned.get("paragraphs")
                    paragraph_items = cleaned_items if isinstance(cleaned_items, list) else []
                    paragraphs = [
                        {"id": str(item["id"]), "text": str(item["text"])}
                        for item in paragraph_items
                        if isinstance(item, dict)
                        and isinstance(item.get("id"), str)
                        and isinstance(item.get("text"), str)
                    ]
                    if not paragraphs:
                        fallback_text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
                        if fallback_text:
                            paragraphs = [{"id": "p1", "text": fallback_text[:5000]}]
                    cleaned_title = str(cleaned.get("title") or "").strip()
                    title = cleaned_title or title
                    excerpt = re.sub(
                        r"\s+",
                        " ",
                        " ".join(paragraph["text"] for paragraph in paragraphs),
                    )[:5000]
                    if not title or not paragraphs:
                        raise ValueError(
                            f"Research source did not contain readable title and text: {url}"
                        )
                    documents.append(
                        ResearchDocument(
                            url=url,
                            title=title[:1000],
                            publisher=host,
                            source_type=source_type,
                            credibility="trusted",
                            excerpt=excerpt,
                            paragraphs=tuple(paragraphs),
                            cleaned_article={
                                "title": title,
                                "paragraphs": paragraphs,
                            },
                        )
                    )
                except (ValueError, httpx.HTTPError):
                    continue
        if not documents:
            raise ValueError("No approved research sources could be fetched")
        return documents


class GroundedScriptProvider:
    def generate(
        self, claims: Sequence[ScriptInput], target_duration_sec: int
    ) -> list[GeneratedScene]:
        del target_duration_sec
        usable_claims = [claim for claim in claims if len(claim.text.split()) > 0][:10]
        if not usable_claims:
            raise ValueError("Script generation requires at least one expert-confirmed, sourced claim")
        word_counts = [len(claim.text.split()) for claim in usable_claims]
        return [
            GeneratedScene(
                narration=claim.text,
                on_screen_text=claim.text,
                visual_brief="Minh họa trung tính, không thêm chữ hoặc thông tin y tế ngoài nguồn.",
                duration_ms=words * 250,
                claim_ids=[claim.claim_id],
            )
            for claim, words in zip(usable_claims, word_counts, strict=True)
        ]


def select_claims_for_target(
    claims: Sequence[ScriptInput],
    target_duration_sec: int,
) -> list[ScriptInput]:
    eligible = [claim for claim in claims if len(claim.text.split()) > 0]
    best: list[ScriptInput] = []
    best_delta = float("inf")
    for start in range(len(eligible)):
        current: list[ScriptInput] = []
        duration_ms = 0
        for claim in eligible[start:]:
            current.append(claim)
            duration_ms += len(claim.text.split()) * 250
            if not 6 <= len(current) <= 10:
                continue
            delta = abs(duration_ms - target_duration_sec * 1000)
            if delta < best_delta:
                best = list(current)
                best_delta = delta
            if duration_ms >= target_duration_sec * 1000:
                break
    if best and best_delta <= 15_000:
        return best
    return list(eligible[:10])


def extract_claim_candidates(excerpt: str) -> list[str]:
    candidates: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", excerpt):
        normalized = sentence.strip()
        if 30 <= len(normalized) <= 2000 and normalized not in candidates:
            candidates.append(normalized)
        if len(candidates) == 10:
            break
    return candidates
