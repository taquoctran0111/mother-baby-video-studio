from uuid import uuid4

import pytest
from sqlalchemy import delete, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Channel, ChannelMember, ContentCategory, User
from app.modules.channels import (
    ChannelForbidden,
    ChannelNotFound,
    get_category,
    require_channel_role,
)


@pytest.mark.asyncio
async def test_membership_authorization_and_cross_channel_lookup(session: AsyncSession) -> None:
    user_a, user_b, inactive = uuid4(), uuid4(), uuid4()
    channel_a, channel_b = uuid4(), uuid4()
    category_a, category_b = uuid4(), uuid4()
    await session.execute(
        insert(User),
        [
            {
                "id": user_a,
                "email": "a@example.test",
                "password_hash": "unused",
                "display_name": "A",
            },
            {
                "id": user_b,
                "email": "b@example.test",
                "password_hash": "unused",
                "display_name": "B",
            },
            {
                "id": inactive,
                "email": "inactive@example.test",
                "password_hash": "unused",
                "display_name": "Inactive",
                "is_active": False,
            },
        ],
    )
    await session.execute(
        insert(Channel),
        [
            {"id": channel_a, "slug": "one", "name": "One"},
            {"id": channel_b, "slug": "two", "name": "Two"},
        ],
    )
    await session.execute(
        insert(ChannelMember),
        [
            {"channel_id": channel_a, "user_id": user_a, "role": "owner"},
            {"channel_id": channel_b, "user_id": user_b, "role": "viewer"},
            {"channel_id": channel_a, "user_id": inactive, "role": "owner"},
        ],
    )
    await session.execute(
        insert(ContentCategory),
        [
            {"id": category_a, "channel_id": channel_a, "slug": "same", "name": "A"},
            {"id": category_b, "channel_id": channel_b, "slug": "same", "name": "B"},
        ],
    )

    context_a = await require_channel_role(session, user_a, channel_a, "owner")
    context_b = await require_channel_role(session, user_b, channel_b, "viewer")
    assert (await get_category(session, context_a, category_a)) is not None
    assert await get_category(session, context_a, category_b) is None
    assert await get_category(session, context_b, category_a) is None
    with pytest.raises(ChannelNotFound):
        await require_channel_role(session, user_a, channel_b, "viewer")
    with pytest.raises(ChannelNotFound):
        await require_channel_role(session, inactive, channel_a, "viewer")
    with pytest.raises(ChannelForbidden):
        await require_channel_role(session, user_b, channel_b, "editor")
    await session.execute(
        delete(ChannelMember).where(
            ChannelMember.channel_id == channel_a, ChannelMember.user_id == user_a
        )
    )
    assert await get_category(session, context_a, category_a) is None


@pytest.mark.asyncio
async def test_database_rejects_cross_channel_category_parent(session: AsyncSession) -> None:
    channel_a, channel_b, parent = uuid4(), uuid4(), uuid4()
    await session.execute(
        insert(Channel),
        [
            {"id": channel_a, "slug": "one", "name": "One"},
            {"id": channel_b, "slug": "two", "name": "Two"},
        ],
    )
    await session.execute(
        insert(ContentCategory),
        {"id": parent, "channel_id": channel_a, "slug": "parent", "name": "Parent"},
    )
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(
                insert(ContentCategory),
                {
                    "id": uuid4(),
                    "channel_id": channel_b,
                    "parent_id": parent,
                    "slug": "child",
                    "name": "Child",
                },
            )
