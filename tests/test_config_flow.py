"""Config flow: manual setup, zeroconf discovery and reconfiguration."""

from __future__ import annotations

from collections.abc import Generator
from ipaddress import ip_address
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import pytest

from custom_components.teufel.const import API_TSSDK, CONF_API, DOMAIN

from .conftest import (
    CINEBAR_MEMBER_ID,
    HOST,
    STEREO_M_ID,
    FakeTeufelClient,
    FakeTssdkClient,
    make_entry,
    stereo_m_info,
)

NEW_HOST = "192.0.2.20"


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Do not set up the integration after the flow creates an entry."""
    with patch("custom_components.teufel.async_setup_entry", return_value=True) as mock:
        yield mock


@pytest.fixture
def flow_client(cinebar_client: FakeTeufelClient) -> Generator[FakeTeufelClient]:
    """Answer the config flow's probe from the Cinebar fixture."""
    with patch(
        "custom_components.teufel.config_flow.StreamSDKClient",
        return_value=cinebar_client,
    ):
        yield cinebar_client


def zeroconf_info(**properties: str) -> ZeroconfServiceInfo:
    """Discovery data as the Cinebar announces it."""
    props = {
        "vendor": "Teufel",
        "uuid": CINEBAR_MEMBER_ID,
        "name": "Cinebar",
        "modelName": "Teufel CINEBAR PRO 2",
        **properties,
    }
    return ZeroconfServiceInfo(
        ip_address=ip_address(HOST),
        ip_addresses=[ip_address(HOST)],
        port=80,
        hostname="cinebar.local.",
        type="_sues800device._tcp.local.",
        name="Cinebar._sues800device._tcp.local.",
        properties={k: v for k, v in props.items() if v},
    )


async def test_user_flow_creates_entry(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: f" {HOST} "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cinebar"
    assert result["data"] == {CONF_HOST: HOST}
    assert result["result"].unique_id == CINEBAR_MEMBER_ID


@pytest.fixture
def tssdk_flow(stereo_client: FakeTssdkClient) -> Generator[None]:
    """Answer the config flow's probe like a STEREO M 2."""
    with (
        patch(
            "custom_components.teufel.config_flow.get_device_info",
            return_value=stereo_m_info(),
        ),
        patch(
            "custom_components.teufel.config_flow.TssdkClient",
            return_value=stereo_client,
        ),
    ):
        yield


TSSDK_DATA = {CONF_HOST: HOST, CONF_API: API_TSSDK, CONF_PORT: 8001}


@pytest.mark.usefixtures("tssdk_flow")
async def test_user_flow_creates_tssdk_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == TSSDK_DATA
    assert result["result"].unique_id == STEREO_M_ID


async def test_user_flow_with_unreachable_host_shows_error_then_recovers(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    flow_client.offline = True
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    flow_client.offline = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: HOST}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_with_other_vendor_shows_error(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    flow_client.set_native(
        "settings:/system/vendor", {"type": "string_", "string_": "Other"}
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    assert result["errors"] == {"base": "not_teufel_device"}


async def test_user_flow_without_member_id_shows_error(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    flow_client.set_native(
        "settings:/system/memberId", {"type": "string_", "string_": ""}
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: HOST}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_for_configured_device_updates_host_and_aborts(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}, data={CONF_HOST: NEW_HOST}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == NEW_HOST


async def test_zeroconf_flow_asks_for_confirmation(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=zeroconf_info()
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"
    assert result["description_placeholders"] == {"name": "Cinebar"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cinebar"
    assert result["data"] == {CONF_HOST: HOST}
    assert result["result"].unique_id == CINEBAR_MEMBER_ID


def tssdk_zeroconf_info(**properties: str) -> ZeroconfServiceInfo:
    """Discovery data as a STEREO M 2 announces it."""
    props = {"deviceId": STEREO_M_ID, "deviceName": "STEREO M 2", **properties}
    return ZeroconfServiceInfo(
        ip_address=ip_address(HOST),
        ip_addresses=[ip_address(HOST)],
        port=8001,
        hostname="stereo.local.",
        type="_teufelstreaming._tcp.local.",
        name="STEREO M 2._teufelstreaming._tcp.local.",
        properties={k: v for k, v in props.items() if v},
    )


async def test_zeroconf_flow_creates_tssdk_entry(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=tssdk_zeroconf_info()
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "zeroconf_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "STEREO M 2"
    assert result["data"] == TSSDK_DATA
    assert result["result"].unique_id == STEREO_M_ID


async def test_zeroconf_tssdk_without_device_id_aborts(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_ZEROCONF},
        data=tssdk_zeroconf_info(deviceId=""),
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_zeroconf_for_configured_device_updates_host(
    hass: HomeAssistant,
) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={CONF_HOST: NEW_HOST})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=zeroconf_info()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOST


@pytest.mark.parametrize(
    ("properties", "reason"),
    [
        ({"vendor": "Other"}, "not_teufel_device"),
        ({"uuid": ""}, "cannot_connect"),
    ],
)
async def test_zeroconf_with_unusable_announcement_aborts(
    hass: HomeAssistant, properties: dict[str, str], reason: str
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=zeroconf_info(**properties)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_zeroconf_with_ipv6_address_aborts(hass: HomeAssistant) -> None:
    info = zeroconf_info()
    info.ip_address = ip_address("2001:db8::1")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_ipv4_address"


async def test_zeroconf_without_name_uses_default_title(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=zeroconf_info(name="")
    )
    assert result["description_placeholders"] == {"name": "Teufel"}


async def test_reconfigure_changes_host(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    flow_client.offline = True
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: NEW_HOST}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    flow_client.offline = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: NEW_HOST}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == NEW_HOST


async def test_reconfigure_to_other_vendor_shows_error(
    hass: HomeAssistant, flow_client: FakeTeufelClient
) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    flow_client.set_native(
        "settings:/system/vendor", {"type": "string_", "string_": "Other"}
    )
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: NEW_HOST}
    )
    assert result["errors"] == {"base": "not_teufel_device"}


async def test_reconfigure_to_other_device_aborts(
    hass: HomeAssistant, motiv_client: FakeTeufelClient
) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.teufel.config_flow.StreamSDKClient",
        return_value=motiv_client,
    ):
        result = await entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: NEW_HOST}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_HOST] == HOST
