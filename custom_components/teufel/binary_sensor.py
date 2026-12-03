"""Binary sensors for read-only flags of Teufel devices."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import BINARY_SENSORS, TeufelBinarySensorDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_binary_sensors

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a binary sensor for each flag the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_binary_sensors(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelBinarySensor(coordinator, description)
        for description in BINARY_SENSORS
        if coordinator.data.node(description.path) is not None
    )


class TeufelBinarySensor(TeufelEntity, BinarySensorEntity):
    """A read-only flag."""

    entity_description: TeufelBinarySensorDescription

    def __init__(
        self,
        coordinator: TeufelCoordinator,
        description: TeufelBinarySensorDescription,
    ) -> None:
        """Bind the binary sensor to its node."""
        super().__init__(coordinator, description, description.path)

    @property
    def is_on(self) -> bool | None:
        """Return the flag."""
        return self.entity_description.value_fn(self.native)
