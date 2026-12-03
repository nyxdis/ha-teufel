"""Base entity for Teufel devices."""

from __future__ import annotations

from typing import Any

from aiostreamsdk import Node, unwrap, wrap
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import EnumOption, TeufelCoordinator


class TeufelEntity(CoordinatorEntity[TeufelCoordinator]):
    """An entity backed by one StreamSDK node."""

    _attr_has_entity_name = True
    # Media players stay available and show "off" while the device is offline.
    _available_offline = False

    def __init__(
        self,
        coordinator: TeufelCoordinator,
        description: EntityDescription,
        path: str,
    ) -> None:
        """Bind the entity to a node of the device."""
        super().__init__(coordinator)
        self.entity_description = description
        self._path = path
        self._attr_unique_id = f"{coordinator.device_id}-{description.key}"
        self._attr_device_info = coordinator.device_info

    @property
    def node(self) -> Node | None:
        """The node behind this entity."""
        return self.coordinator.data.node(self._path)

    @property
    def native(self) -> Any:
        """Plain value of the node."""
        node = self.node
        return node.native if node is not None else None

    @property
    def available(self) -> bool:
        """Available while the device answers and has this node."""
        return (
            super().available
            and (self.coordinator.online or self._available_offline)
            and self.node is not None
        )


def _normalize(value: Any) -> str:
    return str(unwrap(value)).strip().lower()


def find_option(options: list[EnumOption], value: Any) -> EnumOption | None:
    """Find the enum option matching a node value.

    Some devices publish option values with a different spelling than the
    node itself (e.g. the string ``"false"`` for a ``bool_`` node), so values
    are compared as lower-case strings.
    """
    if value is None:
        return None
    wanted = _normalize(value)
    return next((o for o in options if _normalize(o.value) == wanted), None)


def option_value(option: EnumOption, node: Node) -> dict[str, Any]:
    """Return the typed value to write for an enum option."""
    raw = unwrap(option.value)
    node_type = node.value_type
    if node_type == "bool_" and isinstance(raw, str):
        return wrap("bool_", raw.strip().lower() == "true")
    if isinstance(option.value, dict) and "type" in option.value:
        return dict(option.value)
    return wrap(node_type or "string_", raw)
