import base64
import binascii
import io
import logging
import math
import re
import wave
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

logger = logging.getLogger(__name__)


class ProviderError(Exception):
    def __init__(self, provider: str, message: str, status_code: int | None = None):
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status_code = status_code


@dataclass(frozen=True)
class ImageResult:
    data: bytes
    mime: str
    model: str
    usage: dict[str, Any] | None
    request_id: str | None


@dataclass(frozen=True)
class CharacterAlignment:
    characters: list[str]
    starts: list[float]
    ends: list[float]


@dataclass(frozen=True)
class VoiceResult:
    data: bytes
    mime: str
    duration_ms: int
    alignment: CharacterAlignment
    model: str
    request_id: str | None
    character_cost: int | None


class ImageProvider(Protocol):
    async def generate(self, prompt: str) -> ImageResult: ...


class VoiceProvider(Protocol):
    async def synthesize(
        self, text: str, voice_id: str, voice_settings: dict[str, Any], language: str
    ) -> VoiceResult: ...


class _ImageData(BaseModel):
    b64_json: str


class _ImageResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: list[_ImageData] = Field(min_length=1, max_length=1)
    model: str | None = None
    usage: dict[str, Any] | None = None


class _AlignmentResponse(BaseModel):
    characters: list[str]
    character_start_times_seconds: list[float]
    character_end_times_seconds: list[float]


class _VoiceResponse(BaseModel):
    audio_base64: str
    alignment: _AlignmentResponse


def _normalize_elevenlabs_alignment(
    starts: list[float], ends: list[float], duration_ms: int
) -> list[float]:
    if len(starts) < 3 or len(starts) != len(ends) or duration_ms <= 0:
        return ends
    invalid_absolute = any(end < start for start, end in zip(starts, ends, strict=True)) or any(
        later < earlier for earlier, later in zip(ends, ends[1:], strict=False)
    )
    if any(not math.isfinite(value) or value < 0 for value in [*starts, *ends]):
        return ends
    duration = duration_ms / 1000
    if not invalid_absolute:
        if duration < ends[-1] <= duration + 0.002 and max(starts) <= duration:
            logger.warning("ElevenLabs alignment exceeds audio duration by at most 2 ms")
            return [min(end, duration) for end in ends]
        return ends
    if any(
        abs(starts[index] + ends[index] - starts[index + 1]) > 0.0011
        for index in range(len(starts) - 1)
    ):
        return ends
    if starts[-1] + ends[-1] > duration + 0.002:
        return ends
    logger.warning("ElevenLabs returned character durations instead of end timestamps")
    return [min(start + length, duration) for start, length in zip(starts, ends, strict=True)]


def _decode(value: str, provider: str) -> bytes:
    if len(value) > 28 * 1024 * 1024:
        raise ProviderError(provider, "Response exceeds the media size limit")
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProviderError(provider, "Invalid base64 response") from exc


def _check_response(response: httpx.Response, provider: str) -> None:
    if not response.is_success:
        raise ProviderError(provider, "Request failed", response.status_code)


def infographic_prompt(visual_brief: str, colors: dict[str, str]) -> str:
    if not visual_brief.strip():
        raise ValueError("A scene visual brief is required")
    if any(not re.fullmatch(r"#[0-9a-fA-F]{6}", color) for color in colors.values()):
        raise ValueError("Brand colors must be six-digit hexadecimal colors")
    palette = ", ".join(sorted(set(colors.values()))) or "neutral soft colors"
    return (
        "Create a consistent, calm mother-and-baby health infographic illustration. "
        "Use this brand color palette: "
        f"{palette}. Scene brief: {visual_brief.strip()}. "
        "Do not include any text, lettering, numbers, logos or watermarks. "
        "Do not depict diagnoses, treatments, medical procedures or unsupported medical claims. "
        "Use original generic illustrations; do not imitate copyrighted characters or artwork. "
        "The image requires human medical and visual review before publication."
    )


class OpenAIImageProvider:
    def __init__(
        self, client: httpx.AsyncClient, api_key: SecretStr, model: str, quality: str = "medium"
    ):
        if not api_key.get_secret_value() or not model.strip():
            raise ValueError("OpenAI API key and image model are required")
        if quality not in ("low", "medium", "high"):
            raise ValueError("Unsupported image quality")
        self.client = client
        self.api_key = api_key
        self.model = model
        self.quality = quality

    async def generate(self, prompt: str) -> ImageResult:
        if not prompt.strip() or len(prompt) > 32000:
            raise ValueError("Image prompt must contain 1–32000 characters")
        try:
            response = await self.client.post(
                "https://api.openai.com/v1/images/generations",
                headers={"Authorization": f"Bearer {self.api_key.get_secret_value()}"},
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "n": 1,
                    "size": "1024x1792",
                    "quality": self.quality,
                    "output_format": "png",
                },
                timeout=120,
                follow_redirects=False,
            )
        except httpx.RequestError as exc:
            raise ProviderError("openai", "Network error; request outcome is unknown") from exc
        _check_response(response, "openai")
        try:
            payload = _ImageResponse.model_validate(response.json())
        except (ValidationError, ValueError) as exc:
            raise ProviderError("openai", "Invalid response") from exc
        data = _decode(payload.data[0].b64_json, "openai")
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ProviderError("openai", "Response is not a PNG image")
        return ImageResult(
            data=data,
            mime="image/png",
            model=payload.model or self.model,
            usage=payload.usage,
            request_id=response.headers.get("x-request-id"),
        )


class ElevenLabsVoiceProvider:
    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr, model: str):
        if not api_key.get_secret_value() or not model.strip():
            raise ValueError("ElevenLabs API key and model are required")
        self.client = client
        self.api_key = api_key
        self.model = model

    async def synthesize(
        self, text: str, voice_id: str, voice_settings: dict[str, Any], language: str
    ) -> VoiceResult:
        if not text.strip() or len(text) > 5000:
            raise ValueError("Scene narration must contain 1–5000 characters")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", voice_id):
            raise ValueError("Invalid voice ID")
        language_code = language.lower().split("-", 1)[0]
        if not re.fullmatch(r"[a-z]{2}", language_code):
            raise ValueError("Voice language must use an ISO 639-1 language code")
        if self.model == "eleven_multilingual_v2" and language_code == "vi":
            raise ValueError("Eleven Multilingual v2 does not support Vietnamese")
        request_body: dict[str, Any] = {
            "text": text,
            "model_id": self.model,
            "voice_settings": voice_settings,
        }
        if self.model != "eleven_multilingual_v2":
            request_body["language_code"] = language_code
        try:
            response = await self.client.post(
                f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice_id)}/with-timestamps",
                params={"output_format": "wav_24000"},
                headers={"xi-api-key": self.api_key.get_secret_value()},
                json=request_body,
                timeout=120,
                follow_redirects=False,
            )
        except httpx.RequestError as exc:
            raise ProviderError("elevenlabs", "Network error; request outcome is unknown") from exc
        _check_response(response, "elevenlabs")
        try:
            payload = _VoiceResponse.model_validate(response.json())
        except (ValidationError, ValueError) as exc:
            raise ProviderError("elevenlabs", "Invalid response or missing alignment") from exc
        data = _decode(payload.audio_base64, "elevenlabs")
        try:
            with wave.open(io.BytesIO(data), "rb") as audio:
                frames = audio.getnframes()
                frame_size = audio.getnchannels() * audio.getsampwidth()
                duration_ms = round(frames * 1000 / audio.getframerate())
                if len(audio.readframes(frames)) != frames * frame_size:
                    raise ProviderError("elevenlabs", "Response contains truncated WAV audio")
        except (wave.Error, EOFError, ZeroDivisionError) as exc:
            raise ProviderError("elevenlabs", "Response is not valid WAV audio") from exc
        if duration_ms <= 0:
            raise ProviderError("elevenlabs", "Response contains no audio")
        alignment = payload.alignment
        if (
            "".join(alignment.characters) != text
            or len(alignment.characters) != len(alignment.character_start_times_seconds)
            or len(alignment.characters) != len(alignment.character_end_times_seconds)
        ):
            raise ProviderError("elevenlabs", "Alignment does not match narration")
        cost_header = response.headers.get("character-cost")
        if cost_header is not None and not cost_header.isdecimal():
            raise ProviderError("elevenlabs", "Invalid character usage")
        return VoiceResult(
            data=data,
            mime="audio/wav",
            duration_ms=duration_ms,
            alignment=CharacterAlignment(
                alignment.characters,
                alignment.character_start_times_seconds,
                _normalize_elevenlabs_alignment(
                    alignment.character_start_times_seconds,
                    alignment.character_end_times_seconds,
                    duration_ms,
                ),
            ),
            model=self.model,
            request_id=response.headers.get("request-id"),
            character_cost=int(cost_header) if cost_header is not None else None,
        )
