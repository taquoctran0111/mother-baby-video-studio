import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.bootstrap import BootstrapInput, bootstrap
from app.modules.channel_schemas import CategoryInput, ChannelInput, SettingsInput, SocialInput


def test_channel_and_resource_validation() -> None:
    with pytest.raises(ValidationError):
        ChannelInput(name=" ", slug="valid")
    with pytest.raises(ValidationError):
        ChannelInput(name="Name", slug="Invalid Slug")
    with pytest.raises(ValidationError):
        ChannelInput(name="Name", slug="valid", timezone="Invalid/Timezone")
    with pytest.raises(ValidationError):
        CategoryInput(name="Category", slug="valid", channel_id="untrusted")
    with pytest.raises(ValidationError):
        SocialInput(platform="youtube", handle="a", access_token="not accepted")
    with pytest.raises(ValidationError):
        SettingsInput(ai={"providers": [{"api_key": "must-not-be-saved"}]})
    assert SettingsInput(ai={"max_tokens": 100}).ai["max_tokens"] == 100


@pytest.mark.asyncio
async def test_bootstrap_refuses_second_initialization(session: AsyncSession) -> None:
    data = BootstrapInput(
        email="owner@example.test", display_name="Owner", password="testing-password"
    )
    await bootstrap(session, data)
    with pytest.raises(ValueError, match="empty"):
        await bootstrap(session, data)
