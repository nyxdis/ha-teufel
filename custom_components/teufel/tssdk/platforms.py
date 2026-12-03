"""Switch, number, select, text, sensor, binary sensor and button entities."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.text import TextEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .coordinator import TssdkCoordinator
from .descriptions import (
    BINARY_SENSORS,
    BUTTONS,
    ITEM_NUMBERS,
    NUMBERS,
    SELECTS,
    SENSORS,
    SWITCHES,
    TEXTS,
    TssdkBinarySensorDescription,
    TssdkButtonDescription,
    TssdkNumberDescription,
    TssdkSelectDescription,
    TssdkSensorDescription,
    TssdkSwitchDescription,
    TssdkTextDescription,
)
from .entity import TssdkEntity

if TYPE_CHECKING:
    from .. import TeufelConfigEntry


def _coordinator(entry: TeufelConfigEntry) -> TssdkCoordinator:
    coordinator = entry.runtime_data
    if not isinstance(coordinator, TssdkCoordinator):  # pragma: no cover
        raise TypeError("Not a TSSDK config entry")
    return coordinator


# --- switches ---------------------------------------------------------------


async def async_setup_switches(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a switch for each boolean setting the device has."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkSwitch(coordinator, d) for d in SWITCHES if coordinator.data.has(d.prop)
    )


class TssdkSwitch(TssdkEntity, SwitchEntity):
    """A boolean setting."""

    entity_description: TssdkSwitchDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkSwitchDescription
    ) -> None:
        """Bind the switch to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def is_on(self) -> bool | None:
        """Return the setting."""
        return None if self.prop_value is None else bool(self.prop_value)

    async def _switch(self, on: bool) -> None:
        procedure = (
            self.entity_description.on_call if on else self.entity_description.off_call
        )
        if procedure is None:
            await self.coordinator.async_set(self._prop, on)
        else:
            await self.coordinator.async_call(procedure)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on."""
        await self._switch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._switch(False)


# --- numbers ----------------------------------------------------------------


async def async_setup_numbers(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add numbers for integer settings and for list entries (EQ bands, ...)."""
    coordinator = _coordinator(entry)
    entities: list[NumberEntity] = [
        TssdkNumber(coordinator, d) for d in NUMBERS if coordinator.data.has(d.prop)
    ]
    for prop, (procedure, value_key, prefix, enabled) in ITEM_NUMBERS.items():
        items = coordinator.data.get(prop)
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get("id") is not None:
                entities.append(
                    TssdkItemNumber(
                        coordinator,
                        prop,
                        procedure,
                        value_key,
                        str(item["id"]),
                        f"{prefix} {str(item['id']).replace('_', ' ')}",
                        enabled,
                    )
                )
    async_add_entities(entities)


class TssdkNumber(TssdkEntity, NumberEntity):
    """An integer setting."""

    entity_description: TssdkNumberDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkNumberDescription
    ) -> None:
        """Bind the number to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        value = self.prop_value
        return value if isinstance(value, int | float) else None

    async def async_set_native_value(self, value: float) -> None:
        """Write the new value."""
        await self.coordinator.async_set(self._prop, int(round(value)))


class TssdkItemNumber(TssdkEntity, NumberEntity):
    """One entry of a list property, e.g. an EQ band; limits come from the device."""

    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        coordinator: TssdkCoordinator,
        prop: str,
        procedure: str,
        value_key: str,
        item_id: str,
        name: str,
        enabled: bool,
    ) -> None:
        """Bind the number to one entry of the list."""
        key = f"{prop.rsplit('.', 1)[-1]}_{item_id}"
        description = NumberEntityDescription(
            key=key,
            name=name[:1].upper() + name[1:],
            icon="mdi:equalizer",
            entity_category=EntityCategory.CONFIG,
            entity_registry_enabled_default=enabled,
        )
        super().__init__(coordinator, description, prop)
        self._procedure = procedure
        self._value_key = value_key
        self._item_id = item_id

    @property
    def _item(self) -> dict[str, Any]:
        items = self.prop_value
        if isinstance(items, list):
            for item in items:
                if isinstance(item, dict) and str(item.get("id")) == self._item_id:
                    return item
        return {}

    def _limit(self, key: str, default: float) -> float:
        value = self._item.get(key)
        return float(value) if isinstance(value, int | float) else default

    @property
    def available(self) -> bool:
        """Available while the device lists this entry."""
        return super().available and bool(self._item)

    @property
    def native_min_value(self) -> float:
        """Lowest allowed value."""
        return self._limit("min", -10)

    @property
    def native_max_value(self) -> float:
        """Highest allowed value."""
        return self._limit("max", 10)

    @property
    def native_step(self) -> float:
        """Step size."""
        return self._limit("step", 1)

    @property
    def native_value(self) -> float | None:
        """Return the current value."""
        item = self._item
        value = next(
            (item[k] for k in (self._value_key, "level", "gain") if k in item), None
        )
        return value if isinstance(value, int | float) else None

    async def async_set_native_value(self, value: float) -> None:
        """Write the new value."""
        set_key = "gain" if self._value_key == "gain" else "level"
        await self.coordinator.async_set_item(
            self._procedure, {"id": self._item_id, set_key: int(round(value))}
        )


# --- selects ----------------------------------------------------------------


async def async_setup_selects(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a select for each setting with a fixed set of values."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkSelect(coordinator, d) for d in SELECTS if coordinator.data.has(d.prop)
    )


class TssdkSelect(TssdkEntity, SelectEntity):
    """A setting with known values; unknown values the device reports are shown as-is."""

    entity_description: TssdkSelectDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkSelectDescription
    ) -> None:
        """Bind the select to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def options(self) -> list[str]:
        """Known choices, plus the current value if the device reports another one."""
        choices = list(self.entity_description.choices.values())
        current = self.current_option
        if current is not None and current not in choices:
            choices.append(current)
        return choices

    @property
    def current_option(self) -> str | None:
        """Return the active choice."""
        value = self.prop_value
        if value is None:
            return None
        return self.entity_description.choices.get(value, str(value))

    async def async_select_option(self, option: str) -> None:
        """Write the chosen value."""
        value = next(
            (
                v
                for v, label in self.entity_description.choices.items()
                if label == option
            ),
            None,
        )
        if value is None:
            raise ServiceValidationError(f"Unknown option {option!r}")
        await self.coordinator.async_set(self._prop, value)


# --- text -------------------------------------------------------------------


async def async_setup_texts(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a text entity for each text setting."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkText(coordinator, d) for d in TEXTS if coordinator.data.has(d.prop)
    )


class TssdkText(TssdkEntity, TextEntity):
    """A text setting."""

    entity_description: TssdkTextDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkTextDescription
    ) -> None:
        """Bind the text entity to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def native_value(self) -> str | None:
        """Return the text."""
        return None if self.prop_value is None else str(self.prop_value)

    async def async_set_value(self, value: str) -> None:
        """Write the text."""
        await self.coordinator.async_set(self._prop, value)


# --- sensors ----------------------------------------------------------------


async def async_setup_sensors(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a sensor for each read-only value."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkSensor(coordinator, d) for d in SENSORS if coordinator.data.has(d.prop)
    )


class TssdkSensor(TssdkEntity, SensorEntity):
    """A read-only value."""

    entity_description: TssdkSensorDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkSensorDescription
    ) -> None:
        """Bind the sensor to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def native_value(self) -> StateType:
        """Return the value."""
        if self.prop_value is None:
            return None
        return self.entity_description.value_fn(self.prop_value)


async def async_setup_binary_sensors(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a binary sensor for each read-only on/off value."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkBinarySensor(coordinator, d)
        for d in BINARY_SENSORS
        if coordinator.data.has(d.prop)
    )


class TssdkBinarySensor(TssdkEntity, BinarySensorEntity):
    """A read-only on/off value."""

    entity_description: TssdkBinarySensorDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkBinarySensorDescription
    ) -> None:
        """Bind the binary sensor to its property."""
        super().__init__(coordinator, description, description.prop)

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        if self.prop_value is None:
            return None
        return self.entity_description.value_fn(self.prop_value)


# --- buttons ----------------------------------------------------------------


async def async_setup_buttons(
    hass: HomeAssistant,
    entry: TeufelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a button for each action whose feature the device has."""
    coordinator = _coordinator(entry)
    async_add_entities(
        TssdkButton(coordinator, d) for d in BUTTONS if coordinator.data.has(d.requires)
    )


class TssdkButton(TssdkEntity, ButtonEntity):
    """Run one procedure."""

    entity_description: TssdkButtonDescription

    def __init__(
        self, coordinator: TssdkCoordinator, description: TssdkButtonDescription
    ) -> None:
        """Bind the button to its procedure."""
        super().__init__(coordinator, description, description.requires)

    async def async_press(self) -> None:
        """Run the procedure."""
        await self.coordinator.async_call(self.entity_description.procedure)
