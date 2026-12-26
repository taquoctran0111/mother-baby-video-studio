from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import JsonValue

from app.core.models import Channel, User
from app.modules.auth import Session, current_user
from app.modules.channel_schemas import (
    BrandInput,
    ChannelInput,
    MemberInput,
    MemberRoleInput,
    SettingsInput,
)
from app.modules.channel_service import RESOURCE_SCHEMAS, ChannelService, Resource
from app.modules.channels import ChannelNotFound

router = APIRouter(prefix="/api/v1", tags=["channels"])
UserDependency = Annotated[User, Depends(current_user)]
ResourceKind = Literal["categories", "voice-profiles", "templates", "social-accounts"]


def service(session: Session, user: UserDependency) -> ChannelService:
    return ChannelService(session, user)


Service = Annotated[ChannelService, Depends(service)]


def channel_json(channel: Channel, role: str) -> dict[str, object]:
    result: dict[str, object] = ChannelInput.model_validate(
        channel, from_attributes=True
    ).model_dump(mode="json", by_alias=True, exclude={"source_channel_id"})
    result.update(id=str(channel.id), role=role)
    return result


def resource_json(kind: str, resource: Resource) -> dict[str, object]:
    result: dict[str, object] = (
        RESOURCE_SCHEMAS[kind]
        .model_validate(resource, from_attributes=True)
        .model_dump(mode="json", by_alias=True)
    )
    result.update(
        id=str(resource.id),
        channelId=str(resource.channel_id),
        createdAt=resource.created_at.isoformat(),
        updatedAt=resource.updated_at.isoformat(),
    )
    return result


@router.get("/me")
async def me(user: UserDependency) -> dict[str, str]:
    return {"id": str(user.id), "email": user.email, "displayName": user.display_name}


@router.get("/channels")
async def list_channels(svc: Service) -> list[dict[str, object]]:
    return [channel_json(channel, role) for channel, role in await svc.list_channels()]


@router.post("/channels", status_code=201)
async def create_channel(data: ChannelInput, svc: Service) -> dict[str, object]:
    return channel_json(await svc.create_channel(data), "owner")


@router.get("/channels/{channel_id}")
async def get_channel(channel_id: UUID, svc: Service) -> dict[str, object]:
    channel, role = await svc.get_channel(channel_id)
    return channel_json(channel, role)


@router.patch("/channels/{channel_id}")
async def update_channel(
    channel_id: UUID, payload: dict[str, JsonValue], svc: Service
) -> dict[str, object]:
    return channel_json(await svc.update_channel(channel_id, payload), "owner")


@router.delete("/channels/{channel_id}", status_code=204)
async def delete_channel(channel_id: UUID, svc: Service) -> Response:
    await svc.delete_channel(channel_id)
    return Response(status_code=204)


@router.get("/channels/{channel_id}/brand")
async def get_brand(channel_id: UUID, svc: Service) -> dict[str, object]:
    return (await svc.get_singleton(channel_id, "brand")).model_dump(mode="json", by_alias=True)


@router.put("/channels/{channel_id}/brand")
async def put_brand(channel_id: UUID, data: BrandInput, svc: Service) -> dict[str, object]:
    return (await svc.put_singleton(channel_id, "brand", data)).model_dump(
        mode="json", by_alias=True
    )


@router.get("/channels/{channel_id}/settings")
async def get_settings(channel_id: UUID, svc: Service) -> dict[str, object]:
    return (await svc.get_singleton(channel_id, "settings")).model_dump(mode="json", by_alias=True)


@router.put("/channels/{channel_id}/settings")
async def put_settings(channel_id: UUID, data: SettingsInput, svc: Service) -> dict[str, object]:
    return (await svc.put_singleton(channel_id, "settings", data)).model_dump(
        mode="json", by_alias=True
    )


@router.get("/channels/{channel_id}/members")
async def list_members(channel_id: UUID, svc: Service) -> list[dict[str, str]]:
    return [
        {
            "userId": str(user.id),
            "displayName": user.display_name,
            "email": user.email,
            "role": member.role,
        }
        for member, user in await svc.list_members(channel_id)
    ]


@router.post("/channels/{channel_id}/members", status_code=201)
async def create_member(channel_id: UUID, data: MemberInput, svc: Service) -> dict[str, str]:
    await svc.save_member(channel_id, data, create=True)
    return {"userId": str(data.user_id), "role": data.role}


@router.get("/channels/{channel_id}/members/{user_id}")
async def get_member(channel_id: UUID, user_id: UUID, svc: Service) -> dict[str, str]:
    for member, user in await svc.list_members(channel_id):
        if user.id == user_id:
            return {
                "userId": str(user.id),
                "displayName": user.display_name,
                "email": user.email,
                "role": member.role,
            }
    raise ChannelNotFound


@router.patch("/channels/{channel_id}/members/{user_id}")
async def update_member(
    channel_id: UUID, user_id: UUID, data: MemberRoleInput, svc: Service
) -> dict[str, str]:
    await svc.save_member(channel_id, MemberInput(user_id=user_id, role=data.role), create=False)
    return {"userId": str(user_id), "role": data.role}


@router.delete("/channels/{channel_id}/members/{user_id}", status_code=204)
async def delete_member(channel_id: UUID, user_id: UUID, svc: Service) -> Response:
    await svc.delete_member(channel_id, user_id)
    return Response(status_code=204)


@router.get("/channels/{channel_id}/{kind}")
async def list_resources(
    channel_id: UUID, kind: ResourceKind, svc: Service
) -> list[dict[str, object]]:
    return [resource_json(kind, item) for item in await svc.list_resources(channel_id, kind)]


@router.post("/channels/{channel_id}/{kind}", status_code=201)
async def create_resource(
    channel_id: UUID, kind: ResourceKind, payload: dict[str, JsonValue], svc: Service
) -> dict[str, object]:
    return resource_json(kind, await svc.save_resource(channel_id, kind, payload))


@router.get("/channels/{channel_id}/{kind}/{item_id}")
async def get_resource(
    channel_id: UUID, kind: ResourceKind, item_id: UUID, svc: Service
) -> dict[str, object]:
    return resource_json(kind, await svc.get_resource(channel_id, kind, item_id))


@router.patch("/channels/{channel_id}/{kind}/{item_id}")
async def update_resource(
    channel_id: UUID, kind: ResourceKind, item_id: UUID, payload: dict[str, JsonValue], svc: Service
) -> dict[str, object]:
    return resource_json(kind, await svc.save_resource(channel_id, kind, payload, item_id))


@router.delete("/channels/{channel_id}/{kind}/{item_id}", status_code=204)
async def delete_resource(
    channel_id: UUID, kind: ResourceKind, item_id: UUID, svc: Service
) -> Response:
    await svc.delete_resource(channel_id, kind, item_id)
    return Response(status_code=204)
