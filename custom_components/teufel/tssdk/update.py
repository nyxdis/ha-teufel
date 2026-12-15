"""Firmware status entity for TSSDK devices."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityDescription,
    UpdateEntityFeature,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    UPDATE_INSTALLED,
    UPDATE_PENDING,
    UPDATE_PROGRESS,
    UPDATE_STATE,
)
from .coordinator import TssdkCoordinator
from .entity import TssdkEntity

if TYPE_CHECKING:
    from .. import TeufelConfigEntry

DOWNLOADING = "Downloading"
UPDATE_STATES = frozenset({DOWNLOADING, "ReadyToInstall", "AcPowerDisconnected"})

DESCRIPTION = UpdateEntityDescription(
    key="firmware",
    name="Firmware",
    device_class=UpdateDeviceClass.FIRMWARE,
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_update(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the firmware update entity if the device reports update status."""
    coordinator = entry.runtime_data
    if not isinstance(coordinator, TssdkCoordinator):  # pragma: no cover
        raise TypeError("Not a TSSDK config entry")
    if coordinator.data.has(UPDATE_STATE):
        async_add_entities([TssdkFirmwareUpdate(coordinator)])


class TssdkFirmwareUpdate(TssdkEntity, UpdateEntity):
    """Firmware status. Installing is left to the Teufel Home app."""

    _attr_supported_features = (
        UpdateEntityFeature.PROGRESS | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator: TssdkCoordinator) -> None:
        """Bind the entity to the update state."""
        super().__init__(coordinator, DESCRIPTION, UPDATE_STATE)

    @property
    def _pending(self) -> dict[str, Any]:
        pending = self.coordinator.data.get(UPDATE_PENDING)
        return pending if isinstance(pending, dict) else {}

    @property
    def installed_version(self) -> str | None:
        """Firmware version running on the device."""
        version = self.coordinator.data.get(UPDATE_INSTALLED)
        return str(version) if version else None

    @property
    def latest_version(self) -> str | None:
        """Version of the pending update, or the installed one."""
        if self._pending.get("version"):
            return str(self._pending["version"])
        if self.prop_value in UPDATE_STATES:
            return "newer version available"
        return self.installed_version

    @property
    def in_progress(self) -> bool:
        """True while the device downloads."""
        return bool(self.prop_value == DOWNLOADING)

    @property
    def update_percentage(self) -> int | None:
        """Download progress."""
        progress = self.coordinator.data.get(UPDATE_PROGRESS)
        if self.prop_value != DOWNLOADING or not isinstance(progress, int | float):
            return None
        return int(progress)

    async def async_release_notes(self) -> str | None:
        """Description of the pending update."""
        description = self._pending.get("description")
        return str(description) if description else None
