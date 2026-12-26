import argparse
import asyncio
import getpass

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import SessionFactory, engine
from app.core.models import (
    AuditLog,
    BrandProfile,
    Channel,
    ChannelMember,
    ChannelSettings,
    User,
)
from app.modules.auth import password_hasher


class BootstrapInput(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=1024)

    @field_validator("display_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Display name is required")
        return value.strip()


async def bootstrap(session: AsyncSession, data: BootstrapInput) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(527406198)))
    if await session.scalar(select(func.count()).select_from(User)) or await session.scalar(
        select(func.count()).select_from(Channel)
    ):
        raise ValueError("Bootstrap requires an empty users and channels database")
    user = User(
        email=data.email.strip().lower(),
        display_name=data.display_name.strip(),
        password_hash=password_hasher.hash(data.password),
    )
    channel = Channel(slug="mother-baby-health", name="Mother & Baby Health")
    session.add_all([user, channel])
    await session.flush()
    session.add_all(
        [
            ChannelMember(channel_id=channel.id, user_id=user.id, role="owner"),
            BrandProfile(channel_id=channel.id),
            ChannelSettings(channel_id=channel.id),
            AuditLog(
                channel_id=channel.id,
                actor_id=user.id,
                action="channel.created",
                entity_type="channel",
                entity_id=channel.id,
            ),
        ]
    )
    await session.commit()


async def _run(data: BootstrapInput) -> None:
    try:
        async with SessionFactory() as session:
            await bootstrap(session, data)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the first owner and channel once.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    password = getpass.getpass("Password (at least 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match")
    try:
        data = BootstrapInput(email=args.email, display_name=args.name, password=password)
    except ValidationError:
        parser.error("Invalid email, name or password")
    try:
        asyncio.run(_run(data))
    except ValueError as exc:
        parser.error(str(exc))
    print("Owner and initial channel created.")


if __name__ == "__main__":
    main()
