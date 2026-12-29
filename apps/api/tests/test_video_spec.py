import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.models import Asset, BrandProfile, Project, Scene, ScriptVersion, SubtitleTrack
from app.modules.video_spec import build_video_spec, validate_video_spec
from app.workers.render_tasks import render_cost


def test_shared_fixture_is_valid_and_bad_layout_is_rejected() -> None:
    fixture = Path(__file__).resolve().parents[3] / "packages/video-contracts/fixtures/demo.json"
    spec = json.loads(fixture.read_text(encoding="utf-8"))
    validate_video_spec(spec)
    vietnamese = json.loads(fixture.with_name("vietnamese.json").read_text(encoding="utf-8"))
    validate_video_spec(vietnamese)
    invalid = json.loads(fixture.with_name("invalid-layout.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="Invalid VideoSpec"):
        validate_video_spec(invalid)


def test_render_cost_requires_a_configured_rate() -> None:
    assert render_cost(Decimal("90"), Decimal("0.60")) == Decimal("0.9000")
    assert render_cost(Decimal("90"), None) is None


def sample() -> (
    tuple[Project, ScriptVersion, list[Scene], list[Asset], list[SubtitleTrack], BrandProfile]
):
    channel, project_id, version_id = uuid4(), uuid4(), uuid4()
    project = Project(
        id=project_id, channel_id=channel, status="assets", current_script_version_id=version_id
    )
    version = ScriptVersion(
        id=version_id, channel_id=channel, project_id=project_id, status="approved", title="Example"
    )
    scenes, assets, tracks = [], [], []
    for index in range(2):
        scene_id, image_id, voice_id = uuid4(), uuid4(), uuid4()
        scenes.append(
            Scene(
                id=scene_id,
                channel_id=channel,
                script_version_id=version_id,
                order_no=index + 1,
                narration_text="Hello",
                on_screen_text="Title",
            )
        )
        common = dict(
            channel_id=channel, project_id=project_id, scene_id=scene_id, status="approved"
        )
        assets.extend(
            [
                Asset(
                    id=image_id,
                    type="image",
                    storage_key=f"{channel}/{project_id}/{image_id}",
                    **common,
                ),
                Asset(
                    id=voice_id,
                    type="audio",
                    storage_key=f"{channel}/{project_id}/{voice_id}",
                    duration_ms=30000,
                    **common,
                ),
            ]
        )
        tracks.append(
            SubtitleTrack(
                channel_id=channel,
                project_id=project_id,
                audio_asset_id=voice_id,
                cues=[{"startMs": 100, "endMs": 2000, "text": "Hello"}],
            )
        )
    brand = BrandProfile(
        channel_id=channel,
        colors={"primary": "#112233"},
        fonts={"body": "Arial"},
        disclaimer_text="Example disclaimer",
    )
    return project, version, scenes, assets, tracks, brand


def test_builder_uses_approved_audio_duration_and_offsets_cues() -> None:
    project, version, scenes, assets, tracks, brand = sample()
    spec = build_video_spec(project, version, scenes, assets, tracks, brand)
    assert spec["output"]["durationMs"] == 60000
    assert spec["scenes"][1]["startMs"] == 30000
    assert spec["scenes"][0]["content"]["title"] == "Hello"
    assert spec["scenes"][0]["content"]["title"] != "Title"
    assert spec["subtitles"]["cues"][1]["startMs"] == 30100
    assert spec["theme"]["colors"]["primary"] == "#112233"
    assert spec["assets"][str(assets[0].id)]["path"] == assets[0].storage_key


def test_builder_rejects_unapproved_assets_and_cross_project_subtitles() -> None:
    project, version, scenes, assets, tracks, brand = sample()
    assets[0].status = "generated"
    with pytest.raises(ValueError, match="approved image"):
        build_video_spec(project, version, scenes, assets, tracks, brand)
    assets[0].status = "approved"
    tracks[0].project_id = uuid4()
    with pytest.raises(ValueError, match="subtitles"):
        build_video_spec(project, version, scenes, assets, tracks, brand)


def test_builder_uses_configured_brand_assets_and_cta() -> None:
    project, version, scenes, assets, tracks, brand = sample()
    config = {
        "logoAssetId": str(assets[0].id),
        "logoPosition": "top-left",
        "musicAssetId": str(assets[1].id),
        "musicVolume": 0.1,
        "musicDucking": True,
        "cta": "Save this",
    }
    spec = build_video_spec(project, version, scenes, assets, tracks, brand, config)
    assert spec["theme"]["logo"]["assetRef"] == str(assets[0].id)
    assert spec["audio"]["music"]["assetRef"] == str(assets[1].id)
    assert spec["scenes"][-1]["content"]["cta"] == "Save this"
    config["musicAssetId"] = str(uuid4())
    with pytest.raises(ValueError, match="approved project audio"):
        build_video_spec(project, version, scenes, assets, tracks, brand, config)
