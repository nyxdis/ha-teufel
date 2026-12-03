"""Text entities for string settings such as the device name."""

from __future__ import annotations

from aiostreamsdk import wrap
from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import TEXTS, TeufelTextDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_texts

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a text entity for each writable string setting the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_texts(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelText(coordinator, description)
        for description in TEXTS
        if (node := coordinator.data.node(description.path)) is not None
        and node.modifiable
    )


class TeufelText(TeufelEntity, TextEntity):
    """A string setting."""

    entity_description: TeufelTextDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelTextDescription
    ) -> None:
        """Bind the text entity to its node."""
        super().__init__(coordinator, description, description.path)

    @property
    def native_value(self) -> str | None:
        """Return the current text."""
        value = self.native
        return None if value is None else str(value)

    async def async_set_value(self, value: str) -> None:
        """Write new text."""
        await self.coordinator.async_set_value(self._path, wrap("string_", value))
