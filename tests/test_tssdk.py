"""TSSDK devices (STEREO M 2): setup, events, entities, media player, update."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_INPUT_SOURCE_LIST,
    ATTR_MEDIA_ALBUM_NAME,
    ATTR_MEDIA_ARTIST,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    ATTR_MEDIA_DURATION,
    ATTR_MEDIA_POSITION,
    ATTR_MEDIA_SEEK_POSITION,
    ATTR_MEDIA_TITLE,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    DOMAIN as MP_DOMAIN,
    SERVICE_PLAY_MEDIA,
    SERVICE_SELECT_SOURCE,
    MediaPlayerEntityFeature,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_SUPPORTED_FEATURES,
    EVENT_HOMEASSISTANT_STOP,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY,
    SERVICE_MEDIA_PREVIOUS_TRACK,
    SERVICE_MEDIA_SEEK,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    SERVICE_VOLUME_MUTE,
    SERVICE_VOLUME_SET,
    STATE_OFF,
    STATE_ON,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.teufel.const import DOMAIN, SCAN_INTERVAL
from custom_components.teufel.diagnostics import async_get_config_entry_diagnostics
from custom_components.teufel.tssdk.const import RECONNECT_DELAY

from .conftest import (
    STEREO_M_ID,
    FakeTssdkClient,
    entity_id,
    has_entity,
    make_tssdk_entry,
    setup_tssdk,
)

PLAYING_METADATA = {
    "album": "Americana",
    "artist": "The Offspring",
    "audioProperties": {"channels": 2, "encodingFormat": "Pcm", "sampleRate": 44100},
    "duration": 180,
    "imageUrl": "http://192.0.2.10:8005/airplay/1",
    "title": "The Kids Aren't Alright",
}


def eid(hass: HomeAssistant, domain: str, key: str) -> str:
    return entity_id(hass, domain, key, STEREO_M_ID)


def player(hass: HomeAssistant) -> str:
    return eid(hass, MP_DOMAIN, "media_player")


async def call(hass: HomeAssistant, domain: str, service: str, **data: Any) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def start_playing(hass: HomeAssistant, client: FakeTssdkClient) -> None:
    client.not_allowed.discard("playback.position")
    client.push("playback.source", "AirPlay")
    client.push("playback.metadata", PLAYING_METADATA)
    client.push("playback.allowed_actions", ["Pause", "Next", "Previous", "Position"])
    client.push("playback.playback_state", "Playing")
    client.push("playback.position", 29)
    await hass.async_block_till_done()


# --- setup -----------------------------------------------------------------


async def test_setup_creates_device(
    hass: HomeAssistant, stereo: MockConfigEntry
) -> None:
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, STEREO_M_ID), stereo.entry_id
    )
    assert device is not None
    assert device.name == "Teufel STEREO M 2"
    assert device.manufacturer == "Lautsprecher Teufel GmbH"
    assert device.model == "Teufel STEREO M 2"
    assert device.model_id == "Stereo_M_2"
    assert device.sw_version == "1.5.1"
    assert (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:00:02") in device.connections
    assert stereo.state is ConfigEntryState.LOADED


async def test_setup_subscribes_to_properties(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    assert "audiocontrol.volume" in stereo_client.callbacks
    assert "audiocontrol.eq.graphic.band" in stereo_client.callbacks
    assert "playback.presets.slots.changed" in stereo_client.callbacks
    # properties the device does not have are neither read nor followed
    assert "audiocontrol.drc" not in stereo_client.callbacks


async def test_setup_without_discovery_answer(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> None:
    entry = make_tssdk_entry()
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.TssdkClient", return_value=stereo_client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, STEREO_M_ID), entry.entry_id
    )
    assert device is not None
    assert device.model is None
    assert not device.connections


async def test_setup_unreachable_retries(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.offline = True
    entry = make_tssdk_entry()
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.TssdkClient", return_value=stereo_client):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload_closes_connection(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> None:
    entry = await setup_tssdk(hass, stereo_client, make_tssdk_entry())
    assert stereo_client.connected
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not stereo_client.connected


async def test_disabled_by_default(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> None:
    await setup_tssdk(hass, stereo_client, make_tssdk_entry())
    state = hass.states.get(eid(hass, "switch", "button_lock"))
    assert state is not None
    assert hass.states.get(eid(hass, "switch", "mono")) is None
    assert hass.states.get(eid(hass, "sensor", "spotify_user")) is None


# --- events and availability -----------------------------------------------


async def test_events_update_state(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push("audiocontrol.volume", 55)
    stereo_client.push("unknown.topic", 1)
    await hass.async_block_till_done()
    state = hass.states.get(player(hass))
    assert state is not None
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.55


async def test_eq_band_event_updates_one_band(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push("audiocontrol.eq.graphic.band", {"id": "bass", "gain": 4})
    stereo_client.push("audiocontrol.eq.graphic.band", {"id": "nope", "gain": 4})
    stereo_client.push("audiocontrol.eq.graphic.band", {"id": "bass"})
    stereo_client.push("audiocontrol.eq.graphic.band", "garbage")
    await hass.async_block_till_done()
    assert hass.states.get(eid(hass, "number", "bands_bass")).state == "4"
    assert hass.states.get(eid(hass, "number", "bands_treble")).state == "0"


async def test_preset_slots_changed_rereads_slots(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.values["playback.presets.slots"] = ["a", None, None]
    stereo_client.push("playback.presets.slots.changed", None)
    await hass.async_block_till_done()
    assert stereo.runtime_data.data.get("playback.presets.slots") == ["a", None, None]


async def test_no_reconnect_while_home_assistant_stops(
    hass: HomeAssistant,
    stereo: MockConfigEntry,
    stereo_client: FakeTssdkClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    # The HTTP session closes after the state went back to not_running.
    hass.set_state(CoreState.not_running)
    stereo_client.drop()
    freezer.tick(timedelta(seconds=RECONNECT_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert stereo_client.connects == 1
    hass.set_state(CoreState.running)


async def test_reconnect_timer_skips_refresh_while_stopping(
    hass: HomeAssistant,
    stereo: MockConfigEntry,
    stereo_client: FakeTssdkClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    stereo_client.drop()
    hass.bus.async_fire_internal(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    hass.set_state(CoreState.not_running)
    freezer.tick(timedelta(seconds=RECONNECT_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert stereo_client.connects == 1
    # A refresh requested after the stop does not connect either.
    await stereo.runtime_data.async_refresh()
    assert stereo_client.connects == 1
    hass.set_state(CoreState.running)


async def test_connection_loss_and_reconnect(
    hass: HomeAssistant,
    stereo: MockConfigEntry,
    stereo_client: FakeTssdkClient,
    freezer: FrozenDateTimeFactory,
) -> None:
    stereo_client.offline = True
    stereo_client.drop()
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).state == STATE_OFF
    assert hass.states.get(eid(hass, "switch", "button_lock")).state == (
        STATE_UNAVAILABLE
    )

    stereo_client.offline = False
    stereo_client.values["audiocontrol.volume"] = 12
    freezer.tick(timedelta(seconds=RECONNECT_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    state = hass.states.get(player(hass))
    assert state.state == STATE_ON
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.12
    assert stereo_client.connects == 2


async def test_unreachable_device_is_off_then_recovers(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.offline = True
    stereo_client.connected = False
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(player(hass)).state == STATE_OFF
    assert hass.states.get(eid(hass, "switch", "button_lock")).state == (
        STATE_UNAVAILABLE
    )

    stereo_client.offline = False
    stereo_client.connected = False
    stereo_client.values["audiocontrol.volume"] = 20
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * 2)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(player(hass))
    assert state.state == STATE_ON
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.2


async def test_silent_dead_connection_is_dropped_then_reconnects(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    # The speaker died without closing the socket: still "connected", reads fail.
    stereo_client.offline = True
    assert stereo_client.connected
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not stereo_client.connected
    assert hass.states.get(player(hass)).state == STATE_OFF
    assert hass.states.get(eid(hass, "switch", "button_lock")).state == (
        STATE_UNAVAILABLE
    )

    stereo_client.offline = False
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL * 2)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert stereo_client.connects == 2
    assert hass.states.get(player(hass)).state == STATE_ON
    assert hass.states.get(eid(hass, "switch", "button_lock")).state != (
        STATE_UNAVAILABLE
    )


async def test_poll_calls_connect_while_connected(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    # connect() on a live session renews missing subscriptions, so it is never skipped.
    assert stereo_client.connected
    calls = stereo_client.connect_calls
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert stereo_client.connect_calls == calls + 1
    assert stereo_client.connects == 1


async def test_closed_disconnect_is_ignored(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    for callback in stereo_client.disconnect_callbacks:
        callback(None)
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).state == STATE_ON


# --- media player ----------------------------------------------------------


async def test_media_player_idle(hass: HomeAssistant, stereo: MockConfigEntry) -> None:
    state = hass.states.get(player(hass))
    assert state.state == STATE_ON
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.31
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is False
    assert state.attributes[ATTR_INPUT_SOURCE] == "AirPlay"
    assert state.attributes[ATTR_INPUT_SOURCE_LIST] == ["AUX", "Optical"]
    features = MediaPlayerEntityFeature(state.attributes[ATTR_SUPPORTED_FEATURES])
    assert MediaPlayerEntityFeature.PAUSE not in features
    assert MediaPlayerEntityFeature.SELECT_SOURCE in features
    assert ATTR_MEDIA_TITLE not in state.attributes


async def test_media_player_playing(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await start_playing(hass, stereo_client)
    state = hass.states.get(player(hass))
    assert state.state == STATE_PLAYING
    assert state.attributes[ATTR_MEDIA_TITLE] == "The Kids Aren't Alright"
    assert state.attributes[ATTR_MEDIA_ARTIST] == "The Offspring"
    assert state.attributes[ATTR_MEDIA_ALBUM_NAME] == "Americana"
    assert state.attributes[ATTR_MEDIA_DURATION] == 180
    assert state.attributes[ATTR_MEDIA_POSITION] == 29
    assert state.attributes["entity_picture"]
    features = MediaPlayerEntityFeature(state.attributes[ATTR_SUPPORTED_FEATURES])
    assert MediaPlayerEntityFeature.PAUSE in features
    assert MediaPlayerEntityFeature.NEXT_TRACK in features
    assert MediaPlayerEntityFeature.SEEK not in features
    assert state.attributes["repeat"] == "off"
    assert state.attributes["shuffle"] is False

    stereo_client.push("playback.playback_state", "Paused")
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).state == STATE_PAUSED
    stereo_client.push("playback.playback_state", "Transitioning")
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).state == "buffering"


async def test_position_ticks_do_not_write_state(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    stereo: MockConfigEntry,
    stereo_client: FakeTssdkClient,
) -> None:
    await start_playing(hass, stereo_client)
    before = hass.states.get(player(hass))
    for second in range(30, 35):
        freezer.tick(timedelta(seconds=1))
        stereo_client.push("playback.position", second)
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).last_updated == before.last_updated

    stereo_client.push("playback.position", 120)
    await hass.async_block_till_done()
    assert hass.states.get(player(hass)).attributes[ATTR_MEDIA_POSITION] == 120


async def test_line_input_hides_metadata(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await start_playing(hass, stereo_client)
    stereo_client.push("playback.source", "Aux")
    await hass.async_block_till_done()
    state = hass.states.get(player(hass))
    assert state.attributes[ATTR_INPUT_SOURCE] == "AUX"
    assert ATTR_MEDIA_TITLE not in state.attributes
    assert ATTR_MEDIA_POSITION not in state.attributes


async def test_standby_is_off(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push("power.standby.state", "Standby")
    await hass.async_block_till_done()
    state = hass.states.get(player(hass))
    assert state.state == STATE_OFF
    assert ATTR_INPUT_SOURCE not in state.attributes


@pytest.mark.parametrize(
    ("service", "data", "procedure", "args"),
    [
        (SERVICE_TURN_ON, {}, "power.standby.leave", ()),
        (SERVICE_TURN_OFF, {}, "power.standby.enter", ()),
        (SERVICE_MEDIA_PAUSE, {}, "playback.pause", ()),
        (SERVICE_MEDIA_PLAY, {}, "playback.resume", ()),
        (SERVICE_MEDIA_NEXT_TRACK, {}, "playback.next", ()),
        (SERVICE_MEDIA_PREVIOUS_TRACK, {}, "playback.previous", ()),
        (SERVICE_MEDIA_SEEK, {ATTR_MEDIA_SEEK_POSITION: 61.4}, "playback.seek", (61,)),
        (
            SERVICE_SELECT_SOURCE,
            {ATTR_INPUT_SOURCE: "Optical"},
            "playback.source.start.optical",
            (),
        ),
    ],
)
async def test_media_player_actions(
    hass: HomeAssistant,
    stereo: MockConfigEntry,
    stereo_client: FakeTssdkClient,
    service: str,
    data: dict[str, Any],
    procedure: str,
    args: tuple[Any, ...],
) -> None:
    stereo_client.push(
        "playback.allowed_actions", ["Pause", "Resume", "Next", "Previous", "Seek"]
    )
    await hass.async_block_till_done()
    await call(hass, MP_DOMAIN, service, entity_id=player(hass), **data)
    assert stereo_client.calls[-1] == (procedure, args)


async def test_volume_and_mute(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_VOLUME_SET,
        entity_id=player(hass),
        **{ATTR_MEDIA_VOLUME_LEVEL: 0.4},
    )
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_VOLUME_MUTE,
        entity_id=player(hass),
        **{ATTR_MEDIA_VOLUME_MUTED: True},
    )
    assert stereo_client.sets == [
        ("audiocontrol.volume", 40),
        ("audiocontrol.mute", True),
    ]
    state = hass.states.get(player(hass))
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.4
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is True


async def test_presets_as_sources(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push(
        "playback.presets",
        [
            {"id": "p1", "name": "Radio Bob"},
            {"name": "no id"},
            # What a STEREO M 2 stores: no name, the station is in the metadata.
            {
                "id": "button-0",
                "source": "TuneIn",
                "context": {"guideId": "s250285", "startPosition": 0},
                "metadata": {"station": "1A 80er Hits", "title": "radio SAW 80er"},
            },
            {"id": "button-1", "metadata": {"title": "Only a title"}},
            {"id": "button-2", "metadata": {}},
        ],
    )
    await hass.async_block_till_done()
    state = hass.states.get(player(hass))
    assert state.attributes[ATTR_INPUT_SOURCE_LIST] == [
        "AUX",
        "Optical",
        "Radio Bob",
        "1A 80er Hits",
        "Only a title",
    ]
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_SELECT_SOURCE,
        entity_id=player(hass),
        **{ATTR_INPUT_SOURCE: "1A 80er Hits"},
    )
    assert stereo_client.calls[-1] == (
        "playback.presets.start",
        ({"id": "button-0", "resume": False},),
    )
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_SELECT_SOURCE,
        entity_id=player(hass),
        **{ATTR_INPUT_SOURCE: "Radio Bob"},
    )
    assert stereo_client.calls[-1] == (
        "playback.presets.start",
        ({"id": "p1", "resume": False},),
    )
    with pytest.raises(ServiceValidationError):
        await call(
            hass,
            MP_DOMAIN,
            SERVICE_SELECT_SOURCE,
            entity_id=player(hass),
            **{ATTR_INPUT_SOURCE: "Nope"},
        )


async def test_play_media(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_PLAY_MEDIA,
        entity_id=player(hass),
        **{
            ATTR_MEDIA_CONTENT_TYPE: "music",
            ATTR_MEDIA_CONTENT_ID: "http://example.com/stream.mp3",
        },
    )
    assert stereo_client.calls[-1] == (
        "playback.source.start.uri",
        ({"uri": "http://example.com/stream.mp3", "startPosition": 0},),
    )
    await call(
        hass,
        MP_DOMAIN,
        SERVICE_PLAY_MEDIA,
        entity_id=player(hass),
        **{ATTR_MEDIA_CONTENT_TYPE: "music", ATTR_MEDIA_CONTENT_ID: "tunein:s269136"},
    )
    assert stereo_client.calls[-1] == (
        "playback.source.start.tunein",
        ({"guideId": "s269136", "startPosition": 0},),
    )
    with pytest.raises(ServiceValidationError):
        await call(
            hass,
            MP_DOMAIN,
            SERVICE_PLAY_MEDIA,
            entity_id=player(hass),
            **{ATTR_MEDIA_CONTENT_TYPE: "music", ATTR_MEDIA_CONTENT_ID: "file.mp3"},
        )


async def test_play_media_source(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    class Resolved:
        url = "/api/tts_proxy/abc.mp3"

    with (
        patch(
            "custom_components.teufel.tssdk.media_player.media_source.async_resolve_media",
            return_value=Resolved(),
        ),
        patch(
            "custom_components.teufel.tssdk.media_player.async_process_play_media_url",
            return_value="http://192.0.2.1:8123/api/tts_proxy/abc.mp3",
        ),
    ):
        await call(
            hass,
            MP_DOMAIN,
            SERVICE_PLAY_MEDIA,
            entity_id=player(hass),
            **{
                ATTR_MEDIA_CONTENT_TYPE: "music",
                ATTR_MEDIA_CONTENT_ID: "media-source://tts/demo?message=hi",
            },
        )
    assert stereo_client.calls[-1] == (
        "playback.source.start.uri",
        ({"uri": "http://192.0.2.1:8123/api/tts_proxy/abc.mp3", "startPosition": 0},),
    )


async def test_browse_media(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    with patch(
        "custom_components.teufel.tssdk.media_player.media_source.async_browse_media",
        return_value="browse result",
    ) as browse:
        entity = hass.data["entity_components"][MP_DOMAIN].get_entity(player(hass))
        assert await entity.async_browse_media() == "browse result"
    content_filter = browse.call_args.kwargs["content_filter"]

    class Item:
        media_content_type = "audio/mpeg"

    assert content_filter(Item())


async def test_action_error(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.failing.add("power.standby.enter")
    with pytest.raises(HomeAssistantError, match="not_allowed"):
        await call(hass, MP_DOMAIN, SERVICE_TURN_OFF, entity_id=player(hass))


# --- settings entities -----------------------------------------------------


async def test_switch(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    switch = eid(hass, "switch", "button_lock")
    assert hass.states.get(switch).state == "off"
    await call(hass, "switch", SERVICE_TURN_ON, entity_id=switch)
    assert stereo_client.sets[-1] == ("hmi.locked", True)
    assert hass.states.get(switch).state == "on"
    await call(hass, "switch", SERVICE_TURN_OFF, entity_id=switch)
    assert stereo_client.sets[-1] == ("hmi.locked", False)


async def test_bluetooth_switch_uses_actions(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    switch = eid(hass, "switch", "bluetooth_discoverable")
    await call(hass, "switch", SERVICE_TURN_ON, entity_id=switch)
    assert stereo_client.calls[-1] == ("ux.bluetooth.enable_discoverability", ())
    await call(hass, "switch", SERVICE_TURN_OFF, entity_id=switch)
    assert stereo_client.calls[-1] == ("ux.bluetooth.disable_discoverability", ())
    assert not stereo_client.sets


async def test_number(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    number = eid(hass, "number", "brightness_top")
    assert hass.states.get(number).state == "100"
    await call(hass, "number", "set_value", entity_id=number, value=40)
    assert stereo_client.sets[-1] == ("hmi.brightness.top_elements", 40)
    assert hass.states.get(number).state == "40"


async def test_eq_band_number(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    bass = eid(hass, "number", "bands_bass")
    state = hass.states.get(bass)
    assert state.name == "Teufel STEREO M 2 EQ bass"
    assert state.attributes["min"] == -10
    assert state.attributes["max"] == 10
    await call(hass, "number", "set_value", entity_id=bass, value=3)
    assert stereo_client.calls[-1] == (
        "audiocontrol.eq.graphic.band.set",
        ({"id": "bass", "gain": 3},),
    )
    assert hass.states.get(bass).state == "3"


async def test_select(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    select = eid(hass, "select", "primary_wall")
    state = hass.states.get(select)
    assert state.state == "Near a wall"
    assert state.attributes["options"] == [
        "Free-standing",
        "Near a wall",
        "In a corner",
    ]
    await call(hass, "select", "select_option", entity_id=select, option="In a corner")
    assert stereo_client.sets[-1] == (
        "audiocontrol.eq.position_based.primary.wall",
        "Corner",
    )
    with pytest.raises(ServiceValidationError):
        await call(hass, "select", "select_option", entity_id=select, option="Nope")


async def test_select_with_unknown_value(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push("reporting.crash_report_mode", "Minimal")
    await hass.async_block_till_done()
    state = hass.states.get(eid(hass, "select", "crash_reports"))
    assert state.state == "Minimal"
    assert state.attributes["options"] == ["Off", "Full", "Minimal"]


async def test_aux_sensitivity_select(
    hass: HomeAssistant, stereo: MockConfigEntry
) -> None:
    assert hass.states.get(eid(hass, "select", "aux_sensitivity")).state == "Medium"


async def test_text(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    text = eid(hass, "text", "device_name")
    assert hass.states.get(text).state == "Teufel STEREO M 2"
    await call(hass, "text", "set_value", entity_id=text, value="Wohnzimmer")
    assert stereo_client.sets[-1] == ("device.name", "Wohnzimmer")


async def test_sensors(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    assert hass.states.get(eid(hass, "sensor", "wifi_signal")).state == "65"
    assert hass.states.get(eid(hass, "sensor", "ip_address")).state == "192.0.2.30"
    assert hass.states.get(eid(hass, "sensor", "stereo_pairing")).state == "Paired"
    assert hass.states.get(eid(hass, "sensor", "update_channel")).state == "Beta"
    assert hass.states.get(eid(hass, "sensor", "bluetooth_device")).state == "unknown"
    assert hass.states.get(eid(hass, "sensor", "audio_codec")).state == "unknown"
    await start_playing(hass, stereo_client)
    stereo_client.push(
        "connectivity.bluetooth.devices",
        [
            {"id": "1", "name": "Phone", "connectionState": "NotConnected"},
            {"id": "2", "name": "Tablet", "connectionState": "AudioConnected"},
        ],
    )
    await hass.async_block_till_done()
    assert hass.states.get(eid(hass, "sensor", "audio_codec")).state == "Pcm"
    assert hass.states.get(eid(hass, "sensor", "sample_rate")).state == "44.1"
    assert hass.states.get(eid(hass, "sensor", "bluetooth_device")).state == "Tablet"


async def test_binary_sensors(hass: HomeAssistant, stereo: MockConfigEntry) -> None:
    assert (
        hass.states.get(eid(hass, "binary_sensor", "secondary_connected")).state == "on"
    )
    assert hass.states.get(eid(hass, "binary_sensor", "spotify_active")).state == "off"
    assert (
        hass.states.get(eid(hass, "binary_sensor", "cast_setup_required")).state
        == "off"
    )


async def test_button(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await call(hass, "button", "press", entity_id=eid(hass, "button", "check_firmware"))
    assert stereo_client.calls[-1] == ("system.update.check", ())


async def test_other_model_entities_not_created(
    hass: HomeAssistant, stereo: MockConfigEntry
) -> None:
    assert not has_entity(hass, "number", "levels_center", STEREO_M_ID)
    assert has_entity(hass, "number", "bands_treble", STEREO_M_ID)


async def test_set_error(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.offline = True
    with pytest.raises(HomeAssistantError, match="Could not set"):
        await call(
            hass,
            "switch",
            SERVICE_TURN_ON,
            entity_id=eid(hass, "switch", "button_lock"),
        )


# --- update ----------------------------------------------------------------


async def test_update_idle(hass: HomeAssistant, stereo: MockConfigEntry) -> None:
    state = hass.states.get(eid(hass, "update", "firmware"))
    assert state.state == "off"
    assert state.attributes["installed_version"] == "1.5.1"
    assert state.attributes["latest_version"] == "1.5.1"


async def test_update_available_but_not_installable(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    update = eid(hass, "update", "firmware")
    stereo_client.push(
        "system.update.version.pending",
        {"version": "1.6.0", "type": "Regular", "description": "Fixes"},
    )
    stereo_client.push("system.update.state", "Downloading")
    stereo_client.push("system.update.progress", 40)
    await hass.async_block_till_done()
    state = hass.states.get(update)
    assert state.state == "on"
    assert state.attributes["latest_version"] == "1.6.0"
    assert state.attributes["in_progress"] is True
    assert state.attributes["update_percentage"] == 40

    stereo_client.push("system.update.state", "ReadyToInstall")
    await hass.async_block_till_done()
    calls = len(stereo_client.calls)
    with pytest.raises(HomeAssistantError):
        await call(hass, "update", "install", entity_id=update)
    assert len(stereo_client.calls) == calls

    entity = hass.data["entity_components"]["update"].get_entity(update)
    assert await entity.async_release_notes() == "Fixes"


async def test_update_needs_power(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    update = eid(hass, "update", "firmware")
    stereo_client.push("system.update.state", "AcPowerDisconnected")
    await hass.async_block_till_done()
    assert (
        hass.states.get(update).attributes["latest_version"]
        == "newer version available"
    )


async def test_poll_keeps_values_pushed_while_it_reads(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    coordinator = stereo.runtime_data
    reading = asyncio.Event()
    gate = asyncio.Event()
    get = stereo_client.get

    async def slow_get(name: str) -> Any:
        value = await get(name)  # the value from before the event
        if name == "audiocontrol.volume":
            reading.set()
            await gate.wait()
        return value

    with patch.object(stereo_client, "get", slow_get):
        refresh = hass.async_create_task(coordinator.async_refresh())
        await reading.wait()
        stereo_client.push("audiocontrol.volume", 77)
        gate.set()
        await refresh
    assert coordinator.data.get("audiocontrol.volume") == 77


async def test_poll_keeps_position_pushed_while_it_reads(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    await start_playing(hass, stereo_client)
    stereo_client.values["playback.position"] = 29  # the poll can read it now
    coordinator = stereo.runtime_data
    reading = asyncio.Event()
    gate = asyncio.Event()
    get = stereo_client.get

    async def slow_get(name: str) -> Any:
        value = await get(name)  # the position from before the event
        if name == "playback.position":
            reading.set()
            await gate.wait()
        return value

    with patch.object(stereo_client, "get", slow_get):
        refresh = hass.async_create_task(coordinator.async_refresh())
        await reading.wait()
        stereo_client.push("playback.position", 120)
        gate.set()
        await refresh
    assert coordinator.data.position.ms == 120_000


# --- diagnostics -----------------------------------------------------------


async def test_diagnostics_redacts_identifiers(
    hass: HomeAssistant, stereo: MockConfigEntry, stereo_client: FakeTssdkClient
) -> None:
    stereo_client.push(
        "connectivity.bluetooth.devices",
        [
            {
                "name": "Phone",
                "address": "02:00:00:00:00:05",
                "connectionState": "Connected",
            }
        ],
    )
    stereo_client.push(
        "playback.metadata", {**PLAYING_METADATA, "sourceDevice": "Kitchen iPhone"}
    )
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, stereo)
    text = repr(diag)
    for secret in (
        "192.0.2.10",
        "192.0.2.30",
        "02:00:00:00:00:99",
        "02:00:00:00:00:02",
        "02:00:00:00:00:05",
        "spotify-user",
        STEREO_M_ID,
        "Phone",
        "'Home'",
        "Kitchen iPhone",
    ):
        assert secret not in text, secret
    assert diag["properties"]["audiocontrol.volume"] == 31
    assert diag["discovery"]["model_name"] == "Stereo_M_2"
    assert diag["online"] is True
