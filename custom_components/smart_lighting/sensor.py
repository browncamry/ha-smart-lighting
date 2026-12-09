"""Sensor entities for Smart Weather Lighting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, VERSION
from .coordinator import SmartLightingCoordinator
from .models import LightingDecision


@dataclass(frozen=True, kw_only=True)
class SmartLightingSensorDescription(SensorEntityDescription):
    """Describe a Smart Weather Lighting sensor."""

    value_fn: Callable[[SmartLightingCoordinator, LightingDecision], Any]
    attrs_fn: Callable[[SmartLightingCoordinator, LightingDecision], dict[str, Any]] | None = None


def _target_brightness_attrs(
    coordinator: SmartLightingCoordinator, decision: LightingDecision
) -> dict[str, Any]:
    return {
        "target_brightness_255": decision.target_brightness_255,
        "target_color_temp_kelvin": decision.target_color_temp_kelvin,
        "phase": decision.phase.value,
        "automation_enabled": coordinator.automation_enabled,
        "dry_run": coordinator.dry_run,
        "reason": decision.reason,
        "overridden_lights": coordinator.overridden_lights,
        "last_actions": coordinator.last_actions,
        **decision.diagnostics,
    }


def _overridden_attrs(
    coordinator: SmartLightingCoordinator, _decision: LightingDecision
) -> dict[str, Any]:
    return {
        "overridden_lights": coordinator.overridden_lights,
        "target_lights": coordinator.target_lights,
    }


SENSORS: tuple[SmartLightingSensorDescription, ...] = (
    SmartLightingSensorDescription(
        key="target_brightness",
        name="Target Brightness",
        icon="mdi:brightness-auto",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _c, d: d.target_brightness_pct,
        attrs_fn=_target_brightness_attrs,
    ),
    SmartLightingSensorDescription(
        key="target_color_temp",
        name="Target Color Temperature",
        icon="mdi:thermometer-lines",
        native_unit_of_measurement="K",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _c, d: d.target_color_temp_kelvin,
    ),
    SmartLightingSensorDescription(
        key="sky_clarity",
        name="Sky Clarity Index",
        icon="mdi:weather-partly-cloudy",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _c, d: round(d.sky_clarity * 100.0, 1),
    ),
    SmartLightingSensorDescription(
        key="pv_solar_index",
        name="PV Solar Index",
        icon="mdi:solar-power-variant",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda _c, d: round(d.pv_clarity * 100.0, 1) if d.pv_clarity is not None else None,
    ),
    SmartLightingSensorDescription(
        key="lighting_phase",
        name="Lighting Phase",
        icon="mdi:theme-light-dark",
        value_fn=lambda _c, d: d.phase.value,
    ),
    SmartLightingSensorDescription(
        key="overridden_lights_count",
        name="Manually Overridden Lights",
        icon="mdi:lightbulb-alert-outline",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c, _d: len(c.overridden_lights),
        attrs_fn=_overridden_attrs,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smart Weather Lighting sensors."""
    coordinator: SmartLightingCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartLightingSensor(coordinator, entry, desc) for desc in SENSORS
    )


class SmartLightingSensor(CoordinatorEntity[SmartLightingCoordinator], SensorEntity):
    """Representation of a Smart Weather Lighting diagnostic sensor."""

    entity_description: SmartLightingSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmartLightingCoordinator,
        entry: ConfigEntry,
        description: SmartLightingSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=coordinator.instance_name,
            manufacturer="Smart Weather Lighting",
            model="Adaptive Hue Controller",
            sw_version=VERSION,
        )

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator, self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.coordinator.data is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator, self.coordinator.data)
