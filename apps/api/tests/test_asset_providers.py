import base64
import io
import json
import struct
import wave
import zlib
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.modules.subtitle_timing import subtitles_from_alignment
from app.providers.assets import (
    ElevenLabsVoiceProvider,
    OpenAIImageProvider,
    ProviderError,
    _normalize_elevenlabs_alignment,
    infographic_prompt,
)
from app.providers.storage import LocalStorageProvider


def png_chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


PNG = (
    b"\x89PNG\r\n\x1a\n"
    + png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
    + png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff"))
    + png_chunk(b"IEND", b"")
)


def wav_bytes() -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x00\x00" * 24000)
    return output.getvalue()


@pytest.mark.asyncio
async def test_image_provider_sends_one_scene_and_returns_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/v1/images/generations"
        assert request.headers["authorization"] == "Bearer test-key"
        assert payload["prompt"] == "scene"
        assert payload["n"] == 1
        assert payload["output_format"] == "png"
        return httpx.Response(
            200,
            headers={"x-request-id": "request-1"},
            json={
                "data": [{"b64_json": base64.b64encode(PNG).decode()}],
                "model": "snapshot",
                "usage": {"input_tokens": 10, "output_tokens": 20},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OpenAIImageProvider(client, SecretStr("test-key"), "test-model").generate(
            "scene"
        )
    assert result.data == PNG
    assert result.model == "snapshot"
    assert result.usage == {"input_tokens": 10, "output_tokens": 20}
    assert result.request_id == "request-1"


@pytest.mark.asyncio
async def test_voice_provider_returns_audio_duration_and_original_alignment() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/v1/text-to-speech/voice-1/with-timestamps"
        assert request.url.params["output_format"] == "wav_24000"
        assert payload["text"] == "Mẹ bé"
        assert payload["voice_settings"] == {"stability": 0.5}
        assert payload["language_code"] == "vi"
        return httpx.Response(
            200,
            headers={"request-id": "request-2", "character-cost": "5"},
            json={
                "audio_base64": base64.b64encode(wav_bytes()).decode(),
                "alignment": {
                    "characters": ["M", "ẹ", " ", "b", "é"],
                    "character_start_times_seconds": [0, 0.1, 0.2, 0.4, 0.5],
                    "character_end_times_seconds": [0.1, 0.2, 0.3, 0.5, 0.7],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await ElevenLabsVoiceProvider(
            client, SecretStr("test-key"), "eleven_flash_v2_5"
        ).synthesize("Mẹ bé", "voice-1", {"stability": 0.5}, "vi-VN")
    assert result.duration_ms == 1000
    assert result.character_cost == 5
    assert result.request_id == "request-2"
    cues = subtitles_from_alignment(
        "Mẹ bé",
        result.alignment.characters,
        result.alignment.starts,
        result.alignment.ends,
        result.duration_ms,
        2,
    )
    assert [(cue.text, cue.start_ms, cue.end_ms) for cue in cues] == [
        ("Mẹ", 0, 200),
        ("bé", 400, 700),
    ]


@pytest.mark.asyncio
async def test_voice_rejects_vietnamese_with_unsupported_multilingual_v2() -> None:
    async with httpx.AsyncClient() as client:
        provider = ElevenLabsVoiceProvider(client, SecretStr("test-key"), "eleven_multilingual_v2")
        with pytest.raises(ValueError, match="Vietnamese"):
            await provider.synthesize("Mẹ bé", "voice-1", {}, "vi")


@pytest.mark.asyncio
async def test_multilingual_v2_omits_unsupported_language_parameter() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "language_code" not in json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(wav_bytes()).decode(),
                "alignment": {
                    "characters": ["A"],
                    "character_start_times_seconds": [0],
                    "character_end_times_seconds": [0.2],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = ElevenLabsVoiceProvider(client, SecretStr("test-key"), "eleven_multilingual_v2")
        await provider.synthesize("A", "voice-1", {}, "en")


@pytest.mark.asyncio
async def test_voice_recovers_duration_style_character_alignment() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(wav_bytes()).decode(),
                "alignment": {
                    "characters": ["A", "B", "C"],
                    "character_start_times_seconds": [0.0, 0.5, 0.75],
                    "character_end_times_seconds": [0.5, 0.25, 0.251],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = ElevenLabsVoiceProvider(client, SecretStr("test-key"), "eleven_flash_v2_5")
        result = await provider.synthesize("ABC", "voice-1", {}, "vi")
    assert result.alignment.ends == [0.5, 0.75, 1.0]
    cues = subtitles_from_alignment(
        "ABC",
        result.alignment.characters,
        result.alignment.starts,
        result.alignment.ends,
        result.duration_ms,
    )
    assert cues[0].end_ms == 1000


def test_voice_does_not_reinterpret_irregular_alignment() -> None:
    ends = [0.1, 0.1, 0.1]
    assert _normalize_elevenlabs_alignment([0.0, 0.4, 0.8], ends, 1000) == ends


def test_voice_clamps_small_timestamp_rounding_overrun() -> None:
    starts = [0.0, 0.5, 0.75]
    ends = [0.5, 0.75, 1.001]
    normalized = _normalize_elevenlabs_alignment(starts, ends, 1000)
    assert normalized == [0.5, 0.75, 1.0]
    assert subtitles_from_alignment("ABC", list("ABC"), starts, normalized, 1000)
    assert _normalize_elevenlabs_alignment(starts, [0.5, 0.75, 1.1], 1000)[-1] == 1.1


@pytest.mark.asyncio
async def test_provider_errors_do_not_expose_response_or_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "secret provider detail"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenAIImageProvider(client, SecretStr("private-key"), "test-model")
        with pytest.raises(ProviderError) as error:
            await provider.generate("scene")
    assert error.value.status_code == 429
    assert "secret" not in str(error.value)
    assert "private-key" not in str(error.value)


@pytest.mark.asyncio
async def test_voice_rejects_missing_or_mismatched_alignment() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(wav_bytes()).decode(),
                "alignment": {
                    "characters": ["x"],
                    "character_start_times_seconds": [0],
                    "character_end_times_seconds": [0.2],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = ElevenLabsVoiceProvider(client, SecretStr("test-key"), "model")
        with pytest.raises(ProviderError, match="does not match"):
            await provider.synthesize("Mẹ", "voice-1", {}, "vi")


@pytest.mark.asyncio
async def test_voice_rejects_truncated_audio() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "audio_base64": base64.b64encode(wav_bytes()[:-100]).decode(),
                "alignment": {
                    "characters": ["M"],
                    "character_start_times_seconds": [0],
                    "character_end_times_seconds": [0.2],
                },
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = ElevenLabsVoiceProvider(client, SecretStr("test-key"), "model")
        with pytest.raises(ProviderError, match="truncated"):
            await provider.synthesize("M", "voice-1", {}, "vi")


def test_local_storage_scopes_and_validates_files(tmp_path: Path) -> None:
    store = LocalStorageProvider(tmp_path, max_bytes=1024)
    channel, project = uuid4(), uuid4()
    stored = store.put(channel, project, PNG, "image/png")
    assert stored.key.startswith(f"{channel}/{project}/")
    assert stored.size_bytes == len(PNG)
    assert (stored.width, stored.height) == (1, 1)
    assert store.get(stored.key) == PNG
    with pytest.raises(ValueError, match="signature"):
        store.put(channel, project, b"not an image", "image/png")
    with pytest.raises(ValueError, match="checksum"):
        store.put(channel, project, PNG[:-15] + b"invaliddata", "image/png")
    with pytest.raises(ValueError, match="size limit"):
        store.put(channel, project, b"x" * 1025, "image/png")
    with pytest.raises(ValueError, match="Invalid storage key"):
        store.get("../outside/file")
    store.delete(stored.key)
    with pytest.raises(FileNotFoundError):
        store.get(stored.key)


def test_local_storage_rejects_truncated_wav(tmp_path: Path) -> None:
    store = LocalStorageProvider(tmp_path)
    with pytest.raises(ValueError, match="truncated"):
        store.put(uuid4(), uuid4(), wav_bytes()[:-100], "audio/wav")
    stored = store.put(uuid4(), uuid4(), wav_bytes(), "audio/wav")
    assert stored.duration_ms == 1000


def test_infographic_prompt_requires_valid_brand_colors_and_no_text() -> None:
    prompt = infographic_prompt("Mẹ và bé nghỉ ngơi", {"primary": "#f0aabb"})
    assert "#f0aabb" in prompt
    assert "Do not include any text" in prompt
    assert "human medical and visual review" in prompt
    with pytest.raises(ValueError, match="hexadecimal"):
        infographic_prompt("scene", {"primary": "invalid"})
