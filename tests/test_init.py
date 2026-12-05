"""Setup, unload, events, availability and diagnostics."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from unittest.mock import patch

from aiostreamsdk import Event, Node, StreamSDKApiError, StreamSDKConnectionError
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.teufel.const import DOMAIN, SCAN_INTERVAL
from custom_components.teufel.diagnostics import async_get_config_entry_diagnostics

from .conftest import (
    CINEBAR_MEMBER_ID,
    FakeTeufelClient,
    entity_id,
    make_entry,
    push_events,
    setup_device,
    update_event,
)


async def test_setup_creates_device_from_device_data(
    hass: HomeAssistant, cinebar: MockConfigEntry
) -> None:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, CINEBAR_MEMBER_ID), cinebar.entry_id
    )
    assert device is not None
    assert device.name == "Cinebar"
    assert device.manufacturer == "Lautsprecher Teufel GmbH"
    assert device.model == "Teufel CINEBAR PRO 2"
    assert device.sw_version == "1.0.201.0xe75afa2"
    assert (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:00:01") in device.connections
    assert cinebar.state is ConfigEntryState.LOADED


async def test_unload_entry_stops_integration(
    hass: HomeAssistant, cinebar: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_unload(cinebar.entry_id)
    assert cinebar.state is ConfigEntryState.NOT_LOADED


async def test_setup_with_unreachable_device_retries(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    cinebar_client.offline = True
    entry = make_entry()
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.StreamSDKClient", return_value=cinebar_client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_pushed_event_updates_entity_state(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    number = entity_id(hass, "number", "bass")
    assert float(hass.states.get(number).state) == 0
    await push_events(
        hass,
        cinebar_client,
        update_event("settings:/dspc/dspcBass", {"type": "i32_", "i32_": 4}),
        update_event("unknown:/path", {"type": "i32_", "i32_": 1}),
        {"path": "settings:/dspc/dspcTreble", "itemType": "remove"},
    )
    assert float(hass.states.get(number).state) == 4
    assert cinebar.runtime_data.events_connected is True


async def test_failed_refresh_makes_entities_unavailable(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    number = entity_id(hass, "number", "bass")
    cinebar_client.offline = True
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL)
    await hass.async_block_till_done()
    assert hass.states.get(number).state == STATE_UNAVAILABLE

    cinebar_client.offline = False
    cinebar_client.set_native("settings:/dspc/dspcBass", {"type": "i32_", "i32_": -2})
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * 2)
    await hass.async_block_till_done()
    assert float(hass.states.get(number).state) == -2


async def test_device_error_during_poll_is_surfaced_then_recovers(
    hass: HomeAssistant,
    cinebar: MockConfigEntry,
    cinebar_client: FakeTeufelClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    number = entity_id(hass, "number", "bass")
    caplog.set_level(logging.DEBUG)
    with patch.object(
        cinebar_client, "get_nodes", side_effect=StreamSDKApiError("someError", "boom")
    ):
        async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL)
        await hass.async_block_till_done()
    assert hass.states.get(number).state == STATE_UNAVAILABLE
    assert "boom" in caplog.text
    assert "Unexpected error" not in caplog.text

    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * 2)
    await hass.async_block_till_done()
    assert hass.states.get(number).state != STATE_UNAVAILABLE


async def test_event_listener_recovers_from_queue_errors(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    with patch("custom_components.teufel.coordinator.EVENT_RETRY_DELAY", 0):
        entry = await setup_device(hass, cinebar_client, make_entry())
    coordinator = entry.runtime_data
    assert cinebar_client.queues_created == 1
    assert coordinator.events_connected is True

    cinebar_client.queue_error = StreamSDKConnectionError("gone")
    await push_events(hass, cinebar_client)
    for _ in range(10):
        await asyncio.sleep(0)
    assert cinebar_client.queues_created == 2
    assert coordinator.events_connected is True

    await push_events(
        hass,
        cinebar_client,
        update_event("player:volume", {"type": "i32_", "i32_": 40}),
    )
    assert coordinator.data.native("player:volume") == 40
    await hass.config_entries.async_unload(entry.entry_id)


async def test_poll_keeps_values_pushed_while_it_reads(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    coordinator = cinebar.runtime_data
    reading = asyncio.Event()
    gate = asyncio.Event()
    get_nodes = cinebar_client.get_nodes

    async def slow_get_nodes(*args: Any, **kwargs: Any) -> dict[str, Node]:
        nodes = await get_nodes(*args, **kwargs)  # the values from before the event
        reading.set()
        await gate.wait()
        return nodes

    with patch.object(cinebar_client, "get_nodes", slow_get_nodes):
        refresh = hass.async_create_task(coordinator.async_refresh())
        await reading.wait()
        coordinator.apply_events(
            [
                Event(
                    "player:volume",
                    "update",
                    {"type": "i32_", "i32_": 77},
                    has_value=True,
                )
            ]
        )
        gate.set()
        await refresh
    assert coordinator.data.native("player:volume") == 77


async def test_setup_without_inputs_container_succeeds(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    del cinebar_client.rows["ui:"]
    entry = await setup_device(hass, cinebar_client, make_entry())
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data.inputs == []


async def test_diagnostics_redacts_identifiers(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    diagnostics = await async_get_config_entry_diagnostics(hass, cinebar)
    assert diagnostics["entry"]["host"] == "**REDACTED**"
    assert diagnostics["nodes"]["settings:/system/serialNumber"] == "**REDACTED**"
    assert (
        diagnostics["nodes"]["player:volume"]["value"]
        == cinebar_client.data["player:volume"]["value"]
    )
    assert "HDMI-eARC" in [row["title"] for row in diagnostics["inputs"]]
    assert "powermanager:goReboot" in diagnostics["actions"]


async def test_rarely_used_entities_are_disabled_by_default(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    from homeassistant.helpers import entity_registry as er

    entry = await setup_device(hass, cinebar_client, make_entry())
    registry = er.async_get(hass)
    reset = registry.async_get(entity_id(hass, "button", "factory_reset"))
    drc = registry.async_get(entity_id(hass, "switch", "drc"))
    assert (
        reset is not None and reset.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    )
    assert drc is not None and drc.disabled_by is None
    await hass.config_entries.async_unload(entry.entry_id)
