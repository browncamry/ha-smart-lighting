"""Number entities for live tuning of Smart Weather Lighting."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MAX_BRIGHTNESS_LEVEL, MIN_BRIGHTNESS_LEVEL, VERSION
from .coordinator import SmartLightingCoordinator


@dataclass(frozen=True, kw_only=True)
class SmartLightingNumberDescription(NumberEntityDescription):
    """Describe a Smart Weather Lighting numeric tuning control."""

    get_fn: Callable[[SmartLightingCoordinator], float]
    set_fn: Callable[[SmartLightingCoordinator, float], Awaitable[None]]


NUMBERS: tuple[SmartLightingNumberDescription, ...] = (
    SmartLightingNumberDescription(
        key="brightness_level",
        name="Brightness Level",
        icon="mdi:brightness-7",
        native_min_value=MIN_BRIGHTNESS_LEVEL,
        native_max_value=MAX_BRIGHTNESS_LEVEL,
        native_step=1,
        mode=NumberMode.SLIDER,
        get_fn=lambda c: float(c.brightness_level),
        set_fn=lambda c, v: c.async_set_brightness_level(int(round(v))),
    ),
    SmartLightingNumberDescription(
        key="brightness_offset",
        name="Brightness Offset",
        icon="mdi:brightness-6",
        native_min_value=-30,
        native_max_value=30,
        native_step=5,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
        get_fn=lambda c: c.brightness_offset_pct,
        set_fn=lambda c, v: c.async_set_brightness_offset(v),
    ),
    SmartLightingNumberDescription(
        key="color_temp_offset",
        name="Color Temp Offset",
        icon="mdi:sun-thermometer-outline",
        native_min_value=-1000,
        native_max_value=1000,
        native_step=100,
        native_unit_of_measurement="K",
        mode=NumberMode.SLIDER,
        get_fn=lambda c: float(c.color_temp_offset_kelvin),
        set_fn=lambda c, v: c.async_set_color_temp_offset(int(v)),
    ),
    SmartLightingNumberDescription(
        key="pv_weight",
        name="PV Generation Weight",
        icon="mdi:solar-power",
        native_min_value=0,
        native_max_value=100,
        native_step=5,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.SLIDER,
        get_fn=lambda c: c.pv_weight_pct,
        set_fn=lambda c, v: c.async_set_pv_weight(v),
    ),
    SmartLightingNumberDescription(
        key="manual_override_timeout",
        name="Manual Override Timeout",
        icon="mdi:timer-pause-outline",
        native_min_value=0,
        native_max_value=480,
        native_step=15,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        mode=NumberMode.BOX,
        get_fn=lambda c: float(c.manual_override_timeout_min),
        set_fn=lambda c, v: c.async_set_manual_override_timeout(int(v)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smart Weather Lighting number entities."""
    coordinator: SmartLightingCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartLightingNumber(coordinator, entry, desc) for desc in NUMBERS
    )


class SmartLightingNumber(CoordinatorEntity[SmartLightingCoordinator], NumberEntity):
    """Representation of a Smart Weather Lighting tuning control."""

    entity_description: SmartLightingNumberDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmartLightingCoordinator,
        entry: ConfigEntry,
        description: SmartLightingNumberDescription,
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
    def native_value(self) -> float:
        return self.entity_description.get_fn(self.coordinator)

    async def async_set_native_value(self, value: float) -> None:
        await self.entity_description.set_fn(self.coordinator, value)
