"""Coordinator for TSSDK devices: one WAMP session, property values kept current."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, replace
import logging
from typing import TYPE_CHECKING, Any

from aiotssdk import (
    DeviceInfo as TssdkDeviceInfo,
    Event,
    TssdkApiError,
    TssdkClient,
    TssdkConnectionError,
    TssdkError,
    TssdkNoSuchProcedureError,
    get_device_info,
)
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event as HassEvent, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, MANUFACTURER, SCAN_INTERVAL
from ..coordinator import PlayPosition, is_jump
from ..reachability import Reachability, entry_store
from .const import (
    DEVICE_NAME,
    DISTANCE,
    DISTANCES,
    EQ_BAND,
    EQ_BANDS,
    LEVEL,
    LEVELS,
    MAX_PARALLEL_READS,
    PLAYBACK_STATE,
    POSITION,
    PRESET_SLOTS,
    PRESET_SLOTS_CHANGED,
    PROPERTIES,
    RECONNECT_DELAY,
    SOURCE_LIST,
    UPDATE_INSTALLED,
)

if TYPE_CHECKING:
    from .. import TeufelConfigEntry

_LOGGER = logging.getLogger(__name__)

# Events that change one entry of a list property: topic -> (list, value key).
ITEM_EVENTS: dict[str, tuple[str, tuple[str, ...]]] = {
    EQ_BAND: (EQ_BANDS, ("gain",)),
    LEVEL: (LEVELS, ("level",)),
    DISTANCE: (DISTANCES, ("distance", "level")),
}


@dataclass(frozen=True, slots=True)
class TssdkData:
    """Snapshot of the device's properties.

    ``values`` holds every property the device has; the value is ``None``
    while the device refuses to report it (e.g. the play position of a line
    input).
    """

    values: dict[str, Any]
    sources: tuple[str, ...] = ()
    position: PlayPosition | None = None

    def has(self, name: str) -> bool:
        """Whether the device has property ``name``."""
        return name in self.values

    def get(self, name: str) -> Any:
        """The value of property ``name``, or ``None``."""
        return self.values.get(name)


class TssdkCoordinator(DataUpdateCoordinator[TssdkData]):
    """Read all properties, then follow changes through WAMP events.

    What the device has is saved after each successful probe; while the
    device is unreachable the coordinator keeps that last known state and
    reports the device as offline.
    """

    config_entry: TeufelConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: TeufelConfigEntry, client: TssdkClient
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
        self.info: TssdkDeviceInfo | None = None
        self._properties: list[str] = []
        self._sources: tuple[str, ...] = ()
        self._latest_position: PlayPosition | None = None
        self._changed_in_poll: set[str] | None = None
        self._cancel_reconnect: Any = None
        self._probed = False
        self._stopping = False
        self._entity_catalog: tuple[Any, ...] | None = None
        self._store = entry_store(hass, entry.entry_id)
        self._reachability = Reachability(_LOGGER, client.host)

    @property
    def device_id(self) -> str:
        """Stable id of the device (its TSSDK device id)."""
        return self.config_entry.unique_id or self.config_entry.entry_id

    @property
    def online(self) -> bool:
        """Whether the WAMP session is up."""
        return self.client.connected

    async def async_start(self) -> None:
        """First refresh; falls back to the last known state if the device is off.

        Without a stored state the device has to answer, otherwise setup is
        retried later (``ConfigEntryNotReady``).
        """
        self.config_entry.async_on_unload(
            self.client.add_disconnect_callback(self._on_disconnect)
        )
        self.config_entry.async_on_unload(self._stop_reconnect)
        self.config_entry.async_on_unload(
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._on_hass_stop)
        )
        if await self._async_restore():
            await self.async_refresh()
        else:
            await self.async_config_entry_first_refresh()
        self._entity_catalog = self._catalog(self.data.values)

    async def _async_restore(self) -> bool:
        """Load the state saved by the last probe; False if there is none."""
        stored = await self._store.async_load()
        if not stored:
            return False
        try:
            values = dict(stored["values"])
            sources = tuple(str(s) for s in stored["sources"])
            info = stored.get("info")
            device = TssdkDeviceInfo(**info) if info else None
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Ignoring stored state of %s: %s", self.client.host, err)
            return False
        self._properties = sorted(values)
        self._sources = sources
        self.info = device
        self.data = TssdkData(values=values, sources=sources)
        return True

    @staticmethod
    def _catalog(values: dict[str, Any]) -> tuple[Any, ...]:
        """What decides which entities exist: properties and list entries."""
        entries = tuple(
            (name, tuple(str(i.get("id")) for i in items if isinstance(i, dict)))
            for name in (EQ_BANDS, LEVELS, DISTANCES)
            if isinstance(items := values.get(name), list)
        )
        return (tuple(sorted(values)), entries)

    async def _probe(self) -> dict[str, Any]:
        """Find out which properties the device has, subscribe and save the result."""
        values = await self._read(PROPERTIES, probe=True)
        try:
            sources = (await self.client.call(SOURCE_LIST)).value
        except TssdkApiError:
            sources = []
        try:
            self.info = await get_device_info(self.client.host)
        except TssdkError as err:
            _LOGGER.debug("No discovery answer from %s: %s", self.client.host, err)
        self._properties = sorted(values)
        self._sources = tuple(str(s) for s in sources or [])
        for name in [*self._properties, *ITEM_EVENTS, PRESET_SLOTS_CHANGED]:
            try:
                await self.client.subscribe(name, self._on_event)
            except TssdkApiError as err:
                _LOGGER.debug("Cannot subscribe to %s: %s", name, err)
        self._probed = True
        if (
            self._entity_catalog is not None
            and self._catalog(values) != self._entity_catalog
        ):
            _LOGGER.info(
                "Teufel device at %s changed its features; reloading", self.client.host
            )
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)
        await self._store.async_save(
            {
                "values": values,
                "sources": list(self._sources),
                "info": asdict(self.info) if self.info is not None else None,
            }
        )
        return values

    async def _read(self, names: Any, *, probe: bool = False) -> dict[str, Any]:
        """Read properties in parallel.

        With ``probe``, properties the device does not offer are left out;
        otherwise every name gets a value (``None`` on API errors).
        """
        semaphore = asyncio.Semaphore(MAX_PARALLEL_READS)
        missing = object()

        async def read(name: str) -> Any:
            async with semaphore:
                try:
                    return await self.client.get(name)
                except TssdkNoSuchProcedureError:
                    return missing if probe else None
                except TssdkConnectionError:
                    raise
                except TssdkApiError:
                    return None

        names = list(names)
        results = await asyncio.gather(*(read(n) for n in names))
        return {n: v for n, v in zip(names, results, strict=True) if v is not missing}

    async def _async_update_data(self) -> TssdkData:
        """Read all properties, connecting first."""
        if self._stopping and self.data is not None:
            return self.data
        self._changed_in_poll = set()
        try:
            # Also renews subscriptions that a half-failed connect() left missing.
            await self.client.connect()
            if self._probed:
                values = await self._read(self._properties)
            else:
                values = await self._probe()
            if self.data is not None:
                # Events that arrived during the read are newer than what it returned.
                for name in (
                    self._changed_in_poll & values.keys() & self.data.values.keys()
                ):
                    values[name] = self.data.values[name]
            if POSITION not in self._changed_in_poll:
                self._latest_position = _position(values.get(POSITION))
        except TssdkConnectionError as err:
            if self.client.connected:
                # A dead peer keeps the socket open: drop it so the next poll reconnects.
                await self.client.disconnect()
            if self.data is None:
                raise UpdateFailed(f"Cannot reach {self.client.host}: {err}") from err
            self._reachability.mark_offline(err)
            return self.data
        finally:
            self._changed_in_poll = None
        self._reachability.mark_online()
        return TssdkData(
            values=values, sources=self._sources, position=self._latest_position
        )

    @callback
    def _on_disconnect(self, error: Exception | None) -> None:
        """Show the device as offline and try to reconnect shortly."""
        if error is None or self._stopping:
            # Our own disconnect, or Home Assistant closing its HTTP session.
            return
        self._reachability.mark_offline(error)
        self.async_update_listeners()
        self._stop_reconnect()
        self._cancel_reconnect = async_call_later(
            self.hass, RECONNECT_DELAY, self._reconnect
        )

    async def _reconnect(self, _now: Any) -> None:
        self._cancel_reconnect = None
        if not self._stopping:
            await self.async_request_refresh()

    @callback
    def _on_hass_stop(self, _event: HassEvent) -> None:
        """No reconnects from here on: Home Assistant closes its HTTP session last."""
        self._stopping = True
        self._stop_reconnect()

    @callback
    def _stop_reconnect(self) -> None:
        if self._cancel_reconnect is not None:
            self._cancel_reconnect()
            self._cancel_reconnect = None

    @callback
    def _on_event(self, event: Event) -> None:
        if event.topic == PRESET_SLOTS_CHANGED:
            self.config_entry.async_create_background_task(
                self.hass, self._refresh_property(PRESET_SLOTS), "teufel preset slots"
            )
            return
        self.apply_events([event])

    async def _refresh_property(self, name: str) -> None:
        try:
            value = await self.client.get(name)
        except TssdkError:
            return
        self.apply_events([Event(name, [value])])

    @callback
    def apply_events(self, events: list[Event]) -> None:
        """Merge property changes into the current data."""
        if self.data is None:
            return
        values = dict(self.data.values)
        position = self.data.position
        changed = False
        for event in events:
            if event.topic == POSITION:
                self._latest_position = _position(event.value)
                if self._changed_in_poll is not None:
                    self._changed_in_poll.add(POSITION)
                playing = self.data.get(PLAYBACK_STATE) == "Playing"
                if is_jump(self.data.position, self._latest_position, playing):
                    position, changed = self._latest_position, True
                continue
            if event.topic in ITEM_EVENTS:
                if _apply_item_event(values, event):
                    changed = True
                    if self._changed_in_poll is not None:
                        self._changed_in_poll.add(ITEM_EVENTS[event.topic][0])
                continue
            if event.topic not in values:
                continue
            values[event.topic] = event.value
            if self._changed_in_poll is not None:
                self._changed_in_poll.add(event.topic)
            changed = True
            if event.topic == PLAYBACK_STATE:
                position = self._latest_position
        if changed:
            self.async_set_updated_data(
                replace(self.data, values=values, position=position)
            )

    async def async_set(self, name: str, value: Any) -> None:
        """Write a property and show the new value right away."""
        try:
            await self.client.set(name, value)
        except TssdkError as err:
            raise HomeAssistantError(f"Could not set {name}: {err}") from err
        self.apply_events([Event(name, [value])])

    async def async_call(self, procedure: str, *args: Any) -> Any:
        """Run a procedure on the device."""
        try:
            return (await self.client.call(procedure, *args)).value
        except TssdkError as err:
            raise HomeAssistantError(f"Could not run {procedure}: {err}") from err

    async def async_set_item(self, procedure: str, item: dict[str, Any]) -> None:
        """Write one entry of a list property (EQ band, level, distance)."""
        await self.async_call(procedure, item)
        topic = procedure.removesuffix(".set")
        self.apply_events([Event(topic, [item])])

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry entry built from discovery data and properties."""
        info = self.info
        data = self.data
        name = data.get(DEVICE_NAME) if data is not None else None
        version = data.get(UPDATE_INSTALLED) if data is not None else None
        mac = info.mac_address if info is not None else None
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_id)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(mac))} if mac else set(),
            name=str(name) if name else self.config_entry.title,
            manufacturer=MANUFACTURER,
            model=info.product_name if info is not None else None,
            model_id=info.model_name if info is not None else None,
            sw_version=str(version) if version else None,
            configuration_url=f"http://{self.client.host}/",
        )


def _apply_item_event(values: dict[str, Any], event: Event) -> bool:
    """Update the matching entry of a list property from an item event."""
    list_name, keys = ITEM_EVENTS[event.topic]
    item = event.value
    items = values.get(list_name)
    if not isinstance(item, dict) or not isinstance(items, list):
        return False
    new_value = next((item[k] for k in keys if k in item), None)
    if new_value is None:
        return False
    updated = []
    found = False
    for entry in items:
        if isinstance(entry, dict) and entry.get("id") == item.get("id"):
            key = next((k for k in keys if k in entry), keys[0])
            entry = {**entry, key: new_value}
            found = True
        updated.append(entry)
    if found:
        values[list_name] = updated
    return found


def _position(value: Any) -> PlayPosition | None:
    """A play position from the device's value in seconds."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return PlayPosition(ms=int(value * 1000), at=dt_util.utcnow())
