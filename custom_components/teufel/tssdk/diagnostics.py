"""Diagnostics for TSSDK devices: all property values, identifying data redacted."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST

from .coordinator import TssdkCoordinator

REDACT_KEYS = {
    CONF_HOST,
    "host",
    "address",
    "bssid",
    "ssid",
    "v4address",
    "v6address",
    "mac_address",
    "device_id",
    "spotify.username",
    "device.id",
    "sourceDevice",
    "imageUrl",
}


def tssdk_diagnostics(
    entry_data: dict[str, Any], coordinator: TssdkCoordinator
) -> dict[str, Any]:
    """Return everything the integration knows about a TSSDK device."""
    data = coordinator.data
    values = dict(sorted(data.values.items()))
    devices = values.get("connectivity.bluetooth.devices")
    if isinstance(devices, list):
        values["connectivity.bluetooth.devices"] = [
            {**d, "name": "**REDACTED**"} if isinstance(d, dict) else d for d in devices
        ]
    return async_redact_data(
        {
            "entry": entry_data,
            "online": coordinator.online,
            "discovery": asdict(coordinator.info) if coordinator.info else None,
            "sources": list(data.sources),
            "properties": values,
        },
        REDACT_KEYS,
    )
