"""Firmware update entity."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.components.update import (
    ATTR_IN_PROGRESS,
    ATTR_INSTALLED_VERSION,
    ATTR_LATEST_VERSION,
    ATTR_UPDATE_PERCENTAGE,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import FakeTeufelClient, entity_id, push_events, update_event

STATUS = "firmwareupdate:updateStatus"
DOWNLOAD = "firmwareupdate:downloadNewUpdate"
INSTALL = "firmwareupdate:installUpdate"
VERSION = "1.0.201.0xe75afa2"


def status(state: str, **extra: Any) -> dict[str, Any]:
    return {
        "type": "firmwareUpdateStatus",
        "firmwareUpdateStatus": {"state": state, **extra},
    }


@pytest.fixture
def update(hass: HomeAssistant, cinebar: MockConfigEntry) -> str:
    return entity_id(hass, "update", "firmware")


async def install(hass: HomeAssistant, entity: str) -> None:
    await hass.services.async_call(
        "update", "install", {ATTR_ENTITY_ID: entity}, blocking=True
    )


async def test_idle_device_is_up_to_date(hass: HomeAssistant, update: str) -> None:
    state = hass.states.get(update)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == VERSION
    assert state.attributes[ATTR_LATEST_VERSION] == VERSION


async def test_available_update_and_download_progress(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass,
        cinebar_client,
        update_event(STATUS, status("newUpdateAvailable", version="1.0.300")),
    )
    state = hass.states.get(update)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_LATEST_VERSION] == "1.0.300"
    assert state.attributes[ATTR_IN_PROGRESS] is False

    await push_events(
        hass,
        cinebar_client,
        update_event(STATUS, status("downloading", downloadProgress=40)),
    )
    state = hass.states.get(update)
    assert state.attributes[ATTR_LATEST_VERSION] == "newer version available"
    assert state.attributes[ATTR_IN_PROGRESS] is True
    assert state.attributes[ATTR_UPDATE_PERCENTAGE] == 40


async def test_install_downloads_then_installs(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass, cinebar_client, update_event(STATUS, status("newUpdateAvailable"))
    )
    cinebar_client.set_native(STATUS, status("newUpdateAvailable"))
    activate = cinebar_client.activate

    async def device_downloads(path: str, value: Any = None) -> Any:
        if path == DOWNLOAD:
            cinebar_client.set_native(STATUS, status("downloaded"))
        return await activate(path, value)

    cinebar_client.activate = device_downloads  # type: ignore[method-assign]
    with patch("custom_components.teufel.update.STATUS_POLL_INTERVAL", 0):
        await install(hass, update)
    assert [path for path, _ in cinebar_client.activate_calls] == [DOWNLOAD, INSTALL]


async def test_install_without_update_raises(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass, cinebar_client, update_event(STATUS, status("newUpdateAvailable"))
    )
    cinebar_client.offline = True
    with pytest.raises(HomeAssistantError, match="No firmware update"):
        await install(hass, update)


async def test_failed_download_raises(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass, cinebar_client, update_event(STATUS, status("downloadFailed"))
    )
    cinebar_client.set_native(STATUS, status("downloadFailed"))
    with (
        patch("custom_components.teufel.update.STATUS_POLL_INTERVAL", 0),
        pytest.raises(HomeAssistantError, match="download failed"),
    ):
        await install(hass, update)
    assert cinebar_client.activate_calls == [(DOWNLOAD, None)]


async def test_install_of_finished_download_installs_right_away(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(hass, cinebar_client, update_event(STATUS, status("downloaded")))
    cinebar_client.set_native(STATUS, status("downloaded"))
    assert hass.states.get(update).attributes[ATTR_IN_PROGRESS] is False
    await install(hass, update)
    assert cinebar_client.activate_calls == [(INSTALL, None)]


async def test_stalled_download_times_out(
    hass: HomeAssistant, update: str, cinebar_client: FakeTeufelClient
) -> None:
    await push_events(
        hass, cinebar_client, update_event(STATUS, status("downloadRetry"))
    )
    cinebar_client.set_native(STATUS, status("downloadRetry"))
    with (
        patch("custom_components.teufel.update.STATUS_POLL_INTERVAL", 0.001),
        patch("custom_components.teufel.update.DOWNLOAD_TIMEOUT", 0.01),
        pytest.raises(HomeAssistantError, match="timed out"),
    ):
        await install(hass, update)
    assert cinebar_client.activate_calls == [(DOWNLOAD, None)]
