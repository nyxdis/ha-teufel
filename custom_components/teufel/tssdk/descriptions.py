"""Entity catalog for TSSDK devices: which property becomes which entity.

Entities are only created for properties the connected device has. Rarely
used settings are created disabled.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntityDescription
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.components.button import ButtonEntityDescription
from homeassistant.components.number import NumberEntityDescription, NumberMode
from homeassistant.components.select import SelectEntityDescription
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.components.switch import SwitchEntityDescription
from homeassistant.components.text import TextEntityDescription
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfFrequency,
    UnitOfTime,
)
from homeassistant.helpers.typing import StateType

from .const import DEVICE_NAME, METADATA, UPDATE_CHECK

CONFIG = EntityCategory.CONFIG
DIAGNOSTIC = EntityCategory.DIAGNOSTIC


@dataclass(frozen=True, kw_only=True)
class TssdkSwitchDescription(SwitchEntityDescription):
    """A boolean property; optionally switched through actions instead of ``.set``."""

    prop: str
    on_call: str | None = None
    off_call: str | None = None


@dataclass(frozen=True, kw_only=True)
class TssdkNumberDescription(NumberEntityDescription):
    """An integer property."""

    prop: str


@dataclass(frozen=True, kw_only=True)
class TssdkSelectDescription(SelectEntityDescription):
    """A property with a fixed set of values: device value -> label."""

    prop: str
    choices: dict[Any, str] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class TssdkTextDescription(TextEntityDescription):
    """A text property."""

    prop: str


def _identity(value: Any) -> Any:
    return value


@dataclass(frozen=True, kw_only=True)
class TssdkSensorDescription(SensorEntityDescription):
    """A read-only value derived from a property."""

    prop: str
    value_fn: Callable[[Any], StateType] = _identity


@dataclass(frozen=True, kw_only=True)
class TssdkBinarySensorDescription(BinarySensorEntityDescription):
    """A read-only on/off value derived from a property."""

    prop: str
    value_fn: Callable[[Any], bool | None] = bool


@dataclass(frozen=True, kw_only=True)
class TssdkButtonDescription(ButtonEntityDescription):
    """A procedure without arguments, shown when property ``requires`` exists."""

    procedure: str
    requires: str


def _switch(
    key: str, prop: str, name: str, icon: str, *, enabled: bool = False, **kwargs: Any
) -> TssdkSwitchDescription:
    return TssdkSwitchDescription(
        key=key,
        prop=prop,
        name=name,
        icon=icon,
        entity_category=CONFIG,
        entity_registry_enabled_default=enabled,
        **kwargs,
    )


SWITCHES: tuple[TssdkSwitchDescription, ...] = (
    _switch("button_lock", "hmi.locked", "Button lock", "mdi:lock", enabled=True),
    _switch(
        "proximity_sensing",
        "hmi.proximity_sensing",
        "Proximity sensor",
        "mdi:motion-sensor",
        enabled=True,
    ),
    _switch(
        "sound_icons",
        "hmi.sound_icons_enabled",
        "Sound icons",
        "mdi:bell-ring-outline",
        enabled=True,
    ),
    _switch("mono", "audiocontrol.sound_modes.mono", "Mono", "mdi:speaker"),
    _switch(
        "bluetooth_discoverable",
        "connectivity.bluetooth.discoverable",
        "Bluetooth pairing",
        "mdi:bluetooth-connect",
        on_call="ux.bluetooth.enable_discoverability",
        off_call="ux.bluetooth.disable_discoverability",
    ),
    _switch(
        "cast_usage_reports",
        "chromecast.usage_reports_enabled",
        "Google Cast usage reports",
        "mdi:cast",
    ),
)


def _number(
    key: str,
    prop: str,
    name: str,
    icon: str,
    minimum: float,
    maximum: float,
    *,
    step: float = 1,
    unit: str | None = None,
    enabled: bool = False,
    mode: NumberMode = NumberMode.SLIDER,
    **kwargs: Any,
) -> TssdkNumberDescription:
    return TssdkNumberDescription(
        key=key,
        prop=prop,
        name=name,
        icon=icon,
        native_min_value=minimum,
        native_max_value=maximum,
        native_step=step,
        native_unit_of_measurement=unit,
        mode=mode,
        entity_category=CONFIG,
        entity_registry_enabled_default=enabled,
        **kwargs,
    )


# The STEREO M 2 accepts any timer value from 0 (off) up; auto off needs at
# least 60 s. One day is a generous upper bound for the UI.
MAX_TIMER = 86400

NUMBERS: tuple[TssdkNumberDescription, ...] = (
    _number(
        "brightness_top",
        "hmi.brightness.top_elements",
        "Top panel brightness",
        "mdi:brightness-6",
        0,
        100,
        unit=PERCENTAGE,
        enabled=True,
    ),
    _number(
        "brightness_status",
        "hmi.brightness.status_indicator",
        "Status light brightness",
        "mdi:led-on",
        0,
        100,
        unit=PERCENTAGE,
        enabled=True,
    ),
    _number("balance", "audiocontrol.balance", "Balance", "mdi:scale-balance", -10, 10),
    _number("aux_gain", "hmi.aux_gain", "AUX input gain", "mdi:knob", -10, 10),
    _number(
        "standby_timeout",
        "power.standby.timeout",
        "Standby timer",
        "mdi:timer-outline",
        0,
        MAX_TIMER,
        step=60,
        unit=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        enabled=True,
    ),
    _number(
        "auto_off_timeout",
        "power.auto_off.timeout",
        "Auto off timer",
        "mdi:timer-off-outline",
        0,
        MAX_TIMER,
        step=60,
        unit=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
    ),
)

# List properties whose entries become one number each:
# property -> (set procedure, value key, name prefix, enabled).
ITEM_NUMBERS: dict[str, tuple[str, str, str, bool]] = {
    "audiocontrol.eq.graphic.bands": (
        "audiocontrol.eq.graphic.band.set",
        "gain",
        "EQ",
        True,
    ),
    "audiocontrol.levels": ("audiocontrol.level.set", "level", "Level", False),
    "audiocontrol.distances": (
        "audiocontrol.distance.set",
        "distance",
        "Distance",
        False,
    ),
}


def _select(
    key: str, prop: str, name: str, icon: str, choices: dict[Any, str]
) -> TssdkSelectDescription:
    return TssdkSelectDescription(
        key=key,
        prop=prop,
        name=name,
        icon=icon,
        choices=choices,
        entity_category=CONFIG,
        entity_registry_enabled_default=False,
    )


_DESK = {"OnStand": "On stand", "OnDesk": "On desk"}
_WALL = {
    "FreeStanding": "Free-standing",
    "Wall": "Near a wall",
    "Corner": "In a corner",
}

SELECTS: tuple[TssdkSelectDescription, ...] = (
    _select(
        "primary_side",
        "audiocontrol.channel_configuration",
        "Primary speaker side",
        "mdi:speaker-multiple",
        {"MainLeft": "Left", "MainRight": "Right"},
    ),
    _select(
        "secondary_connection",
        "audiocontrol.connection.secondary",
        "Secondary speaker connection",
        "mdi:connection",
        {"Wired": "Wired", "Wireless": "Wireless"},
    ),
    _select(
        "primary_stand",
        "audiocontrol.eq.position_based.primary.desk",
        "Primary speaker stand",
        "mdi:desk",
        _DESK,
    ),
    _select(
        "primary_wall",
        "audiocontrol.eq.position_based.primary.wall",
        "Primary speaker placement",
        "mdi:wall",
        _WALL,
    ),
    _select(
        "secondary_stand",
        "audiocontrol.eq.position_based.secondary.desk",
        "Secondary speaker stand",
        "mdi:desk",
        _DESK,
    ),
    _select(
        "secondary_wall",
        "audiocontrol.eq.position_based.secondary.wall",
        "Secondary speaker placement",
        "mdi:wall",
        _WALL,
    ),
    _select(
        "aux_sensitivity",
        "hmi.aux_signal_detection_sensitivity",
        "AUX detection sensitivity",
        "mdi:waveform",
        {0: "Off", 1: "Low", 2: "Medium", 3: "High"},
    ),
    _select(
        "crash_reports",
        "reporting.crash_report_mode",
        "Crash reports",
        "mdi:bug-outline",
        {"Off": "Off", "Full": "Full"},
    ),
)

TEXTS: tuple[TssdkTextDescription, ...] = (
    TssdkTextDescription(
        key="device_name",
        prop=DEVICE_NAME,
        name="Device name",
        icon="mdi:rename",
        entity_category=CONFIG,
        native_max=64,
    ),
)


def _key(key: str) -> Callable[[Any], Any]:
    def get(value: Any) -> Any:
        return value.get(key) if isinstance(value, dict) else None

    return get


def _audio(key: str) -> Callable[[Any], Any]:
    def get(value: Any) -> Any:
        props = value.get("audioProperties") if isinstance(value, dict) else None
        return props.get(key) if isinstance(props, dict) else None

    return get


def _bluetooth_device(value: Any) -> str | None:
    """Name of the connected Bluetooth source, if any."""
    if not isinstance(value, list):
        return None
    for device in value:
        if isinstance(device, dict) and device.get("connectionState") in (
            "AudioConnected",
            "Connected",
        ):
            return str(device.get("name") or device.get("address") or "")
    return None


def _ipv4(value: Any) -> str | None:
    if isinstance(value, list) and value and isinstance(value[0], dict):
        address = value[0].get("v4address")
        return str(address) if address else None
    return None


def _sensor(
    key: str, prop: str, name: str, icon: str, **kwargs: Any
) -> TssdkSensorDescription:
    return TssdkSensorDescription(
        key=key,
        prop=prop,
        name=name,
        icon=icon,
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
        **kwargs,
    )


SENSORS: tuple[TssdkSensorDescription, ...] = (
    _sensor(
        "wifi_signal",
        "connectivity.signal_strength",
        "Wi-Fi signal",
        "mdi:wifi",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    _sensor("wifi_state", "connectivity.wifi.state", "Wi-Fi", "mdi:wifi"),
    _sensor(
        "ethernet_state", "connectivity.ethernet.state", "Ethernet", "mdi:ethernet"
    ),
    _sensor(
        "ip_address",
        "connectivity.connected_networks",
        "IP address",
        "mdi:ip-network",
        value_fn=_ipv4,
    ),
    _sensor(
        "bluetooth_device",
        "connectivity.bluetooth.devices",
        "Bluetooth device",
        "mdi:bluetooth-audio",
        value_fn=_bluetooth_device,
    ),
    _sensor(
        "update_channel",
        "system.update.channel",
        "Firmware channel",
        "mdi:source-branch",
    ),
    _sensor(
        "last_update_status",
        "system.update.last_update_status",
        "Last firmware update",
        "mdi:update",
    ),
    _sensor("cast_version", "chromecast.version", "Google Cast version", "mdi:cast"),
    _sensor(
        "cast_terms", "chromecast.tos.status", "Google Cast terms", "mdi:file-sign"
    ),
    _sensor("spotify_user", "spotify.username", "Spotify user", "mdi:spotify"),
    _sensor(
        "stereo_pairing",
        "stereo_pairing.wireless.status",
        "Speaker pairing",
        "mdi:speaker-multiple",
        value_fn=_key("state"),
    ),
    _sensor(
        "audio_codec",
        METADATA,
        "Audio codec",
        "mdi:music-box-outline",
        value_fn=_audio("encodingFormat"),
    ),
    _sensor(
        "sample_rate",
        METADATA,
        "Sample rate",
        "mdi:sine-wave",
        value_fn=_audio("sampleRate"),
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        suggested_unit_of_measurement=UnitOfFrequency.KILOHERTZ,
        suggested_display_precision=1,
    ),
)


BINARY_SENSORS: tuple[TssdkBinarySensorDescription, ...] = (
    TssdkBinarySensorDescription(
        key="secondary_connected",
        prop="stereo_pairing.wireless.status",
        name="Secondary speaker",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda v: v.get("connected") if isinstance(v, dict) else None,
    ),
    TssdkBinarySensorDescription(
        key="spotify_active",
        prop="spotify.active_device",
        name="Spotify active",
        icon="mdi:spotify",
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TssdkBinarySensorDescription(
        key="cast_setup_required",
        prop="chromecast.user_setup.is_required",
        name="Google Cast setup required",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

BUTTONS: tuple[TssdkButtonDescription, ...] = (
    TssdkButtonDescription(
        key="check_firmware",
        procedure=UPDATE_CHECK,
        requires="system.update.state",
        name="Check for firmware update",
        icon="mdi:update",
        entity_category=CONFIG,
        entity_registry_enabled_default=False,
    ),
)
