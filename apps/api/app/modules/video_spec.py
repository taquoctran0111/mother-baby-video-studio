import json
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft7Validator  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict

from app.core.config import settings
from app.core.models import Asset, BrandProfile, Project, Scene, ScriptVersion, SubtitleTrack
from app.modules.subtitle_timing import SubtitleCue, validate_cues


class VideoSpecModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schemaVersion: Literal[1]
    templateKey: Literal["infographic-v1"]
    meta: dict[str, Any]
    output: dict[str, Any]
    theme: dict[str, Any]
    audio: dict[str, Any] | None = None
    scenes: list[dict[str, Any]]
    subtitles: dict[str, Any] | None = None
    disclaimer: dict[str, Any] | None = None
    assets: dict[str, dict[str, Any]]


def validate_video_spec(spec: dict[str, Any], schema_path: Path | None = None) -> None:
    VideoSpecModel.model_validate(spec)
    with (schema_path or settings.video_schema_path).open(encoding="utf-8") as source:
        schema = json.load(source)
    errors = sorted(
        Draft7Validator(schema).iter_errors(spec), key=lambda error: str(list(error.path))
    )
    if errors:
        raise ValueError(f"Invalid VideoSpec: {errors[0].message}")
    end = 0
    ids: set[str] = set()
    assets = spec["assets"]
    fps = spec["output"]["fps"]

    def asset(ref: str, kind: str) -> None:
        if ref not in assets or assets[ref]["kind"] != kind:
            raise ValueError(f"Invalid {kind} asset reference: {ref}")

    for order, scene in enumerate(spec["scenes"], 1):
        if scene["order"] != order or scene["startMs"] != end or scene["id"] in ids:
            raise ValueError("Scenes must have unique IDs, consecutive order and contiguous timing")
        ids.add(scene["id"])
        end = scene["startMs"] + scene["durationMs"]
        if scene["transition"]["durationMs"] > scene["durationMs"] or (
            (end * fps + 500) // 1000 <= (scene["startMs"] * fps + 500) // 1000
        ):
            raise ValueError("Scene transition or frame duration is invalid")
        if narration := scene.get("narration"):
            asset(narration["assetRef"], "audio")
            duration = assets[narration["assetRef"]].get("durationMs")
            if duration is not None and duration != scene["durationMs"]:
                raise ValueError("Scene duration must match its narration duration")
        for visual in scene["visuals"]:
            asset(visual["assetRef"], "image")
    if end != spec["output"]["durationMs"]:
        raise ValueError("Scene durations must match output duration")
    audio = spec.get("audio") or {}
    if voice := audio.get("voiceover"):
        asset(voice["assetRef"], "audio")
        if any(scene.get("narration") for scene in spec["scenes"]):
            raise ValueError("Global and scene narration cannot be combined")
    if music := audio.get("music"):
        asset(music["assetRef"], "audio")
    if logo := spec["theme"].get("logo"):
        asset(logo["assetRef"], "image")
    if subtitles := spec.get("subtitles"):
        validate_cues(
            [SubtitleCue(c["startMs"], c["endMs"], c["text"]) for c in subtitles["cues"]], end
        )
    if disclaimer := spec.get("disclaimer"):
        if disclaimer["showAtMs"] + disclaimer["durationMs"] > end:
            raise ValueError("Disclaimer must fit within the video")


def build_video_spec(
    project: Project,
    version: ScriptVersion,
    scenes: list[Scene],
    assets: list[Asset],
    tracks: list[SubtitleTrack],
    brand: BrandProfile | None,
    video_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if project.status != "assets" or version.status != "approved":
        raise ValueError("An approved script in the asset stage is required")
    if version.id != project.current_script_version_id or not scenes:
        raise ValueError("Current approved script has no scenes")
    selected: dict[str, dict[str, Any]] = {}
    output_scenes: list[dict[str, Any]] = []
    cues: list[dict[str, Any]] = []
    start = 0
    tracks_by_audio = {
        track.audio_asset_id: track
        for track in tracks
        if track.channel_id == project.channel_id and track.project_id == project.id
    }
    for index, scene in enumerate(scenes):
        if scene.order_no != index + 1 or scene.script_version_id != version.id:
            raise ValueError("Script scenes are not contiguous or belong to another version")
        scene_assets = [
            item
            for item in assets
            if item.channel_id == project.channel_id
            and item.project_id == project.id
            and item.scene_id == scene.id
            and item.status == "approved"
        ]
        images = [item for item in scene_assets if item.type == "image"]
        voices = [item for item in scene_assets if item.type == "audio"]
        if not images or not voices:
            raise ValueError(f"Scene {scene.order_no} needs an approved image and narration")
        image, voice = images[0], voices[0]
        if voice.duration_ms is None or voice.duration_ms <= 0:
            raise ValueError(f"Scene {scene.order_no} narration duration is unavailable")
        track = tracks_by_audio.get(voice.id)
        if track is None or not track.cues:
            raise ValueError(f"Scene {scene.order_no} needs subtitles")
        scene_cues = [SubtitleCue(c["startMs"], c["endMs"], c["text"]) for c in track.cues]
        validate_cues(scene_cues, voice.duration_ms)
        for cue in scene_cues:
            cues.append(
                {"startMs": start + cue.start_ms, "endMs": start + cue.end_ms, "text": cue.text}
            )
        for item, kind in ((image, "image"), (voice, "audio")):
            entry: dict[str, Any] = {"kind": kind, "path": item.storage_key}
            if item.duration_ms is not None:
                entry["durationMs"] = item.duration_ms
            selected[str(item.id)] = entry
        is_last = index == len(scenes) - 1
        output_scenes.append(
            {
                "id": str(scene.id),
                "order": index + 1,
                "startMs": start,
                "durationMs": voice.duration_ms,
                "layout": "outro-disclaimer" if is_last else "title-bullets",
                "kind": "outro" if is_last else "hook" if index == 0 else "information",
                "narrationText": scene.narration_text,
                "narration": {"assetRef": str(voice.id), "volume": 1},
                "content": {"title": scene.on_screen_text or scene.narration_text},
                "visuals": [
                    {
                        "type": "image",
                        "assetRef": str(image.id),
                        "fit": "cover",
                        "motion": "kenburns",
                    }
                ],
                "transition": {"type": "fade", "durationMs": min(300, voice.duration_ms)},
            }
        )
        start += voice.duration_ms
    if not 60_000 <= start <= 90_000:
        raise ValueError("Approved narration must total between 60 and 90 seconds")
    config = video_config or {}
    if config.get("templateKey", "infographic-v1") != "infographic-v1":
        raise ValueError("Configured video template is not supported by this engine")

    def configured_asset(key: str, kind: str) -> str | None:
        ref = config.get(key)
        if ref is None:
            return None
        if not isinstance(ref, str):
            raise ValueError(f"{key} must be an asset ID")
        match = next(
            (
                item
                for item in assets
                if str(item.id) == ref
                and item.channel_id == project.channel_id
                and item.project_id == project.id
                and item.status == "approved"
                and item.type == kind
            ),
            None,
        )
        if match is None:
            raise ValueError(f"{key} must refer to an approved project {kind} asset")
        entry: dict[str, Any] = {"kind": kind, "path": match.storage_key}
        if match.duration_ms is not None:
            entry["durationMs"] = match.duration_ms
        selected[ref] = entry
        return ref

    logo_ref = configured_asset("logoAssetId", "image")
    music_ref = configured_asset("musicAssetId", "audio")
    cta = config.get("cta")
    if cta is not None:
        if not isinstance(cta, str) or len(cta) > 500:
            raise ValueError("CTA must be text of at most 500 characters")
        output_scenes[-1]["content"]["cta"] = cta
    colors: dict[str, Any] = {
        "primary": "#315f73",
        "secondary": "#e8a87c",
        "background": "#f5f1e8",
        "text": "#173744",
    }
    if brand:
        colors.update({key: value for key, value in brand.colors.items() if key in colors})
    spec: dict[str, Any] = {
        "schemaVersion": 1,
        "templateKey": "infographic-v1",
        "meta": {
            "channelId": str(project.channel_id),
            "projectId": str(project.id),
            "scriptVersionId": str(version.id),
            "title": version.title,
        },
        "output": {"width": 1080, "height": 1920, "fps": 30, "format": "mp4", "durationMs": start},
        "theme": {
            "colors": colors,
            "fontFamily": (
                brand.fonts.get("body", "Arial, sans-serif") if brand else "Arial, sans-serif"
            ),
        },
        "scenes": output_scenes,
        "subtitles": {"style": "default", "cues": cues},
        "assets": selected,
    }
    if brand and brand.disclaimer_text:
        duration = min(6000, start)
        spec["disclaimer"] = {
            "text": brand.disclaimer_text,
            "showAtMs": start - duration,
            "durationMs": duration,
        }
    if logo_ref:
        spec["theme"]["logo"] = {
            "assetRef": logo_ref,
            "position": config.get("logoPosition", "top-right"),
        }
    if music_ref:
        spec["audio"] = {
            "music": {
                "assetRef": music_ref,
                "volume": config.get("musicVolume", 0.12),
                "ducking": config.get("musicDucking", True),
            }
        }
    validate_video_spec(spec)
    return spec
