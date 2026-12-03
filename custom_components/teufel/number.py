"""Number entities for numeric settings of Teufel devices."""

from __future__ import annotations

from aiostreamsdk import wrap
from homeassistant.components.number import NumberEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import NUMBERS, TeufelNumberDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_numbers

PARALLEL_UPDATES = 0


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a number entity for each writable numeric setting the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_numbers(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelNumber(coordinator, description)
        for description in NUMBERS
        if (node := coordinator.data.node(description.path)) is not None
        and node.modifiable
        # Settings with a list of allowed values are select entities instead.
        and node.edit.get("type") != "enum_"
    )


class TeufelNumber(TeufelEntity, NumberEntity):
    """A numeric setting. Limits reported by the device win over the defaults."""

    entity_description: TeufelNumberDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelNumberDescription
    ) -> None:
        """Bind the number to its node."""
        super().__init__(coordinator, description, description.path)

    def _limit(self, key: str, default: float | None) -> float:
        node = self.node
        value = _float(node.edit.get(key)) if node is not None else None
        if value is not None:
            return value
        return default if default is not None else 0.0

    @property
    def native_min_value(self) -> float:
        """Lowest allowed value."""
        return self._limit("min", self.entity_description.native_min_value)

    @property
    def native_max_value(self) -> float:
        """Highest allowed value."""
        return self._limit("max", self.entity_description.native_max_value)

    @property
    def native_step(self) -> float | None:
        """Step size."""
        return self._limit("step", self.entity_description.native_step)

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        return _float(self.native)

    async def async_set_native_value(self, value: float) -> None:
        """Write a new value using the node's own number type."""
        node = self.node
        value_type = (node.value_type if node is not None else None) or "i32_"
        if value_type.startswith(("i", "u")):
            await self.coordinator.async_set_value(
                self._path, wrap(value_type, int(round(value)))
            )
        else:
            await self.coordinator.async_set_value(
                self._path, wrap(value_type, float(value))
            )
