"""Config flow for Teufel devices."""

from __future__ import annotations

from typing import Any

from aiostreamsdk import StreamSDKClient, StreamSDKError, unwrap
from aiotssdk import TssdkClient, TssdkError, get_device_info
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import probatio

from .const import (
    API_TSSDK,
    CONF_API,
    DOMAIN,
    PATH_DEVICE_NAME,
    PATH_MEMBER_ID,
    PATH_VENDOR,
)
from .tssdk.const import DEFAULT_PORT as TSSDK_PORT

TSSDK_SERVICE = "_teufelstreaming._tcp.local."

USER_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): str})


class NotTeufelDevice(Exception):
    """The device runs StreamSDK but is not made by Teufel."""


class TeufelConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a Teufel device by host or from zeroconf discovery."""

    VERSION = 1

    def __init__(self) -> None:
        """Start with nothing discovered."""
        self._host: str | None = None
        self._name: str | None = None
        self._data: dict[str, Any] = {}

    async def _probe(self, host: str) -> tuple[str, str]:
        """Return the device's member id and name, or raise."""
        client = StreamSDKClient(host, async_get_clientsession(self.hass))
        member_id = unwrap(await client.get_value(PATH_MEMBER_ID))
        name = unwrap(await client.get_value(PATH_DEVICE_NAME))
        vendor = unwrap(await client.get_value(PATH_VENDOR))
        if not str(vendor or "").lower().startswith("teufel"):
            raise NotTeufelDevice
        if not member_id:
            raise StreamSDKError("Device did not report a member id")
        return str(member_id), str(name or "Teufel")

    async def _probe_tssdk(self, host: str) -> tuple[str, str, int]:
        """Return a TSSDK device's id, name and WAMP port, or raise TssdkError."""
        info = await get_device_info(host)
        port = info.wamp_port or TSSDK_PORT
        client = TssdkClient(host, async_get_clientsession(self.hass), port=port)
        try:
            await client.connect()
        finally:
            await client.close()
        return info.device_id, info.name or info.product_name or "Teufel", port

    async def _probe_any(self, host: str) -> tuple[str, str, dict[str, Any]]:
        """Identify a TSSDK or StreamSDK device; returns id, name and entry data."""
        try:
            device_id, name, port = await self._probe_tssdk(host)
        except TssdkError:
            member_id, name = await self._probe(host)
            return member_id, name, {CONF_HOST: host}
        return device_id, name, {CONF_HOST: host, CONF_API: API_TSSDK, CONF_PORT: port}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host name or IP address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                device_id, name, data = await self._probe_any(host)
            except NotTeufelDevice:
                errors["base"] = "not_teufel_device"
            except StreamSDKError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title=name, data=data)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device announced as ``_sues800device._tcp`` or ``_teufelstreaming._tcp``."""
        if discovery_info.ip_address.version != 4:
            return self.async_abort(reason="not_ipv4_address")
        if discovery_info.type == TSSDK_SERVICE:
            return await self._discovered_tssdk(discovery_info)
        properties = discovery_info.properties
        if not str(properties.get("vendor", "")).lower().startswith("teufel"):
            return self.async_abort(reason="not_teufel_device")
        member_id = properties.get("uuid")
        if not member_id:
            return self.async_abort(reason="cannot_connect")

        host = str(discovery_info.ip_address)
        await self.async_set_unique_id(member_id)
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})

        self._host = host
        self._name = properties.get("name") or properties.get("productName") or "Teufel"
        self._data = {CONF_HOST: host}
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_zeroconf_confirm()

    async def _discovered_tssdk(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """A TSSDK device (e.g. STEREO M 2) found through zeroconf."""
        properties = discovery_info.properties
        device_id = properties.get("deviceId")
        if not device_id:
            return self.async_abort(reason="cannot_connect")
        host = str(discovery_info.ip_address)
        data = {
            CONF_HOST: host,
            CONF_API: API_TSSDK,
            CONF_PORT: discovery_info.port or TSSDK_PORT,
        }
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured(updates=data)
        self._host = host
        self._data = data
        self._name = (
            properties.get("deviceName") or properties.get("productName") or "Teufel"
        )
        self.context["title_placeholders"] = {"name": self._name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user confirm a discovered device."""
        if self._host is None:
            return self.async_abort(reason="cannot_connect")
        if user_input is not None:
            return self.async_create_entry(
                title=self._name or "Teufel", data=self._data
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders={"name": self._name or "Teufel"},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of an existing device."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                device_id, _, data = await self._probe_any(host)
            except NotTeufelDevice:
                errors["base"] = "not_teufel_device"
            except StreamSDKError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(device_id)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )
