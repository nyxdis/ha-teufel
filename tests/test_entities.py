"""Generic entities built from the description catalog."""

from __future__ import annotations

from typing import Any

from homeassistant.const import (
    ATTR_ENTITY_ID,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.teufel.coordinator import EnumOption
from custom_components.teufel.entity import find_option, option_value

from .conftest import (
    MOTIV_MEMBER_ID,
    FakeTeufelClient,
    entity_id,
    has_entity,
    push_events,
    update_event,
)


async def call(
    hass: HomeAssistant, domain: str, service: str, entity: str, **data: Any
) -> None:
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity, **data}, blocking=True
    )


async def test_switch_writes_bool(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    switch = entity_id(hass, "switch", "drc")
    before = hass.states.get(switch).state
    assert before in (STATE_ON, STATE_OFF)
    await call(hass, "switch", "turn_on", switch)
    assert hass.states.get(switch).state == STATE_ON
    await call(hass, "switch", "turn_off", switch)
    assert hass.states.get(switch).state == STATE_OFF
    assert cinebar_client.set_calls == [
        ("settings:/teufel/drc", {"type": "bool_", "bool_": True}),
        ("settings:/teufel/drc", {"type": "bool_", "bool_": False}),
    ]


async def test_number_uses_device_limits_and_integer_type(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    number = entity_id(hass, "number", "bass")
    state = hass.states.get(number)
    assert (state.attributes["min"], state.attributes["max"]) == (-10, 10)
    assert state.attributes["step"] == 1
    await call(hass, "number", "set_value", number, value=3)
    assert cinebar_client.set_calls == [
        ("settings:/dspc/dspcBass", {"type": "i32_", "i32_": 3})
    ]
    assert float(hass.states.get(number).state) == 3


async def test_number_with_double_type_writes_float(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    band = entity_id(hass, "number", "eq_band_0")
    assert hass.states.get(band).attributes["step"] == 0.5
    await call(hass, "number", "set_value", band, value=-1.5)
    assert cinebar_client.set_calls == [
        ("ui:/settings/audio/eq/0", {"type": "double_", "double_": -1.5})
    ]


async def test_number_rejects_value_outside_device_limits(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    with pytest.raises(ServiceValidationError):
        await call(
            hass, "number", "set_value", entity_id(hass, "number", "bass"), value=11
        )
    assert cinebar_client.set_calls == []


async def test_select_with_string_bool_options_writes_real_bool(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    select = entity_id(hass, "select", "subwoofer_phase")
    state = hass.states.get(select)
    assert state.state == "0°"
    assert state.attributes["options"] == ["0°", "180°"]
    await call(hass, "select", "select_option", select, option="180°")
    assert cinebar_client.set_calls == [
        ("settings:/teufel/subwooferPhase", {"type": "bool_", "bool_": True})
    ]
    assert hass.states.get(select).state == "180°"


async def test_text_writes_device_name(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    text = entity_id(hass, "text", "device_name")
    assert hass.states.get(text).state == "Cinebar"
    await call(hass, "text", "set_value", text, value="Wohnzimmer")
    assert cinebar_client.set_calls == [
        ("settings:/deviceName", {"type": "string_", "string_": "Wohnzimmer"})
    ]


async def test_sensors_and_binary_sensors_read_values(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    assert hass.states.get(entity_id(hass, "sensor", "power_reason")).state == (
        "idleTimer"
    )
    assert hass.states.get(entity_id(hass, "sensor", "standby_timer")).state not in (
        STATE_UNKNOWN,
        STATE_UNAVAILABLE,
    )
    sub = entity_id(hass, "binary_sensor", "subwoofer_connected")
    rear = entity_id(hass, "binary_sensor", "rear_left_connected")
    assert hass.states.get(sub).state == STATE_ON
    assert hass.states.get(rear).state == STATE_OFF

    await push_events(
        hass,
        cinebar_client,
        update_event(
            "settings:/teufel/wirelessSpeakerState",
            {
                "type": "wirelessSpeakerState",
                "wirelessSpeakerState": {"subwoofer": False, "left": True},
            },
        ),
    )
    assert hass.states.get(sub).state == STATE_OFF
    assert hass.states.get(rear).state == STATE_ON


async def test_button_runs_action(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    await call(hass, "button", "press", entity_id(hass, "button", "reboot"))
    await call(hass, "button", "press", entity_id(hass, "button", "factory_reset"))
    assert cinebar_client.activate_calls == [
        ("powermanager:goReboot", None),
        ("teufel:/performFactoryReset", None),
    ]


async def test_write_error_raises_home_assistant_error(
    hass: HomeAssistant, cinebar: MockConfigEntry, cinebar_client: FakeTeufelClient
) -> None:
    cinebar_client.offline = True
    with pytest.raises(HomeAssistantError):
        await call(hass, "switch", "turn_on", entity_id(hass, "switch", "drc"))
    with pytest.raises(HomeAssistantError):
        await call(hass, "button", "press", entity_id(hass, "button", "reboot"))


async def test_cinebar_entity_set(
    hass: HomeAssistant, cinebar: MockConfigEntry
) -> None:
    # The idle timer is read-only on the Cinebar: a sensor, not a number.
    assert has_entity(hass, "sensor", "standby_timer")
    assert not has_entity(hass, "number", "standby_timer")
    assert not has_entity(hass, "sensor", "battery_level")
    assert has_entity(hass, "button", "factory_reset")


async def test_motiv_entity_set(
    hass: HomeAssistant, motiv: MockConfigEntry, motiv_client: FakeTeufelClient
) -> None:
    def eid(domain: str, key: str) -> str:
        return entity_id(hass, domain, key, MOTIV_MEMBER_ID)

    def has(domain: str, key: str) -> bool:
        return has_entity(hass, domain, key, MOTIV_MEMBER_ID)

    # The idle timer can be changed on the Motiv Home.
    assert has("number", "standby_timer")
    assert not has("sensor", "standby_timer")
    # Display brightness has fixed levels on the Motiv Home.
    assert has("select", "display_brightness_level")
    assert not has("number", "display_brightness")
    assert hass.states.get(eid("select", "display_brightness_level")).state == "High"
    assert hass.states.get(eid("sensor", "battery_level")).state == "86"
    assert hass.states.get(eid("binary_sensor", "power_cable")).state == STATE_OFF
    assert not has("button", "factory_reset")

    await call(
        hass,
        "select",
        "select_option",
        eid("select", "display_brightness_level"),
        option="Low",
    )
    assert motiv_client.set_calls == [
        ("settings:/ui/displayBrightness", {"type": "i32_", "i32_": 25})
    ]


def test_find_option_compares_normalized_values() -> None:
    options = [EnumOption("A", {"type": "string_", "string_": " On "})]
    assert find_option(options, {"type": "string_", "string_": "on"}) is options[0]
    assert find_option(options, None) is None
    assert find_option(options, "off") is None


def test_option_value_for_untyped_option_uses_node_type() -> None:
    from aiostreamsdk import Node

    node = Node.from_api(
        "x:/y", {"type": "value", "value": {"type": "i32_", "i32_": 1}}
    )
    assert option_value(EnumOption("Two", 2), node) == {"type": "i32_", "i32_": 2}
