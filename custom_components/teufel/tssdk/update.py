"""Firmware update entity for TSSDK devices."""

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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    UPDATE_ACCEPT,
    UPDATE_INSTALLED,
    UPDATE_PENDING,
    UPDATE_PROGRESS,
    UPDATE_STATE,
)
from .coordinator import TssdkCoordinator
from .entity import TssdkEntity

if TYPE_CHECKING:
    from .. import TeufelConfigEntry

READY = "ReadyToInstall"
DOWNLOADING = "Downloading"
UPDATE_STATES = frozenset({DOWNLOADING, READY, "AcPowerDisconnected"})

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
    """Firmware status; installs an update the device has downloaded."""

    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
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
        """True while the device downloads (a ready update can be installed)."""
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

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Install the downloaded update (the device restarts)."""
        if self.prop_value == "AcPowerDisconnected":
            raise HomeAssistantError("Connect the device to mains power first")
        if self.prop_value != READY:
            raise HomeAssistantError("No firmware update is ready to install")
        await self.coordinator.async_call(UPDATE_ACCEPT)
