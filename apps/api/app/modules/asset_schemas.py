from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class AssetModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class AssetJobInput(AssetModel):
    scene_id: UUID
    voice_profile_id: UUID | None = None
    visual_brief: str | None = Field(default=None, min_length=1, max_length=2000)


class AssetReviewInput(AssetModel):
    status: Literal["approved", "rejected"]


class SubtitleCueInput(AssetModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=200)

    @field_validator("text")
    @classmethod
    def text_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Subtitle text must not be blank")
        return value.strip()


class SubtitleTrackInput(AssetModel):
    cues: list[SubtitleCueInput] = Field(min_length=1, max_length=200)
