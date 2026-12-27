import asyncio
import getpass

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import BootstrapInput
from app.core.database import SessionFactory, engine
from app.core.models import Channel, User
from app.modules.auth import password_hasher
from app.modules.channel_schemas import BrandInput, ChannelInput, SettingsInput
from app.modules.channel_service import ChannelService


class SeedChannelService(ChannelService):
    async def commit(self) -> None:
        await self.session.flush()


async def seed(session: AsyncSession, data: BootstrapInput) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(527406198)))
    if await session.scalar(select(func.count()).select_from(User)) or await session.scalar(
        select(func.count()).select_from(Channel)
    ):
        raise ValueError("Seed requires an empty users and channels database; no changes made")

    user = User(
        email=data.email.strip().lower(),
        display_name=data.display_name,
        password_hash=password_hasher.hash(data.password),
    )
    session.add(user)
    await session.flush()
    service = SeedChannelService(session, user)
    channel = await service.create_channel(
        ChannelInput(name="Mother & Baby Health", slug="mother-baby-health", language="vi")
    )
    await service.put_singleton(
        channel.id,
        "brand",
        BrandInput(
            colors={
                "primary": "#315f73",
                "secondary": "#e8a87c",
                "background": "#f5f1e8",
                "text": "#173744",
            },
            fonts={"body": "Arial, sans-serif"},
            tone=(
                "Clean, friendly, trustworthy and easy to understand; modern infographic "
                "with a soft, calm visual style, consistent typography and colors. "
                "Avoid excessive visual effects."
            ),
            audience="Pregnant women, postpartum mothers, parents of newborns and young children.",
            disclaimer_text=(
                "Nội dung chỉ mang tính giáo dục, không thay thế tư vấn y tế chuyên môn."
            ),
        ),
    )
    await service.put_singleton(
        channel.id,
        "settings",
        SettingsInput(
            content={
                "style": "infographic",
                "medicalRules": [
                    "Every important medical claim must have a traceable source.",
                    "Prefer official and reputable medical sources.",
                    "Record source URL and access date.",
                    "Do not generate unsupported medical advice.",
                    "No diagnosis or individual treatment instructions.",
                    "Do not exaggerate risks to attract views.",
                    "Human approval is mandatory.",
                ],
                "videoStructure": [
                    "Hook",
                    "Context",
                    "Main information",
                    "Practical takeaway",
                    "Safety note when appropriate",
                    "CTA",
                ],
                "ctaPolicy": (
                    "Encourage viewers to follow the channel, save the video or read trusted "
                    "sources. Avoid aggressive product promotion in educational content."
                ),
            },
            video={
                "engine": "Remotion",
                "templateKey": "infographic-v1",
                "durationMinSeconds": 60,
                "durationMaxSeconds": 90,
                "aspectRatio": "9:16",
                "width": 1080,
                "height": 1920,
                "fps": 30,
                "voice": {"language": "vi", "gender": "female", "accent": "northern"},
                "cta": "Theo dõi kênh, lưu video và tìm hiểu thêm từ các nguồn đáng tin cậy.",
            },
        ),
    )
    for name, slug in (
        ("Pregnancy Health", "pregnancy-health"),
        ("Pregnancy by Week", "pregnancy-by-week"),
        ("Postpartum Care", "postpartum-care"),
        ("Newborn Care", "newborn-care"),
        ("Baby Nutrition", "baby-nutrition"),
        ("Baby Sleep", "baby-sleep"),
        ("Mother Nutrition", "mother-nutrition"),
        ("Common Parenting Mistakes", "common-parenting-mistakes"),
        ("Mother & Baby Safety", "mother-baby-safety"),
    ):
        await service.save_resource(channel.id, "categories", {"name": name, "slug": slug})


async def run(data: BootstrapInput) -> None:
    try:
        async with SessionFactory() as session, session.begin():
            await seed(session, data)
    finally:
        await engine.dispose()


def main() -> None:
    password = getpass.getpass("Password for owner@gmail.com (at least 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        raise SystemExit("Passwords do not match; no changes made")
    try:
        data = BootstrapInput(email="owner@gmail.com", display_name="Owner", password=password)
    except ValidationError:
        raise SystemExit("Invalid password; no changes made") from None
    try:
        asyncio.run(run(data))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print("Owner and Mother & Baby Health channel created.")


if __name__ == "__main__":
    main()
