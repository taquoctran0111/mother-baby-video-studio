from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import AiJob, Project, Scene, User
from app.modules.channels import ChannelContext
from app.modules.content_schemas import SceneInput, ScriptVersionCreate
from app.modules.content_service import ContentService
from app.workers import content_tasks


@pytest.mark.asyncio
async def test_create_version_saves_scene_claim_ids_as_strings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    claim_ids = [uuid4() for _ in range(6)]
    session = AsyncMock(spec=AsyncSession)
    session.scalars.return_value = claim_ids
    session.scalar.return_value = None
    project = Project(id=project_id, channel_id=channel_id, status="research")
    service = ContentService(
        session,
        User(id=user_id),
        ChannelContext(channel_id=channel_id, user_id=user_id, role="editor"),
    )
    monkeypatch.setattr(service, "authorize", AsyncMock())
    monkeypatch.setattr(service, "project", AsyncMock(return_value=project))
    payload = ScriptVersionCreate(
        title="Script",
        scenes=[
            SceneInput(narration_text=f"Scene {index}", est_duration_ms=10000, claim_ids=[claim_id])
            for index, claim_id in enumerate(claim_ids)
        ],
    )

    await service.create_version(project_id, payload, origin="ai")

    scenes = [
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], Scene)
    ]
    assert [scene.claim_ids for scene in scenes] == [[str(claim_id)] for claim_id in claim_ids]
    assert [scene.order_no for scene in scenes] == list(range(1, 7))
    assert project.status == "script_draft"


@pytest.mark.asyncio
async def test_unexpected_content_job_error_is_recorded_and_reraised(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    job = AiJob(
        id=uuid4(),
        channel_id=uuid4(),
        project_id=uuid4(),
        type="research",
        status="queued",
        input={"urls": ["https://who.int"]},
    )
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = job
    session.scalar.return_value = SimpleNamespace(topic="topic")
    provider = SimpleNamespace(search=AsyncMock(side_effect=RuntimeError("unexpected failure")))
    monkeypatch.setattr(content_tasks, "research_provider", lambda: provider)

    with pytest.raises(RuntimeError, match="unexpected failure"):
        await content_tasks._process_job(session, job.id)

    assert job.status == "failed"
    assert job.finished_at is not None
    assert job.error_message
    assert "unexpected" in caplog.text.lower()
