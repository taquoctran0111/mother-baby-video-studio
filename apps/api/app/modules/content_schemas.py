from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class ContentModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ProjectCreate(ContentModel):
    title: str = Field(min_length=1, max_length=240)
    topic: str = Field(min_length=1, max_length=4000)
    idea: str = Field(default="", max_length=10000)
    target_duration_sec: int = Field(default=60, ge=60, le=90)
    creation_mode: Literal["manual", "auto"] = "manual"

    @field_validator("title", "topic")
    @classmethod
    def required_text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text must not be blank")
        return value.strip()


class ProjectUpdate(ContentModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    topic: str | None = Field(default=None, min_length=1, max_length=4000)
    idea: str | None = Field(default=None, max_length=10000)
    target_duration_sec: int | None = Field(default=None, ge=60, le=90)

    @field_validator("title", "topic")
    @classmethod
    def optional_text_not_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Text must not be blank")
        return value.strip() if value is not None else None


class TransitionInput(ContentModel):
    to: Literal["idea", "research", "script_draft", "in_review", "approved", "assets", "archived"]
    reason: str = Field(default="", max_length=2000)


class ResearchInput(ContentModel):
    urls: list[Annotated[str, Field(min_length=1, max_length=2048)]] = Field(
        min_length=1, max_length=10
    )

    @field_validator("urls")
    @classmethod
    def clean_urls(cls, value: list[str]) -> list[str]:
        urls = [url.strip() for url in value]
        if any(not url for url in urls):
            raise ValueError("Research URLs must not be blank")
        return urls


class AutoPipelineInput(ContentModel):
    topic: str | None = Field(default=None, max_length=4000)
    target_duration_sec: int = Field(default=60, ge=60, le=90)


class ClaimCreate(ContentModel):
    text: str = Field(min_length=10, max_length=2000)
    source_id: UUID
    quote: str = Field(min_length=10, max_length=5000)
    risk_level: Literal["low", "medium", "high"] = "medium"

    @field_validator("text", "quote")
    @classmethod
    def claim_text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Claim text and source quote must not be blank")
        return value.strip()


class ClaimReview(ContentModel):
    status: Literal["supported", "unsupported", "needs_review"]


class SceneInput(ContentModel):
    narration_text: str = Field(min_length=1, max_length=5000)
    on_screen_text: str = Field(default="", max_length=5000)
    visual_brief: str = Field(default="", max_length=2000)
    est_duration_ms: int = Field(gt=0, le=90000)
    claim_ids: list[UUID] = Field(min_length=1, max_length=10)

    @field_validator("narration_text")
    @classmethod
    def narration_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Scene narration must not be blank")
        return value.strip()


class ScriptVersionCreate(ContentModel):
    title: str = Field(min_length=1, max_length=240)
    scenes: list[SceneInput] = Field(min_length=6, max_length=10)
    notes: str = Field(default="", max_length=2000)

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Script title must not be blank")
        return value.strip()


class ReviewInput(ContentModel):
    comment: str = Field(default="", max_length=2000)


class ProjectOutput(ContentModel):
    id: UUID
    channel_id: UUID
    title: str
    topic: str
    idea: str
    status: str
    target_duration_sec: int
    current_script_version_id: UUID | None
    approved_by: UUID | None
    approved_at: str | None
    created_at: str
    updated_at: str


class SourceOutput(ContentModel):
    id: UUID
    project_id: UUID
    url: str
    title: str
    publisher: str
    source_type: str
    accessed_at: str
    excerpt: str
    credibility: str


class ClaimOutput(ContentModel):
    id: UUID
    project_id: UUID
    text: str
    risk_level: str
    status: str
    sources: list[dict[str, str]]


class SceneOutput(ContentModel):
    id: UUID
    order_no: int
    narration_text: str
    on_screen_text: str
    visual_brief: str
    est_duration_ms: int
    claim_ids: list[str]


class ScriptVersionOutput(ContentModel):
    id: UUID
    project_id: UUID
    version_no: int
    title: str
    narration: str
    status: str
    origin: str
    notes: str
    created_at: str
    scenes: list[SceneOutput]


class JobOutput(ContentModel):
    id: UUID
    project_id: UUID
    type: str
    status: str
    input: dict[str, object]
    output: dict[str, object] | None
    error_message: str | None
    created_at: str
