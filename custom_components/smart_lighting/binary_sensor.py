"""Binary sensor entities for Smart Weather Lighting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, VERSION
from .coordinator import SmartLightingCoordinator
from .models import LightingDecision


@dataclass(frozen=True, kw_only=True)
class SmartLightingBinarySensorDescription(BinarySensorEntityDescription):
    """Describe a Smart Weather Lighting binary sensor."""

    is_on_fn: Callable[[SmartLightingCoordinator, LightingDecision], bool]


BINARY_SENSORS: tuple[SmartLightingBinarySensorDescription, ...] = (
    SmartLightingBinarySensorDescription(
        key="overcast_boost_active",
        name="Overcast Boost Active",
        icon="mdi:weather-cloudy-alert",
        is_on_fn=lambda _c, d: d.overcast_boost_active,
    ),
    SmartLightingBinarySensorDescription(
        key="manual_override_active",
        name="Manual Override Active",
        icon="mdi:hand-back-right-outline",
        is_on_fn=lambda c, _d: len(c.overridden_lights) > 0,
    ),
    SmartLightingBinarySensorDescription(
        key="night_mode_active",
        name="Night Mode Active",
        icon="mdi:weather-night",
        is_on_fn=lambda _c, d: d.night_factor >= 0.5,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smart Weather Lighting binary sensors."""
    coordinator: SmartLightingCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartLightingBinarySensor(coordinator, entry, desc) for desc in BINARY_SENSORS
    )


class SmartLightingBinarySensor(CoordinatorEntity[SmartLightingCoordinator], BinarySensorEntity):
    """Representation of a Smart Weather Lighting binary sensor."""

    entity_description: SmartLightingBinarySensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmartLightingCoordinator,
        entry: ConfigEntry,
        description: SmartLightingBinarySensorDescription,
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
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return self.entity_description.is_on_fn(self.coordinator, self.coordinator.data)
