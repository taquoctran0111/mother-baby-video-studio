import asyncio
import json
import os
import shutil
import signal
import tempfile
import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionFactory, engine
from app.core.models import Asset, Project, RenderJob, ScriptVersion
from app.modules.video_engine_version import engine_digest
from app.modules.video_spec import validate_video_spec
from app.providers.storage import LocalStorageProvider
from app.workers.celery_app import celery_app


class RenderFailure(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


class RenderStopped(Exception):
    pass


def render_cost(seconds: Decimal, rate: Decimal | None) -> Decimal | None:
    if rate is None:
        return None
    return (seconds * rate / 60).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _output_path(job: RenderJob) -> Path:
    return (
        settings.render_storage_path.resolve()
        / str(job.channel_id)
        / str(job.project_id)
        / f"{job.id}.mp4"
    )


async def _materialize(
    session: AsyncSession, job: RenderJob, directory: Path, lock: bool = False
) -> dict[str, Any]:
    spec = deepcopy(job.video_spec)
    try:
        validate_video_spec(spec)
    except (ValueError, ValidationError) as exc:
        raise RenderFailure(2, f"Invalid saved VideoSpec: {exc}") from exc
    if job.engine_version != settings.render_engine_version or job.engine_digest != engine_digest():
        raise RenderFailure(2, "Saved engine version is unavailable")
    project_query = (
        select(Project)
        .where(
            Project.channel_id == job.channel_id,
            Project.id == job.project_id,
            Project.status == "assets",
        )
        .execution_options(populate_existing=True)
    )
    project = await session.scalar(project_query.with_for_update() if lock else project_query)
    version_id = spec["meta"]["scriptVersionId"]
    try:
        version_uuid = UUID(version_id)
    except ValueError as exc:
        raise RenderFailure(2, "Invalid script version identifier") from exc
    version_query = (
        select(ScriptVersion)
        .where(
            ScriptVersion.channel_id == job.channel_id,
            ScriptVersion.project_id == job.project_id,
            ScriptVersion.id == version_uuid,
            ScriptVersion.status == "approved",
        )
        .execution_options(populate_existing=True)
    )
    version = await session.scalar(version_query.with_for_update() if lock else version_query)
    if project is None or version is None or str(project.current_script_version_id) != version_id:
        raise RenderFailure(3, "The approved script is no longer available")
    if set(spec["assets"]) != set(job.asset_checksums):
        raise RenderFailure(2, "Saved asset snapshot is incomplete")
    storage = LocalStorageProvider(settings.asset_storage_path, settings.asset_max_bytes)
    for ref, entry in spec["assets"].items():
        try:
            asset_id = UUID(ref)
        except ValueError as exc:
            raise RenderFailure(2, "Invalid asset identifier") from exc
        asset_query = (
            select(Asset)
            .where(
                Asset.id == asset_id,
                Asset.channel_id == job.channel_id,
                Asset.project_id == job.project_id,
                Asset.status == "approved",
            )
            .execution_options(populate_existing=True)
        )
        asset = await session.scalar(asset_query.with_for_update() if lock else asset_query)
        if (
            asset is None
            or asset.storage_key != entry["path"]
            or asset.checksum_sha256 != job.asset_checksums[ref]
            or asset.type != entry["kind"]
        ):
            raise RenderFailure(3, "An approved asset is unavailable or changed")
        extensions = {"image/png": ".png", "audio/wav": ".wav"}
        extension = extensions.get(asset.mime)
        if extension is None:
            raise RenderFailure(3, "Unsupported asset type")
        try:
            data = storage.get(asset.storage_key)
            if sha256(data).hexdigest() != asset.checksum_sha256:
                raise RenderFailure(3, "Asset checksum mismatch")
            name = f"{asset.id}{extension}"
            (directory / name).write_bytes(data)
        except (OSError, ValueError) as exc:
            raise RenderFailure(3, "Asset file is unavailable") from exc
        entry["path"] = name
    return spec


async def _stop_process(process: asyncio.subprocess.Process) -> None:
    if process.returncode is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.Signals(9))  # type: ignore[attr-defined]
        else:
            process.kill()
    except ProcessLookupError:
        pass
    await process.wait()


async def _check_render_active(session: AsyncSession, job: RenderJob) -> None:
    await session.refresh(job, ["status"])
    if job.status != "running":
        raise RenderStopped


async def _run_renderer(
    session: AsyncSession, job: RenderJob, spec_path: Path, output: Path
) -> None:
    try:
        with tempfile.TemporaryFile() as errors:
            process = await asyncio.create_subprocess_exec(
                "node",
                str(settings.video_engine_cli),
                "render",
                "--spec",
                str(spec_path),
                "--out",
                str(output),
                "--progress",
                "jsonl",
                stdout=asyncio.subprocess.PIPE,
                stderr=errors,
                start_new_session=os.name == "posix",
            )

            async def consume() -> tuple[int, str]:
                assert process.stdout is not None
                message = ""
                last_check = 0.0
                while True:
                    if time.monotonic() - last_check >= 1:
                        await _check_render_active(session, job)
                        last_check = time.monotonic()
                    try:
                        line = await asyncio.wait_for(process.stdout.readline(), timeout=1)
                    except TimeoutError:
                        continue
                    if not line:
                        break
                    try:
                        event = json.loads(line)
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise RenderFailure(4, "Renderer returned invalid progress data") from exc
                    if not isinstance(event, dict):
                        raise RenderFailure(4, "Renderer returned invalid progress data")
                    if event.get("type") == "progress":
                        pct = event.get("pct")
                        if isinstance(pct, int) and job.progress_pct < pct <= 99:
                            job.progress_pct = pct
                            await session.commit()
                    elif event.get("type") == "error":
                        message = str(event.get("message", "Render failed"))[:2000]
                return await process.wait(), message

            try:
                code, message = await asyncio.wait_for(
                    consume(), timeout=settings.render_timeout_seconds
                )
            except TimeoutError as exc:
                await _stop_process(process)
                raise RenderFailure(5, "Renderer timed out") from exc
            finally:
                await _stop_process(process)
            if code:
                raise RenderFailure(
                    code if code in (2, 3, 4, 5) else 4, message or "Renderer failed"
                )
    except OSError as exc:
        raise RenderFailure(4, "Renderer could not be started") from exc


async def _probe(output: Path, expected_duration: int) -> int:
    try:
        process = await asyncio.create_subprocess_exec(
            settings.ffprobe_executable,
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(output),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=os.name == "posix",
        )
        try:
            stdout, _ = await asyncio.wait_for(process.communicate(), timeout=30)
        except TimeoutError as exc:
            await _stop_process(process)
            raise RenderFailure(5, "Media inspection timed out") from exc
        if process.returncode != 0:
            raise RenderFailure(4, "Media inspection failed")
        metadata = json.loads(stdout)
        video = next(
            (stream for stream in metadata["streams"] if stream["codec_type"] == "video"), None
        )
        has_audio = any(stream["codec_type"] == "audio" for stream in metadata["streams"])
        duration = round(float(metadata["format"]["duration"]) * 1000)
        if (
            video is None
            or video.get("codec_name") != "h264"
            or video.get("width") != 1080
            or video.get("height") != 1920
            or video.get("r_frame_rate") != "30/1"
            or not has_audio
            or not 60000 <= duration <= 90100
            or abs(duration - expected_duration) > 100
        ):
            raise RenderFailure(4, "Rendered MP4 does not match the output contract")
        return duration
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RenderFailure(4, "Could not inspect rendered MP4") from exc


async def _process_render_job(session: AsyncSession, job_id: UUID) -> dict[str, object]:
    job = await session.scalar(select(RenderJob).where(RenderJob.id == job_id).with_for_update())
    if job is None:
        raise ValueError("Render job does not exist")
    if job.status != "queued":
        return {"status": job.status}
    job.status = "running"
    job.started_at = datetime.now(UTC)
    await session.commit()
    started = time.monotonic()
    destination = _output_path(job)
    part = destination.with_suffix(".part")
    copied = False
    failure: RenderFailure | None = None
    duration = 0
    size = 0
    checksum = ""
    try:
        with tempfile.TemporaryDirectory(prefix="video-render-") as temp:
            directory = Path(temp)
            spec = await _materialize(session, job, directory)
            await _check_render_active(session, job)
            spec_path = directory / "spec.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            output = directory / "output.mp4"
            await _run_renderer(session, job, spec_path, output)
            await _check_render_active(session, job)
            duration = await _probe(output, spec["output"]["durationMs"])
            await _check_render_active(session, job)
            # Recheck approvals after the render, not only before it.
            await _materialize(session, job, directory, lock=True)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(output, part)
            size = part.stat().st_size
            digest = sha256()
            with part.open("rb") as media:
                for chunk in iter(lambda: media.read(1024 * 1024), b""):
                    digest.update(chunk)
            checksum = digest.hexdigest()
            os.replace(part, destination)
            copied = True
    except RenderFailure as exc:
        failure = exc
    except RenderStopped:
        pass
    except (OSError, ValueError, ValidationError) as exc:
        failure = RenderFailure(4, str(exc))
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError as exc:
            failure = RenderFailure(4, f"Could not remove temporary output: {exc}")
    await session.refresh(job, with_for_update=True)
    if job.status != "running":
        if copied:
            destination.unlink(missing_ok=True)
        if job.status == "cancelling":
            elapsed = Decimal(str(time.monotonic() - started))
            job.render_seconds = elapsed.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            job.cost_amount = render_cost(elapsed, job.cost_rate_per_minute)
            job.status = "cancelled"
            job.finished_at = datetime.now(UTC)
            await session.commit()
        return {"status": job.status}
    elapsed = Decimal(str(time.monotonic() - started))
    job.render_seconds = elapsed.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    job.cost_amount = render_cost(elapsed, job.cost_rate_per_minute)
    job.finished_at = datetime.now(UTC)
    if failure:
        job.status = "failed"
        job.error_code = failure.code
        job.error_message = str(failure)[:2000]
    else:
        job.status = "succeeded"
        job.progress_pct = 100
        job.output_key = f"{job.channel_id}/{job.project_id}/{job.id}.mp4"
        job.output_size_bytes = size
        job.output_checksum_sha256 = checksum
        job.output_duration_ms = duration
    await session.commit()
    return {"status": job.status}


@celery_app.task(name="video.render_job", bind=True, max_retries=0)  # type: ignore[misc]
def run_render_job(_task: object, job_id: str) -> dict[str, object]:
    async def run() -> dict[str, object]:
        try:
            async with SessionFactory() as session:
                return await _process_render_job(session, UUID(job_id))
        finally:
            await engine.dispose()

    return asyncio.run(run())


@celery_app.task(name="video.reap_stale")  # type: ignore[misc]
def reap_stale_renders() -> int:
    async def run() -> int:
        try:
            async with SessionFactory() as session:
                cutoff = datetime.now(UTC) - timedelta(
                    seconds=settings.render_timeout_seconds + 120
                )
                jobs = list(
                    await session.scalars(
                        select(RenderJob)
                        .where(
                            RenderJob.status.in_(("running", "cancelling")),
                            RenderJob.started_at < cutoff,
                        )
                        .with_for_update(skip_locked=True)
                    )
                )
                for job in jobs:
                    if job.status == "cancelling":
                        job.status = "cancelled"
                    else:
                        job.status = "failed"
                        job.error_code = 5
                        job.error_message = "Render worker stopped or timed out"
                    job.finished_at = datetime.now(UTC)
                await session.commit()
                return len(jobs)
        finally:
            await engine.dispose()

    return asyncio.run(run())
