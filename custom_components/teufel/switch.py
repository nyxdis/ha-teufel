"""Switches for boolean settings of Teufel devices."""

from __future__ import annotations

from typing import Any

from aiostreamsdk import wrap
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import SWITCHES, TeufelSwitchDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_switches

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a switch for each writable boolean setting the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_switches(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelSwitch(coordinator, description)
        for description in SWITCHES
        if (node := coordinator.data.node(description.path)) is not None
        and node.modifiable
    )


class TeufelSwitch(TeufelEntity, SwitchEntity):
    """A boolean setting."""

    entity_description: TeufelSwitchDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelSwitchDescription
    ) -> None:
        """Bind the switch to its node."""
        super().__init__(coordinator, description, description.path)

    @property
    def is_on(self) -> bool | None:
        """Return the current setting."""
        value = self.native
        return None if value is None else bool(value)

    async def _write(self, value: bool) -> None:
        node = self.node
        value_type = node.value_type if node is not None else None
        await self.coordinator.async_set_value(
            self._path, wrap(value_type or "bool_", value)
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the setting."""
        await self._write(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the setting."""
        await self._write(False)
