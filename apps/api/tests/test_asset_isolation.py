from uuid import uuid4

import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Asset, Channel, ChannelMember, Project, SubtitleTrack, User
from app.modules.asset_service import AssetService
from app.modules.channels import ChannelContext, ChannelNotFound


@pytest.mark.asyncio
async def test_assets_and_subtitles_are_project_and_channel_scoped(
    session: AsyncSession,
) -> None:
    user_id, channel_a, channel_b = uuid4(), uuid4(), uuid4()
    project_a, project_b = uuid4(), uuid4()
    audio_id, image_id = uuid4(), uuid4()
    await session.execute(
        insert(User),
        {
            "id": user_id,
            "email": "assets@example.test",
            "password_hash": "unused",
            "display_name": "Asset reviewer",
        },
    )
    await session.execute(
        insert(Channel),
        [
            {"id": channel_a, "slug": "asset-a", "name": "Asset A"},
            {"id": channel_b, "slug": "asset-b", "name": "Asset B"},
        ],
    )
    await session.execute(
        insert(ChannelMember),
        {"channel_id": channel_a, "user_id": user_id, "role": "owner"},
    )
    await session.execute(
        insert(Project),
        [
            {
                "id": project_a,
                "channel_id": channel_a,
                "title": "A",
                "topic": "Topic A",
                "status": "assets",
                "target_duration_sec": 60,
                "created_by": user_id,
            },
            {
                "id": project_b,
                "channel_id": channel_b,
                "title": "B",
                "topic": "Topic B",
                "status": "assets",
                "target_duration_sec": 60,
                "created_by": user_id,
            },
        ],
    )
    await session.execute(
        insert(Asset),
        [
            {
                "id": audio_id,
                "channel_id": channel_a,
                "project_id": project_a,
                "type": "audio",
                "storage_key": f"{channel_a}/{project_a}/{audio_id}",
                "mime": "audio/wav",
                "size_bytes": 8,
                "checksum_sha256": "a" * 64,
                "duration_ms": 1000,
                "provider": "elevenlabs",
            },
            {
                "id": image_id,
                "channel_id": channel_a,
                "project_id": project_a,
                "type": "image",
                "storage_key": f"{channel_a}/{project_a}/{image_id}",
                "mime": "image/png",
                "size_bytes": 8,
                "checksum_sha256": "b" * 64,
                "provider": "openai",
            },
        ],
    )

    context = ChannelContext(channel_id=channel_a, user_id=user_id, role="owner")
    user = await session.get(User, user_id)
    assert user is not None
    service = AssetService(session, user, context)
    assert (await service.asset(project_a, audio_id)).id == audio_id
    with pytest.raises(ChannelNotFound):
        await service.asset(project_b, audio_id)

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                insert(Asset),
                {
                    "id": uuid4(),
                    "channel_id": channel_a,
                    "project_id": project_b,
                    "type": "image",
                    "storage_key": f"{channel_a}/{project_b}/{uuid4()}",
                    "mime": "image/png",
                    "size_bytes": 8,
                    "checksum_sha256": "c" * 64,
                    "provider": "openai",
                },
            )

    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                insert(SubtitleTrack),
                {
                    "id": uuid4(),
                    "channel_id": channel_a,
                    "project_id": project_b,
                    "audio_asset_id": audio_id,
                    "cues": [{"startMs": 0, "endMs": 1000, "text": "Nội dung"}],
                    "source": "manual",
                },
            )
