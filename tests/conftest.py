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
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.teufel.const import DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"

CINEBAR_MEMBER_ID = "stream1955cinebarpro-00000000-0000-4000-8000-000000000000"
MOTIV_MEMBER_ID = "stream1832motivhome-00000000-0000-4000-8000-000000000000"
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
        self, path: str, start: int = 0, end: int = 200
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

    async def poll_queue(
        self, queue_id: str, timeout: int = 10
    ) -> list[dict[str, Any]]:
        self._check()
        events = await self.events.get()
        if self.queue_error is not None:
            error, self.queue_error = self.queue_error, None
            raise error
        return events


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
