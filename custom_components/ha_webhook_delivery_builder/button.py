"""Send now button."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import DeliveryEntry
from .delivery import Delivery


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DeliveryEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the send button for the configured delivery."""
    async_add_entities([SendNowButton(entry.runtime_data)])


class SendNowButton(ButtonEntity):
    """Send the current body immediately."""

    _attr_has_entity_name = True
    _attr_translation_key = "send_now"

    def __init__(self, delivery: Delivery) -> None:
        self._delivery = delivery
        self._attr_unique_id = f"{delivery.entry.entry_id}_send_now"
        self._attr_translation_placeholders = {"delivery": delivery.entry.title}

    async def async_press(self) -> None:
        """Send this delivery."""
        await self._delivery.async_send()
