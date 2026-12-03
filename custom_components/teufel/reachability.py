"""Last known device state and reachability, for devices that are often off.

Battery-powered speakers such as the Motiv Home are unreachable whenever they
are switched off. The integration keeps what it learned about a device in a
per-entry store, so the entry can be set up from it while the device is off,
and it logs going offline and coming back once at info level.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN

STORAGE_VERSION = 1


def entry_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """The store that keeps the last known state of one config entry's device."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


class Reachability:
    """Whether a device answers; each change is logged once."""

    def __init__(self, logger: logging.Logger, host: str) -> None:
        """Start with an unknown state."""
        self._logger = logger
        self._host = host
        self._online: bool | None = None

    @property
    def online(self) -> bool:
        """Whether the device answered the last request."""
        return self._online is True

    def mark_online(self) -> None:
        """The device answered."""
        if self._online is False:
            self._logger.info("Teufel device at %s is reachable again", self._host)
        self._online = True

    def mark_offline(self, error: Exception) -> None:
        """The device did not answer (normal for a switched-off battery speaker)."""
        if self._online is not False:
            self._logger.info(
                "Teufel device at %s is not reachable (%s); its entities are "
                "unavailable until it answers again",
                self._host,
                error,
            )
        self._online = False
