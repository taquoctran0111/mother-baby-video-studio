import asyncio
import io
import os
import sys
import wave
from collections.abc import Coroutine
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from test_asset_job_flow import _png

import app.modules.video_api as video_api
import app.modules.video_service as video_service
import app.workers.render_tasks as render_tasks
from app.core.config import settings
from app.core.database import get_session
from app.core.models import (
    Asset,
    Channel,
    ChannelMember,
    Project,
    Scene,
    ScriptVersion,
    SubtitleTrack,
    User,
)
from app.main import app
from app.modules.auth import current_user
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext, ChannelNotFound
from app.modules.video_service import VideoService
from app.providers.storage import LocalStorageProvider
from app.workers.render_tasks import _process_render_job


def voice() -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x00\x00" * 24000 * 30)
    return output.getvalue()


async def setup_project(
    session: AsyncSession, tmp_path: Path
) -> tuple[VideoService, Project, list[Asset]]:
    user = User(
        id=uuid4(), email=f"{uuid4()}@example.test", password_hash="unused", display_name="Owner"
    )
    channel = Channel(id=uuid4(), slug=f"p5-{uuid4().hex}", name="P5")
    session.add_all([user, channel])
    await session.flush()
    session.add(ChannelMember(channel_id=channel.id, user_id=user.id, role="owner"))
    project = Project(
        id=uuid4(),
        channel_id=channel.id,
        title="Video",
        topic="Example",
        status="assets",
        target_duration_sec=60,
        created_by=user.id,
    )
    session.add(project)
    await session.flush()
    version = ScriptVersion(
        id=uuid4(),
        channel_id=channel.id,
        project_id=project.id,
        version_no=1,
        title="Video",
        narration="Hello",
        status="approved",
        created_by=user.id,
    )
    session.add(version)
    await session.flush()
    project.current_script_version_id = version.id
    storage = LocalStorageProvider(tmp_path)
    assets = []
    for order in (1, 2):
        scene = Scene(
            id=uuid4(),
            channel_id=channel.id,
            script_version_id=version.id,
            order_no=order,
            narration_text="Hello",
            on_screen_text="Hello",
            visual_brief="",
            est_duration_ms=30000,
            claim_ids=[],
        )
        session.add(scene)
        await session.flush()
        for kind, data, mime in (("image", _png(), "image/png"), ("audio", voice(), "audio/wav")):
            stored = storage.put(channel.id, project.id, data, mime)
            asset = Asset(
                id=uuid4(),
                channel_id=channel.id,
                project_id=project.id,
                scene_id=scene.id,
                type=kind,
                storage_key=stored.key,
                mime=mime,
                size_bytes=stored.size_bytes,
                checksum_sha256=stored.checksum_sha256,
                duration_ms=stored.duration_ms,
                provider="test",
                status="approved",
            )
            session.add(asset)
            await session.flush()
            assets.append(asset)
            if kind == "audio":
                session.add(
                    SubtitleTrack(
                        channel_id=channel.id,
                        project_id=project.id,
                        audio_asset_id=asset.id,
                        cues=[{"startMs": 0, "endMs": 1000, "text": "Hello"}],
                        source="manual",
                    )
                )
    await session.commit()
    context = ChannelContext(channel_id=channel.id, user_id=user.id, role="owner")
    return VideoService(session, user, context), project, assets


@pytest.mark.asyncio
async def test_render_snapshot_output_retry_and_cost(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    monkeypatch.setattr(settings, "render_storage_path", tmp_path / "renders")
    monkeypatch.setattr(settings, "render_cost_per_minute_usd", Decimal("0.6000"))
    service, project, assets = await setup_project(session, tmp_path)
    assert (await service.video_status(project.id))["state"] == "not_rendered"
    job = await service.create(project.id)
    assert (await service.video_status(project.id))["state"] == "queued"
    with pytest.raises(Conflict, match="already active"):
        await service.create(project.id)
    assert job.video_spec["output"]["durationMs"] == 60000
    assert len(job.asset_checksums) == 4

    async def render(_session: AsyncSession, _job: object, _spec: Path, output: Path) -> None:
        output.write_bytes(b"test video")

    async def probe(_output: Path, _duration: int) -> int:
        return 60000

    monkeypatch.setattr(render_tasks, "_run_renderer", render)
    monkeypatch.setattr(render_tasks, "_probe", probe)
    assert await _process_render_job(session, job.id) == {"status": "succeeded"}
    assert job.output_size_bytes == len(b"test video")
    assert job.cost_amount is not None
    assert (tmp_path / "renders" / job.output_key).read_bytes() == b"test video"
    assert (await service.video_status(project.id))["state"] == "in_review"
    with pytest.raises(Conflict, match="requires reviewer approval"):
        await service.require_publishable(project.id, job.id)
    await service.approve(project.id, job.id)
    assert job.reviewed_by == service.user.id
    assert (await service.video_status(project.id))["publishable"] is True
    output = tmp_path / "renders" / job.output_key
    output.write_bytes(b"tampered")
    assert (await service.video_status(project.id))["state"] == "stale"
    with pytest.raises(Conflict, match="file has changed"):
        await service.require_publishable(project.id, job.id)
    output.write_bytes(b"test video")
    replay = await service.create(project.id, job.id)
    assert replay.video_spec == job.video_spec
    assert replay.asset_checksums == job.asset_checksums

    assets[0].status = "rejected"
    await session.commit()
    with pytest.raises(Conflict, match="assets are no longer available"):
        await service.require_publishable(project.id, job.id)
    assert await _process_render_job(session, replay.id) == {"status": "failed"}
    assert replay.error_code == 3
    with pytest.raises(Conflict, match="Only render or timeout"):
        await service.create(project.id, replay.id, retry=True)


@pytest.mark.asyncio
async def test_cancel_queued_and_running_render(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    monkeypatch.setattr(settings, "render_storage_path", tmp_path / "renders")
    monkeypatch.setattr(settings, "render_cost_per_minute_usd", Decimal("0.60"))
    service, project, _ = await setup_project(session, tmp_path)
    queued = await service.create(project.id)
    assert (await service.cancel(project.id, queued.id)).status == "cancelled"
    assert await _process_render_job(session, queued.id) == {"status": "cancelled"}
    job = await service.create(project.id)

    async def render(_session: AsyncSession, active: object, _spec: Path, _output: Path) -> None:
        assert active is job
        assert (await service.cancel(project.id, job.id)).status == "cancelling"
        with pytest.raises(Conflict, match="already active"):
            await service.create(project.id)
        await render_tasks._check_render_active(session, job)

    monkeypatch.setattr(render_tasks, "_run_renderer", render)
    assert await _process_render_job(session, job.id) == {"status": "cancelled"}
    assert job.finished_at is not None
    assert job.cost_amount is not None
    assert not (tmp_path / "renders" / str(project.channel_id)).exists()
    assert (await service.cancel(project.id, job.id)).status == "cancelled"


@pytest.mark.asyncio
async def test_cancellation_stops_renderer_without_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_spawn = asyncio.create_subprocess_exec
    processes: list[asyncio.subprocess.Process] = []
    checks = 0

    async def spawn(*_args: object, **kwargs: object) -> asyncio.subprocess.Process:
        process = await original_spawn(
            sys.executable, "-c", "import time; time.sleep(30)", **kwargs
        )
        processes.append(process)
        return process

    async def check(_session: object, _job: object) -> None:
        nonlocal checks
        checks += 1
        if checks == 2:
            raise render_tasks.RenderStopped

    monkeypatch.setattr(render_tasks.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(render_tasks, "_check_render_active", check)
    with pytest.raises(render_tasks.RenderStopped):
        await render_tasks._run_renderer(
            MagicMock(), MagicMock(), tmp_path / "spec", tmp_path / "out"
        )
    assert len(processes) == 1
    assert processes[0].returncode is not None


@pytest.mark.asyncio
async def test_probe_timeout_stops_its_process_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = MagicMock()
    process.communicate = AsyncMock()
    spawn = AsyncMock(return_value=process)
    stop = AsyncMock()

    async def timeout(coroutine: Coroutine[Any, Any, Any], timeout: float) -> None:
        coroutine.close()
        raise TimeoutError

    monkeypatch.setattr(render_tasks.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(render_tasks.asyncio, "wait_for", timeout)
    monkeypatch.setattr(render_tasks, "_stop_process", stop)
    with pytest.raises(render_tasks.RenderFailure, match="timed out"):
        await render_tasks._probe(tmp_path / "out.mp4", 60000)
    assert spawn.await_args.kwargs["start_new_session"] is (os.name == "posix")
    stop.assert_awaited_once_with(process)


@pytest.mark.asyncio
async def test_render_rejects_cross_channel_and_tampered_asset(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    monkeypatch.setattr(settings, "render_storage_path", tmp_path / "renders")
    service, project, assets = await setup_project(session, tmp_path)
    job = await service.create(project.id)
    with pytest.raises(ChannelNotFound):
        await service.job(uuid4(), job.id)
    storage = LocalStorageProvider(tmp_path)
    storage._path(assets[0].storage_key).write_bytes(b"tampered")
    assert await _process_render_job(session, job.id) == {"status": "failed"}
    assert job.error_code == 3


@pytest.mark.asyncio
async def test_render_rejects_invalid_script_version_id(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    monkeypatch.setattr(settings, "render_storage_path", tmp_path / "renders")
    service, project, _ = await setup_project(session, tmp_path)
    job = await service.create(project.id)
    job.video_spec = {
        **job.video_spec,
        "meta": {**job.video_spec["meta"], "scriptVersionId": "invalid"},
    }
    await session.commit()
    assert await _process_render_job(session, job.id) == {"status": "failed"}
    assert job.error_code == 2


@pytest.mark.asyncio
async def test_stop_process_reaps_process_that_exited_during_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = MagicMock()
    process.returncode = None
    process.kill.side_effect = ProcessLookupError
    process.wait = AsyncMock(return_value=0)

    def missing_process(*_args: object) -> None:
        raise ProcessLookupError

    monkeypatch.setattr(render_tasks.os, "killpg", missing_process, raising=False)
    await render_tasks._stop_process(process)
    process.wait.assert_awaited_once()


@pytest.mark.asyncio
async def test_video_api_requires_membership_and_hides_storage_keys(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    service, project, assets = await setup_project(session, tmp_path)
    outsider = User(
        id=uuid4(), email=f"{uuid4()}@example.test", password_hash="unused", display_name="Other"
    )
    viewer = User(
        id=uuid4(), email=f"{uuid4()}@example.test", password_hash="unused", display_name="Viewer"
    )
    session.add_all([outsider, viewer])
    await session.flush()
    session.add(ChannelMember(channel_id=project.channel_id, user_id=viewer.id, role="viewer"))
    await session.commit()

    async def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[current_user] = lambda: service.user
    calls: list[str] = []

    def enqueue(job_id: str) -> SimpleNamespace:
        calls.append(job_id)
        return SimpleNamespace(id="task")

    monkeypatch.setattr(video_api.run_render_job, "delay", enqueue)
    url = f"/api/v1/channels/{project.channel_id}/projects/{project.id}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get(f"{url}/video-spec")
            assert response.status_code == 200
            preview = response.json()
            assert preview["assets"][str(assets[0].id)]["path"] == str(assets[0].id)
            assert assets[0].storage_key not in response.text
            headers = {"Idempotency-Key": "render-request"}
            queued = await client.post(f"{url}/render-jobs", headers=headers)
            assert queued.status_code == 202
            assert queued.json()["status"] == "queued"
            repeated = await client.post(f"{url}/render-jobs", headers=headers)
            assert repeated.json()["id"] == queued.json()["id"]
            assert len(calls) == 1
            assert (await client.post(f"{url}/render-jobs")).status_code == 409
            job = await service.job(project.id, UUID(queued.json()["id"]))
            app.dependency_overrides[current_user] = lambda: viewer
            assert (await client.get(f"{url}/video-status")).status_code == 200
            assert (await client.post(f"{url}/render-jobs/{job.id}/cancel")).status_code == 403
            app.dependency_overrides[current_user] = lambda: service.user
            job.status = "failed"
            job.error_code = 4
            await session.commit()

            @asynccontextmanager
            async def event_session():
                yield session

            monkeypatch.setattr(video_api, "SessionFactory", event_session)
            events = await client.get(f"{url}/render-jobs/{job.id}/events")
            assert events.status_code == 200
            assert "event: job.updated" in events.text
            assert '"status": "failed"' in events.text
            app.dependency_overrides[current_user] = lambda: outsider
            assert (await client.get(f"{url}/render-jobs")).status_code == 404
            assert (await client.get(f"{url}/video-spec")).status_code == 404
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_retry_creates_one_immutable_successor(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    service, project, _ = await setup_project(session, tmp_path)
    job = await service.create(project.id)
    job.status = "failed"
    job.error_code = 4
    await session.commit()
    with monkeypatch.context() as changed:
        changed.setattr(video_service, "engine_digest", lambda: "different")
        with pytest.raises(Conflict, match="engine version"):
            await service.create(project.id, job.id, retry=True)
    retry = await service.create(project.id, job.id, retry=True)
    assert retry.attempt == 2
    assert retry.video_spec == job.video_spec
    retry.status = "failed"
    retry.error_code = 4
    await session.commit()
    with pytest.raises(Conflict, match="already been retried"):
        await service.create(project.id, job.id, retry=True)
    last = await service.create(project.id, retry.id, retry=True)
    assert last.attempt == 3
    last.status = "failed"
    last.error_code = 5
    await session.commit()
    with pytest.raises(Conflict, match="retry limit"):
        await service.create(project.id, last.id, retry=True)


@pytest.mark.asyncio
async def test_real_render_from_approved_assets(
    session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if os.environ.get("P5_REAL_RENDER") != "1":
        pytest.skip("Set P5_REAL_RENDER=1 to run the full Remotion render")
    probe = os.environ.get("P5_FFPROBE_PATH")
    if not probe:
        pytest.skip("Set P5_FFPROBE_PATH to the ffprobe executable")
    monkeypatch.setattr(settings, "asset_storage_path", tmp_path)
    monkeypatch.setattr(settings, "render_storage_path", tmp_path / "renders")
    monkeypatch.setattr(settings, "ffprobe_executable", probe)
    service, project, _ = await setup_project(session, tmp_path)
    job = await service.create(project.id)
    assert await _process_render_job(session, job.id) == {"status": "succeeded"}
    assert job.output_duration_ms is not None
    assert 60000 <= job.output_duration_ms <= 60100
    assert job.output_size_bytes and job.output_size_bytes > 0


@pytest.mark.asyncio
async def test_live_celery_render_api() -> None:
    database_url = os.environ.get("P5_LIVE_DATABASE_URL")
    if not database_url or os.environ.get("P5_LIVE_CELERY") != "1":
        pytest.skip("Set P5_LIVE_DATABASE_URL and P5_LIVE_CELERY for a dedicated integration DB")
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            service, project, _ = await setup_project(session, settings.asset_storage_path)

            async def override_session():
                yield session

            app.dependency_overrides[get_session] = override_session
            app.dependency_overrides[current_user] = lambda: service.user
            url = f"/api/v1/channels/{project.channel_id}/projects/{project.id}"
            try:
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as client:
                    response = await client.post(
                        f"{url}/render-jobs", headers={"Idempotency-Key": str(uuid4())}
                    )
                    assert response.status_code == 202, response.text
                    job = await service.job(project.id, UUID(response.json()["id"]))
                    for _ in range(300):
                        await session.refresh(job)
                        if job.status in ("succeeded", "failed"):
                            break
                        await asyncio.sleep(3)
                    assert job.status == "succeeded", job.error_message
                    assert job.output_duration_ms is not None
                    assert 60000 <= job.output_duration_ms <= 60100
                    assert job.cost_amount is not None
                    media = await client.get(f"{url}/render-jobs/{job.id}/file")
                    assert media.status_code == 200
                    assert media.headers["content-type"] == "video/mp4"
                    assert len(media.content) == job.output_size_bytes
            finally:
                app.dependency_overrides.clear()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_live_celery_cancel_api() -> None:
    database_url = os.environ.get("P5_LIVE_DATABASE_URL")
    if not database_url or os.environ.get("P5_LIVE_CELERY") != "1":
        pytest.skip("Set P5_LIVE_DATABASE_URL and P5_LIVE_CELERY for a dedicated integration DB")
    engine = create_async_engine(database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            service, project, _ = await setup_project(session, settings.asset_storage_path)

            async def override_session():
                yield session

            app.dependency_overrides[get_session] = override_session
            app.dependency_overrides[current_user] = lambda: service.user
            url = f"/api/v1/channels/{project.channel_id}/projects/{project.id}"
            try:
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as client:
                    response = await client.post(f"{url}/render-jobs")
                    assert response.status_code == 202, response.text
                    job = await service.job(project.id, UUID(response.json()["id"]))
                    for _ in range(180):
                        await session.refresh(job)
                        if job.progress_pct > 0 or job.status in ("succeeded", "failed"):
                            break
                        await asyncio.sleep(1)
                    assert job.status == "running" and job.progress_pct > 0, job.error_message
                    cancelled = await client.post(f"{url}/render-jobs/{job.id}/cancel")
                    assert cancelled.status_code == 200
                    assert cancelled.json()["status"] == "cancelling"
                    for _ in range(30):
                        await session.refresh(job)
                        if job.status == "cancelled":
                            break
                        await asyncio.sleep(1)
                    assert job.status == "cancelled"
                    assert job.output_key is None
                    assert job.cost_amount is not None
                    assert (await client.get(f"{url}/video-status")).json()["state"] == "cancelled"
            finally:
                app.dependency_overrides.clear()
    finally:
        await engine.dispose()
