"""Button entities for Smart Weather Lighting."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, VERSION
from .coordinator import SmartLightingCoordinator


@dataclass(frozen=True, kw_only=True)
class SmartLightingButtonDescription(ButtonEntityDescription):
    """Describe a Smart Weather Lighting action button."""

    press_fn: Callable[[SmartLightingCoordinator], Awaitable[None]]


BUTTONS: tuple[SmartLightingButtonDescription, ...] = (
    SmartLightingButtonDescription(
        key="reset_manual_overrides",
        name="Reset Manual Overrides",
        icon="mdi:restore",
        press_fn=lambda c: c.async_reset_override(None),
    ),
    SmartLightingButtonDescription(
        key="force_apply_now",
        name="Force Apply Now",
        icon="mdi:lightbulb-on-outline",
        press_fn=lambda c: c.async_force_apply(transition_override=0.0, clear_overrides=True),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Smart Weather Lighting buttons."""
    coordinator: SmartLightingCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmartLightingButton(coordinator, entry, desc) for desc in BUTTONS
    )


class SmartLightingButton(CoordinatorEntity[SmartLightingCoordinator], ButtonEntity):
    """Representation of a Smart Weather Lighting action button."""

    entity_description: SmartLightingButtonDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmartLightingCoordinator,
        entry: ConfigEntry,
        description: SmartLightingButtonDescription,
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

    async def async_press(self) -> None:
        await self.entity_description.press_fn(self.coordinator)
