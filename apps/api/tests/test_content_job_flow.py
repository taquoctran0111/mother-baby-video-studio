from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import AiJob, Claim, Project, Scene, User
from app.modules.channel_service import Conflict
from app.modules.channels import ChannelContext
from app.modules.content_schemas import ClaimCreate, SceneInput, ScriptVersionCreate
from app.modules.content_service import ContentService, source_contains_quote
from app.workers import content_tasks


def test_source_quote_can_match_cleaned_paragraph_beyond_excerpt_limit() -> None:
    source = SimpleNamespace(
        excerpt="Nội dung đầu bài.",
        metadata_json={
            "cleanedArticle": {
                "paragraphs": [
                    {"id": "p31", "text": "Trẻ có dấu hiệu chậm tăng trưởng."},
                ]
            }
        },
    )
    assert source_contains_quote(source, "Tre\u0302 em?") is False
    assert source_contains_quote(
        source,
        "Trẻ   có dấu hiệu chậm tăng trưởng.",
    )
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
    assert all(scene.on_screen_text == scene.narration_text for scene in scenes)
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
        input={"urls": ["https://viendinhduong.vn"]},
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


@pytest.mark.asyncio
async def test_reviewer_can_return_supported_claim_to_needs_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    claim = Claim(
        id=uuid4(),
        channel_id=channel_id,
        project_id=project_id,
        text="A verified claim",
        risk_level="medium",
        status="supported",
    )
    session = AsyncMock(spec=AsyncSession)
    session.scalar.side_effect = [claim, None]
    service = ContentService(
        session,
        User(id=user_id),
        ChannelContext(channel_id=channel_id, user_id=user_id, role="reviewer"),
    )
    monkeypatch.setattr(service, "authorize", AsyncMock())
    monkeypatch.setattr(service, "project", AsyncMock())

    result = await service.review_claim(project_id, claim.id, "needs_review")

    assert result.status == "needs_review"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_claim_rejects_normalized_duplicate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel_id, project_id, user_id = uuid4(), uuid4(), uuid4()
    source_id = uuid4()
    source = SimpleNamespace(id=source_id)
    session = AsyncMock(spec=AsyncSession)
    session.scalar.return_value = source
    session.scalars.return_value = ["  Bé   cần ăn uống cân bằng.  "]
    service = ContentService(
        session,
        User(id=user_id),
        ChannelContext(channel_id=channel_id, user_id=user_id, role="editor"),
    )
    monkeypatch.setattr(service, "authorize", AsyncMock())
    monkeypatch.setattr(service, "project", AsyncMock())

    with pytest.raises(Conflict, match="đã trùng"):
        await service.create_claim(
            project_id,
            ClaimCreate(
                text="Bé cần ăn uống cân bằng.",
                source_id=source_id,
                quote="Trích dẫn hợp lệ và đủ dài",
                risk_level="medium",
            ),
        )

    session.commit.assert_not_awaited()


def _delete_service(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> tuple[ContentService, Project]:
    channel_id, user_id = uuid4(), uuid4()
    project = Project(id=uuid4(), channel_id=channel_id, status="script_draft")
    service = ContentService(
        session,
        User(id=user_id),
        ChannelContext(channel_id=channel_id, user_id=user_id, role="editor"),
    )
    monkeypatch.setattr(service, "authorize", AsyncMock())
    return service, project


@pytest.mark.asyncio
async def test_delete_project_is_soft_and_makes_project_read_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    service, project = _delete_service(monkeypatch, session)
    # no active AI/render job, lock project, no active AI/render job
    session.scalar.side_effect = [None, None, project, None, None]

    await service.delete_project(project.id)

    assert project.deleted_at is not None
    assert project.status == "script_draft"
    session.delete.assert_not_called()

    session.scalar.side_effect = [project]
    with pytest.raises(Conflict, match="read-only"):
        await service.project(project.id, lock=True)


@pytest.mark.asyncio
async def test_delete_project_is_rejected_while_a_job_is_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = AsyncMock(spec=AsyncSession)
    service, project = _delete_service(monkeypatch, session)
    session.scalar.side_effect = [uuid4()]

    with pytest.raises(Conflict, match="running job"):
        await service.delete_project(project.id)

    assert project.deleted_at is None
    session.commit.assert_not_called()

