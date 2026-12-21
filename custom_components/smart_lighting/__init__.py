"""The Smart Weather Lighting Home Assistant integration."""

from __future__ import annotations

import logging
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_FORCE_EVALUATE,
    SERVICE_PAUSE_LIGHT,
    SERVICE_RESET_OVERRIDE,
)
from .coordinator import SmartLightingCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Smart Weather Lighting from a config entry."""
    coordinator = SmartLightingCoordinator(hass, entry)
    await coordinator.async_load_persisted_state()
    await coordinator.async_config_entry_first_refresh()
    coordinator.async_start_listeners()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator: SmartLightingCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        coordinator.async_stop_listeners()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry when options change so target lights and intervals update immediately."""
    await hass.config_entries.async_reload(entry.entry_id)


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if not hass.services.has_service(DOMAIN, SERVICE_FORCE_EVALUATE):

        async def _handle_force_evaluate(call: ServiceCall) -> None:
            for coordinator in hass.data.get(DOMAIN, {}).values():
                await coordinator.async_force_apply(transition_override=0.0, clear_overrides=True)

        hass.services.async_register(DOMAIN, SERVICE_FORCE_EVALUATE, _handle_force_evaluate)

    if not hass.services.has_service(DOMAIN, SERVICE_RESET_OVERRIDE):

        async def _handle_reset_override(call: ServiceCall) -> None:
            entity_id = call.data.get("entity_id")
            for coordinator in hass.data.get(DOMAIN, {}).values():
                if entity_id is None or entity_id in coordinator.target_lights:
                    await coordinator.async_reset_override(entity_id)

        hass.services.async_register(
            DOMAIN,
            SERVICE_RESET_OVERRIDE,
            _handle_reset_override,
            schema=vol.Schema({vol.Optional("entity_id"): str}),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_PAUSE_LIGHT):

        async def _handle_pause_light(call: ServiceCall) -> None:
            entity_id = str(call.data["entity_id"])
            minutes = call.data.get("minutes")
            for coordinator in hass.data.get(DOMAIN, {}).values():
                if entity_id in coordinator.target_lights:
                    await coordinator.async_pause_light(
                        entity_id,
                        int(minutes) if minutes is not None else None,
                    )

        hass.services.async_register(
            DOMAIN,
            SERVICE_PAUSE_LIGHT,
            _handle_pause_light,
            schema=vol.Schema(
                {
                    vol.Required("entity_id"): str,
                    vol.Optional("minutes"): vol.All(int, vol.Range(min=0, max=720)),
                }
            ),
        )
