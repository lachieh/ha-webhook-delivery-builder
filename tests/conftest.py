"""Home Assistant fixtures for webhook delivery tests."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_webhook_delivery_builder.const import DOMAIN

URL = "https://webhook.example.test/receive?opaque=private-query"
TOKEN = "private-header-token"


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Load the integration from this checkout."""


@pytest.fixture
def delivery_data():
    """Return a complete form submission."""
    return {
        "name": "Phone",
        "url": URL,
        "method": "POST",
        "headers": [{"name": "Authorization", "value": f"Bearer {TOKEN}"}],
        "body_template": '{"level": {{ states("sensor.phone_battery") | int(0) }}}',
        "interval": 30,
        "entities": ["sensor.phone_battery"],
        "debounce": 10,
        "timeout": 10,
    }


@pytest.fixture
async def entry(hass, delivery_data, aioclient_mock):
    """Load a delivery with mocked HTTP before startup."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=delivery_data, title=delivery_data["name"]
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
