import os
from collections.abc import AsyncIterator
from typing import NoReturn
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import BootstrapInput, bootstrap
from app.core.config import settings
from app.core.database import get_session
from app.core.models import User
from app.main import app
from app.modules import channel_api, content_api
from app.modules.auth import password_hasher
from app.modules.channels import ChannelNotFound


@pytest.mark.asyncio
async def test_project_routes_do_not_conflict_with_channel_resources() -> None:
    class FakeService:
        async def list_projects(self) -> list[object]:
            return []

        async def list_resources(self, *args: object) -> list[object]:
            return []

        async def not_found(self, *args: object) -> NoReturn:
            raise ChannelNotFound

        create_project = not_found
        project = not_found
        update_project = not_found
        delete_project = not_found

    fake = FakeService()
    app.dependency_overrides[content_api.get_service] = lambda: fake
    app.dependency_overrides[channel_api.service] = lambda: fake
    channel_id, project_id = uuid4(), uuid4()
    base = f"/api/v1/channels/{channel_id}"
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            projects = await client.get(f"{base}/projects")
            assert projects.status_code == 200
            assert projects.json() == []
            assert (
                await client.post(f"{base}/projects", json={"title": "Title", "topic": "Topic"})
            ).status_code == 404
            assert (await client.get(f"{base}/projects/{project_id}")).status_code == 404
            assert (await client.patch(f"{base}/projects/{project_id}", json={})).status_code == 404
            assert (await client.delete(f"{base}/projects/{project_id}")).status_code == 404
            categories = await client.get(f"{base}/categories")
            assert categories.status_code == 200
            assert categories.json() == []
    finally:
        app.dependency_overrides.pop(content_api.get_service, None)
        app.dependency_overrides.pop(channel_api.service, None)


@pytest.mark.asyncio
async def test_auth_channel_crud_and_isolation(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    redis_url = os.environ.get("TEST_REDIS_URL")
    if not redis_url:
        pytest.skip("Set TEST_REDIS_URL to run authentication integration tests")
    monkeypatch.setattr(settings, "jwt_secret", "test-only-signing-key-not-for-production-123")
    monkeypatch.setattr(settings, "auth_cookie_secure", False)
    monkeypatch.setattr(settings, "redis_url", redis_url)

    await bootstrap(
        session,
        BootstrapInput(
            email="owner@example.test", display_name="Owner", password="testing-password"
        ),
    )
    second_user = User(
        id=uuid4(),
        email="other@example.test",
        display_name="Other",
        password_hash=password_hasher.hash("another-password"),
    )
    session.add(second_user)
    await session.commit()

    async def override_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = override_session
    headers = {"Origin": "http://localhost:4173"}
    try:
        async with (
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as owner,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as other,
        ):
            login = await owner.post(
                "/api/v1/auth/login",
                headers=headers,
                json={"email": "owner@example.test", "password": "testing-password"},
            )
            assert login.status_code == 200, login.text
            owner.headers["Authorization"] = f"Bearer {login.json()['accessToken']}"
            channels = (await owner.get("/api/v1/channels")).json()
            assert len(channels) == 1
            first = channels[0]["id"]
            assert channels[0]["name"] == "Mother & Baby Health"

            brand = {"tone": "calm", "audience": "parents", "disclaimerText": "test"}
            assert (
                await owner.put(f"/api/v1/channels/{first}/brand", json=brand)
            ).status_code == 200
            invalid_settings = await owner.put(
                f"/api/v1/channels/{first}/settings",
                json={"ai": {"apiKey": "must-not-be-reflected"}},
            )
            assert invalid_settings.status_code == 422
            assert "must-not-be-reflected" not in invalid_settings.text
            parent = await owner.post(
                f"/api/v1/channels/{first}/categories", json={"name": "Parent", "slug": "parent"}
            )
            assert parent.status_code == 201, parent.text
            child = await owner.post(
                f"/api/v1/channels/{first}/categories",
                json={"name": "Child", "slug": "child", "parentId": parent.json()["id"]},
            )
            assert child.status_code == 201, child.text
            voice = await owner.post(
                f"/api/v1/channels/{first}/voice-profiles",
                json={
                    "name": "First voice",
                    "provider": "example",
                    "providerVoiceId": "voice-1",
                    "isDefault": True,
                },
            )
            assert voice.status_code == 201, voice.text
            replacement_voice = await owner.post(
                f"/api/v1/channels/{first}/voice-profiles",
                json={
                    "name": "Second voice",
                    "provider": "example",
                    "providerVoiceId": "voice-2",
                    "isDefault": True,
                },
            )
            assert replacement_voice.status_code == 201, replacement_voice.text
            voices = (await owner.get(f"/api/v1/channels/{first}/voice-profiles")).json()
            assert sum(item["isDefault"] for item in voices) == 1
            template = await owner.post(
                f"/api/v1/channels/{first}/templates",
                json={"name": "Template", "engineTemplateKey": "example", "version": "1"},
            )
            assert template.status_code == 201, template.text
            social = await owner.post(
                f"/api/v1/channels/{first}/social-accounts",
                json={"platform": "youtube", "handle": "first"},
            )
            assert social.status_code == 201
            invalid_social = await owner.post(
                f"/api/v1/channels/{first}/social-accounts",
                json={"platform": "youtube", "handle": "first", "accessToken": "must-not-appear"},
            )
            assert invalid_social.status_code == 422
            assert "must-not-appear" not in invalid_social.text
            copied = await owner.post(
                "/api/v1/channels",
                json={"name": "Second", "slug": "second", "sourceChannelId": first},
            )
            assert copied.status_code == 201, copied.text
            second = copied.json()["id"]
            assert (await owner.get(f"/api/v1/channels/{second}/brand")).json()["tone"] == "calm"
            copied_categories = (await owner.get(f"/api/v1/channels/{second}/categories")).json()
            assert len(copied_categories) == 2
            copied_parent = next(item for item in copied_categories if item["slug"] == "parent")
            copied_child = next(item for item in copied_categories if item["slug"] == "child")
            assert copied_child["parentId"] == copied_parent["id"]
            assert (await owner.get(f"/api/v1/channels/{second}/social-accounts")).json() == []
            assert len((await owner.get(f"/api/v1/channels/{second}/voice-profiles")).json()) == 2
            assert len((await owner.get(f"/api/v1/channels/{second}/templates")).json()) == 1
            assert (
                await owner.put(
                    f"/api/v1/channels/{second}/brand", json={"tone": "different channel"}
                )
            ).status_code == 200
            assert (await owner.get(f"/api/v1/channels/{first}/brand")).json()["tone"] == "calm"
            assert (
                await owner.get(f"/api/v1/channels/{second}/categories/{parent.json()['id']}")
            ).status_code == 404
            assert (
                await owner.post(
                    f"/api/v1/channels/{second}/categories",
                    json={"name": "Bad", "slug": "bad", "parentId": parent.json()["id"]},
                )
            ).status_code == 404
            assert (
                await owner.patch(
                    f"/api/v1/channels/{first}/categories/{parent.json()['id']}",
                    json={"parentId": child.json()["id"]},
                )
            ).status_code == 422
            assert (
                await owner.delete(f"/api/v1/channels/{first}/members/{second_user.id}")
            ).status_code == 404
            assert (
                await owner.delete(
                    f"/api/v1/channels/{first}/members/"
                    f"{(await owner.get('/api/v1/me')).json()['id']}"
                )
            ).status_code == 409

            other_login = await other.post(
                "/api/v1/auth/login",
                headers=headers,
                json={"email": "other@example.test", "password": "another-password"},
            )
            assert other_login.status_code == 200
            other.headers["Authorization"] = f"Bearer {other_login.json()['accessToken']}"
            assert (await other.get("/api/v1/channels")).json() == []
            assert (await other.get(f"/api/v1/channels/{first}/brand")).status_code == 404
            for kind in ("categories", "voice-profiles", "templates", "social-accounts"):
                assert (await other.get(f"/api/v1/channels/{first}/{kind}")).status_code == 404
            assert (
                await other.post(
                    "/api/v1/channels",
                    json={"name": "Stolen", "slug": "stolen", "sourceChannelId": first},
                )
            ).status_code == 404
            assert (
                await owner.post(
                    f"/api/v1/channels/{second}/members",
                    json={"userId": str(second_user.id), "role": "viewer"},
                )
            ).status_code == 201
            assert (await other.get(f"/api/v1/channels/{second}/categories")).status_code == 200
            for kind in ("categories", "voice-profiles", "templates", "social-accounts"):
                assert (
                    await other.post(f"/api/v1/channels/{second}/{kind}", json={})
                ).status_code == 403
            assert (
                await other.patch(
                    f"/api/v1/channels/{second}/categories/{copied_child['id']}",
                    json={"name": "Not allowed"},
                )
            ).status_code == 403
            assert (await owner.post("/api/v1/auth/refresh", headers=headers)).status_code == 403
            csrf = owner.cookies.get("csrf_token")
            old_refresh = owner.cookies.get("refresh_token")
            refresh_headers = {**headers, "X-CSRF-Token": csrf}
            refreshed = await owner.post("/api/v1/auth/refresh", headers=refresh_headers)
            assert refreshed.status_code == 200, refreshed.text
            assert owner.cookies.get("refresh_token") != old_refresh
            replay = await other.post(
                "/api/v1/auth/refresh",
                headers={
                    **headers,
                    "X-CSRF-Token": csrf,
                    "Cookie": f"refresh_token={old_refresh}; csrf_token={csrf}",
                },
            )
            assert replay.status_code == 401
            assert (
                await owner.post(
                    "/api/v1/auth/logout",
                    headers={**headers, "X-CSRF-Token": owner.cookies.get("csrf_token")},
                )
            ).status_code == 204
            assert (await owner.delete(f"/api/v1/channels/{second}")).status_code == 204
    finally:
        app.dependency_overrides.clear()
