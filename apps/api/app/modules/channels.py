from dataclasses import dataclass
from typing import Literal, cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Channel, ChannelMember, ContentCategory, User

ChannelRole = Literal["viewer", "reviewer", "editor", "owner"]

ROLE_LEVEL: dict[ChannelRole, int] = {
    "viewer": 0,
    "reviewer": 1,
    "editor": 2,
    "owner": 3,
}


class ChannelNotFound(Exception):
    """Channel does not exist or is not accessible to this user."""


class ChannelForbidden(Exception):
    """The member does not have the required role."""


@dataclass(frozen=True)
class ChannelContext:
    channel_id: UUID
    user_id: UUID
    role: ChannelRole


async def require_channel_role(
    session: AsyncSession, user_id: UUID, channel_id: UUID, minimum_role: ChannelRole
) -> ChannelContext:
    statement = (
        select(ChannelMember.role)
        .join(Channel, Channel.id == ChannelMember.channel_id)
        .join(User, User.id == ChannelMember.user_id)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.user_id == user_id,
            User.is_active.is_(True),
        )
    )
    role = (await session.execute(statement)).scalar_one_or_none()
    if role is None:
        raise ChannelNotFound
    if role not in ROLE_LEVEL:
        raise ValueError(f"Unknown channel role: {role}")
    checked_role = cast(ChannelRole, role)
    if ROLE_LEVEL[checked_role] < ROLE_LEVEL[minimum_role]:
        raise ChannelForbidden
    return ChannelContext(channel_id=channel_id, user_id=user_id, role=checked_role)


async def get_category(
    session: AsyncSession, context: ChannelContext, category_id: UUID
) -> ContentCategory | None:
    result = await session.execute(
        select(ContentCategory).where(
            ContentCategory.channel_id == context.channel_id,
            ContentCategory.id == category_id,
            select(ChannelMember.channel_id)
            .join(User, User.id == ChannelMember.user_id)
            .where(
                ChannelMember.channel_id == ContentCategory.channel_id,
                ChannelMember.user_id == context.user_id,
                User.is_active.is_(True),
            )
            .exists(),
        )
    )
    return result.scalar_one_or_none()
