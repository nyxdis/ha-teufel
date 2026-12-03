"""Diagnostics: a dump of all nodes, with identifying values redacted."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import TeufelConfigEntry
from .const import PATH_MAC, PATH_MEMBER_ID, PATH_SERIAL
from .tssdk.coordinator import TssdkCoordinator
from .tssdk.diagnostics import tssdk_diagnostics

REDACT_PATHS = {PATH_MAC, PATH_MEMBER_ID, PATH_SERIAL}
REDACT_KEYS = {CONF_HOST, "systemMemberId", "serial", "uuid"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TeufelConfigEntry
) -> dict[str, Any]:
    """Return everything the integration knows about the device."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, TssdkCoordinator):
        return tssdk_diagnostics(dict(entry.data), coordinator)
    data = coordinator.data
    nodes = {
        path: "**REDACTED**"
        if path in REDACT_PATHS
        else {
            "value": node.value,
            "modifiable": node.modifiable,
            "edit": node.edit,
        }
        for path, node in sorted(data.nodes.items())
    }
    return async_redact_data(
        {
            "entry": dict(entry.data),
            "events_connected": coordinator.events_connected,
            "nodes": nodes,
            "enums": {
                path: [{"title": o.title, "value": o.value} for o in options]
                for path, options in data.enums.items()
            },
            "inputs": data.inputs,
            "actions": sorted(data.actions),
        },
        REDACT_KEYS,
    )
