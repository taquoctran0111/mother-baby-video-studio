import io
import struct
import wave
import zlib
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr

import app.workers.asset_tasks as asset_tasks
from app.core.config import settings
from app.core.models import AiJob, Asset, ProductionCost, ProviderUsageRecord, SubtitleTrack
from app.providers.assets import (
    CharacterAlignment,
    ImageResult,
    ProviderError,
    VoiceResult,
)
from app.providers.storage import LocalStorageProvider
from app.workers.asset_tasks import _process_asset_job


def _chunk(kind: bytes, body: bytes) -> bytes:
    chunk = kind + body
    return struct.pack(">I", len(body)) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)


def _png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\xff"))
        + _chunk(b"IEND", b"")
    )


def _wav() -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x00\x00" * 24000)
    return output.getvalue()


class MemorySession:
    def __init__(self, rows: list[object | None]):
        self.rows = rows
        self.added: list[object] = []
        self.commits = 0

    async def scalar(self, _statement: object) -> object | None:
        return self.rows.pop(0)

    def add(self, value: object) -> None:
        self.added.append(value)

    async def commit(self) -> None:
        self.commits += 1

    async def refresh(self, _value: object) -> None:
        return None

    async def flush(self) -> None:
        return None

    async def rollback(self) -> None:
        return None

    async def get(self, _model: object, _identity: UUID) -> object | None:
        return None


def _job(kind: str, input_data: dict[str, object]) -> tuple[AiJob, UUID, UUID, UUID]:
    channel_id, project_id, version_id = uuid4(), uuid4(), uuid4()
    job = AiJob(
        id=uuid4(),
        channel_id=channel_id,
        project_id=project_id,
        type=kind,
        status="queued",
        input=input_data,
        attempt=0,
        max_attempts=3,
    )
    return job, channel_id, project_id, version_id


def _set_provider_config(monkeypatch: pytest.MonkeyPatch, storage: Path) -> None:
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-openai"))
    monkeypatch.setattr(settings, "openai_image_cost_usd", Decimal("0.05"))
    monkeypatch.setattr(settings, "elevenlabs_api_key", SecretStr("test-eleven"))
    monkeypatch.setattr(settings, "elevenlabs_cost_per_1000_chars_usd", Decimal("1"))
    monkeypatch.setattr(settings, "asset_storage_path", storage)
    monkeypatch.setattr(settings, "asset_max_bytes", 1_000_000)


@pytest.mark.asyncio
async def test_image_job_persists_scene_asset_usage_and_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_provider_config(monkeypatch, tmp_path)
    job, channel_id, project_id, version_id = _job(
        "image", {"sceneId": str(uuid4()), "prompt": "safe visual"}
    )
    scene_id = UUID(str(job.input["sceneId"]))
    project = SimpleNamespace(
        id=project_id, channel_id=channel_id, status="assets", current_script_version_id=version_id
    )
    scene = SimpleNamespace(
        id=scene_id,
        narration_text="Mẹ và bé",
    )

    async def generate(_provider: object, prompt: str) -> ImageResult:
        assert prompt == "safe visual"
        return ImageResult(_png(), "image/png", "image-model", {"output_tokens": 3}, "req-image")

    monkeypatch.setattr(asset_tasks.OpenAIImageProvider, "generate", generate)
    session = MemorySession([job, project, scene, None])
    result = await _process_asset_job(session, job.id)

    assert result["status"] == "succeeded"
    assert job.status == "succeeded"
    assert job.attempt == 1
    usage = next(row for row in session.added if isinstance(row, ProviderUsageRecord))
    cost = next(row for row in session.added if isinstance(row, ProductionCost))
    asset = next(row for row in session.added if isinstance(row, Asset))
    assert usage.status == "completed"
    assert usage.cost_amount == Decimal("0.0500")
    assert usage.request_id == "req-image"
    assert cost.amount == Decimal("0.0500")
    assert asset.scene_id == scene_id
    assert asset.status == "generated"
    assert LocalStorageProvider(tmp_path).get(asset.storage_key) == _png()


@pytest.mark.asyncio
async def test_voice_job_creates_aligned_subtitles_per_scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_provider_config(monkeypatch, tmp_path)
    scene_id, profile_id = uuid4(), uuid4()
    job, channel_id, project_id, version_id = _job(
        "tts",
        {
            "sceneId": str(scene_id),
            "voiceProfileId": str(profile_id),
            "voiceProfileName": "Miền Bắc",
            "voiceId": "voice-1",
            "voiceSettings": {"stability": 0.5},
            "voiceGender": "female",
            "voiceAccent": "northern",
        },
    )
    project = SimpleNamespace(
        id=project_id, channel_id=channel_id, status="assets", current_script_version_id=version_id
    )
    scene = SimpleNamespace(id=scene_id, narration_text="Mẹ bé")
    profile = SimpleNamespace(
        id=profile_id,
        provider="elevenlabs",
        language="vi",
        gender="female",
        accent="northern",
        provider_voice_id="voice-1",
        settings={"stability": 0.5},
    )

    async def synthesize(
        _provider: object,
        text: str,
        voice_id: str,
        voice_settings: dict[str, object],
        language: str,
    ) -> VoiceResult:
        assert text == "Mẹ bé"
        assert voice_id == "voice-1"
        assert voice_settings == {"stability": 0.5}
        assert language == "vi"
        return VoiceResult(
            _wav(),
            "audio/wav",
            1000,
            CharacterAlignment(
                ["M", "ẹ", " ", "b", "é"],
                [0.0, 0.1, 0.2, 0.4, 0.5],
                [0.1, 0.2, 0.3, 0.5, 0.7],
            ),
            "eleven_multilingual_v2",
            "req-voice",
            5,
        )

    monkeypatch.setattr(asset_tasks.ElevenLabsVoiceProvider, "synthesize", synthesize)
    session = MemorySession([job, project, scene, profile, None])
    result = await _process_asset_job(session, job.id)

    assert result["status"] == "succeeded"
    asset = next(row for row in session.added if isinstance(row, Asset))
    usage = next(row for row in session.added if isinstance(row, ProviderUsageRecord))
    cost = next(row for row in session.added if isinstance(row, ProductionCost))
    track = next(row for row in session.added if isinstance(row, SubtitleTrack))
    assert asset.duration_ms == 1000
    assert usage.units["characters"] == 5
    assert usage.cost_amount == Decimal("0.0050")
    assert cost.amount == Decimal("0.0050")
    assert track.audio_asset_id == asset.id
    assert track.source == "tts_alignment"
    assert track.cues == [{"startMs": 0, "endMs": 700, "text": "Mẹ bé"}]


@pytest.mark.asyncio
async def test_voice_job_preserves_audio_when_alignment_is_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_provider_config(monkeypatch, tmp_path)
    scene_id, profile_id = uuid4(), uuid4()
    job, channel_id, project_id, version_id = _job(
        "tts",
        {
            "sceneId": str(scene_id),
            "voiceProfileId": str(profile_id),
            "voiceId": "voice-1",
            "voiceSettings": {},
            "voiceGender": "female",
            "voiceAccent": "northern",
        },
    )
    project = SimpleNamespace(
        id=project_id, channel_id=channel_id, status="assets", current_script_version_id=version_id
    )
    scene = SimpleNamespace(id=scene_id, narration_text="Mẹ")
    profile = SimpleNamespace(
        id=profile_id,
        provider="elevenlabs",
        language="vi",
        gender="female",
        accent="northern",
        provider_voice_id="voice-1",
        settings={},
    )

    async def synthesize(
        _provider: object,
        text: str,
        voice_id: str,
        voice_settings: dict[str, object],
        language: str,
    ) -> VoiceResult:
        return VoiceResult(
            _wav(),
            "audio/wav",
            1000,
            CharacterAlignment(["M", "ẹ"], [0.0, 0.6], [0.2, 0.5]),
            "eleven_flash_v2_5",
            "req-voice",
            2,
        )

    monkeypatch.setattr(asset_tasks.ElevenLabsVoiceProvider, "synthesize", synthesize)
    session = MemorySession([job, project, scene, profile])
    result = await _process_asset_job(session, job.id)

    asset = next(row for row in session.added if isinstance(row, Asset))
    assert result["status"] == job.status == "failed"
    assert "Audio saved" in job.error_message
    assert job.output["assetId"] == str(asset.id)
    assert not any(isinstance(row, SubtitleTrack) for row in session.added)
    assert LocalStorageProvider(tmp_path).get(asset.storage_key) == _wav()


@pytest.mark.asyncio
async def test_unknown_provider_outcome_is_recorded_without_blind_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_provider_config(monkeypatch, tmp_path)
    job, channel_id, project_id, version_id = _job(
        "image", {"sceneId": str(uuid4()), "prompt": "safe visual"}
    )
    project = SimpleNamespace(
        id=project_id, channel_id=channel_id, status="assets", current_script_version_id=version_id
    )
    scene = SimpleNamespace(id=UUID(str(job.input["sceneId"])), narration_text="Mẹ bé")

    async def fail(_provider: object, _prompt: str) -> ImageResult:
        raise ProviderError("openai", "Network error; request outcome is unknown")

    monkeypatch.setattr(asset_tasks.OpenAIImageProvider, "generate", fail)
    session = MemorySession([job, project, scene])
    result = await _process_asset_job(session, job.id)

    usage = next(row for row in session.added if isinstance(row, ProviderUsageRecord))
    assert result["status"] == "failed"
    assert usage.status == "unknown"
    assert usage.cost_amount is None
    assert job.status == "failed"
    assert job.attempt == 1
