from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator
from pydantic.alias_generators import to_camel


class APIModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class ChannelInput(APIModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    description: str = Field(default="", max_length=5000)
    language: str = Field(default="vi", min_length=2, max_length=20)
    timezone: str = Field(default="Asia/Ho_Chi_Minh", max_length=100)
    default_currency: str = Field(default="VND", pattern=r"^[A-Z]{3}$")
    status: Literal["active", "archived"] = "active"
    source_channel_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value.strip()

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown timezone") from exc
        return value


class BrandInput(APIModel):
    colors: dict[str, str] = Field(default_factory=dict)
    fonts: dict[str, str] = Field(default_factory=dict)
    tone: str = Field(default="", max_length=5000)
    audience: str = Field(default="", max_length=5000)
    disclaimer_text: str = Field(default="", max_length=10000)


def no_secret_fields(value: dict[str, JsonValue]) -> dict[str, JsonValue]:
    secret_names = {
        "apikey",
        "accesstoken",
        "refreshtoken",
        "password",
        "clientsecret",
        "secret",
        "privatekey",
        "credentials",
        "authorization",
    }

    def check(item: JsonValue) -> None:
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = "".join(character for character in key.lower() if character.isalnum())
                if normalized in secret_names:
                    raise ValueError("Secrets are not supported in channel configuration")
                check(child)
        elif isinstance(item, list):
            for child in item:
                check(child)

    check(value)
    return value


class SettingsInput(APIModel):
    content: dict[str, JsonValue] = Field(default_factory=dict)
    video: dict[str, JsonValue] = Field(default_factory=dict)
    publishing: dict[str, JsonValue] = Field(default_factory=dict)
    ai: dict[str, JsonValue] = Field(default_factory=dict)

    _no_secrets = field_validator("content", "video", "publishing", "ai")(no_secret_fields)


class NamedResource(APIModel):
    name: str = Field(min_length=1, max_length=200)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Name must not be blank")
        return value.strip()


class CategoryInput(NamedResource):
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    parent_id: UUID | None = None
    description: str = Field(default="", max_length=5000)
    is_active: bool = True


class VoiceInput(NamedResource):
    provider: str = Field(min_length=1, max_length=100)
    provider_voice_id: str = Field(min_length=1, max_length=200)
    language: str = Field(default="vi", min_length=2, max_length=20)
    gender: Literal["female", "male", "unspecified"] = "unspecified"
    accent: Literal["northern", "central", "southern", "unspecified"] = "unspecified"
    settings: dict[str, JsonValue] = Field(default_factory=dict)
    is_default: bool = False

    _no_secrets = field_validator("settings")(no_secret_fields)


class TemplateInput(NamedResource):
    engine_template_key: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=40)
    default_spec: dict[str, JsonValue] = Field(default_factory=dict)
    is_active: bool = True

    _no_secrets = field_validator("default_spec")(no_secret_fields)


class SocialInput(APIModel):
    platform: Literal["tiktok", "facebook", "youtube"]
    handle: str = Field(min_length=1, max_length=200)
    external_id: str | None = Field(default=None, max_length=200)
    status: Literal["manual"] = "manual"


class MemberInput(APIModel):
    user_id: UUID
    role: Literal["owner", "editor", "reviewer", "viewer"]


class MemberRoleInput(APIModel):
    role: Literal["owner", "editor", "reviewer", "viewer"]
