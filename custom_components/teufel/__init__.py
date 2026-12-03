"""The Teufel integration."""

from __future__ import annotations

from aiostreamsdk import StreamSDKClient
from aiotssdk import TssdkClient
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import API_TSSDK, CONF_API
from .coordinator import TeufelCoordinator
from .reachability import entry_store
from .tssdk.const import DEFAULT_PORT as TSSDK_PORT
from .tssdk.coordinator import TssdkCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.UPDATE,
]

type TeufelConfigEntry = ConfigEntry[TeufelCoordinator | TssdkCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TeufelConfigEntry) -> bool:
    """Set up a Teufel device from a config entry."""
    session = async_get_clientsession(hass)
    if entry.data.get(CONF_API) == API_TSSDK:
        tssdk_client = TssdkClient(
            entry.data[CONF_HOST], session, port=entry.data.get(CONF_PORT, TSSDK_PORT)
        )
        entry.async_on_unload(tssdk_client.close)
        tssdk = TssdkCoordinator(hass, entry, tssdk_client)
        await tssdk.async_start()
        entry.runtime_data = tssdk
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        return True

    client = StreamSDKClient(entry.data[CONF_HOST], session)
    coordinator = TeufelCoordinator(hass, entry, client)
    await coordinator.async_start()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.start_event_listener()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TeufelConfigEntry) -> bool:
    """Unload a config entry; event listeners and connections stop with it."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TeufelConfigEntry) -> None:
    """Forget the stored state of a removed device."""
    await entry_store(hass, entry.entry_id).async_remove()
