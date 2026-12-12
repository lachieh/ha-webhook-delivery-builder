"""Verify the documented example with Home Assistant's template engine."""

import json
from pathlib import Path

import pytest

from custom_components.ha_webhook_delivery_builder.delivery import render_body

README = Path(__file__).resolve().parents[1] / "README.md"


@pytest.mark.parametrize(
    "location_attributes",
    [
        {
            "Locality": "Atlanta",
            "Administrative Area": "GA",
            "ISO Country Code": "US",
            "Location": [33.7, -84.4],
            "Thoroughfare": "Private street",
        },
        {
            "locality": "Atlanta",
            "administrative_area": "GA",
            "iso_country_code": "US",
            "location": [33.7, -84.4],
            "thoroughfare": "Private street",
        },
        None,
    ],
)
async def test_phone_status_example(hass, freezer, location_attributes):
    template = README.read_text().split("```jinja\n")[1].split("```")[0]
    if location_attributes is not None:
        hass.states.async_set("sensor.phone_battery_level", "82")
        hass.states.async_set("sensor.phone_battery_state", "Not Charging")
        hass.states.async_set(
            "sensor.phone_geocoded_location",
            "Private street address",
            location_attributes,
        )

    payload = json.loads(render_body(hass, template))
    assert payload.pop("sentAt").endswith("Z")
    if location_attributes is None:
        assert payload == {}
    else:
        assert payload == {
            "battery": {"level": 82, "charging": False},
            "place": {"city": "Atlanta", "region": "GA", "country": "US"},
        }
