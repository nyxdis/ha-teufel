"""Base entity for TSSDK devices."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import TssdkCoordinator


class TssdkEntity(CoordinatorEntity[TssdkCoordinator]):
    """An entity backed by one property of a TSSDK device."""

    _attr_has_entity_name = True
    # Media players stay available and show "off" while the device is offline.
    _available_offline = False

    def __init__(
        self,
        coordinator: TssdkCoordinator,
        description: EntityDescription,
        prop: str,
        key: str | None = None,
    ) -> None:
        """Bind the entity to a property of the device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._prop = prop
        self._attr_unique_id = f"{coordinator.device_id}-{key or description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    def prop_value(self) -> Any:
        """Current value of the property."""
        return self.coordinator.data.get(self._prop)

    @property
    def available(self) -> bool:
        """Available while the device is connected and has the property."""
        return (
            super().available
            and (self.coordinator.online or self._available_offline)
            and self.coordinator.data.has(self._prop)
        )
