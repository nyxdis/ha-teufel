"""Select entities for settings with a fixed list of choices."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import SELECTS, TeufelSelectDescription
from .entity import TeufelEntity, find_option, option_value
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_selects

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a select for each writable enum setting the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_selects(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelSelect(coordinator, description)
        for description in SELECTS
        if (node := coordinator.data.node(description.path)) is not None
        and node.modifiable
        and coordinator.data.enum_options(description.path)
    )


class TeufelSelect(TeufelEntity, SelectEntity):
    """A setting whose choices are published by the device."""

    entity_description: TeufelSelectDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelSelectDescription
    ) -> None:
        """Bind the select to its node."""
        super().__init__(coordinator, description, description.path)

    @property
    def options(self) -> list[str]:
        """Choices as titled by the device."""
        return [o.title for o in self.coordinator.data.enum_options(self._path)]

    @property
    def current_option(self) -> str | None:
        """Return the active choice."""
        node = self.node
        if node is None:
            return None
        option = find_option(self.coordinator.data.enum_options(self._path), node.value)
        return option.title if option is not None else None

    async def async_select_option(self, option: str) -> None:
        """Activate a choice."""
        node = self.node
        choice = next(
            (
                o
                for o in self.coordinator.data.enum_options(self._path)
                if o.title == option
            ),
            None,
        )
        if node is None or choice is None:
            raise ServiceValidationError(f"Unknown option {option!r}")
        await self.coordinator.async_set_value(self._path, option_value(choice, node))
