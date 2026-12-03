"""Media player: power, volume, sources, sound mode, transport and TuneIn."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any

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
    ATTR_MEDIA_POSITION_UPDATED_AT,
    ATTR_MEDIA_TITLE,
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    ATTR_SOUND_MODE,
    ATTR_SOUND_MODE_LIST,
    DOMAIN as MP_DOMAIN,
)
from homeassistant.components.media_player.const import MediaPlayerEntityFeature
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_ENTITY_PICTURE,
    ATTR_SUPPORTED_FEATURES,
    STATE_OFF,
    STATE_ON,
    STATE_PAUSED,
    STATE_PLAYING,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import (
    MOTIV_MEMBER_ID,
    FakeTeufelClient,
    entity_id,
    push_events,
    update_event,
)

POWER = "powermanager:target"
PLAY_TIME = "player:player/data/playTime"
PLAYER = "player:player/data"
CONTROL = "player:player/control"


def power(target: str) -> dict[str, Any]:
    return {
        "type": "powerTarget",
        "powerTarget": {"target": target, "reason": "userActivity"},
    }


def hdmi_player(state: str = "playing") -> dict[str, Any]:
    return {
        "state": state,
        "mediaRoles": {
            "title": "HDMI-eARC",
            "mediaData": {"resources": [{"uri": "HDMI:3"}], "metaData": {"live": True}},
        },
    }


def stream_player(
    state: str = "playing",
    service: str = "spotify",
    icon: str = "https://x/a.jpg",
    duration: int | None = None,
) -> dict[str, Any]:
    status = {"status": {"duration": duration}} if duration is not None else {}
    return {
        **status,
        "state": state,
        "mediaRoles": {
            "title": "Song",
            "mediaData": {"metaData": {"serviceID": service}},
        },
        "trackRoles": {
            "title": "Song",
            "icon": icon,
            "mediaData": {"metaData": {"artist": "Artist", "album": "Album"}},
        },
    }


@pytest.fixture
def player(hass: HomeAssistant, cinebar: MockConfigEntry) -> str:
    return entity_id(hass, MP_DOMAIN, "media_player")


async def call(hass: HomeAssistant, service: str, entity: str, **data: Any) -> None:
    await hass.services.async_call(
        MP_DOMAIN, service, {ATTR_ENTITY_ID: entity, **data}, blocking=True
    )


async def test_standby_device_is_off_with_inputs_and_sound_modes(
    hass: HomeAssistant, player: str
) -> None:
    state = hass.states.get(player)
    assert state.state == STATE_OFF
    features = MediaPlayerEntityFeature(state.attributes[ATTR_SUPPORTED_FEATURES])
    for feature in (
        MediaPlayerEntityFeature.VOLUME_SET,
        MediaPlayerEntityFeature.VOLUME_MUTE,
        MediaPlayerEntityFeature.SELECT_SOURCE,
        MediaPlayerEntityFeature.SELECT_SOUND_MODE,
        MediaPlayerEntityFeature.PLAY_MEDIA,
        MediaPlayerEntityFeature.TURN_ON,
    ):
        assert feature in features
    assert state.attributes[ATTR_INPUT_SOURCE_LIST] == [
        "HDMI-eARC",
        "HDMI-1",
        "HDMI-2",
        "Line-in",
        "S/PDIF",
    ]
    assert state.attributes[ATTR_SOUND_MODE_LIST] == [
        "Off",
        "Voice+",
        "Night",
        "Music",
        "Game",
    ]


async def test_online_device_reports_hdmi_input_without_media_info(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(hass, cinebar_client, update_event(POWER, power("online")))
    state = hass.states.get(player)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.23
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is False
    assert state.attributes[ATTR_SOUND_MODE] == "Off"
    assert ATTR_INPUT_SOURCE not in state.attributes

    await push_events(hass, cinebar_client, update_event(PLAYER, hdmi_player()))
    state = hass.states.get(player)
    assert state.state == STATE_PLAYING
    assert state.attributes[ATTR_INPUT_SOURCE] == "HDMI-eARC"
    assert ATTR_MEDIA_TITLE not in state.attributes


async def test_stream_reports_service_and_track(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass,
        cinebar_client,
        update_event(POWER, power("online")),
        update_event(PLAYER, stream_player("paused")),
    )
    state = hass.states.get(player)
    assert state.state == STATE_PAUSED
    assert state.attributes[ATTR_INPUT_SOURCE] == "Spotify"
    assert state.attributes[ATTR_MEDIA_TITLE] == "Song"
    assert state.attributes[ATTR_MEDIA_ARTIST] == "Artist"
    assert state.attributes[ATTR_MEDIA_ALBUM_NAME] == "Album"
    assert state.attributes[ATTR_MEDIA_CONTENT_TYPE] == "music"
    assert ATTR_ENTITY_PICTURE in state.attributes

    await push_events(
        hass,
        cinebar_client,
        update_event(PLAYER, stream_player(service="someNewService", icon="file:x")),
    )
    state = hass.states.get(player)
    assert state.attributes[ATTR_INPUT_SOURCE] == "someNewService"
    assert ATTR_ENTITY_PICTURE not in state.attributes


async def test_stream_without_service_has_no_source(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass,
        cinebar_client,
        update_event(POWER, power("online")),
        update_event(PLAYER, {"state": "playing", "mediaRoles": {"title": "X"}}),
    )
    assert ATTR_INPUT_SOURCE not in hass.states.get(player).attributes


async def test_turn_on_and_off_use_power_actions(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await call(hass, "turn_on", player)
    await call(hass, "turn_off", player)
    assert cinebar_client.activate_calls == [
        ("powermanager:goOnline", None),
        ("powermanager:goNetworkStandby", None),
    ]


async def test_volume_and_mute_write_typed_values(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await call(hass, "volume_set", player, **{ATTR_MEDIA_VOLUME_LEVEL: 0.305})
    await call(hass, "volume_mute", player, **{ATTR_MEDIA_VOLUME_MUTED: True})
    # Writes wake the device, which then reports itself online.
    await push_events(hass, cinebar_client, update_event(POWER, power("online")))
    assert cinebar_client.set_calls == [
        ("player:volume", {"type": "i32_", "i32_": 30}),
        ("settings:/mediaPlayer/mute", {"type": "bool_", "bool_": True}),
    ]
    state = hass.states.get(player)
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.3
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is True


async def test_select_source_plays_input_row(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await call(hass, "select_source", player, **{ATTR_INPUT_SOURCE: "HDMI-1"})
    path, value = cinebar_client.activate_calls[-1]
    assert path == CONTROL
    assert value["control"] == "play"
    assert value["mediaRoles"]["title"] == "HDMI-1"


async def test_select_unknown_source_raises(hass: HomeAssistant, player: str) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, "select_source", player, **{ATTR_INPUT_SOURCE: "Nope"})


async def test_select_sound_mode_writes_option_value(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    await call(hass, "select_sound_mode", player, **{ATTR_SOUND_MODE: "Night"})
    assert cinebar_client.set_calls == [
        (
            "settings:/teufel/soundmode",
            {"type": "dspSoundMode", "dspSoundMode": "night"},
        )
    ]
    await push_events(hass, cinebar_client, update_event(POWER, power("online")))
    assert hass.states.get(player).attributes[ATTR_SOUND_MODE] == "Night"
    with pytest.raises(ServiceValidationError):
        await call(hass, "select_sound_mode", player, **{ATTR_SOUND_MODE: "Nope"})


@pytest.mark.parametrize(
    ("service", "control"),
    [
        ("media_play", "play"),
        ("media_pause", "pause"),
        ("media_stop", "stop"),
        ("media_next_track", "next"),
        ("media_previous_track", "previous"),
    ],
)
async def test_transport_controls(
    hass: HomeAssistant,
    player: str,
    cinebar_client: FakeTeufelClient,
    service: str,
    control: str,
) -> None:
    await call(hass, service, player)
    assert cinebar_client.activate_calls == [(CONTROL, {"control": control})]


@pytest.mark.parametrize(
    ("content_type", "content_id"), [("tunein", "s24896"), ("music", "tunein:s24896")]
)
async def test_play_media_starts_tunein_station(
    hass: HomeAssistant,
    player: str,
    cinebar_client: FakeTeufelClient,
    content_type: str,
    content_id: str,
) -> None:
    await call(
        hass,
        "play_media",
        player,
        **{ATTR_MEDIA_CONTENT_TYPE: content_type, ATTR_MEDIA_CONTENT_ID: content_id},
    )
    assert cinebar_client.activate_calls == [
        ("tunein:tuneInRequestByGuideId", {"type": "string_", "string_": "s24896"})
    ]


async def test_play_media_with_other_type_raises(
    hass: HomeAssistant, player: str
) -> None:
    with pytest.raises(ServiceValidationError):
        await call(
            hass,
            "play_media",
            player,
            **{ATTR_MEDIA_CONTENT_TYPE: "music", ATTR_MEDIA_CONTENT_ID: "x"},
        )


async def test_device_error_becomes_home_assistant_error(
    hass: HomeAssistant, player: str, cinebar_client: FakeTeufelClient
) -> None:
    cinebar_client.offline = True
    with pytest.raises(HomeAssistantError):
        await call(hass, "turn_on", player)
    with pytest.raises(HomeAssistantError):
        await call(hass, "volume_set", player, **{ATTR_MEDIA_VOLUME_LEVEL: 0.5})


async def test_stored_presets_are_sources(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> None:
    from .conftest import make_entry, setup_device

    preset = {
        "title": "Radio Eins",
        "type": "audio",
        "path": "presets:0",
        "mediaData": {"metaData": {"serviceID": "tunein"}},
    }
    cinebar_client.rows["presets:"][0] = preset
    entry = await setup_device(hass, cinebar_client, make_entry())
    player = entity_id(hass, MP_DOMAIN, "media_player")
    sources = hass.states.get(player).attributes[ATTR_INPUT_SOURCE_LIST]
    assert sources[-1] == "Radio Eins"
    assert "Empty 2" not in sources

    await call(hass, "select_source", player, **{ATTR_INPUT_SOURCE: "Radio Eins"})
    assert cinebar_client.activate_calls[-1] == (
        CONTROL,
        {"control": "play", "mediaRoles": preset},
    )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_motiv_without_player_data(
    hass: HomeAssistant, motiv: MockConfigEntry, motiv_client: FakeTeufelClient
) -> None:
    player = entity_id(hass, MP_DOMAIN, "media_player", MOTIV_MEMBER_ID)
    await push_events(hass, motiv_client, update_event(POWER, power("online")))
    state = hass.states.get(player)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_INPUT_SOURCE_LIST] == ["Line in (AUX)", "SPDIF in"]
    assert ATTR_SOUND_MODE_LIST not in state.attributes


def play_time(ms: int) -> dict[str, Any]:
    return update_event(PLAY_TIME, {"type": "i64_", "i64_": ms})


@pytest.fixture
async def streaming(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> AsyncGenerator[str]:
    """A Cinebar whose firmware reports the play position, playing a stream."""
    from .conftest import make_entry, setup_device

    cinebar_client.data[PLAY_TIME] = {
        "path": PLAY_TIME,
        "type": "value",
        "value": {"type": "i64_", "i64_": -1},
    }
    entry = await setup_device(hass, cinebar_client, make_entry())
    await push_events(
        hass,
        cinebar_client,
        update_event(POWER, power("online")),
        play_time(10_000),
        update_event(PLAYER, stream_player(duration=236_781)),
    )
    yield entity_id(hass, MP_DOMAIN, "media_player")
    await hass.config_entries.async_unload(entry.entry_id)


async def test_stream_reports_position_and_duration(
    hass: HomeAssistant, streaming: str
) -> None:
    attributes = hass.states.get(streaming).attributes
    assert attributes[ATTR_MEDIA_DURATION] == 237
    assert attributes[ATTR_MEDIA_POSITION] == 10
    assert attributes[ATTR_MEDIA_POSITION_UPDATED_AT] is not None


async def test_steady_position_ticks_do_not_write_state(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    streaming: str,
    cinebar_client: FakeTeufelClient,
) -> None:
    before = hass.states.get(streaming)
    for second in range(1, 4):
        freezer.tick(1)
        # Real ticks drift by some tens of milliseconds.
        await push_events(hass, cinebar_client, play_time(10_000 + second * 1000 + 40))
    after = hass.states.get(streaming)
    assert after.last_updated == before.last_updated
    assert after.attributes[ATTR_MEDIA_POSITION] == 10


async def test_seek_updates_position(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    streaming: str,
    cinebar_client: FakeTeufelClient,
) -> None:
    freezer.tick(1)
    await push_events(hass, cinebar_client, play_time(95_000))
    assert hass.states.get(streaming).attributes[ATTR_MEDIA_POSITION] == 95


async def test_unknown_position_hides_position(
    hass: HomeAssistant, streaming: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(hass, cinebar_client, play_time(-1))
    attributes = hass.states.get(streaming).attributes
    assert ATTR_MEDIA_POSITION not in attributes
    assert ATTR_MEDIA_DURATION in attributes


async def test_pause_reports_current_position(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    streaming: str,
    cinebar_client: FakeTeufelClient,
) -> None:
    freezer.tick(1)
    await push_events(hass, cinebar_client, play_time(11_000))
    await push_events(
        hass,
        cinebar_client,
        update_event(PLAYER, stream_player("paused", duration=236_781)),
    )
    state = hass.states.get(streaming)
    assert state.state == STATE_PAUSED
    assert state.attributes[ATTR_MEDIA_POSITION] == 11

    # While paused the position does not move, so a stale tick is no seek.
    freezer.tick(5)
    await push_events(hass, cinebar_client, play_time(11_000))
    assert hass.states.get(streaming).attributes[ATTR_MEDIA_POSITION] == 11


async def test_poll_refreshes_position(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    streaming: str,
    cinebar_client: FakeTeufelClient,
) -> None:
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    from custom_components.teufel.const import SCAN_INTERVAL

    cinebar_client.set_native(PLAY_TIME, {"type": "i64_", "i64_": 120_000})
    cinebar_client.set_native(PLAYER, stream_player(duration=236_781))
    freezer.tick(SCAN_INTERVAL)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert hass.states.get(streaming).attributes[ATTR_MEDIA_POSITION] == 120


async def test_hdmi_has_no_position(
    hass: HomeAssistant, streaming: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass, cinebar_client, play_time(657_077), update_event(PLAYER, hdmi_player())
    )
    attributes = hass.states.get(streaming).attributes
    assert ATTR_MEDIA_POSITION not in attributes
    assert ATTR_MEDIA_DURATION not in attributes
