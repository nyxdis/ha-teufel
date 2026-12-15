"""Media player for TSSDK devices."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components import media_source
from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityDescription,
)
from homeassistant.components.media_player.browse_media import (
    BrowseMedia,
    async_process_play_media_url,
)
from homeassistant.components.media_player.const import (
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    RepeatMode,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    ALLOWED_ACTIONS,
    METADATA,
    MUTE,
    PLAY_NEXT,
    PLAY_PAUSE,
    PLAY_PREVIOUS,
    PLAY_RESUME,
    PLAY_SEEK,
    PLAYBACK_STATE,
    PRESETS,
    REPEAT_MODE,
    SHUFFLE_MODE,
    SOURCE,
    STANDBY_ENTER,
    STANDBY_LEAVE,
    STANDBY_STATE,
    START_PRESET,
    START_SOURCE,
    START_TUNEIN,
    START_URI,
    VOLUME,
)
from .coordinator import TssdkCoordinator
from .entity import TssdkEntity

if TYPE_CHECKING:
    from .. import TeufelConfigEntry

MEDIA_TYPE_TUNEIN = "tunein"

SOURCE_NAMES = {
    "Aux": "AUX",
    "AirPlay": "AirPlay",
    "Bluetooth": "Bluetooth",
    "Chromecast": "Google Cast",
    "Hdmi": "HDMI",
    "HdmiArc": "HDMI ARC",
    "MyMusic": "My Music",
    "Optical": "Optical",
    "Spotify": "Spotify",
    "Tidal": "TIDAL Connect",
    "TuneIn": "TuneIn",
    "Uri": "URL",
}
# Line inputs: whatever metadata the device reports belongs to no track.
LINE_SOURCES = frozenset({"Aux", "Optical", "Hdmi", "HdmiArc"})

REPEAT_MODES = {"Off": RepeatMode.OFF, "One": RepeatMode.ONE, "All": RepeatMode.ALL}

# playback.allowed_actions entry -> feature it enables.
ACTION_FEATURES = {
    "Pause": MediaPlayerEntityFeature.PAUSE,
    "Resume": MediaPlayerEntityFeature.PLAY,
    "Next": MediaPlayerEntityFeature.NEXT_TRACK,
    "Previous": MediaPlayerEntityFeature.PREVIOUS_TRACK,
    "Seek": MediaPlayerEntityFeature.SEEK,
}

BASE_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.PLAY_MEDIA
    | MediaPlayerEntityFeature.BROWSE_MEDIA
)

DESCRIPTION = MediaPlayerEntityDescription(key="media_player", name=None)


async def async_setup_media_player(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the media player."""
    coordinator = entry.runtime_data
    if not isinstance(coordinator, TssdkCoordinator):  # pragma: no cover
        raise TypeError("Not a TSSDK config entry")
    if coordinator.data.has(STANDBY_STATE):
        async_add_entities([TssdkMediaPlayer(coordinator)])


class TssdkMediaPlayer(TssdkEntity, MediaPlayerEntity):
    """The device as a media player; off means standby or unreachable."""

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _available_offline = True
    _attr_volume_step = 0.02

    def __init__(self, coordinator: TssdkCoordinator) -> None:
        """Bind the media player to the standby state."""
        super().__init__(coordinator, DESCRIPTION, STANDBY_STATE)

    def _get(self, name: str) -> Any:
        return self.coordinator.data.get(name)

    @property
    def _metadata(self) -> dict[str, Any]:
        value = self._get(METADATA)
        return value if isinstance(value, dict) else {}

    @property
    def _presets(self) -> list[dict[str, Any]]:
        value = self._get(PRESETS)
        if not isinstance(value, list):
            return []
        presets = []
        for preset in value:
            if not isinstance(preset, dict) or not preset.get("id"):
                continue
            metadata = preset.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            # A STEREO M 2 stores no name: the station or title stands in.
            name = (
                preset.get("name") or metadata.get("station") or metadata.get("title")
            )
            if name:
                presets.append({"id": preset["id"], "name": str(name)})
        return presets

    @property
    def _startable_sources(self) -> list[str]:
        return [s for s in self.coordinator.data.sources if s in START_SOURCE]

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Playback features follow what the device allows right now."""
        data = self.coordinator.data
        features = BASE_FEATURES
        if data.has(VOLUME):
            features |= (
                MediaPlayerEntityFeature.VOLUME_SET
                | MediaPlayerEntityFeature.VOLUME_STEP
            )
        if data.has(MUTE):
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        if self._startable_sources or self._presets:
            features |= MediaPlayerEntityFeature.SELECT_SOURCE
        actions = self._get(ALLOWED_ACTIONS)
        for action in actions if isinstance(actions, list) else []:
            features |= ACTION_FEATURES.get(action, MediaPlayerEntityFeature(0))
        return features

    @property
    def state(self) -> MediaPlayerState | None:
        """Off in standby or while unreachable; otherwise the playback state."""
        if not self.coordinator.online:
            return MediaPlayerState.OFF
        standby = self.prop_value
        if standby is None:
            return None
        if standby != "Active":
            return MediaPlayerState.OFF
        playback = self._get(PLAYBACK_STATE)
        if playback == "Playing":
            return MediaPlayerState.PLAYING
        if playback == "Paused":
            return MediaPlayerState.PAUSED
        if playback == "Transitioning":
            return MediaPlayerState.BUFFERING
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        """Volume from 0 to 1."""
        volume = self._get(VOLUME)
        return volume / 100 if isinstance(volume, int | float) else None

    @property
    def is_volume_muted(self) -> bool | None:
        """Mute state."""
        muted = self._get(MUTE)
        return None if muted is None else bool(muted)

    @property
    def source_list(self) -> list[str] | None:
        """Inputs that can be started, then stored presets."""
        names = [SOURCE_NAMES.get(s, s) for s in self._startable_sources]
        names += [str(p["name"]) for p in self._presets]
        return list(dict.fromkeys(names)) or None

    @property
    def source(self) -> str | None:
        """The active source."""
        source = self._get(SOURCE)
        if self.state is MediaPlayerState.OFF or source in (None, "None"):
            return None
        return SOURCE_NAMES.get(source, str(source))

    @property
    def _has_track(self) -> bool:
        return self._get(SOURCE) not in LINE_SOURCES and bool(
            self._metadata.get("title")
        )

    @property
    def media_content_type(self) -> MediaType | None:
        """Music while a track is playing."""
        return MediaType.MUSIC if self._has_track else None

    def _meta(self, key: str) -> str | None:
        if not self._has_track:
            return None
        value = self._metadata.get(key)
        return str(value) if value else None

    @property
    def media_title(self) -> str | None:
        """Track title."""
        return self._meta("title")

    @property
    def media_artist(self) -> str | None:
        """Track artist."""
        return self._meta("artist")

    @property
    def media_album_name(self) -> str | None:
        """Track album."""
        return self._meta("album")

    @property
    def media_playlist(self) -> str | None:
        """Playlist the track belongs to."""
        return self._meta("playlist")

    @property
    def media_channel(self) -> str | None:
        """Radio station."""
        return self._meta("station")

    @property
    def media_image_url(self) -> str | None:
        """Cover art."""
        url = self._meta("imageUrl") or self._meta("albumImageUrl")
        return url if url and url.startswith(("http://", "https://")) else None

    @property
    def media_duration(self) -> int | None:
        """Track length in seconds."""
        duration = self._metadata.get("duration") if self._has_track else None
        if isinstance(duration, int | float) and duration > 0:
            return int(duration)
        return None

    @property
    def media_position(self) -> int | None:
        """Play position in seconds when the track length is known."""
        position = self.coordinator.data.position
        duration = self.media_duration
        if position is None or duration is None:
            return None
        return min(round(position.ms / 1000), duration)

    @property
    def media_position_updated_at(self) -> datetime | None:
        """When the position was read; Home Assistant extrapolates from it."""
        position = self.coordinator.data.position
        if position is None or self.media_position is None:
            return None
        return position.at

    @property
    def repeat(self) -> RepeatMode | None:
        """Repeat mode reported by the streaming source."""
        mode = self._get(REPEAT_MODE)
        return REPEAT_MODES.get(mode) if isinstance(mode, str) else None

    @property
    def shuffle(self) -> bool | None:
        """Shuffle mode reported by the streaming source."""
        mode = self._get(SHUFFLE_MODE)
        return None if not isinstance(mode, str) else mode != "Off"

    async def async_turn_on(self) -> None:
        """Leave standby."""
        if not self.coordinator.online:
            raise HomeAssistantError(
                "The device is not reachable; switch it on at the device"
            )
        await self.coordinator.async_call(STANDBY_LEAVE)

    async def async_turn_off(self) -> None:
        """Go to standby."""
        await self.coordinator.async_call(STANDBY_ENTER)

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume (0..1)."""
        await self.coordinator.async_set(VOLUME, round(volume * 100))

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.coordinator.async_set(MUTE, mute)

    async def async_media_play(self) -> None:
        """Resume playback."""
        await self.coordinator.async_call(PLAY_RESUME)

    async def async_media_pause(self) -> None:
        """Pause playback."""
        await self.coordinator.async_call(PLAY_PAUSE)

    async def async_media_next_track(self) -> None:
        """Skip to the next track."""
        await self.coordinator.async_call(PLAY_NEXT)

    async def async_media_previous_track(self) -> None:
        """Go back to the previous track."""
        await self.coordinator.async_call(PLAY_PREVIOUS)

    async def async_media_seek(self, position: float) -> None:
        """Jump to a position in seconds."""
        await self.coordinator.async_call(PLAY_SEEK, int(position))

    async def async_select_source(self, source: str) -> None:
        """Start an input or a stored preset."""
        for name in self._startable_sources:
            if SOURCE_NAMES.get(name, name) == source:
                await self.coordinator.async_call(START_SOURCE[name])
                return
        for preset in self._presets:
            if preset["name"] == source:
                await self.coordinator.async_call(
                    START_PRESET, {"id": preset["id"], "resume": False}
                )
                return
        raise ServiceValidationError(f"Unknown source {source!r}")

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play a URL, a media source item or a TuneIn station (type ``tunein``)."""
        if media_id.startswith("tunein:"):
            media_type, media_id = MEDIA_TYPE_TUNEIN, media_id.removeprefix("tunein:")
        if media_type == MEDIA_TYPE_TUNEIN:
            await self.coordinator.async_call(
                START_TUNEIN, {"guideId": media_id, "startPosition": 0}
            )
            return
        if media_source.is_media_source_id(media_id):
            item = await media_source.async_resolve_media(
                self.hass, media_id, self.entity_id
            )
            media_id = item.url
        url = async_process_play_media_url(self.hass, media_id)
        if not url.startswith(("http://", "https://")):
            raise ServiceValidationError(f"Cannot play {media_id!r}: not a URL")
        await self.coordinator.async_call(START_URI, {"uri": url, "startPosition": 0})

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Browse Home Assistant media sources (audio only)."""
        return await media_source.async_browse_media(
            self.hass,
            media_content_id,
            content_filter=lambda item: item.media_content_type.startswith("audio/"),
        )
