"""Coordinator: keeps the state of one Teufel device current."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
import logging
from typing import TYPE_CHECKING, Any

from aiostreamsdk import (
    Event,
    EventListener,
    Node,
    StreamSDKApiError,
    StreamSDKClient,
    StreamSDKConnectionError,
    StreamSDKError,
    StreamSDKPathNotFoundError,
    unwrap,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    EVENT_POLL_TIMEOUT,
    EVENT_RETRY_DELAY,
    MANUFACTURER,
    MAX_PARALLEL_REQUESTS,
    PATH_DEVICE_NAME,
    PATH_INPUTS,
    PATH_MAC,
    PATH_MANUFACTURER,
    PATH_MODEL,
    PATH_PLAY_TIME,
    PATH_PLAYER_DATA,
    PATH_PRESETS,
    PATH_SERIAL,
    PATH_VERSION,
    POSITION_TOLERANCE_MS,
    SCAN_INTERVAL,
)
from .descriptions import ACTION_PATHS, VALUE_PATHS
from .reachability import Reachability, entry_store

if TYPE_CHECKING:
    from . import TeufelConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EnumOption:
    """One choice of an enum setting, as published by the device."""

    title: str
    value: Any


@dataclass(frozen=True, slots=True)
class PlayPosition:
    """Play position in milliseconds and when it was read."""

    ms: int
    at: datetime


def is_jump(
    reported: PlayPosition | None, actual: PlayPosition | None, playing: bool
) -> bool:
    """Whether a position update differs from what Home Assistant assumes.

    The position ticks every second; Home Assistant extrapolates it from
    the last reported value while playing, so only seeks, track changes
    and an unknown position need a state update.
    """
    if actual is None or reported is None:
        return (actual is None) != (reported is None)
    expected = reported.ms
    if playing:
        expected += int((actual.at - reported.at).total_seconds() * 1000)
    return abs(actual.ms - expected) > POSITION_TOLERANCE_MS


@dataclass(frozen=True, slots=True)
class TeufelData:
    """Snapshot of everything the entities need."""

    nodes: dict[str, Node]
    enums: dict[str, list[EnumOption]] = field(default_factory=dict)
    inputs: list[dict[str, Any]] = field(default_factory=list)
    presets: list[dict[str, Any]] = field(default_factory=list)
    actions: frozenset[str] = frozenset()
    position: PlayPosition | None = None

    def node(self, path: str) -> Node | None:
        """Return a node if the device has it."""
        return self.nodes.get(path)

    def native(self, path: str) -> Any:
        """Return the plain value of a node, or None."""
        node = self.nodes.get(path)
        return node.native if node is not None else None

    def enum_options(self, path: str) -> list[EnumOption]:
        """Return the choices for an enum node."""
        node = self.nodes.get(path)
        if node is None or node.enum_path is None:
            return []
        return self.enums.get(node.enum_path, [])


class TeufelCoordinator(DataUpdateCoordinator[TeufelData]):
    """Read all known nodes, then follow changes through the event queue.

    What the device has is saved after each successful probe; while the
    device is unreachable (a switched-off battery speaker) the coordinator
    keeps that last known state and reports the device as offline.
    """

    config_entry: TeufelConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: TeufelConfigEntry, client: StreamSDKClient
    ) -> None:
        """Set up the coordinator for one device."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.events_connected = False
        self._value_paths: list[str] = []
        self._enums: dict[str, list[EnumOption]] = {}
        self._inputs: list[dict[str, Any]] = []
        self._presets: list[dict[str, Any]] = []
        self._actions: frozenset[str] = frozenset()
        self._has_play_time = False
        self._latest_position: PlayPosition | None = None
        self._changed_in_poll: set[str] | None = None
        self._probed = False
        self._entity_catalog: tuple[Any, ...] | None = None
        self._store = entry_store(hass, entry.entry_id)
        self._reachability = Reachability(_LOGGER, client.host)

    @property
    def device_id(self) -> str:
        """Stable id of the device (its StreamSDK member id)."""
        return self.config_entry.unique_id or self.config_entry.entry_id

    @property
    def online(self) -> bool:
        """Whether the device answered the last request."""
        return self._reachability.online

    async def async_start(self) -> None:
        """First refresh; falls back to the last known state if the device is off.

        Without a stored state the device has to answer, otherwise setup is
        retried later (``ConfigEntryNotReady``).
        """
        if await self._async_restore():
            await self.async_refresh()
        else:
            await self.async_config_entry_first_refresh()
        self._entity_catalog = self._catalog()

    async def _async_restore(self) -> bool:
        """Load the state saved by the last probe; False if there is none."""
        stored = await self._store.async_load()
        if not stored:
            return False
        try:
            nodes = {str(n["path"]): Node(**n) for n in stored["nodes"]}
            enums = {
                str(path): [EnumOption(title=str(t), value=v) for t, v in options]
                for path, options in stored["enums"].items()
            }
            actions = frozenset(str(a) for a in stored["actions"])
            inputs = [dict(row) for row in stored["inputs"]]
            presets = [dict(row) for row in stored["presets"]]
            has_play_time = bool(stored["play_time"])
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Ignoring stored state of %s: %s", self.client.host, err)
            return False
        self._value_paths = sorted(nodes)
        self._enums = enums
        self._actions = actions
        self._inputs = inputs
        self._presets = presets
        self._has_play_time = has_play_time
        self.data = self._snapshot(nodes)
        return True

    def _catalog(self) -> tuple[Any, ...]:
        """What decides which entities exist."""
        return (tuple(self._value_paths), tuple(sorted(self._actions)))

    def _snapshot(self, nodes: dict[str, Node]) -> TeufelData:
        return TeufelData(
            nodes=nodes,
            enums=self._enums,
            inputs=self._inputs,
            presets=self._presets,
            actions=self._actions,
            position=self._latest_position,
        )

    async def _probe(self) -> dict[str, Node]:
        """Find out which nodes this device has, read them and save the result."""
        nodes = await self.client.get_nodes(
            sorted(VALUE_PATHS), max_parallel=MAX_PARALLEL_REQUESTS
        )
        actions = await self.client.get_nodes(
            sorted(ACTION_PATHS), max_parallel=MAX_PARALLEL_REQUESTS
        )
        try:
            input_rows = await self.client.get_rows(PATH_INPUTS)
        except StreamSDKPathNotFoundError:
            input_rows = []
        enum_paths = sorted(
            {node.enum_path for node in nodes.values() if node.enum_path}
        )
        enums = {path: await self._fetch_enum(path) for path in enum_paths}

        self._value_paths = sorted(p for p, n in nodes.items() if n.type == "value")
        self._actions = frozenset(p for p, n in actions.items() if n.type == "action")
        self._inputs = [
            row
            for row in input_rows
            if row.get("type") == "audio" and isinstance(row.get("mediaData"), dict)
        ]
        self._presets = await self._fetch_presets()
        self._enums = enums
        await self._read_position()
        self._probed = True
        values = {p: nodes[p] for p in self._value_paths}
        if self._entity_catalog is not None and self._catalog() != self._entity_catalog:
            _LOGGER.info(
                "Teufel device at %s changed its features; reloading", self.client.host
            )
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        await self._store.async_save(
            {
                "nodes": [asdict(node) for node in values.values()],
                "enums": {
                    path: [[o.title, o.value] for o in options]
                    for path, options in self._enums.items()
                },
                "actions": sorted(self._actions),
                "inputs": self._inputs,
                "presets": self._presets,
                "play_time": self._has_play_time,
            }
        )
        return values

    async def _fetch_enum(self, path: str) -> list[EnumOption]:
        try:
            rows = await self.client.get_rows(path)
        except StreamSDKApiError:
            return []
        return [
            EnumOption(title=str(row["title"]), value=row["value"])
            for row in rows
            if row.get("title") and "value" in row
        ]

    async def _read_position(self) -> None:
        """Read the play position once (setup and polls)."""
        try:
            value = await self.client.get_value(PATH_PLAY_TIME)
        except StreamSDKApiError:
            self._has_play_time = False
            return
        self._has_play_time = True
        self._latest_position = _position(unwrap(value))

    async def _fetch_presets(self) -> list[dict[str, Any]]:
        """Stored presets; empty slots have no media data and are left out."""
        try:
            rows = await self.client.get_rows(PATH_PRESETS)
        except StreamSDKApiError:
            return self._presets
        return [
            row
            for row in rows
            if row.get("title") and isinstance(row.get("mediaData"), dict)
        ]

    async def _async_update_data(self) -> TeufelData:
        """Read all nodes; the first successful time, find out what the device has."""
        self._changed_in_poll = set()
        try:
            if not self._probed:
                nodes = await self._probe()
            else:
                nodes = await self.client.get_nodes(
                    self._value_paths, max_parallel=MAX_PARALLEL_REQUESTS
                )
                self._presets = await self._fetch_presets()
                if self._has_play_time:
                    await self._read_position()
            if self.data is not None:
                # Events that arrived during the read are newer than what it returned.
                for path in (
                    self._changed_in_poll & nodes.keys() & self.data.nodes.keys()
                ):
                    nodes[path] = self.data.nodes[path]
        except StreamSDKConnectionError as err:
            if self.data is None:
                raise UpdateFailed(f"Cannot reach {self.client.host}: {err}") from err
            self._reachability.mark_offline(err)
            return self.data
        except StreamSDKApiError as err:
            raise UpdateFailed(f"Error from {self.client.host}: {err}") from err
        finally:
            self._changed_in_poll = None
        self._reachability.mark_online()
        return self._snapshot(nodes)

    @callback
    def start_event_listener(self) -> None:
        """Follow changes pushed by the device for as long as the entry is loaded."""
        paths = [*self._value_paths, *([PATH_PLAY_TIME] if self._has_play_time else [])]
        listener = EventListener(
            self.client,
            paths,
            self.apply_events,
            on_connection_change=self._set_events_connected,
            poll_timeout=EVENT_POLL_TIMEOUT,
            retry_delay=EVENT_RETRY_DELAY,
        )
        self.config_entry.async_create_background_task(
            self.hass,
            listener.run(),
            name=f"{DOMAIN} events {self.config_entry.entry_id}",
        )

    @callback
    def _set_events_connected(self, connected: bool) -> None:
        self.events_connected = connected
        _LOGGER.debug(
            "Event queue of %s %s",
            self.client.host,
            "connected" if connected else "disconnected",
        )
        if connected != self.online:
            # The device was switched on or off: find out now, not at the next poll.
            self.config_entry.async_create_task(
                self.hass,
                self.async_request_refresh(),
                name=f"{DOMAIN} refresh {self.config_entry.entry_id}",
            )

    @callback
    def apply_events(self, events: list[Event]) -> None:
        """Merge value updates from the event queue into the current data."""
        if self.data is None:
            return
        nodes = dict(self.data.nodes)
        changed = False
        position = self.data.position
        for event in events:
            if event.path == PATH_PLAY_TIME:
                if event.item_type == "update" and event.has_value:
                    self._latest_position = _position(event.native)
                    player = self.data.native(PATH_PLAYER_DATA)
                    playing = (
                        isinstance(player, dict) and player.get("state") == "playing"
                    )
                    if is_jump(self.data.position, self._latest_position, playing):
                        position, changed = self._latest_position, True
                continue
            if (
                event.path not in nodes
                or event.item_type != "update"
                or not event.has_value
            ):
                continue
            nodes[event.path] = nodes[event.path].with_value(event.value)
            if self._changed_in_poll is not None:
                self._changed_in_poll.add(event.path)
            changed = True
            if event.path == PATH_PLAYER_DATA:
                # Play, pause and track changes: report the position as it is.
                position = self._latest_position
        if changed:
            self.async_set_updated_data(
                replace(self.data, nodes=nodes, position=position)
            )

    async def async_set_value(self, path: str, value: dict[str, Any]) -> None:
        """Write a typed value and show it right away."""
        try:
            await self.client.set_value(path, value)
        except StreamSDKError as err:
            raise HomeAssistantError(f"Could not set {path}: {err}") from err
        self.apply_events([Event(path, "update", value, has_value=True)])

    async def async_activate(self, path: str, value: Any = None) -> None:
        """Trigger an action on the device."""
        try:
            await self.client.activate(path, value)
        except StreamSDKError as err:
            raise HomeAssistantError(f"Could not run {path}: {err}") from err

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry entry built from the device's own data."""
        data = self.data

        def text(path: str) -> str | None:
            value = data.native(path) if data is not None else None
            return str(value) if value not in (None, "") else None

        mac = text(PATH_MAC)
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(mac))} if mac else set(),
            name=text(PATH_DEVICE_NAME) or self.config_entry.title,
            manufacturer=text(PATH_MANUFACTURER) or MANUFACTURER,
            model=text(PATH_MODEL),
            sw_version=text(PATH_VERSION),
            serial_number=text(PATH_SERIAL),
            configuration_url=f"http://{self.client.host}/",
        )


def _position(value: Any) -> PlayPosition | None:
    """A play position from the device's value (-1 means unknown)."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return PlayPosition(ms=int(value), at=dt_util.utcnow())
