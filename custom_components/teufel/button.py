"""Buttons for actions of Teufel devices (reboot, presets, ...)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import BUTTONS, TeufelButtonDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_buttons

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a button for each action the device supports."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_buttons(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelButton(coordinator, description)
        for description in BUTTONS
        if description.path in coordinator.data.actions
    )


class TeufelButton(TeufelEntity, ButtonEntity):
    """Trigger one action node."""

    entity_description: TeufelButtonDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelButtonDescription
    ) -> None:
        """Bind the button to its action."""
        super().__init__(coordinator, description, description.path)

    @property
    def available(self) -> bool:
        """Action nodes have no value; available while the device answers."""
        return self.coordinator.last_update_success and self.coordinator.online

    async def async_press(self) -> None:
        """Run the action."""
        await self.coordinator.async_activate(self._path)
