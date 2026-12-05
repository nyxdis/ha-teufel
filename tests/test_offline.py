"""Devices that are off when Home Assistant starts (e.g. battery speakers)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.components.media_player import (
    ATTR_MEDIA_VOLUME_LEVEL,
    DOMAIN as MP_DOMAIN,
    SERVICE_TURN_ON,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.teufel.button import TeufelButton
from custom_components.teufel.const import SCAN_INTERVAL
from custom_components.teufel.descriptions import BUTTONS

from .conftest import (
    STEREO_M_ID,
    FakeTeufelClient,
    FakeTssdkClient,
    entity_id,
    make_entry,
    make_tssdk_entry,
    setup_device,
    setup_tssdk,
    stereo_m_info,
)

BASS = "settings:/dspc/dspcBass"


def store_key(entry: MockConfigEntry) -> str:
    return f"teufel.{entry.entry_id}"


async def restart(
    hass: HomeAssistant, entry: MockConfigEntry, target: str, client: Any
) -> None:
    """Unload the entry and set it up again, like a Home Assistant restart."""
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    with patch(target, return_value=client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def poll(hass: HomeAssistant, times: int = 1, *, tssdk: bool = False) -> None:
    """Let the regular poll run (the StreamSDK event listener never finishes,
    so background tasks are only waited for with TSSDK devices)."""
    for n in range(1, times + 1):
        async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * n)
        await hass.async_block_till_done(wait_background_tasks=tssdk)


async def turn_on(hass: HomeAssistant, player: str) -> None:
    await hass.services.async_call(
        MP_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: player}, blocking=True
    )


# --- StreamSDK ----------------------------------------------------------------


async def test_setup_saves_what_the_device_has(
    hass: HomeAssistant,
    cinebar_client: FakeTeufelClient,
    hass_storage: dict[str, Any],
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    stored = hass_storage[store_key(entry)]["data"]
    assert BASS in {node["path"] for node in stored["nodes"]}
    assert "powermanager:goReboot" in stored["actions"]
    assert stored["enums"]


async def test_offline_start_uses_stored_state(
    hass: HomeAssistant,
    cinebar_client: FakeTeufelClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    bass = entity_id(hass, "number", "bass")
    player = entity_id(hass, MP_DOMAIN, "media_player")

    cinebar_client.offline = True
    await restart(
        hass, entry, "custom_components.teufel.StreamSDKClient", cinebar_client
    )
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(bass).state == STATE_UNAVAILABLE
    assert hass.states.get(player).state == STATE_OFF
    with pytest.raises(HomeAssistantError, match="not reachable"):
        await turn_on(hass, player)

    await poll(hass, 3)
    assert caplog.text.count("is not reachable") == 1

    cinebar_client.offline = False
    cinebar_client.set_native(BASS, {"type": "i32_", "i32_": 3})
    await poll(hass)
    assert float(hass.states.get(bass).state) == 3
    assert hass.states.get(player).state != STATE_UNAVAILABLE
    assert "is reachable again" in caplog.text


async def test_going_offline_while_loaded(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    bass = entity_id(hass, "number", "bass")
    player = entity_id(hass, MP_DOMAIN, "media_player")
    cinebar_client.offline = True
    await poll(hass)
    assert hass.states.get(bass).state == STATE_UNAVAILABLE
    assert hass.states.get(player).state == STATE_OFF


async def test_buttons_are_unavailable_while_offline(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    button = TeufelButton(entry.runtime_data, BUTTONS[0])
    assert button.available

    cinebar_client.offline = True
    await poll(hass)
    assert not button.available


async def test_event_queue_reconnect_refreshes_at_once(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    cinebar_client.offline = True
    await restart(
        hass, entry, "custom_components.teufel.StreamSDKClient", cinebar_client
    )
    coordinator = entry.runtime_data
    assert not coordinator.online

    cinebar_client.offline = False
    coordinator._set_events_connected(True)
    await hass.async_block_till_done()
    assert coordinator.online


async def test_changed_features_reload_the_entry(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    cinebar_client.offline = True
    await restart(
        hass, entry, "custom_components.teufel.StreamSDKClient", cinebar_client
    )

    del cinebar_client.data[BASS]  # e.g. a firmware update removed a setting
    cinebar_client.offline = False
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await poll(hass)
    reload.assert_called_once_with(entry.entry_id)


async def test_unchanged_features_do_not_reload(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    cinebar_client.offline = True
    await restart(
        hass, entry, "custom_components.teufel.StreamSDKClient", cinebar_client
    )
    cinebar_client.offline = False
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await poll(hass)
    reload.assert_not_called()


async def test_broken_stored_state_is_ignored(
    hass: HomeAssistant,
    cinebar_client: FakeTeufelClient,
    hass_storage: dict[str, Any],
) -> None:
    entry = make_entry()
    hass_storage[store_key(entry)] = {
        "version": 1,
        "minor_version": 1,
        "key": store_key(entry),
        "data": {"nodes": [{"no": "path"}]},
    }
    cinebar_client.offline = True
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.StreamSDKClient", return_value=cinebar_client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_removing_the_entry_deletes_stored_state(
    hass: HomeAssistant,
    cinebar_client: FakeTeufelClient,
    hass_storage: dict[str, Any],
) -> None:
    entry = await setup_device(hass, cinebar_client, make_entry())
    assert store_key(entry) in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert store_key(entry) not in hass_storage


# --- TSSDK --------------------------------------------------------------------


def tssdk_entity(hass: HomeAssistant, domain: str, key: str) -> str:
    return entity_id(hass, domain, key, STEREO_M_ID)


async def test_tssdk_offline_start_uses_stored_state(
    hass: HomeAssistant,
    stereo_client: FakeTssdkClient,
    hass_storage: dict[str, Any],
) -> None:
    entry = await setup_tssdk(hass, stereo_client, make_tssdk_entry())
    assert hass_storage[store_key(entry)]["data"]["info"]["mac_address"]
    player = tssdk_entity(hass, MP_DOMAIN, "media_player")
    lock = tssdk_entity(hass, "switch", "button_lock")

    stereo_client.offline = True
    await restart(hass, entry, "custom_components.teufel.TssdkClient", stereo_client)
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(player).state == STATE_OFF
    assert hass.states.get(lock).state == STATE_UNAVAILABLE
    assert entry.runtime_data.info == stereo_m_info()
    with pytest.raises(HomeAssistantError, match="not reachable"):
        await turn_on(hass, player)

    stereo_client.offline = False
    stereo_client.callbacks.clear()
    await poll(hass, tssdk=True)
    assert hass.states.get(player).state == STATE_ON
    assert hass.states.get(lock).state == STATE_OFF
    # The probe after coming back subscribed to the device's events.
    stereo_client.push("audiocontrol.volume", 33)
    await hass.async_block_till_done()
    assert hass.states.get(player).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.33


async def test_tssdk_changed_features_reload_the_entry(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> None:
    entry = await setup_tssdk(hass, stereo_client, make_tssdk_entry())
    stereo_client.offline = True
    await restart(hass, entry, "custom_components.teufel.TssdkClient", stereo_client)

    del stereo_client.values["hmi.locked"]
    stereo_client.offline = False
    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await poll(hass, tssdk=True)
    reload.assert_called_once_with(entry.entry_id)


async def test_tssdk_broken_stored_state_is_ignored(
    hass: HomeAssistant,
    stereo_client: FakeTssdkClient,
    hass_storage: dict[str, Any],
) -> None:
    entry = make_tssdk_entry()
    hass_storage[store_key(entry)] = {
        "version": 1,
        "minor_version": 1,
        "key": store_key(entry),
        "data": {"values": [1, 2]},
    }
    stereo_client.offline = True
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.TssdkClient", return_value=stereo_client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
