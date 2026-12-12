"""Drive deliveries through the schedule, state machine, entities and service."""

import json
from datetime import timedelta
from time import monotonic

import pytest
from aiohttp import ClientConnectionError
from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.ha_webhook_delivery_builder.const import DOMAIN
from custom_components.ha_webhook_delivery_builder.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import TOKEN, URL

SENSOR = "sensor.phone_status"
BUTTON = "button.phone_send_now"


async def _advance(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def _send(hass, entry, **fields):
    await hass.services.async_call(
        DOMAIN, "send", {"config_entry_id": entry.entry_id} | fields, blocking=True
    )


async def test_schedule(hass, freezer, aioclient_mock, entry):
    aioclient_mock.post(URL, status=201)
    assert hass.states.get(SENSOR).state == "unknown"
    await _advance(hass, freezer, 29)
    assert aioclient_mock.call_count == 0
    await _advance(hass, freezer, 1)

    assert aioclient_mock.call_count == 1
    _, _, body, headers = aioclient_mock.mock_calls[0]
    assert json.loads(body) == {"level": 0}
    assert headers["Content-Type"] == "application/json"
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert hass.states.get(SENSOR).state == "201"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await _advance(hass, freezer, 31)
    assert aioclient_mock.call_count == 1


async def test_change_debounce(hass, freezer, aioclient_mock, entry):
    aioclient_mock.post(URL, status=204)
    hass.states.async_set("sensor.other_battery", "43")
    await hass.async_block_till_done()
    await _advance(hass, freezer, 10)
    assert aioclient_mock.call_count == 0

    hass.states.async_set("sensor.phone_battery", "43")
    await hass.async_block_till_done()
    await _advance(hass, freezer, 5)
    hass.states.async_set("sensor.phone_battery", "45")
    await hass.async_block_till_done()
    await _advance(hass, freezer, 9)
    assert aioclient_mock.call_count == 0
    await _advance(hass, freezer, 1)

    assert aioclient_mock.call_count == 1
    assert json.loads(aioclient_mock.mock_calls[0][2]) == {"level": 45}


@pytest.mark.parametrize(
    "failure", [503, ClientConnectionError("private-network-detail")]
)
async def test_retry_then_success(hass, aioclient_mock, entry, failure):
    timestamps = []
    recovery = aioclient_mock.request("post", URL, status=202)
    if isinstance(failure, int):
        first = aioclient_mock.request("post", URL, status=failure)
    else:
        first = aioclient_mock.request("post", URL, exc=failure)

    async def respond(*args):
        timestamps.append(monotonic())
        return first if len(timestamps) < 3 else recovery

    recovery.side_effect = respond
    await _send(hass, entry)
    assert aioclient_mock.call_count == 3
    assert timestamps[1] - timestamps[0] >= 1
    assert timestamps[2] - timestamps[1] >= 2
    assert hass.states.get(SENSOR).state == "202"


async def test_no_retry_on_client_error_and_redaction(
    hass, aioclient_mock, entry, caplog
):
    response = aioclient_mock.request("post", URL, status=204)
    await _send(hass, entry)
    prior_success = hass.states.get(SENSOR).attributes["last_success"]
    assert prior_success is not None

    response.status = 401
    await _send(hass, entry)
    assert aioclient_mock.call_count == 2
    sensor = hass.states.get(SENSOR)
    assert sensor.state == "401"
    assert sensor.attributes["last_attempt"] is not None
    assert sensor.attributes["last_success"] == prior_success
    assert (
        sensor.attributes["last_error"] == "Endpoint returned an unsuccessful status."
    )
    assert sensor.attributes["response_time_ms"] >= 0
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["status"]["status"] == 401
    exported = str(sensor.attributes) + str(diagnostics) + caplog.text
    for secret in (TOKEN, "Authorization", "private-query", "body_template"):
        assert secret not in exported


async def test_send_now_button(hass, aioclient_mock, entry):
    aioclient_mock.post(URL, status=200)
    hass.states.async_set("sensor.phone_battery", "82")
    await hass.services.async_call(
        "button", "press", {"entity_id": BUTTON}, blocking=True
    )
    assert aioclient_mock.call_count == 1
    assert json.loads(aioclient_mock.mock_calls[0][2]) == {"level": 82}


async def test_send_action_override(hass, aioclient_mock, entry):
    aioclient_mock.post(URL, status=200)
    await _send(hass, entry, body='{"manual": true}')
    await _send(hass, entry)
    assert [json.loads(call[2]) for call in aioclient_mock.mock_calls] == [
        {"manual": True},
        {"level": 0},
    ]
    with pytest.raises(ServiceValidationError):
        await _send(hass, entry, body="{{ broken }}")
    assert aioclient_mock.call_count == 2

    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await _send(hass, entry)


async def test_template_can_fail_after_setup(hass, aioclient_mock, entry):
    # Have a valid state at validation time, then lose the value at runtime.
    hass.states.async_set("sensor.source", "2")
    data = dict(entry.data) | {"body_template": '{{ states("sensor.source") }}'}
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()

    hass.states.async_set("sensor.source", "private-body-text")
    await _send(hass, entry)
    assert aioclient_mock.call_count == 0
    sensor = hass.states.get(SENSOR)
    assert sensor.state == "error"
    assert (
        sensor.attributes["last_error"] == "Body template did not produce valid JSON."
    )


async def test_send_action_requires_admin(
    hass, hass_read_only_user, aioclient_mock, entry
):
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "send",
            {"config_entry_id": entry.entry_id, "body": "{}"},
            context=Context(user_id=hass_read_only_user.id),
            blocking=True,
        )
    assert aioclient_mock.call_count == 0
