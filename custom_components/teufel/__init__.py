"""The Teufel integration."""

from __future__ import annotations

from aiostreamsdk import StreamSDKClient
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .coordinator import TeufelCoordinator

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

type TeufelConfigEntry = ConfigEntry[TeufelCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: TeufelConfigEntry) -> bool:
    """Set up a Teufel device from a config entry."""
    client = StreamSDKClient(entry.data[CONF_HOST], async_get_clientsession(hass))
    coordinator = TeufelCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.start_event_listener()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TeufelConfigEntry) -> bool:
    """Unload a config entry; the event listener stops with it."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
