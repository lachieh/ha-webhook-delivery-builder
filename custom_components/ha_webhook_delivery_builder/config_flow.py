"""Configure a webhook delivery."""

import re
from http import HTTPMethod
from math import isfinite

import voluptuous as vol
from aiohttp import hdrs
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import selector
from yarl import URL

from .const import DEFAULT_DEBOUNCE, DEFAULT_INTERVAL, DEFAULT_TIMEOUT, DOMAIN
from .delivery import render_body

HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
MANAGED_HEADERS = {
    hdrs.CONTENT_LENGTH.lower(),
    hdrs.HOST.lower(),
    hdrs.TRANSFER_ENCODING.lower(),
}
PASSWORD = selector.TextSelector(
    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
)
MULTILINE = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


def _seconds(minimum: int, maximum: int) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )
    )


def _schema(defaults: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required("name", default=defaults.get("name", "")): str,
            vol.Required("url", default=defaults.get("url", "")): str,
            vol.Required(
                "method", default=defaults.get("method", "POST")
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[HTTPMethod.POST, HTTPMethod.PUT, HTTPMethod.PATCH]
                )
            ),
            vol.Optional(
                "headers", default=defaults.get("headers", [])
            ): selector.ObjectSelector(
                {
                    "multiple": True,
                    "label_field": "name",
                    "fields": {
                        "name": {
                            "selector": selector.TextSelector(),
                            "required": True,
                            "label": "Name",
                        },
                        "value": {
                            "selector": PASSWORD,
                            "required": True,
                            "label": "Value",
                        },
                    },
                }
            ),
            vol.Required(
                "body_template", default=defaults.get("body_template", "{}")
            ): MULTILINE,
            vol.Required(
                "interval", default=defaults.get("interval", DEFAULT_INTERVAL)
            ): _seconds(30, 86400),
            vol.Optional(
                "entities", default=defaults.get("entities", [])
            ): selector.EntitySelector(selector.EntitySelectorConfig(multiple=True)),
            vol.Required(
                "debounce", default=defaults.get("debounce", DEFAULT_DEBOUNCE)
            ): _seconds(1, 300),
            vol.Required(
                "timeout", default=defaults.get("timeout", DEFAULT_TIMEOUT)
            ): _seconds(1, 120),
        }
    )


def _errors(hass: HomeAssistant, data: dict) -> dict[str, str]:
    errors = {}
    try:
        url = URL(data["url"])
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or url.user is not None
            or url.fragment
            or any(char.isspace() for char in data["url"])
            or not 1 <= url.port <= 65535
        ):
            errors["url"] = "invalid_url"
    except ValueError:
        errors["url"] = "invalid_url"

    headers = data["headers"]
    if not isinstance(headers, list) or any(
        not isinstance(header, dict)
        or not HEADER_NAME.fullmatch(header.get("name", ""))
        or header["name"].lower() in MANAGED_HEADERS
        or "value" not in header
        or any(
            ord(char) < 32 and char != "\t" or ord(char) == 127
            for char in header["value"]
        )
        for header in headers
    ):
        errors["headers"] = "invalid_headers"

    try:
        render_body(hass, data["body_template"])
    except TemplateError, ValueError, RecursionError:
        errors["body_template"] = "invalid_template"

    for key in ("interval", "debounce", "timeout"):
        if not isfinite(data[key]):
            errors[key] = "invalid_seconds"

    if not data["name"].strip():
        errors["name"] = "invalid_name"
    return errors


class DeliveryConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create an entry for a delivery."""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DeliveryOptionsFlow()

    async def async_step_user(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors = _errors(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input["name"].strip(), data=user_input
                )
        return self.async_show_form(
            step_id="user", data_schema=_schema(user_input or {}), errors=errors
        )


class DeliveryOptionsFlow(OptionsFlow):
    """Edit an existing delivery."""

    async def async_step_init(self, user_input: dict | None = None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors = _errors(self.hass, user_input)
            if not errors:
                self.hass.config_entries.async_update_entry(
                    self.config_entry, title=user_input["name"].strip(), data=user_input
                )
                return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(user_input or dict(self.config_entry.data)),
            errors=errors,
        )
