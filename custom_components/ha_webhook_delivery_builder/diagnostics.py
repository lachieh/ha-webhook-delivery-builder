"""Redacted config entry diagnostics."""

from dataclasses import asdict

from homeassistant.core import HomeAssistant

from . import DeliveryEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DeliveryEntry
) -> dict:
    """Export allowlisted settings and safe runtime status."""
    return {
        "settings": {
            key: entry.data[key]
            for key in ("method", "interval", "debounce", "timeout")
        },
        "status": asdict(entry.runtime_data.status),
    }
