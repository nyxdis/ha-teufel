"""Sensors for read-only values of Teufel devices."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import TeufelConfigEntry
from .coordinator import TeufelCoordinator
from .descriptions import SENSORS, TeufelSensorDescription
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.platforms import async_setup_sensors

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a sensor for each value the device has."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_sensors(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    async_add_entities(
        TeufelSensor(coordinator, description)
        for description in SENSORS
        if (node := coordinator.data.node(description.path)) is not None
        and not (description.only_if_readonly and node.modifiable)
    )


class TeufelSensor(TeufelEntity, SensorEntity):
    """A read-only value."""

    entity_description: TeufelSensorDescription

    def __init__(
        self, coordinator: TeufelCoordinator, description: TeufelSensorDescription
    ) -> None:
        """Bind the sensor to its node."""
        super().__init__(coordinator, description, description.path)

    @property
    def native_value(self) -> StateType:
        """Return the converted value."""
        value = self.native
        return None if value is None else self.entity_description.value_fn(value)
