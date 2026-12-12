"""Exercise both flows through Home Assistant's flow manager."""

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.ha_webhook_delivery_builder.const import DOMAIN


async def test_config_flow(hass, delivery_data, aioclient_mock):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], delivery_data
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Phone"
    assert result["result"].data == delivery_data
    await hass.async_block_till_done()
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("url", "ftp://webhook.example.test", "invalid_url"),
        ("url", "https://webhook.example.test:99999", "invalid_url"),
        ("url", "https://user:pass@webhook.example.test", "invalid_url"),
        ("body_template", "{{ 'private-body-text' }}", "invalid_template"),
        ("body_template", "{{ broken( }}", "invalid_template"),
        ("body_template", '{"value": NaN}', "invalid_template"),
        ("headers", [{"name": "X-Test", "value": "bad\r\nvalue"}], "invalid_headers"),
    ],
)
async def test_inline_errors(hass, delivery_data, field, value, error):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], delivery_data | {field: value}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {field: error}


async def test_options_flow(hass, entry, delivery_data, aioclient_mock):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], delivery_data | {"body_template": "invalid"}
    )
    assert result["errors"] == {"body_template": "invalid_template"}

    updated_url = "https://another.example.test/status"
    updated = delivery_data | {
        "name": "Office",
        "url": updated_url,
        "method": "PATCH",
        "headers": [{"name": "X-Secret", "value": "replacement"}],
        "body_template": '{"working": true}',
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], updated
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.title == "Office"
    assert entry.data == updated
    aioclient_mock.patch(updated_url, status=204)
    await hass.services.async_call(
        DOMAIN, "send", {"config_entry_id": entry.entry_id}, blocking=True
    )
    [(method, _, body, headers)] = aioclient_mock.mock_calls
    assert method == "PATCH"
    assert body == b'{"working": true}'
    assert headers.get("X-Secret") == "replacement"
    assert "Authorization" not in headers
