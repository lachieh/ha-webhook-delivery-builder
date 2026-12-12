"""Webhook Delivery Builder integration."""

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN
from .delivery import Delivery, validate_json

type DeliveryEntry = ConfigEntry[Delivery]
PLATFORMS = (Platform.SENSOR, Platform.BUTTON)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the send action even when no delivery is loaded."""

    async def send(call: ServiceCall) -> None:
        entry = hass.config_entries.async_get_entry(call.data["config_entry_id"])
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="delivery_unavailable"
            )

        body = call.data.get("body")
        if body is not None:
            try:
                validate_json(body)
            except ValueError, RecursionError:
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="invalid_body"
                ) from None
        await entry.runtime_data.async_send(body)

    async_register_admin_service(
        hass,
        DOMAIN,
        "send",
        send,
        schema=vol.Schema(
            {
                vol.Required("config_entry_id"): cv.string,
                vol.Optional("body"): cv.string,
            }
        ),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DeliveryEntry) -> bool:
    """Set up the entities and triggers for one delivery."""
    entry.runtime_data = Delivery(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload_entry))
    entry.runtime_data.async_start()
    return True


async def _reload_entry(hass: HomeAssistant, entry: DeliveryEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: DeliveryEntry) -> bool:
    """Unload the entities. Home Assistant cleans up entry listeners and tasks."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
