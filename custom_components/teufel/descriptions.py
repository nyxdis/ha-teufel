"""Entity catalog: which StreamSDK node becomes which Home Assistant entity.

Entities are only created for nodes that exist on the connected device, so
the catalog can list nodes that some StreamSDK models do not have. Rarely
used or risky nodes are created disabled.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntityDescription
from homeassistant.components.binary_sensor.const import BinarySensorDeviceClass
from homeassistant.components.button import ButtonEntityDescription
from homeassistant.components.button.const import ButtonDeviceClass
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
    EntityCategory,
    UnitOfFrequency,
    UnitOfLength,
    UnitOfSoundPressure,
    UnitOfTime,
)
from homeassistant.helpers.typing import StateType

from .const import (
    DEVICE_INFO_PATHS,
    MEDIA_PLAYER_PATHS,
    PATH_DEVICE_NAME,
    PATH_FW_CHECK,
    PATH_FW_STATUS,
    PATH_PLAYER_DATA,
    PATH_POWER,
)

CONFIG = EntityCategory.CONFIG
DIAGNOSTIC = EntityCategory.DIAGNOSTIC


@dataclass(frozen=True, kw_only=True)
class TeufelSwitchDescription(SwitchEntityDescription):
    """A boolean setting."""

    path: str


@dataclass(frozen=True, kw_only=True)
class TeufelNumberDescription(NumberEntityDescription):
    """A numeric setting; limits come from the device when it reports them."""

    path: str


@dataclass(frozen=True, kw_only=True)
class TeufelSelectDescription(SelectEntityDescription):
    """A setting with a list of choices published by the device."""

    path: str


@dataclass(frozen=True, kw_only=True)
class TeufelTextDescription(TextEntityDescription):
    """A text setting."""

    path: str


def _identity(value: Any) -> Any:
    return value


@dataclass(frozen=True, kw_only=True)
class TeufelSensorDescription(SensorEntityDescription):
    """A read-only value."""

    path: str
    value_fn: Callable[[Any], StateType] = _identity
    # Only create the sensor when the node cannot be written (otherwise it is a
    # number entity, e.g. the standby timer on battery speakers).
    only_if_readonly: bool = False


@dataclass(frozen=True, kw_only=True)
class TeufelBinarySensorDescription(BinarySensorEntityDescription):
    """A read-only on/off value."""

    path: str
    value_fn: Callable[[Any], bool | None]


@dataclass(frozen=True, kw_only=True)
class TeufelButtonDescription(ButtonEntityDescription):
    """An action node."""

    path: str


def _switch(
    key: str,
    path: str,
    name: str,
    *,
    enabled: bool = False,
    icon: str | None = None,
) -> TeufelSwitchDescription:
    return TeufelSwitchDescription(
        key=key,
        path=path,
        name=name,
        icon=icon,
        entity_category=CONFIG,
        entity_registry_enabled_default=enabled,
    )


def _number(
    key: str,
    path: str,
    name: str,
    *,
    minimum: float,
    maximum: float,
    step: float = 1,
    unit: str | None = None,
    enabled: bool = False,
    icon: str | None = None,
) -> TeufelNumberDescription:
    return TeufelNumberDescription(
        key=key,
        path=path,
        name=name,
        icon=icon,
        native_min_value=minimum,
        native_max_value=maximum,
        native_step=step,
        native_unit_of_measurement=unit,
        mode=NumberMode.SLIDER,
        entity_category=CONFIG,
        entity_registry_enabled_default=enabled,
    )


def _select(
    key: str, path: str, name: str, *, enabled: bool = False, icon: str | None = None
) -> TeufelSelectDescription:
    return TeufelSelectDescription(
        key=key,
        path=path,
        name=name,
        icon=icon,
        entity_category=CONFIG,
        entity_registry_enabled_default=enabled,
    )


SWITCHES: tuple[TeufelSwitchDescription, ...] = (
    _switch(
        "drc",
        "settings:/teufel/drc",
        "Dynamic range compression",
        enabled=True,
        icon="mdi:arrow-collapse-vertical",
    ),
    _switch(
        "dynamore",
        "settings:/dspc/dynamoreEnabled",
        "Dynamore",
        enabled=True,
        icon="mdi:surround-sound",
    ),
    _switch(
        "virtual_surround",
        "teufel:virtualizer",
        "Virtual surround",
        enabled=True,
        icon="mdi:surround-sound",
    ),
    _switch(
        "dynamic_bass",
        "settings:/dspc/dynamicBassEnabled",
        "Dynamic bass",
        enabled=True,
        icon="mdi:speaker",
    ),
    _switch(
        "kids_mode",
        "settings:/dspc/kidsModeEnabled",
        "Kids mode",
        enabled=True,
        icon="mdi:human-child",
    ),
    _switch("bypass_dsp", "settings:/dspc/bypassDspcEnabled", "Bypass DSP"),
    _switch(
        "reconnect_at_online",
        "settings:/teufel/reconnectAtOnline",
        "Reconnect Bluetooth when waking",
        icon="mdi:bluetooth-connect",
    ),
    _switch(
        "dolby_virtualizer",
        "settings:/teufel/dolby/virtualizer",
        "Dolby speaker virtualizer",
        enabled=True,
        icon="mdi:dolby",
    ),
    _switch(
        "dts_virtual_x",
        "settings:/teufel/dts/virtualX",
        "DTS Virtual:X",
        enabled=True,
        icon="mdi:surround-sound",
    ),
    _switch(
        "stereo_mode",
        "settings:/teufel/bypassDsp",
        "Stereo mode",
        enabled=True,
        icon="mdi:speaker-multiple",
    ),
    _switch(
        "cec",
        "settings:/imx8AudioFramework/cecEnabled",
        "HDMI CEC",
        enabled=True,
        icon="mdi:video-input-hdmi",
    ),
    _switch(
        "notification_sounds",
        "settings:/teufel/notificationsEnabled",
        "Notification sounds",
        enabled=True,
        icon="mdi:bell-ring",
    ),
    _switch(
        "lock_buttons",
        "settings:/teufel/lockUserPanel",
        "Lock buttons",
        enabled=True,
        icon="mdi:lock",
    ),
    _switch("bass_management", "settings:/teufel/bassManagement", "Bass management"),
    _switch(
        "dolby_passthrough", "settings:/teufel/dolby/passtrough", "Dolby passthrough"
    ),
    _switch(
        "force_pcm",
        "settings:/teufel/dolby/forcePcm",
        "Force PCM through Dolby decoder",
    ),
    _switch("dts_passthrough", "settings:/teufel/dts/passtrough", "DTS passthrough"),
    _switch("dts_dsp_routing", "settings:/teufel/dts/routing", "DTS DSP routing"),
    _switch(
        "dts_direct_mode",
        "settings:/imx8AudioFramework/dts/directMode",
        "DTS direct mode",
    ),
    _switch("auto_mode", "settings:/teufel/autoMode", "Automatic audio mode"),
    _switch("eco_mode", "settings:/dspc/ecoModeEnabled", "Eco mode", icon="mdi:leaf"),
    _switch("loudness", "settings:/mediaPlayer/loudness", "Loudness"),
    _switch(
        "equalizer",
        "settings:/mediaPlayer/equalizerOnOff",
        "Equalizer",
        icon="mdi:equalizer",
    ),
    _switch(
        "bluetooth_auto_on",
        "settings:/teufel/bluetoothAutoOn",
        "Bluetooth auto-on",
        icon="mdi:bluetooth",
    ),
    _switch(
        "bluetooth_always_pairable",
        "settings:/bluetooth/alwaysPairable",
        "Bluetooth always pairable",
        icon="mdi:bluetooth",
    ),
    _switch(
        "bluetooth_auto_connect",
        "settings:/bluetooth/autoConnectMode",
        "Bluetooth auto-connect on startup",
        icon="mdi:bluetooth-connect",
    ),
    _switch(
        "off_timer", "settings:/system/offTimer", "Off timer", icon="mdi:timer-off"
    ),
    _switch(
        "offline_timeout",
        "ui:/settings/powerManagement/idleOffTime",
        "Offline timeout",
        icon="mdi:timer-off",
    ),
    _switch(
        "do_not_disturb",
        "settings:/system/doNotDisturb",
        "Do not disturb",
        icon="mdi:minus-circle",
    ),
    _switch("mic_mute", "player:micMute", "Microphone mute", icon="mdi:microphone-off"),
    _switch(
        "time_format_24h",
        "settings:/timeManager/timeFormat24",
        "24-hour clock",
        icon="mdi:clock",
    ),
    _switch(
        "cast_usage_report",
        "googlecastlite:/usageReport",
        "Send Google Cast usage reports",
        icon="mdi:google",
    ),
    _switch(
        "airplane_mode",
        "network:airplaneMode",
        "Airplane mode (disconnects the device)",
        icon="mdi:airplane",
    ),
)

_BALANCES = (
    ("center", "Center", True),
    ("subwoofer", "Subwoofer", True),
    ("front_left", "Front left", False),
    ("front_right", "Front right", False),
    ("height_left", "Height left", False),
    ("height_right", "Height right", False),
    ("side_left", "Side left", False),
    ("side_right", "Side right", False),
    ("rear_left", "Rear left", False),
    ("rear_right", "Rear right", False),
)

_DISTANCES = (
    ("soundbar", "Soundbar", 30),
    ("subwoofer", "Subwoofer", 30),
    ("rear_left", "Rear left", 30),
    ("rear_right", "Rear right", 30),
    ("height", "Height", 100),
)

_EQ_BANDS = ("60 Hz", "250 Hz", "1 kHz", "3.5 kHz", "12 kHz")


def _pascal(key: str) -> str:
    return "".join(part.title() for part in key.split("_"))


NUMBERS: tuple[TeufelNumberDescription, ...] = (
    _number(
        "bass",
        "settings:/dspc/dspcBass",
        "Bass",
        minimum=-10,
        maximum=10,
        enabled=True,
        icon="mdi:speaker",
    ),
    _number(
        "treble",
        "settings:/dspc/dspcTreble",
        "Treble",
        minimum=-10,
        maximum=10,
        enabled=True,
        icon="mdi:speaker",
    ),
    _number(
        "lip_sync",
        "settings:/imx8AudioFramework/lipSyncConf",
        "Lip sync",
        minimum=0,
        maximum=200,
        unit=UnitOfTime.MILLISECONDS,
        enabled=True,
        icon="mdi:sync",
    ),
    _number(
        "display_brightness",
        "settings:/ui/displayBrightness",
        "Display brightness",
        minimum=0,
        maximum=100,
        step=10,
        unit="%",
        enabled=True,
        icon="mdi:brightness-6",
    ),
    _number(
        "buttons_brightness",
        "settings:/ui/buttonsBrightness",
        "Button brightness",
        minimum=0,
        maximum=100,
        step=10,
        unit="%",
        icon="mdi:brightness-6",
    ),
    _number(
        "attenuation",
        "settings:/dspc/dspcMidrange",
        "Attenuation",
        minimum=-120,
        maximum=0,
        step=0.5,
        unit=UnitOfSoundPressure.DECIBEL,
    ),
    *(
        _number(
            f"balance_{key}",
            f"settings:/teufel/balance{_pascal(key)}",
            f"Balance {label.lower()}",
            minimum=-10,
            maximum=10,
            enabled=enabled,
            icon="mdi:tune-vertical",
        )
        for key, label, enabled in _BALANCES
    ),
    *(
        _number(
            f"distance_{key}",
            f"settings:/teufel/speakerDistance{_pascal(key)}",
            f"Distance {label.lower()}",
            minimum=minimum,
            maximum=1200,
            step=10,
            unit=UnitOfLength.CENTIMETERS,
            icon="mdi:ruler",
        )
        for key, label, minimum in _DISTANCES
    ),
    _number(
        "rears_extra_delay",
        "settings:/teufel/rearsExtraDelay",
        "Rear speakers extra delay",
        minimum=0,
        maximum=200,
        unit=UnitOfTime.MILLISECONDS,
    ),
    _number(
        "hdmi_volume", "settings:/hdmi/volume", "HDMI volume", minimum=0, maximum=100
    ),
    *(
        _number(
            f"eq_band_{index}",
            f"ui:/settings/audio/eq/{index}",
            f"Equalizer {label}",
            minimum=-6,
            maximum=6,
            step=0.5,
            unit=UnitOfSoundPressure.DECIBEL,
            icon="mdi:equalizer",
        )
        for index, label in enumerate(_EQ_BANDS)
    ),
    _number(
        "dts_dialog_control",
        "settings:/imx8AudioFramework/dts/dialogControl",
        "DTS dialog gain",
        minimum=0,
        maximum=6,
    ),
    _number(
        "dts_drc",
        "settings:/imx8AudioFramework/dts/drcPercent",
        "DTS dynamic range control",
        minimum=0,
        maximum=100,
        unit="%",
    ),
    _number(
        "source_loading_time",
        "settings:/teufel/loadingSourceStateTime",
        "Source loading time",
        minimum=50,
        maximum=10000,
        step=50,
        unit=UnitOfTime.MILLISECONDS,
    ),
    _number(
        "standby_timer",
        "settings:/system/maxIdleTime",
        "Standby timer",
        minimum=0,
        maximum=86400,
        step=60,
        unit=UnitOfTime.SECONDS,
        enabled=True,
        icon="mdi:timer-outline",
    ),
    _number(
        "low_battery_threshold",
        "settings:/teufel/lowBatteryThreshold",
        "Low battery warning threshold",
        minimum=0,
        maximum=600,
        unit=UnitOfTime.MINUTES,
        icon="mdi:battery-alert",
    ),
    _number(
        "low_battery_interval",
        "settings:/teufel/lowBatteryNotificationInterval",
        "Low battery warning interval",
        minimum=1,
        maximum=240,
        unit=UnitOfTime.MINUTES,
        icon="mdi:battery-alert",
    ),
    _number(
        "shutdown_battery_level",
        "settings:/teufel/shutdownBatteryPercentage",
        "Shut down at battery level",
        minimum=0,
        maximum=100,
        unit="%",
        icon="mdi:battery-off",
    ),
    _number(
        "aux_gain",
        "settings:/teufel/dspcAuxGain",
        "Line-in gain",
        minimum=-20,
        maximum=20,
    ),
    _number(
        "battery_standby_timer",
        "settings:/system/maxBatteryIdleTime",
        "Standby timer on battery",
        minimum=0,
        maximum=86400,
        step=60,
        unit=UnitOfTime.SECONDS,
        enabled=True,
        icon="mdi:timer-outline",
    ),
    _number(
        "bluetooth_mic_volume",
        "settings:/bluetooth/micVolume",
        "Bluetooth microphone volume",
        minimum=0,
        maximum=100,
    ),
)

SELECTS: tuple[TeufelSelectDescription, ...] = (
    _select(
        "sound_mode",
        "settings:/teufel/soundmode",
        "Sound mode",
        enabled=True,
        icon="mdi:waveform",
    ),
    _select(
        "display_brightness_level",
        "settings:/ui/displayBrightness",
        "Display brightness",
        enabled=True,
        icon="mdi:brightness-6",
    ),
    _select(
        "upmix",
        "settings:/teufel/upmixMode",
        "Upmix",
        enabled=True,
        icon="mdi:surround-sound",
    ),
    _select(
        "speaker_layout",
        "settings:/teufel/speakers/layout",
        "Speaker layout",
        icon="mdi:speaker-multiple",
    ),
    _select(
        "subwoofer_phase",
        "settings:/teufel/subwooferPhase",
        "Subwoofer phase",
        icon="mdi:sine-wave",
    ),
    _select(
        "aux_auto_on",
        "settings:/teufel/auxAutoOnSensitivity",
        "Line-in auto-on sensitivity",
    ),
    _select(
        "stop_playback_after",
        "ui:/settings/powerManagement/idlePlayTime",
        "Stop playback after",
        icon="mdi:timer-sand",
    ),
    _select(
        "play_mode", "settings:/mediaPlayer/playMode", "Play mode", icon="mdi:shuffle"
    ),
    _select(
        "language", "settings:/ui/language", "Display language", icon="mdi:translate"
    ),
    _select(
        "play_screen_return",
        "settings:/ui/playScreenReturnTimer",
        "Return to play screen after",
    ),
    _select(
        "bluetooth_connectable_mode",
        "settings:/bluetooth/connectableMode",
        "Bluetooth connectable mode",
        icon="mdi:bluetooth",
    ),
)

TEXTS: tuple[TeufelTextDescription, ...] = (
    TeufelTextDescription(
        key="device_name",
        path=PATH_DEVICE_NAME,
        name="Device name",
        icon="mdi:rename",
        entity_category=CONFIG,
        native_max=64,
    ),
)


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _nonzero_int(value: Any) -> int | None:
    number = _int_or_none(value)
    return number or None


def _get(key: str) -> Callable[[Any], Any]:
    def getter(value: Any) -> Any:
        return value.get(key) if isinstance(value, dict) else None

    return getter


def _flag(key: str) -> Callable[[Any], bool | None]:
    def getter(value: Any) -> bool | None:
        if not isinstance(value, dict) or key not in value:
            return None
        return bool(value[key])

    return getter


def _not_silent(value: Any) -> bool | None:
    return None if value is None else not bool(value)


POWER_REASONS = [
    "none",
    "userActivity",
    "idleTimer",
    "swUpdate",
    "factoryReset",
    "autoShutdown",
]

SENSORS: tuple[TeufelSensorDescription, ...] = (
    TeufelSensorDescription(
        key="decoder",
        path="teufel:decoder/string",
        name="Decoder",
        icon="mdi:audio-input-stereo-minijack",
        entity_category=DIAGNOSTIC,
    ),
    TeufelSensorDescription(
        key="sample_rate",
        path="teufel:samplingFrequency/string",
        name="Sample rate",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        suggested_unit_of_measurement=UnitOfFrequency.KILOHERTZ,
        value_fn=_nonzero_int,
        entity_category=DIAGNOSTIC,
    ),
    TeufelSensorDescription(
        key="channels",
        path="teufel:numChannels/string",
        name="Audio channels",
        icon="mdi:surround-sound",
        value_fn=_nonzero_int,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAGNOSTIC,
    ),
    TeufelSensorDescription(
        key="power_reason",
        path=PATH_POWER,
        name="Last power change reason",
        icon="mdi:power-settings",
        device_class=SensorDeviceClass.ENUM,
        options=POWER_REASONS,
        value_fn=lambda value: (
            reason if (reason := _get("reason")(value)) in POWER_REASONS else None
        ),
        entity_category=DIAGNOSTIC,
    ),
    TeufelSensorDescription(
        key="standby_timer",
        path="settings:/system/maxIdleTime",
        name="Standby timer",
        icon="mdi:timer-outline",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        value_fn=_int_or_none,
        only_if_readonly=True,
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="battery_level",
        path="teufel:batteryRelativeStateOfCharge",
        name="Battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_int_or_none,
    ),
    TeufelSensorDescription(
        key="battery_cycles",
        path="teufel:batteryCycleCount",
        name="Battery cycles",
        icon="mdi:battery-sync",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=_int_or_none,
        entity_category=DIAGNOSTIC,
    ),
    TeufelSensorDescription(
        key="battery_status",
        path="teufel:batteryStat",
        name="Battery status",
        icon="mdi:battery-heart-variant",
        value_fn=lambda value: None if value is None else str(value),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="battery_percentage_status",
        path="teufel:batteryPercentageStatus",
        name="Battery level status",
        icon="mdi:battery-heart-variant",
        value_fn=lambda value: None if value is None else str(value),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="player_state",
        path=PATH_PLAYER_DATA,
        name="Player state",
        icon="mdi:play-pause",
        value_fn=_get("state"),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="firmware_update_state",
        path=PATH_FW_STATUS,
        name="Firmware update state",
        icon="mdi:update",
        value_fn=_get("state"),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="host_version",
        path="ui:/settings/version/hostlink_version",
        name="Host firmware",
        icon="mdi:chip",
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="hdmi_version",
        path="ui:/settings/version/ep_version",
        name="HDMI firmware",
        icon="mdi:chip",
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelSensorDescription(
        key="wifi_signal",
        path="teufel:wifiSignalStrength",
        name="Wi-Fi signal",
        icon="mdi:wifi",
        value_fn=_int_or_none,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

_WIRELESS = "settings:/teufel/wirelessSpeakerState"

BINARY_SENSORS: tuple[TeufelBinarySensorDescription, ...] = (
    TeufelBinarySensorDescription(
        key="audio_signal",
        path="player:silenceState",
        name="Audio signal",
        device_class=BinarySensorDeviceClass.SOUND,
        value_fn=_not_silent,
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="subwoofer_connected",
        path=_WIRELESS,
        name="Wireless subwoofer",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_flag("subwoofer"),
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="rear_left_connected",
        path=_WIRELESS,
        name="Wireless rear left",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_flag("left"),
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="rear_right_connected",
        path=_WIRELESS,
        name="Wireless rear right",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_flag("right"),
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="wireless_speaker_problem",
        path=_WIRELESS,
        name="Wireless speaker problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=_flag("failure"),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelBinarySensorDescription(
        key="wireless_pairing",
        path=_WIRELESS,
        name="Wireless speaker pairing",
        icon="mdi:link-variant",
        value_fn=_flag("pairing"),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelBinarySensorDescription(
        key="power_cable",
        path="teufel:batteryAcPlug",
        name="Power cable",
        device_class=BinarySensorDeviceClass.PLUG,
        value_fn=lambda value: None if value is None else bool(value),
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="battery_problem",
        path="teufel:batteryDefective",
        name="Battery problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda value: None if value is None else bool(value),
        entity_category=DIAGNOSTIC,
    ),
    TeufelBinarySensorDescription(
        key="ble_connected",
        path="teufel:/bleConnected",
        name="Bluetooth LE app connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda value: None if value is None else bool(value),
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)

BUTTONS: tuple[TeufelButtonDescription, ...] = (
    TeufelButtonDescription(
        key="reboot",
        path="powermanager:goReboot",
        name="Reboot",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=CONFIG,
        entity_registry_enabled_default=False,
    ),
    TeufelButtonDescription(
        key="check_firmware",
        path=PATH_FW_CHECK,
        name="Check for firmware update",
        icon="mdi:update",
        entity_category=DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
    TeufelButtonDescription(
        key="factory_reset",
        path="teufel:/performFactoryReset",
        name="Factory reset",
        icon="mdi:restore-alert",
        entity_category=CONFIG,
        entity_registry_enabled_default=False,
    ),
)

# Nodes whose values are read and kept current by the coordinator.
VALUE_PATHS: frozenset[str] = frozenset(
    {
        *DEVICE_INFO_PATHS,
        *MEDIA_PLAYER_PATHS,
        *(d.path for d in SWITCHES),
        *(d.path for d in NUMBERS),
        *(d.path for d in SELECTS),
        *(d.path for d in TEXTS),
        *(d.path for d in SENSORS),
        *(d.path for d in BINARY_SENSORS),
    }
)

# Action nodes: probed once at setup so buttons only appear when supported.
ACTION_PATHS: frozenset[str] = frozenset(
    {*(d.path for d in BUTTONS), "tunein:tuneInRequestByGuideId"}
)
