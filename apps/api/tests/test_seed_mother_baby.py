import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import BootstrapInput
from app.core.models import BrandProfile, Channel, ChannelMember, ChannelSettings, User
from app.modules.auth import verify_password
from app.modules.channel_service import ChannelService
from app.seed_mother_baby import SeedChannelService, seed


@pytest.mark.asyncio
async def test_seed_creates_owner_and_channel_configuration(session: AsyncSession) -> None:
    data = BootstrapInput(
        email="owner@gmail.com", display_name="Owner", password="testing-password"
    )
    await seed(session, data)
    user = await session.scalar(select(User))
    channel = await session.scalar(select(Channel))
    assert user is not None and channel is not None
    assert user.email == data.email and verify_password(data.password, user.password_hash)
    assert channel.slug == "mother-baby-health" and channel.language == "vi"
    member = await session.get(ChannelMember, (channel.id, user.id))
    assert member is not None and member.role == "owner"
    brand = await session.get(BrandProfile, channel.id)
    settings = await session.get(ChannelSettings, channel.id)
    assert brand is not None and "pregnant women" in brand.audience.lower()
    assert settings is not None
    assert settings.video["templateKey"] == "infographic-v1"
    assert (settings.video["width"], settings.video["height"], settings.video["fps"]) == (
        1080,
        1920,
        30,
    )
    assert settings.video["voice"] == {"language": "vi", "gender": "female", "accent": "northern"}
    assert len(settings.content["medicalRules"]) == 7
    assert len(settings.content["videoStructure"]) == 6
    categories = await ChannelService(session, user).list_resources(channel.id, "categories")
    assert {category.name for category in categories} == {
        "Pregnancy Health",
        "Pregnancy by Week",
        "Postpartum Care",
        "Newborn Care",
        "Baby Nutrition",
        "Baby Sleep",
        "Mother Nutrition",
        "Common Parenting Mistakes",
        "Mother & Baby Safety",
    }
    with pytest.raises(ValueError, match="empty"):
        await seed(session, data)
    assert await session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.asyncio
async def test_seed_failure_can_roll_back_all_changes(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("Simulated resource failure")

    monkeypatch.setattr(SeedChannelService, "save_resource", fail)
    data = BootstrapInput(
        email="owner@gmail.com", display_name="Owner", password="testing-password"
    )
    with pytest.raises(RuntimeError, match="Simulated"):
        async with session.begin_nested():
            await seed(session, data)
    assert await session.scalar(select(func.count()).select_from(User)) == 0
    assert await session.scalar(select(func.count()).select_from(Channel)) == 0
