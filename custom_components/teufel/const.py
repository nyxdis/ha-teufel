"""Constants for the Teufel integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "teufel"
MANUFACTURER: Final = "Lautsprecher Teufel GmbH"

# Which API a config entry uses; entries without it are StreamSDK devices.
CONF_API: Final = "api"
API_STREAMSDK: Final = "streamsdk"
API_TSSDK: Final = "tssdk"

# Full refresh as a safety net; changes normally arrive through the event queue.
SCAN_INTERVAL: Final = timedelta(seconds=60)
EVENT_POLL_TIMEOUT: Final = 10
EVENT_RETRY_DELAY: Final = 5.0
MAX_PARALLEL_REQUESTS: Final = 4

PATH_POWER: Final = "powermanager:target"
PATH_GO_ONLINE: Final = "powermanager:goOnline"
PATH_GO_STANDBY: Final = "powermanager:goNetworkStandby"
PATH_VOLUME: Final = "player:volume"
PATH_MUTE: Final = "settings:/mediaPlayer/mute"
PATH_PLAYER_DATA: Final = "player:player/data"
# Ticks every second while anything plays; handled apart from the other nodes.
PATH_PLAY_TIME: Final = "player:player/data/playTime"
# A play position further off than this from the expected one is a seek.
POSITION_TOLERANCE_MS: Final = 2000
PATH_SOUND_MODE: Final = "settings:/teufel/soundmode"
PATH_INPUTS: Final = "ui:"
PATH_PRESETS: Final = "presets:"

PATH_DEVICE_NAME: Final = "settings:/deviceName"
PATH_MANUFACTURER: Final = "settings:/system/manufacturer"
PATH_VENDOR: Final = "settings:/system/vendor"
PATH_MODEL: Final = "settings:/teufel/deviceInfo/modelName"
PATH_VERSION: Final = "settings:/version"
PATH_MAC: Final = "settings:/system/primaryMacAddress"
PATH_SERIAL: Final = "settings:/system/serialNumber"
PATH_MEMBER_ID: Final = "settings:/system/memberId"
PATH_HOST_VERSION: Final = "ui:/settings/version/hostlink_version"

PATH_FW_STATUS: Final = "firmwareupdate:updateStatus"
PATH_FW_CHECK: Final = "firmwareupdate:checkForUpdate"
PATH_FW_DOWNLOAD: Final = "firmwareupdate:downloadNewUpdate"
PATH_FW_INSTALL: Final = "firmwareupdate:installUpdate"

POWER_ONLINE: Final = "online"

DEVICE_INFO_PATHS: Final = (
    PATH_DEVICE_NAME,
    PATH_MANUFACTURER,
    PATH_VENDOR,
    PATH_MODEL,
    PATH_VERSION,
    PATH_MAC,
    PATH_SERIAL,
    PATH_MEMBER_ID,
    PATH_HOST_VERSION,
)

MEDIA_PLAYER_PATHS: Final = (
    PATH_POWER,
    PATH_VOLUME,
    PATH_MUTE,
    PATH_PLAYER_DATA,
    PATH_SOUND_MODE,
    PATH_FW_STATUS,
)
