"""Media player entity for Teufel devices: power, volume, inputs, sound mode."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from aiostreamsdk import wrap
from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityDescription,
)
from homeassistant.components.media_player.const import (
    MediaPlayerDeviceClass,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import TeufelConfigEntry
from .const import (
    PATH_GO_ONLINE,
    PATH_GO_STANDBY,
    PATH_MUTE,
    PATH_PLAYER_DATA,
    PATH_POWER,
    PATH_SOUND_MODE,
    PATH_VOLUME,
    POWER_ONLINE,
)
from .coordinator import TeufelCoordinator
from .entity import TeufelEntity, find_option, option_value
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.media_player import async_setup_media_player

PARALLEL_UPDATES = 1

PATH_PLAYER_CONTROL = "player:player/control"
PATH_TUNEIN = "tunein:tuneInRequestByGuideId"
MEDIA_TYPE_TUNEIN = "tunein"

SERVICE_NAMES = {
    "airplay": "AirPlay",
    "bluetooth": "Bluetooth",
    "googlecast": "Google Cast",
    "googlecastlite": "Google Cast",
    "roon": "Roon",
    "spotify": "Spotify",
    "tidalconnect": "TIDAL Connect",
    "tunein": "TuneIn",
    "upnp": "UPnP",
}

BASE_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
)

DESCRIPTION = MediaPlayerEntityDescription(key="media_player", name=None)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the media player."""
    if isinstance(entry.runtime_data, TssdkCoordinator):
        await async_setup_media_player(hass, entry, async_add_entities)
        return
    coordinator = entry.runtime_data
    if coordinator.data.node(PATH_POWER) is not None:
        async_add_entities([TeufelMediaPlayer(coordinator)])


def _first_uri(item: dict[str, Any]) -> str | None:
    media_data = item.get("mediaData")
    resources = media_data.get("resources") if isinstance(media_data, dict) else None
    if isinstance(resources, list) and resources and isinstance(resources[0], dict):
        uri = resources[0].get("uri")
        return str(uri) if uri else None
    return None


def _meta(item: dict[str, Any]) -> dict[str, Any]:
    media_data = item.get("mediaData")
    meta = media_data.get("metaData") if isinstance(media_data, dict) else None
    return meta if isinstance(meta, dict) else {}


class TeufelMediaPlayer(TeufelEntity, MediaPlayerEntity):
    """The device as a media player.

    On means the device is ``online``; off means network standby, or that the
    device does not answer (e.g. a switched-off battery speaker).
    """

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _available_offline = True
    _attr_volume_step = 0.02

    def __init__(self, coordinator: TeufelCoordinator) -> None:
        """Bind the media player to the power node."""
        super().__init__(coordinator, DESCRIPTION, PATH_POWER)

    @property
    def _power_target(self) -> str | None:
        value = self.native
        return value.get("target") if isinstance(value, dict) else None

    @property
    def _player(self) -> dict[str, Any]:
        value = self.coordinator.data.native(PATH_PLAYER_DATA)
        return value if isinstance(value, dict) else {}

    @property
    def _track(self) -> dict[str, Any]:
        track = self._player.get("trackRoles")
        return track if isinstance(track, dict) else {}

    @property
    def _input(self) -> dict[str, Any] | None:
        """The input row that is playing, if the current item is an input."""
        media = self._player.get("mediaRoles")
        if not isinstance(media, dict):
            return None
        uri = _first_uri(media)
        title = media.get("title")
        for row in self.coordinator.data.inputs:
            if (uri and _first_uri(row) == uri) or (
                title and row.get("title") == title and _meta(row).get("live")
            ):
                return row
        return None

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Features depend on what the device offers."""
        data = self.coordinator.data
        features = BASE_FEATURES
        if data.node(PATH_VOLUME) is not None:
            features |= (
                MediaPlayerEntityFeature.VOLUME_SET
                | MediaPlayerEntityFeature.VOLUME_STEP
            )
        if data.node(PATH_MUTE) is not None:
            features |= MediaPlayerEntityFeature.VOLUME_MUTE
        if data.inputs or data.presets:
            features |= MediaPlayerEntityFeature.SELECT_SOURCE
        if data.enum_options(PATH_SOUND_MODE):
            features |= MediaPlayerEntityFeature.SELECT_SOUND_MODE
        if PATH_TUNEIN in data.actions:
            features |= MediaPlayerEntityFeature.PLAY_MEDIA
        return features

    @property
    def state(self) -> MediaPlayerState | None:
        """Off in standby or while unreachable; otherwise the player state."""
        if not self.coordinator.online:
            return MediaPlayerState.OFF
        target = self._power_target
        if target is None:
            return None
        if target != POWER_ONLINE:
            return MediaPlayerState.OFF
        player_state = self._player.get("state")
        if player_state == "playing":
            return MediaPlayerState.PLAYING
        if player_state == "paused":
            return MediaPlayerState.PAUSED
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        """Volume from 0 to 1."""
        volume = self.coordinator.data.native(PATH_VOLUME)
        return volume / 100 if isinstance(volume, int | float) else None

    @property
    def is_volume_muted(self) -> bool | None:
        """Mute state."""
        muted = self.coordinator.data.native(PATH_MUTE)
        return None if muted is None else bool(muted)

    @property
    def source_list(self) -> list[str] | None:
        """Inputs and stored presets that can be selected."""
        data = self.coordinator.data
        titles = [str(row["title"]) for row in (*data.inputs, *data.presets)]
        return list(dict.fromkeys(titles)) or None

    @property
    def source(self) -> str | None:
        """The active input or streaming service."""
        if self.state in (None, MediaPlayerState.OFF):
            return None
        if self._player.get("state") in (None, "stopped"):
            return None
        row = self._input
        if row is not None:
            return str(row["title"])
        media = self._player.get("mediaRoles")
        service = _meta(media).get("serviceID") if isinstance(media, dict) else None
        if not service:
            return None
        return SERVICE_NAMES.get(str(service).lower(), str(service))

    @property
    def sound_mode_list(self) -> list[str] | None:
        """Sound modes published by the device."""
        options = self.coordinator.data.enum_options(PATH_SOUND_MODE)
        return [o.title for o in options] or None

    @property
    def sound_mode(self) -> str | None:
        """Active sound mode."""
        node = self.coordinator.data.node(PATH_SOUND_MODE)
        if node is None:
            return None
        option = find_option(
            self.coordinator.data.enum_options(PATH_SOUND_MODE), node.value
        )
        return option.title if option is not None else None

    @property
    def media_content_type(self) -> MediaType | None:
        """Music while a stream (not an input) is playing."""
        return MediaType.MUSIC if self.media_title else None

    @property
    def media_title(self) -> str | None:
        """Track title; hidden for plain inputs."""
        if self.source is None or self._input is not None:
            return None
        title = self._track.get("title")
        return str(title) if title else None

    @property
    def media_artist(self) -> str | None:
        """Track artist."""
        artist = _meta(self._track).get("artist") if self.media_title else None
        return str(artist) if artist else None

    @property
    def media_album_name(self) -> str | None:
        """Track album."""
        album = _meta(self._track).get("album") if self.media_title else None
        return str(album) if album else None

    @property
    def media_duration(self) -> int | None:
        """Track length in seconds, for streams that report it."""
        status = self._player.get("status")
        duration = status.get("duration") if isinstance(status, dict) else None
        if not self.media_title or not isinstance(duration, int | float):
            return None
        return round(duration / 1000) if duration > 0 else None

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
    def media_image_url(self) -> str | None:
        """Cover art, when the device provides a web URL."""
        if not self.media_title:
            return None
        icon = self._track.get("icon") or _meta(self._track).get("albumArtUri")
        if isinstance(icon, str) and icon.startswith(("http://", "https://")):
            return icon
        return None

    async def async_turn_on(self) -> None:
        """Leave standby."""
        if not self.coordinator.online:
            raise HomeAssistantError(
                "The device is not reachable; switch it on at the device"
            )
        await self.coordinator.async_activate(PATH_GO_ONLINE)

    async def async_turn_off(self) -> None:
        """Go to network standby."""
        await self.coordinator.async_activate(PATH_GO_STANDBY)

    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume (0..1)."""
        node = self.coordinator.data.node(PATH_VOLUME)
        value_type = (node.value_type if node is not None else None) or "i32_"
        await self.coordinator.async_set_value(
            PATH_VOLUME, wrap(value_type, round(volume * 100))
        )

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.coordinator.async_set_value(PATH_MUTE, wrap("bool_", mute))

    async def async_select_source(self, source: str) -> None:
        """Switch to an input or play a stored preset."""
        data = self.coordinator.data
        row = next(
            (r for r in (*data.inputs, *data.presets) if r.get("title") == source),
            None,
        )
        if row is None:
            raise ServiceValidationError(f"Unknown source {source!r}")
        await self.coordinator.async_activate(
            PATH_PLAYER_CONTROL, {"control": "play", "mediaRoles": row}
        )

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Switch the sound mode."""
        node = self.coordinator.data.node(PATH_SOUND_MODE)
        option = next(
            (
                o
                for o in self.coordinator.data.enum_options(PATH_SOUND_MODE)
                if o.title == sound_mode
            ),
            None,
        )
        if node is None or option is None:
            raise ServiceValidationError(f"Unknown sound mode {sound_mode!r}")
        await self.coordinator.async_set_value(
            PATH_SOUND_MODE, option_value(option, node)
        )

    async def _control(self, control: str) -> None:
        await self.coordinator.async_activate(PATH_PLAYER_CONTROL, {"control": control})

    async def async_media_play(self) -> None:
        """Resume playback."""
        await self._control("play")

    async def async_media_pause(self) -> None:
        """Pause playback."""
        await self._control("pause")

    async def async_media_stop(self) -> None:
        """Stop playback."""
        await self._control("stop")

    async def async_media_next_track(self) -> None:
        """Skip to the next track."""
        await self._control("next")

    async def async_media_previous_track(self) -> None:
        """Go back to the previous track."""
        await self._control("previous")

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play a TuneIn station by guide id (media type ``tunein``)."""
        if media_id.startswith("tunein:"):
            media_type, media_id = MEDIA_TYPE_TUNEIN, media_id.removeprefix("tunein:")
        if media_type != MEDIA_TYPE_TUNEIN:
            raise ServiceValidationError(
                f"Unsupported media type {media_type!r}; use 'tunein' with a guide id"
            )
        await self.coordinator.async_activate(PATH_TUNEIN, wrap("string_", media_id))
