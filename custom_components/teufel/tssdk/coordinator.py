"""Coordinator for TSSDK devices: one WAMP session, property values kept current."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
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
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from ..const import DOMAIN, MANUFACTURER, POSITION_TOLERANCE_MS, SCAN_INTERVAL
from ..coordinator import PlayPosition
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
    extra: dict[str, Any] = field(default_factory=dict)

    def has(self, name: str) -> bool:
        """Whether the device has property ``name``."""
        return name in self.values

    def get(self, name: str) -> Any:
        """The value of property ``name``, or ``None``."""
        return self.values.get(name)


class TssdkCoordinator(DataUpdateCoordinator[TssdkData]):
    """Read all properties, then follow changes through WAMP events."""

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
        self._prefetched: dict[str, Any] | None = None
        self._latest_position: PlayPosition | None = None
        self._cancel_reconnect: Any = None

    @property
    def device_id(self) -> str:
        """Stable id of the device (its TSSDK device id)."""
        return self.config_entry.unique_id or self.config_entry.entry_id

    @property
    def connected(self) -> bool:
        """Whether the WAMP session is up."""
        return self.client.connected

    async def _async_setup(self) -> None:
        """Connect, find out which properties the device has and subscribe."""
        try:
            await self.client.connect()
            values = await self._read(PROPERTIES, probe=True)
            try:
                sources = (await self.client.call(SOURCE_LIST)).value
            except TssdkApiError:
                sources = []
        except TssdkConnectionError as err:
            raise UpdateFailed(f"Cannot reach {self.client.host}: {err}") from err
        try:
            self.info = await get_device_info(self.client.host)
        except TssdkError as err:
            _LOGGER.debug("No discovery answer from %s: %s", self.client.host, err)
        self._properties = sorted(values)
        self._sources = tuple(str(s) for s in sources or [])
        self._prefetched = values
        self._latest_position = _position(values.get(POSITION))
        try:
            for name in [*self._properties, *ITEM_EVENTS, PRESET_SLOTS_CHANGED]:
                try:
                    await self.client.subscribe(name, self._on_event)
                except TssdkApiError as err:
                    _LOGGER.debug("Cannot subscribe to %s: %s", name, err)
        except TssdkConnectionError as err:
            raise UpdateFailed(f"Cannot reach {self.client.host}: {err}") from err
        self.config_entry.async_on_unload(
            self.client.add_disconnect_callback(self._on_disconnect)
        )
        self.config_entry.async_on_unload(self._stop_reconnect)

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
        """Read all properties (reconnecting first if the session dropped)."""
        if self._prefetched is not None:
            values, self._prefetched = self._prefetched, None
        else:
            try:
                if not self.client.connected:
                    await self.client.connect()
                values = await self._read(self._properties)
            except TssdkConnectionError as err:
                raise UpdateFailed(f"Cannot reach {self.client.host}: {err}") from err
            self._latest_position = _position(values.get(POSITION))
        return TssdkData(
            values=values, sources=self._sources, position=self._latest_position
        )

    @callback
    def _on_disconnect(self, error: Exception | None) -> None:
        """Mark the device unavailable and try to reconnect shortly."""
        if error is None:
            return
        _LOGGER.debug("Connection to %s lost: %s", self.client.host, error)
        self.async_set_update_error(UpdateFailed(str(error)))
        self._stop_reconnect()
        self._cancel_reconnect = async_call_later(
            self.hass, RECONNECT_DELAY, self._reconnect
        )

    async def _reconnect(self, _now: Any) -> None:
        self._cancel_reconnect = None
        await self.async_request_refresh()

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
                if self._is_jump(self._latest_position):
                    position, changed = self._latest_position, True
                continue
            if event.topic in ITEM_EVENTS:
                changed |= _apply_item_event(values, event)
                continue
            if event.topic not in values:
                continue
            values[event.topic] = event.value
            changed = True
            if event.topic == PLAYBACK_STATE:
                position = self._latest_position
        if changed:
            self.async_set_updated_data(
                replace(self.data, values=values, position=position)
            )

    def _is_jump(self, actual: PlayPosition | None) -> bool:
        """Whether a position differs from what Home Assistant extrapolates."""
        reported = self.data.position
        if actual is None or reported is None:
            return (actual is None) != (reported is None)
        expected = reported.ms
        if self.data.get(PLAYBACK_STATE) == "Playing":
            expected += int((actual.at - reported.at).total_seconds() * 1000)
        return abs(actual.ms - expected) > POSITION_TOLERANCE_MS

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
