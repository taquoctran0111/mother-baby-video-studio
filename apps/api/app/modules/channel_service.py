from copy import deepcopy
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.models import (
    AuditLog,
    BrandProfile,
    Channel,
    ChannelMember,
    ChannelSettings,
    ContentCategory,
    SocialAccount,
    User,
    VideoTemplate,
    VoiceProfile,
)
from app.modules.channel_schemas import (
    APIModel,
    BrandInput,
    CategoryInput,
    ChannelInput,
    MemberInput,
    SettingsInput,
    SocialInput,
    TemplateInput,
    VoiceInput,
)
from app.modules.channels import ChannelNotFound, ChannelRole, require_channel_role

Resource = ContentCategory | VoiceProfile | VideoTemplate | SocialAccount
RESOURCE_MODELS: dict[str, type[Resource]] = {
    "categories": ContentCategory,
    "voice-profiles": VoiceProfile,
    "templates": VideoTemplate,
    "social-accounts": SocialAccount,
}
RESOURCE_SCHEMAS: dict[str, type[APIModel]] = {
    "categories": CategoryInput,
    "voice-profiles": VoiceInput,
    "templates": TemplateInput,
    "social-accounts": SocialInput,
}


class Conflict(Exception):
    pass


class InvalidInput(Exception):
    pass


class ChannelService:
    def __init__(self, session: AsyncSession, user: User):
        self.session = session
        self.user = user

    def membership_exists(self, channel_id: UUID) -> ColumnElement[bool]:
        return (
            select(ChannelMember.channel_id)
            .join(User, User.id == ChannelMember.user_id)
            .where(
                ChannelMember.channel_id == channel_id,
                ChannelMember.user_id == self.user.id,
                User.is_active.is_(True),
            )
            .correlate(None)
            .exists()
        )

    async def authorize(self, channel_id: UUID, role: ChannelRole, lock: bool = False) -> None:
        await require_channel_role(self.session, self.user.id, channel_id, role)
        if lock:
            await self.session.execute(
                select(Channel.id).where(Channel.id == channel_id).with_for_update()
            )
            await require_channel_role(self.session, self.user.id, channel_id, role)

    def audit(self, channel_id: UUID, action: str, kind: str, entity_id: UUID) -> None:
        self.session.add(
            AuditLog(
                channel_id=channel_id,
                actor_id=self.user.id,
                action=action,
                entity_type=kind,
                entity_id=entity_id,
            )
        )

    async def commit(self) -> None:
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise Conflict("Data conflicts with an existing record or reference") from exc

    async def list_channels(self) -> list[tuple[Channel, str]]:
        rows = await self.session.execute(
            select(Channel, ChannelMember.role)
            .join(ChannelMember, ChannelMember.channel_id == Channel.id)
            .join(User, User.id == ChannelMember.user_id)
            .where(ChannelMember.user_id == self.user.id, User.is_active.is_(True))
            .order_by(Channel.created_at, Channel.id)
        )
        return [(channel, role) for channel, role in rows]

    async def get_channel(self, channel_id: UUID) -> tuple[Channel, str]:
        context = await require_channel_role(self.session, self.user.id, channel_id, "viewer")
        channel = await self.session.scalar(
            select(Channel).where(Channel.id == channel_id, self.membership_exists(channel_id))
        )
        if channel is None:
            raise ChannelNotFound
        return channel, context.role

    async def create_channel(self, data: ChannelInput) -> Channel:
        source_id = data.source_channel_id
        if source_id is not None:
            await self.authorize(source_id, "viewer", lock=True)
        channel = Channel(**data.model_dump(exclude={"source_channel_id"}))
        self.session.add(channel)
        await self.session.flush()
        self.session.add(ChannelMember(channel_id=channel.id, user_id=self.user.id, role="owner"))
        brand = await self.session.get(BrandProfile, source_id) if source_id else None
        settings = await self.session.get(ChannelSettings, source_id) if source_id else None
        self.session.add(
            BrandProfile(
                channel_id=channel.id,
                **(
                    deepcopy(BrandInput.model_validate(brand, from_attributes=True).model_dump())
                    if brand
                    else {}
                ),
            )
        )
        self.session.add(
            ChannelSettings(
                channel_id=channel.id,
                **(
                    deepcopy(
                        SettingsInput.model_validate(settings, from_attributes=True).model_dump()
                    )
                    if settings
                    else {}
                ),
            )
        )
        if source_id is not None:
            categories = (
                await self.session.scalars(
                    select(ContentCategory).where(ContentCategory.channel_id == source_id)
                )
            ).all()
            id_map = {category.id: uuid4() for category in categories}
            copies: list[tuple[ContentCategory, UUID | None]] = []
            for category in categories:
                values = CategoryInput.model_validate(category, from_attributes=True).model_dump()
                values["parent_id"] = None
                copy = ContentCategory(id=id_map[category.id], channel_id=channel.id, **values)
                self.session.add(copy)
                copies.append((copy, category.parent_id))
            await self.session.flush()
            for copy, parent_id in copies:
                copy.parent_id = id_map[parent_id] if parent_id is not None else None
            for model, schema in ((VoiceProfile, VoiceInput), (VideoTemplate, TemplateInput)):
                rows = (
                    await self.session.scalars(select(model).where(model.channel_id == source_id))
                ).all()
                for row in rows:
                    values = deepcopy(schema.model_validate(row, from_attributes=True).model_dump())
                    self.session.add(model(channel_id=channel.id, **values))
        self.audit(channel.id, "channel.created", "channel", channel.id)
        await self.commit()
        return channel

    async def update_channel(self, channel_id: UUID, payload: dict[str, JsonValue]) -> Channel:
        await self.authorize(channel_id, "owner", lock=True)
        channel = await self.session.get(Channel, channel_id)
        if channel is None:
            raise ChannelNotFound
        existing = ChannelInput.model_validate(channel, from_attributes=True).model_dump(
            by_alias=True
        )
        data = ChannelInput.model_validate({**existing, **payload})
        if (
            data.source_channel_id is not None
            or "sourceChannelId" in payload
            or "source_channel_id" in payload
        ):
            raise InvalidInput("A template can only be used when creating a channel")
        for key, value in data.model_dump(exclude={"source_channel_id"}).items():
            setattr(channel, key, value)
        self.audit(channel_id, "channel.updated", "channel", channel_id)
        await self.commit()
        return channel

    async def delete_channel(self, channel_id: UUID) -> None:
        await self.authorize(channel_id, "owner", lock=True)
        channel = await self.session.get(Channel, channel_id)
        if channel is None:
            raise ChannelNotFound
        self.audit(channel_id, "channel.deleted", "channel", channel_id)
        await self.session.delete(channel)
        await self.commit()

    async def get_singleton(self, channel_id: UUID, kind: str) -> APIModel:
        await self.authorize(channel_id, "viewer")
        row: BrandProfile | ChannelSettings | None
        schema: type[APIModel]
        if kind == "brand":
            row = await self.session.scalar(
                select(BrandProfile).where(
                    BrandProfile.channel_id == channel_id, self.membership_exists(channel_id)
                )
            )
            schema = BrandInput
        else:
            row = await self.session.scalar(
                select(ChannelSettings).where(
                    ChannelSettings.channel_id == channel_id, self.membership_exists(channel_id)
                )
            )
            schema = SettingsInput
        if row is None:
            raise ChannelNotFound
        return schema.model_validate(row, from_attributes=True)

    async def put_singleton(self, channel_id: UUID, kind: str, data: APIModel) -> APIModel:
        await self.authorize(channel_id, "owner", lock=True)
        model = BrandProfile if kind == "brand" else ChannelSettings
        row = await self.session.get(model, channel_id)
        if row is None:
            raise ChannelNotFound
        for key, value in data.model_dump().items():
            setattr(row, key, value)
        self.audit(channel_id, f"{kind}.updated", kind, channel_id)
        await self.commit()
        return data

    async def list_resources(self, channel_id: UUID, kind: str) -> list[Resource]:
        await self.authorize(channel_id, "viewer")
        model = RESOURCE_MODELS[kind]
        result = await self.session.scalars(
            select(model)
            .where(model.channel_id == channel_id, self.membership_exists(channel_id))
            .order_by(model.created_at, model.id)
        )
        rows: list[Resource] = []
        for row in result:
            if not isinstance(row, ContentCategory | VoiceProfile | VideoTemplate | SocialAccount):
                raise TypeError("Unexpected channel resource type")
            rows.append(row)
        return rows

    async def get_resource(self, channel_id: UUID, kind: str, item_id: UUID) -> Resource:
        await self.authorize(channel_id, "viewer")
        model = RESOURCE_MODELS[kind]
        row = await self.session.scalar(
            select(model).where(
                model.channel_id == channel_id,
                model.id == item_id,
                self.membership_exists(channel_id),
            )
        )
        if row is None:
            raise ChannelNotFound
        if not isinstance(row, ContentCategory | VoiceProfile | VideoTemplate | SocialAccount):
            raise TypeError("Unexpected channel resource type")
        return row

    async def _validate_parent(
        self, channel_id: UUID, item_id: UUID, parent_id: UUID | None
    ) -> None:
        visited = {item_id}
        while parent_id is not None:
            if parent_id in visited:
                raise InvalidInput("Category parent cannot form a cycle")
            visited.add(parent_id)
            parent = await self.session.scalar(
                select(ContentCategory).where(
                    ContentCategory.channel_id == channel_id, ContentCategory.id == parent_id
                )
            )
            if parent is None:
                raise ChannelNotFound
            parent_id = parent.parent_id

    async def save_resource(
        self,
        channel_id: UUID,
        kind: str,
        payload: dict[str, JsonValue],
        item_id: UUID | None = None,
    ) -> Resource:
        await self.authorize(channel_id, "editor", lock=True)
        model, schema = RESOURCE_MODELS[kind], RESOURCE_SCHEMAS[kind]
        row = await self.get_resource(channel_id, kind, item_id) if item_id is not None else None
        existing = (
            schema.model_validate(row, from_attributes=True).model_dump(by_alias=True)
            if row
            else {}
        )
        data = schema.model_validate({**existing, **payload})
        values = data.model_dump()
        item_id = item_id or uuid4()
        if isinstance(data, CategoryInput):
            await self._validate_parent(channel_id, item_id, data.parent_id)
        if isinstance(data, VoiceInput) and data.is_default:
            await self.session.execute(
                update(VoiceProfile)
                .where(VoiceProfile.channel_id == channel_id, VoiceProfile.id != item_id)
                .values(is_default=False)
            )
        if row is None:
            row = model(id=item_id, channel_id=channel_id, **values)
            self.session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
        self.audit(channel_id, f"{kind}.saved", kind, item_id)
        await self.commit()
        return row

    async def delete_resource(self, channel_id: UUID, kind: str, item_id: UUID) -> None:
        await self.authorize(channel_id, "editor", lock=True)
        row = await self.get_resource(channel_id, kind, item_id)
        self.audit(channel_id, f"{kind}.deleted", kind, item_id)
        await self.session.delete(row)
        await self.commit()

    async def list_members(self, channel_id: UUID) -> list[tuple[ChannelMember, User]]:
        await self.authorize(channel_id, "viewer")
        rows = await self.session.execute(
            select(ChannelMember, User)
            .join(User, User.id == ChannelMember.user_id)
            .where(ChannelMember.channel_id == channel_id, self.membership_exists(channel_id))
            .order_by(User.display_name)
        )
        return [(member, user) for member, user in rows]

    async def save_member(self, channel_id: UUID, data: MemberInput, create: bool) -> None:
        await self.authorize(channel_id, "owner", lock=True)
        member = await self.session.get(ChannelMember, (channel_id, data.user_id))
        user = await self.session.get(User, data.user_id)
        if user is None or not user.is_active:
            raise ChannelNotFound
        if create and member is not None:
            raise Conflict("Member already exists")
        if not create and member is None:
            raise ChannelNotFound
        if member is not None:
            if member.role == "owner" and data.role != "owner":
                await self._check_other_owner(channel_id, data.user_id)
            member.role = data.role
        else:
            self.session.add(
                ChannelMember(channel_id=channel_id, user_id=data.user_id, role=data.role)
            )
        self.audit(channel_id, "member.saved", "member", data.user_id)
        await self.commit()

    async def _check_other_owner(self, channel_id: UUID, user_id: UUID) -> None:
        count = await self.session.scalar(
            select(func.count())
            .select_from(ChannelMember)
            .join(User, User.id == ChannelMember.user_id)
            .where(
                ChannelMember.channel_id == channel_id,
                ChannelMember.user_id != user_id,
                ChannelMember.role == "owner",
                User.is_active.is_(True),
            )
        )
        if not count:
            raise Conflict("A channel must have at least one owner")

    async def delete_member(self, channel_id: UUID, user_id: UUID) -> None:
        await self.authorize(channel_id, "owner", lock=True)
        member = await self.session.get(ChannelMember, (channel_id, user_id))
        if member is None:
            raise ChannelNotFound
        if member.role == "owner":
            await self._check_other_owner(channel_id, user_id)
        self.audit(channel_id, "member.deleted", "member", user_id)
        await self.session.execute(
            delete(ChannelMember).where(
                ChannelMember.channel_id == channel_id, ChannelMember.user_id == user_id
            )
        )
        await self.commit()
