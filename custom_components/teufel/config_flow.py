"""Config flow for Teufel devices."""

from __future__ import annotations

from typing import Any

from aiostreamsdk import StreamSDKClient, StreamSDKError, unwrap
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
import probatio

from .const import DOMAIN, PATH_DEVICE_NAME, PATH_MEMBER_ID, PATH_VENDOR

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

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the host name or IP address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            try:
                member_id, name = await self._probe(host)
            except NotTeufelDevice:
                errors["base"] = "not_teufel_device"
            except StreamSDKError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(member_id)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(title=name, data={CONF_HOST: host})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a device announced as ``_sues800device._tcp``."""
        if discovery_info.ip_address.version != 4:
            return self.async_abort(reason="not_ipv4_address")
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
                title=self._name or "Teufel", data={CONF_HOST: self._host}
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
                member_id, _ = await self._probe(host)
            except NotTeufelDevice:
                errors["base"] = "not_teufel_device"
            except StreamSDKError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(member_id)
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: host}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )
