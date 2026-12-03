"""Firmware update entity for Teufel devices."""

from __future__ import annotations

import asyncio
from typing import Any

from aiostreamsdk import StreamSDKError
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

from . import TeufelConfigEntry
from .const import PATH_FW_DOWNLOAD, PATH_FW_INSTALL, PATH_FW_STATUS, PATH_VERSION
from .coordinator import TeufelCoordinator
from .entity import TeufelEntity
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.update import async_setup_update

PARALLEL_UPDATES = 1

UPDATE_AVAILABLE_STATES = frozenset(
    {
        "newUpdateAvailable",
        "downloading",
        "downloaded",
        "downloadFailed",
        "downloadRetry",
    }
)
NEEDS_DOWNLOAD_STATES = frozenset(
    {"newUpdateAvailable", "downloadFailed", "downloadRetry"}
)
DOWNLOAD_TIMEOUT = 1800.0
STATUS_POLL_INTERVAL = 5.0

DESCRIPTION = UpdateEntityDescription(
    key="firmware",
    name="Firmware",
    device_class=UpdateDeviceClass.FIRMWARE,
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the firmware update entity if the device reports update status."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_update(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    if coordinator.data.node(PATH_FW_STATUS) is not None:
        async_add_entities([TeufelFirmwareUpdate(coordinator)])


class TeufelFirmwareUpdate(TeufelEntity, UpdateEntity):
    """Firmware status, download and install.

    The device checks for updates by itself; this entity does not trigger
    checks because any action would wake the device from standby.
    """

    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.PROGRESS
    )

    def __init__(self, coordinator: TeufelCoordinator) -> None:
        """Bind the entity to the firmware status node."""
        super().__init__(coordinator, DESCRIPTION, PATH_FW_STATUS)

    @property
    def _status(self) -> dict[str, Any]:
        value = self.native
        return value if isinstance(value, dict) else {}

    @property
    def installed_version(self) -> str | None:
        """Firmware version running on the device."""
        version = self.coordinator.data.native(PATH_VERSION)
        return str(version) if version else None

    @property
    def latest_version(self) -> str | None:
        """Newest version known to the device."""
        status = self._status
        if status.get("state") not in UPDATE_AVAILABLE_STATES:
            return self.installed_version
        for key in ("version", "newVersion", "availableVersion"):
            if status.get(key):
                return str(status[key])
        return "newer version available"

    @property
    def in_progress(self) -> bool:
        """True while the device downloads.

        A finished download is not "in progress": Home Assistant would then
        refuse to start the installation.
        """
        return self._status.get("state") == "downloading"

    @property
    def update_percentage(self) -> int | None:
        """Download progress."""
        if self._status.get("state") != "downloading":
            return None
        progress = self._status.get("downloadProgress")
        return int(progress) if isinstance(progress, int | float) else None

    async def _read_state(self) -> str | None:
        try:
            value = await self.coordinator.client.get_value(PATH_FW_STATUS)
        except StreamSDKError:
            return None
        status = value.get("firmwareUpdateStatus") if isinstance(value, dict) else None
        return status.get("state") if isinstance(status, dict) else None

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Download the update if needed, then install it (the device reboots)."""
        state = await self._read_state()
        if state in NEEDS_DOWNLOAD_STATES:
            await self.coordinator.async_activate(PATH_FW_DOWNLOAD)
            state = "downloading"
        if state not in {"downloading", "downloaded"}:
            raise HomeAssistantError("No firmware update is available")
        try:
            async with asyncio.timeout(DOWNLOAD_TIMEOUT):
                while state != "downloaded":
                    if state == "downloadFailed":
                        raise HomeAssistantError("Firmware download failed")
                    await asyncio.sleep(STATUS_POLL_INTERVAL)
                    state = await self._read_state()
        except TimeoutError as err:
            raise HomeAssistantError("Firmware download timed out") from err
        await self.coordinator.async_activate(PATH_FW_INSTALL)
