"""Switch entities for Smart Weather Lighting."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, VERSION
from .coordinator import SmartLightingCoordinator


@dataclass(frozen=True, kw_only=True)
class SmartLightingSwitchDescription(SwitchEntityDescription):
    """Describe a Smart Weather Lighting control switch."""

    get_fn: Callable[[SmartLightingCoordinator], bool]
    set_fn: Callable[[SmartLightingCoordinator, bool], Awaitable[None]]


SWITCHES: tuple[SmartLightingSwitchDescription, ...] = (
    SmartLightingSwitchDescription(
        key="automation_enabled",
        name="Automation Enabled",
        icon="mdi:lightbulb-auto",
        get_fn=lambda c: c.automation_enabled,
        set_fn=lambda c, val: c.async_set_automation_enabled(val),
    ),
    SmartLightingSwitchDescription(
        key="dry_run",
        name="Dry Run Mode",
        icon="mdi:test-tube",
        get_fn=lambda c: c.dry_run,
        set_fn=lambda c, val: c.async_set_dry_run(val),
    ),
    SmartLightingSwitchDescription(
        key="adapt_on_turn_on",
        name="Adapt On Turn-On",
        icon="mdi:flash-auto",
        get_fn=lambda c: c.adapt_on_turn_on,
        set_fn=lambda c, val: c.async_set_adapt_on_turn_on(val),
    ),
    SmartLightingSwitchDescription(
        key="night_mode_enabled",
        name="Late-Night Dimming",
        icon="mdi:moon-waning-crescent",
        get_fn=lambda c: c.night_mode_enabled,
        set_fn=lambda c, val: c.async_set_night_mode_enabled(val),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smart Weather Lighting switches."""
    coordinator: SmartLightingCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartLightingSwitch(coordinator, entry, desc) for desc in SWITCHES
    )


class SmartLightingSwitch(CoordinatorEntity[SmartLightingCoordinator], SwitchEntity):
    """Representation of a Smart Weather Lighting switch."""

    entity_description: SmartLightingSwitchDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmartLightingCoordinator,
        entry: ConfigEntry,
        description: SmartLightingSwitchDescription,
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
    def is_on(self) -> bool:
        return self.entity_description.get_fn(self.coordinator)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.entity_description.set_fn(self.coordinator, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.entity_description.set_fn(self.coordinator, False)
