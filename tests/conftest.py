"""Shared fixtures: a fake StreamSDK device backed by recorded fixtures."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Generator
import copy
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from aiostreamsdk import (
    Node,
    StreamSDKConnectionError,
    StreamSDKPathNotFoundError,
)
from aiotssdk import (
    CallResult,
    DeviceInfo,
    Event,
    TssdkConnectionError,
    TssdkNoSuchProcedureError,
    TssdkNotAllowedError,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.teufel.const import API_TSSDK, CONF_API, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"

CINEBAR_MEMBER_ID = "stream1955cinebarpro-00000000-0000-4000-8000-000000000000"
MOTIV_MEMBER_ID = "stream1832motivhome-00000000-0000-4000-8000-000000000000"
STEREO_M_ID = "00000000-0000-4000-8000-000000000002"
HOST = "192.0.2.10"


def load_fixture(name: str) -> dict[str, Any]:
    """Load a recorded device fixture."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeTeufelClient:
    """Stands in for TeufelClient, answering from a recorded fixture."""

    def __init__(self, fixture: dict[str, Any], host: str = HOST) -> None:
        self.host = host
        self.data: dict[str, dict[str, Any]] = copy.deepcopy(fixture["getData"])
        self.rows: dict[str, list[dict[str, Any]]] = copy.deepcopy(fixture["getRows"])
        self.set_calls: list[tuple[str, Any]] = []
        self.activate_calls: list[tuple[str, Any]] = []
        self.offline = False
        self.queue_error: Exception | None = None
        self.events: asyncio.Queue[list[dict[str, Any]]] = asyncio.Queue()
        self.queues_created = 0

    def _check(self) -> None:
        if self.offline:
            raise StreamSDKConnectionError("offline")

    def set_native(self, path: str, value: Any) -> None:
        """Change a stored value (typed) without going through set_value."""
        self.data[path]["value"] = value

    async def get_node(self, path: str) -> Node:
        self._check()
        if path not in self.data:
            raise StreamSDKPathNotFoundError("CMAbstractWorker::invalidPath", path)
        return Node.from_api(path, copy.deepcopy(self.data[path]))

    async def get_nodes(self, paths: Any, *, max_parallel: int = 4) -> dict[str, Node]:
        self._check()
        return {
            path: Node.from_api(path, copy.deepcopy(self.data[path]))
            for path in dict.fromkeys(paths)
            if path in self.data
        }

    async def get_value(self, path: str) -> Any:
        node = await self.get_node(path)
        return node.value

    async def get_rows(
        self, path: str, start: int = 0, end: int | None = None
    ) -> list[dict[str, Any]]:
        self._check()
        if path not in self.rows:
            raise StreamSDKPathNotFoundError("CMAbstractWorker::invalidPath", path)
        return copy.deepcopy(self.rows[path])

    async def set_value(self, path: str, value: dict[str, Any]) -> None:
        self._check()
        self.set_calls.append((path, value))
        self.data[path]["value"] = value

    async def activate(self, path: str, value: Any = None) -> Any:
        self._check()
        self.activate_calls.append((path, value))
        return None

    async def create_queue(self, paths: list[str]) -> str:
        self._check()
        if self.queue_error is not None:
            error, self.queue_error = self.queue_error, None
            raise error
        self.queues_created += 1
        return f"queue-{self.queues_created}"

    async def delete_queue(
        self, queue_id: str, paths: Any, *, timeout: float | None = None
    ) -> None:
        return None  # best effort, never raises

    async def poll_queue(
        self, queue_id: str, timeout: int = 10
    ) -> list[dict[str, Any]]:
        self._check()
        events = await self.events.get()
        if self.queue_error is not None:
            error, self.queue_error = self.queue_error, None
            raise error
        return events


class FakeTssdkClient:
    """Stands in for TssdkClient, answering from a recorded STEREO M 2 fixture."""

    def __init__(self, fixture: dict[str, Any], host: str = HOST) -> None:
        self.host = host
        self.port = 8001
        self.values: dict[str, Any] = copy.deepcopy(fixture["values"])
        self.not_allowed: set[str] = set(fixture["not_allowed"])
        self.sources: list[str] = list(fixture["sources"])
        self.connected = False
        self.offline = False
        self.connects = 0  # sessions opened
        self.connect_calls = 0  # connect() calls, also while connected
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.sets: list[tuple[str, Any]] = []
        self.failing: set[str] = set()
        self.callbacks: dict[str, list[Any]] = {}
        self.disconnect_callbacks: list[Any] = []

    def _check(self) -> None:
        if self.offline or not self.connected:
            raise TssdkConnectionError("offline")

    async def connect(self) -> None:
        self.connect_calls += 1
        if self.connected:
            return
        if self.offline:
            raise TssdkConnectionError("offline")
        self.connected = True
        self.connects += 1

    async def disconnect(self) -> None:
        self.connected = False
        for callback in list(self.disconnect_callbacks):
            callback(None)

    async def close(self) -> None:
        self.connected = False

    async def get(self, name: str) -> Any:
        self._check()
        if name in self.not_allowed:
            raise TssdkNotAllowedError("de.teufel.error.not_allowed")
        if name not in self.values:
            raise TssdkNoSuchProcedureError("wamp.error.no_such_procedure")
        return copy.deepcopy(self.values[name])

    async def set(self, name: str, value: Any) -> None:
        self._check()
        if name not in self.values:
            raise TssdkNoSuchProcedureError("wamp.error.no_such_procedure")
        self.sets.append((name, value))
        self.values[name] = value

    async def call(self, procedure: str, *args: Any) -> CallResult:
        self._check()
        self.calls.append((procedure, args))
        if procedure in self.failing:
            raise TssdkNotAllowedError("de.teufel.error.not_allowed")
        if procedure == "playback.source.list":
            return CallResult([list(self.sources)])
        return CallResult([None])

    async def subscribe(self, topic: str, callback: Any) -> Any:
        self.callbacks.setdefault(topic, []).append(callback)

        async def remove() -> None:
            self.callbacks[topic].remove(callback)

        return remove

    def add_disconnect_callback(self, callback: Any) -> Any:
        self.disconnect_callbacks.append(callback)
        return lambda: self.disconnect_callbacks.remove(callback)

    def push(self, topic: str, value: Any) -> None:
        """Publish an event like the device does (stored value changes too)."""
        if topic in self.values:
            self.values[topic] = copy.deepcopy(value)
        for callback in list(self.callbacks.get(topic, [])):
            callback(Event(topic, [value]))

    def drop(self) -> None:
        """Lose the connection."""
        self.connected = False
        for callback in list(self.disconnect_callbacks):
            callback(TssdkConnectionError("connection lost"))


@pytest.fixture(autouse=True)
def no_udp_discovery() -> Generator[None]:
    """No TSSDK device answers UDP discovery unless a test says otherwise."""
    with (
        patch(
            "custom_components.teufel.config_flow.get_device_info",
            side_effect=TssdkConnectionError("no answer"),
        ),
        patch(
            "custom_components.teufel.tssdk.coordinator.get_device_info",
            side_effect=TssdkConnectionError("no answer"),
        ),
    ):
        yield


def stereo_m_info(host: str = HOST) -> DeviceInfo:
    """The discovery answer of the recorded STEREO M 2."""
    return DeviceInfo.from_response(host, load_fixture("stereo_m_2")["discovery"])


@pytest.fixture
def stereo_client() -> FakeTssdkClient:
    """A fake STEREO M 2."""
    return FakeTssdkClient(load_fixture("stereo_m_2"))


def make_tssdk_entry(title: str = "Teufel STEREO M 2") -> MockConfigEntry:
    """A config entry for a TSSDK device."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=title,
        unique_id=STEREO_M_ID,
        data={CONF_HOST: HOST, CONF_API: API_TSSDK, CONF_PORT: 8001},
    )


async def setup_tssdk(
    hass: HomeAssistant, client: FakeTssdkClient, entry: MockConfigEntry
) -> MockConfigEntry:
    """Set up a TSSDK device with a fake client."""
    entry.add_to_hass(hass)
    with (
        patch("custom_components.teufel.TssdkClient", return_value=client),
        patch(
            "custom_components.teufel.tssdk.coordinator.get_device_info",
            return_value=stereo_m_info(),
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


@pytest.fixture
async def stereo(
    hass: HomeAssistant, stereo_client: FakeTssdkClient
) -> AsyncGenerator[MockConfigEntry]:
    """A set-up STEREO M 2 with every entity enabled."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default", True
    ):
        entry = await setup_tssdk(hass, stereo_client, make_tssdk_entry())
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> Generator[None]:
    """Load the integration from custom_components."""
    yield


@pytest.fixture
def cinebar_client() -> FakeTeufelClient:
    """A fake Cinebar Pro 2."""
    return FakeTeufelClient(load_fixture("cinebar_pro_2"))


@pytest.fixture
def motiv_client() -> FakeTeufelClient:
    """A fake Motiv Home."""
    return FakeTeufelClient(load_fixture("motiv_home"))


def make_entry(
    member_id: str = CINEBAR_MEMBER_ID, title: str = "Cinebar"
) -> MockConfigEntry:
    """A config entry for a device."""
    return MockConfigEntry(
        domain=DOMAIN, title=title, unique_id=member_id, data={CONF_HOST: HOST}
    )


async def setup_device(
    hass: HomeAssistant, client: FakeTeufelClient, entry: MockConfigEntry
) -> MockConfigEntry:
    """Set up the integration with a fake client."""
    entry.add_to_hass(hass)
    with patch("custom_components.teufel.StreamSDKClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


@pytest.fixture
async def cinebar(
    hass: HomeAssistant, cinebar_client: FakeTeufelClient
) -> AsyncGenerator[MockConfigEntry]:
    """A set-up Cinebar Pro 2 with every entity enabled."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default", True
    ):
        entry = await setup_device(hass, cinebar_client, make_entry())
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.fixture
async def motiv(
    hass: HomeAssistant, motiv_client: FakeTeufelClient
) -> AsyncGenerator[MockConfigEntry]:
    """A set-up Motiv Home with every entity enabled."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default", True
    ):
        entry = await setup_device(
            hass, motiv_client, make_entry(MOTIV_MEMBER_ID, "Motiv Home")
        )
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)


def entity_id(
    hass: HomeAssistant, domain: str, key: str, member_id: str = CINEBAR_MEMBER_ID
) -> str:
    """Look up an entity id by its unique id."""
    from homeassistant.helpers import entity_registry as er

    found = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{member_id}-{key}")
    assert found is not None, f"{domain} {key} not registered"
    return found


def has_entity(
    hass: HomeAssistant, domain: str, key: str, member_id: str = CINEBAR_MEMBER_ID
) -> bool:
    """Whether an entity was created."""
    from homeassistant.helpers import entity_registry as er

    return (
        er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{member_id}-{key}")
        is not None
    )


async def push_events(
    hass: HomeAssistant, client: FakeTeufelClient, *events: dict[str, Any]
) -> None:
    """Deliver events through the fake queue and let the listener apply them.

    Like the real device, the stored values change too, so a poll that runs
    afterwards reads the same state.
    """
    for event in events:
        if event.get("itemType") == "update" and event["path"] in client.data:
            client.data[event["path"]]["value"] = event.get("itemValue")
    client.events.put_nowait(list(events))
    for _ in range(20):
        await asyncio.sleep(0)
        if client.events.empty():
            break
    await asyncio.sleep(0)
    await hass.async_block_till_done()


def update_event(path: str, value: Any) -> dict[str, Any]:
    """An event as the device sends it."""
    return {"path": path, "itemType": "update", "rowsEvents": [], "itemValue": value}
