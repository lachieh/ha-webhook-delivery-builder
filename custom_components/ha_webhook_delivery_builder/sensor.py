"""Last delivery status sensor."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DeliveryEntry
from .delivery import Delivery


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DeliveryEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the status sensor for the configured delivery."""
    async_add_entities([DeliveryStatusSensor(entry.runtime_data)])


class DeliveryStatusSensor(SensorEntity):
    """Show the latest result without exposing request or response data."""

    _attr_has_entity_name = True
    _attr_translation_key = "status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, delivery: Delivery) -> None:
        self._delivery = delivery
        self._attr_unique_id = f"{delivery.entry.entry_id}_status"
        self._attr_translation_placeholders = {"delivery": delivery.entry.title}

    async def async_added_to_hass(self) -> None:
        """Update the entity on every recorded result."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._delivery.signal, self._async_status_changed
            )
        )

    @callback
    def _async_status_changed(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> int | str | None:
        """Return the HTTP status code or error."""
        return self._delivery.status.status

    @property
    def extra_state_attributes(self) -> dict:
        """Return public delivery metadata."""
        status = self._delivery.status
        return {
            "last_attempt": status.last_attempt.isoformat()
            if status.last_attempt
            else None,
            "last_success": status.last_success.isoformat()
            if status.last_success
            else None,
            "last_error": status.last_error,
            "response_time_ms": status.response_time_ms,
        }
