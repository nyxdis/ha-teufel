"""Property and procedure names of the TSSDK WAMP API."""

from __future__ import annotations

from typing import Final

DEFAULT_PORT: Final = 8001
RECONNECT_DELAY: Final = 5.0
MAX_PARALLEL_READS: Final = 8

DEVICE_ID: Final = "device.id"
DEVICE_NAME: Final = "device.name"
VOLUME: Final = "audiocontrol.volume"
MUTE: Final = "audiocontrol.mute"
STANDBY_STATE: Final = "power.standby.state"
STANDBY_ENTER: Final = "power.standby.enter"
STANDBY_LEAVE: Final = "power.standby.leave"
SOURCE: Final = "playback.source"
SOURCE_LIST: Final = "playback.source.list"
PLAYBACK_STATE: Final = "playback.playback_state"
METADATA: Final = "playback.metadata"
POSITION: Final = "playback.position"
ALLOWED_ACTIONS: Final = "playback.allowed_actions"
REPEAT_MODE: Final = "playback.repeat_mode"
SHUFFLE_MODE: Final = "playback.shuffle_mode"
PRESETS: Final = "playback.presets"
PRESET_SLOTS: Final = "playback.presets.slots"
PRESET_SLOTS_CHANGED: Final = "playback.presets.slots.changed"
EQ_BANDS: Final = "audiocontrol.eq.graphic.bands"
EQ_BAND: Final = "audiocontrol.eq.graphic.band"
LEVELS: Final = "audiocontrol.levels"
LEVEL: Final = "audiocontrol.level"
DISTANCES: Final = "audiocontrol.distances"
DISTANCE: Final = "audiocontrol.distance"
UPDATE_STATE: Final = "system.update.state"
UPDATE_PROGRESS: Final = "system.update.progress"
UPDATE_INSTALLED: Final = "system.update.version.installed"
UPDATE_PENDING: Final = "system.update.version.pending"
UPDATE_CHECK: Final = "system.update.check"
UPDATE_ACCEPT: Final = "system.update.accept"

PLAY_PAUSE: Final = "playback.pause"
PLAY_RESUME: Final = "playback.resume"
PLAY_NEXT: Final = "playback.next"
PLAY_PREVIOUS: Final = "playback.previous"
PLAY_SEEK: Final = "playback.seek"
START_PRESET: Final = "playback.presets.start"
START_URI: Final = "playback.source.start.uri"
START_TUNEIN: Final = "playback.source.start.tunein"
# Sources that can be started without arguments: source name -> procedure.
START_SOURCE: Final = {
    "Aux": "playback.source.start.aux",
    "Optical": "playback.source.start.optical",
}

# Every property the integration reads. Properties a device does not have
# (wamp.error.no_such_procedure) are skipped; several only exist on other
# TSSDK models (soundbars with level and distance calibration).
PROPERTIES: Final = (
    "airplay.name",
    "audiocontrol.balance",
    "audiocontrol.channel_configuration",
    "audiocontrol.connection.secondary",
    DISTANCES,
    "audiocontrol.dolby.virtualization",
    "audiocontrol.drc",
    "audiocontrol.dts.virtualization",
    "audiocontrol.dynamore",
    EQ_BANDS,
    "audiocontrol.eq.position_based.primary.desk",
    "audiocontrol.eq.position_based.primary.wall",
    "audiocontrol.eq.position_based.secondary.desk",
    "audiocontrol.eq.position_based.secondary.wall",
    LEVELS,
    MUTE,
    "audiocontrol.sound_modes.audio_mode",
    "audiocontrol.sound_modes.mono",
    "audiocontrol.upmix",
    VOLUME,
    "chromecast.tos.status",
    "chromecast.usage_reports_enabled",
    "chromecast.user_setup.is_required",
    "chromecast.version",
    "connectivity.bluetooth.devices",
    "connectivity.bluetooth.discoverable",
    "connectivity.connected_networks",
    "connectivity.ethernet.state",
    "connectivity.signal_strength",
    "connectivity.wifi.state",
    DEVICE_ID,
    DEVICE_NAME,
    "hmi.aux_gain",
    "hmi.aux_signal_detection_sensitivity",
    "hmi.brightness.automatic_adjustment",
    "hmi.brightness.status_indicator",
    "hmi.brightness.top_elements",
    "hmi.locked",
    "hmi.proximity_sensing",
    "hmi.sound_icons_enabled",
    ALLOWED_ACTIONS,
    METADATA,
    PLAYBACK_STATE,
    POSITION,
    PRESETS,
    PRESET_SLOTS,
    REPEAT_MODE,
    SHUFFLE_MODE,
    SOURCE,
    "power.auto_off.timeout",
    STANDBY_STATE,
    "power.standby.timeout",
    "reporting.crash_report_mode",
    "spotify.active_device",
    "spotify.username",
    "stereo_pairing.wireless.status",
    "system.update.channel",
    "system.update.last_update_status",
    UPDATE_PROGRESS,
    UPDATE_STATE,
    UPDATE_INSTALLED,
    UPDATE_PENDING,
)
