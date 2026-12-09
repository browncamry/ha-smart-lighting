"""Multi-step Config Flow and menu-driven Options Flow for Smart Weather Lighting."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_ADAPT_ON_TURN_ON,
    CONF_DRY_RUN,
    CONF_EVENING_BRIGHTNESS_PCT,
    CONF_EVENING_KELVIN,
    CONF_EVENING_RAMP_MINUTES,
    CONF_EVENING_SCHEDULE_ENABLED,
    CONF_EVENING_START,
    CONF_FORECAST_LOOKAHEAD_HOURS,
    CONF_FULL_DAY_ELEVATION_DEG,
    CONF_MANUAL_OVERRIDE_TIMEOUT_MIN,
    CONF_MAX_BRIGHTNESS_PCT,
    CONF_MIN_BRIGHTNESS_PCT,
    CONF_NAME,
    CONF_NIGHT_BRIGHTNESS_PCT,
    CONF_NIGHT_END,
    CONF_NIGHT_KELVIN,
    CONF_NIGHT_MODE_ENABLED,
    CONF_NIGHT_RAMP_MINUTES,
    CONF_NIGHT_START,
    CONF_OVERCAST_DAY_BRIGHTNESS_PCT,
    CONF_OVERCAST_DAY_KELVIN,
    CONF_PV_PEAK_ELEVATION_DEG,
    CONF_PV_PEAK_KW,
    CONF_PV_POWER_SENSOR,
    CONF_PV_WEIGHT_PCT,
    CONF_RESPECT_COLOR_SCENES,
    CONF_SCAN_INTERVAL_SECONDS,
    CONF_SMOOTHING_ALPHA,
    CONF_SUN_ENTITY,
    CONF_SUNNY_DAY_BRIGHTNESS_PCT,
    CONF_SUNNY_DAY_KELVIN,
    CONF_TARGET_LIGHTS,
    CONF_TRANSITION_SECONDS,
    CONF_TURN_ON_TRANSITION_SECONDS,
    CONF_WEATHER_ENTITY,
    DEFAULT_ADAPT_ON_TURN_ON,
    DEFAULT_DRY_RUN,
    DEFAULT_EVENING_BRIGHTNESS_PCT,
    DEFAULT_EVENING_KELVIN,
    DEFAULT_EVENING_RAMP_MINUTES,
    DEFAULT_EVENING_SCHEDULE_ENABLED,
    DEFAULT_EVENING_START,
    DEFAULT_FORECAST_LOOKAHEAD_HOURS,
    DEFAULT_FULL_DAY_ELEVATION_DEG,
    DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN,
    DEFAULT_MAX_BRIGHTNESS_PCT,
    DEFAULT_MIN_BRIGHTNESS_PCT,
    DEFAULT_NAME,
    DEFAULT_NIGHT_BRIGHTNESS_PCT,
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_KELVIN,
    DEFAULT_NIGHT_MODE_ENABLED,
    DEFAULT_NIGHT_RAMP_MINUTES,
    DEFAULT_NIGHT_START,
    DEFAULT_OVERCAST_DAY_BRIGHTNESS_PCT,
    DEFAULT_OVERCAST_DAY_KELVIN,
    DEFAULT_PV_PEAK_ELEVATION_DEG,
    DEFAULT_PV_PEAK_KW,
    DEFAULT_PV_WEIGHT_PCT,
    DEFAULT_RESPECT_COLOR_SCENES,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DEFAULT_SMOOTHING_ALPHA,
    DEFAULT_SUN_ENTITY,
    DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT,
    DEFAULT_SUNNY_DAY_KELVIN,
    DEFAULT_TRANSITION_SECONDS,
    DEFAULT_TURN_ON_TRANSITION_SECONDS,
    DOMAIN,
)


def _entity_selector(
    domain: str,
    *,
    multiple: bool = False,
    device_class: str | None = None,
) -> selector.EntitySelector:
    kwargs: dict[str, Any] = {"domain": domain, "multiple": multiple}
    if device_class is not None:
        kwargs["device_class"] = device_class
    return selector.EntitySelector(selector.EntitySelectorConfig(**kwargs))


def _number_selector(
    min_val: float,
    max_val: float,
    step: float = 1,
    unit: str | None = None,
) -> selector.NumberSelector:
    kwargs: dict[str, Any] = {
        "min": min_val,
        "max": max_val,
        "step": step,
        "mode": selector.NumberSelectorMode.BOX,
    }
    if unit is not None:
        kwargs["unit_of_measurement"] = unit
    return selector.NumberSelector(selector.NumberSelectorConfig(**kwargs))


def _time_default(data: dict[str, Any], key: str, fallback: str) -> str:
    val = str(data.get(key, fallback))
    return val if len(val) >= 8 else f"{val}:00"


def _opt_entity_key(data: dict[str, Any], key: str) -> vol.Optional:
    """Create a voluptuous Optional key that pre-fills without blocking clearing."""
    existing = data.get(key)
    if existing:
        return vol.Optional(key, description={"suggested_value": existing})
    return vol.Optional(key)


def _build_sources_schema(defaults: dict[str, Any]) -> vol.Schema:
    schema_dict: dict[Any, Any] = {
        vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME)): str,
        vol.Required(
            CONF_TARGET_LIGHTS,
            default=defaults.get(CONF_TARGET_LIGHTS, []),
        ): _entity_selector("light", multiple=True),
        _opt_entity_key(defaults, CONF_WEATHER_ENTITY): _entity_selector("weather"),
        _opt_entity_key(defaults, CONF_PV_POWER_SENSOR): _entity_selector(
            "sensor", device_class="power"
        ),
        vol.Required(
            CONF_PV_PEAK_KW,
            default=defaults.get(CONF_PV_PEAK_KW, DEFAULT_PV_PEAK_KW),
        ): _number_selector(0.5, 100.0, step=0.1, unit="kW"),
        vol.Optional(
            CONF_SUN_ENTITY,
            default=defaults.get(CONF_SUN_ENTITY, DEFAULT_SUN_ENTITY),
        ): _entity_selector("sun"),
    }
    return vol.Schema(schema_dict)


def _build_curves_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SUNNY_DAY_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_SUNNY_DAY_BRIGHTNESS_PCT, DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT
                ),
            ): _number_selector(5, 100, step=5, unit="%"),
            vol.Required(
                CONF_OVERCAST_DAY_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_OVERCAST_DAY_BRIGHTNESS_PCT, DEFAULT_OVERCAST_DAY_BRIGHTNESS_PCT
                ),
            ): _number_selector(10, 100, step=5, unit="%"),
            vol.Required(
                CONF_EVENING_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_EVENING_BRIGHTNESS_PCT, DEFAULT_EVENING_BRIGHTNESS_PCT
                ),
            ): _number_selector(5, 100, step=5, unit="%"),
            vol.Required(
                CONF_NIGHT_BRIGHTNESS_PCT,
                default=defaults.get(
                    CONF_NIGHT_BRIGHTNESS_PCT, DEFAULT_NIGHT_BRIGHTNESS_PCT
                ),
            ): _number_selector(1, 100, step=5, unit="%"),
            vol.Required(
                CONF_SUNNY_DAY_KELVIN,
                default=defaults.get(CONF_SUNNY_DAY_KELVIN, DEFAULT_SUNNY_DAY_KELVIN),
            ): _number_selector(2000, 6500, step=100, unit="K"),
            vol.Required(
                CONF_OVERCAST_DAY_KELVIN,
                default=defaults.get(CONF_OVERCAST_DAY_KELVIN, DEFAULT_OVERCAST_DAY_KELVIN),
            ): _number_selector(2000, 6500, step=100, unit="K"),
            vol.Required(
                CONF_EVENING_KELVIN,
                default=defaults.get(CONF_EVENING_KELVIN, DEFAULT_EVENING_KELVIN),
            ): _number_selector(2000, 5000, step=100, unit="K"),
            vol.Required(
                CONF_NIGHT_KELVIN,
                default=defaults.get(CONF_NIGHT_KELVIN, DEFAULT_NIGHT_KELVIN),
            ): _number_selector(1800, 4000, step=100, unit="K"),
            vol.Required(
                CONF_MIN_BRIGHTNESS_PCT,
                default=defaults.get(CONF_MIN_BRIGHTNESS_PCT, DEFAULT_MIN_BRIGHTNESS_PCT),
            ): _number_selector(1, 50, step=1, unit="%"),
            vol.Required(
                CONF_MAX_BRIGHTNESS_PCT,
                default=defaults.get(CONF_MAX_BRIGHTNESS_PCT, DEFAULT_MAX_BRIGHTNESS_PCT),
            ): _number_selector(50, 100, step=1, unit="%"),
        }
    )


def _build_behavior_schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(
                CONF_SCAN_INTERVAL_SECONDS,
                default=defaults.get(
                    CONF_SCAN_INTERVAL_SECONDS, DEFAULT_SCAN_INTERVAL_SECONDS
                ),
            ): _number_selector(15, 300, step=5, unit="s"),
            vol.Required(
                CONF_TRANSITION_SECONDS,
                default=defaults.get(CONF_TRANSITION_SECONDS, DEFAULT_TRANSITION_SECONDS),
            ): _number_selector(0, 60, step=1, unit="s"),
            vol.Required(
                CONF_TURN_ON_TRANSITION_SECONDS,
                default=defaults.get(
                    CONF_TURN_ON_TRANSITION_SECONDS, DEFAULT_TURN_ON_TRANSITION_SECONDS
                ),
            ): _number_selector(0, 10, step=0.5, unit="s"),
            vol.Required(
                CONF_PV_WEIGHT_PCT,
                default=defaults.get(CONF_PV_WEIGHT_PCT, DEFAULT_PV_WEIGHT_PCT),
            ): _number_selector(0, 100, step=5, unit="%"),
            vol.Required(
                CONF_FORECAST_LOOKAHEAD_HOURS,
                default=defaults.get(
                    CONF_FORECAST_LOOKAHEAD_HOURS, DEFAULT_FORECAST_LOOKAHEAD_HOURS
                ),
            ): _number_selector(0, 6, step=1, unit="h"),
            vol.Required(
                CONF_SMOOTHING_ALPHA,
                default=defaults.get(CONF_SMOOTHING_ALPHA, DEFAULT_SMOOTHING_ALPHA),
            ): _number_selector(0.1, 1.0, step=0.05),
            vol.Required(
                CONF_PV_PEAK_ELEVATION_DEG,
                default=defaults.get(
                    CONF_PV_PEAK_ELEVATION_DEG, DEFAULT_PV_PEAK_ELEVATION_DEG
                ),
            ): _number_selector(20, 80, step=5, unit="°"),
            vol.Required(
                CONF_FULL_DAY_ELEVATION_DEG,
                default=defaults.get(
                    CONF_FULL_DAY_ELEVATION_DEG, DEFAULT_FULL_DAY_ELEVATION_DEG
                ),
            ): _number_selector(10, 60, step=2, unit="°"),
            vol.Required(
                CONF_MANUAL_OVERRIDE_TIMEOUT_MIN,
                default=defaults.get(
                    CONF_MANUAL_OVERRIDE_TIMEOUT_MIN, DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN
                ),
            ): _number_selector(0, 480, step=15, unit="min"),
            vol.Required(
                CONF_ADAPT_ON_TURN_ON,
                default=bool(defaults.get(CONF_ADAPT_ON_TURN_ON, DEFAULT_ADAPT_ON_TURN_ON)),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_RESPECT_COLOR_SCENES,
                default=bool(
                    defaults.get(CONF_RESPECT_COLOR_SCENES, DEFAULT_RESPECT_COLOR_SCENES)
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_EVENING_SCHEDULE_ENABLED,
                default=bool(
                    defaults.get(
                        CONF_EVENING_SCHEDULE_ENABLED, DEFAULT_EVENING_SCHEDULE_ENABLED
                    )
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_EVENING_START,
                default=_time_default(defaults, CONF_EVENING_START, DEFAULT_EVENING_START),
            ): selector.TimeSelector(),
            vol.Required(
                CONF_EVENING_RAMP_MINUTES,
                default=defaults.get(
                    CONF_EVENING_RAMP_MINUTES, DEFAULT_EVENING_RAMP_MINUTES
                ),
            ): _number_selector(15, 180, step=15, unit="min"),
            vol.Required(
                CONF_NIGHT_MODE_ENABLED,
                default=bool(defaults.get(CONF_NIGHT_MODE_ENABLED, DEFAULT_NIGHT_MODE_ENABLED)),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_NIGHT_START,
                default=_time_default(defaults, CONF_NIGHT_START, DEFAULT_NIGHT_START),
            ): selector.TimeSelector(),
            vol.Required(
                CONF_NIGHT_END,
                default=_time_default(defaults, CONF_NIGHT_END, DEFAULT_NIGHT_END),
            ): selector.TimeSelector(),
            vol.Required(
                CONF_NIGHT_RAMP_MINUTES,
                default=defaults.get(CONF_NIGHT_RAMP_MINUTES, DEFAULT_NIGHT_RAMP_MINUTES),
            ): _number_selector(0, 90, step=5, unit="min"),
            vol.Required(
                CONF_DRY_RUN,
                default=bool(defaults.get(CONF_DRY_RUN, DEFAULT_DRY_RUN)),
            ): selector.BooleanSelector(),
        }
    )


class SmartLightingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a multi-step config flow for Smart Weather Lighting."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            lights = user_input.get(CONF_TARGET_LIGHTS) or []
            if not lights:
                errors[CONF_TARGET_LIGHTS] = "no_lights_selected"
            else:
                self._data.update(user_input)
                return await self.async_step_curves()

        return self.async_show_form(
            step_id="user",
            data_schema=_build_sources_schema(user_input or self._data),
            errors=errors,
        )

    async def async_step_curves(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_MIN_BRIGHTNESS_PCT] > user_input[CONF_MAX_BRIGHTNESS_PCT]:
                errors["base"] = "min_greater_than_max"
            else:
                self._data.update(user_input)
                return await self.async_step_behavior()

        return self.async_show_form(
            step_id="curves",
            data_schema=_build_curves_schema(user_input or self._data),
            errors=errors,
        )

    async def async_step_behavior(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        if user_input is not None:
            self._data.update(user_input)
            title = str(self._data.get(CONF_NAME) or DEFAULT_NAME).strip()
            return self.async_create_entry(title=title, data=self._data)

        return self.async_show_form(
            step_id="behavior",
            data_schema=_build_behavior_schema(self._data),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return SmartLightingOptionsFlow(config_entry)


class SmartLightingOptionsFlow(OptionsFlow):
    """Menu-driven options flow for updating Smart Weather Lighting without recreating the entry."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._entry = config_entry

    def _current(self) -> dict[str, Any]:
        return {**self._entry.data, **self._entry.options}

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["sources", "curves", "behavior"],
        )

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        current = self._current()
        if user_input is not None:
            lights = user_input.get(CONF_TARGET_LIGHTS) or []
            if not lights:
                errors[CONF_TARGET_LIGHTS] = "no_lights_selected"
            else:
                updated = {**self._entry.options, **user_input}
                # Allow clearing optional weather/PV entities cleanly
                for opt_key in (CONF_WEATHER_ENTITY, CONF_PV_POWER_SENSOR):
                    if opt_key not in user_input:
                        updated[opt_key] = None
                return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="sources",
            data_schema=_build_sources_schema(user_input or current),
            errors=errors,
        )

    async def async_step_curves(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        current = self._current()
        if user_input is not None:
            if user_input[CONF_MIN_BRIGHTNESS_PCT] > user_input[CONF_MAX_BRIGHTNESS_PCT]:
                errors["base"] = "min_greater_than_max"
            else:
                updated = {**self._entry.options, **user_input}
                return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="curves",
            data_schema=_build_curves_schema(user_input or current),
            errors=errors,
        )

    async def async_step_behavior(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        current = self._current()
        if user_input is not None:
            updated = {**self._entry.options, **user_input}
            return self.async_create_entry(title="", data=updated)

        return self.async_show_form(
            step_id="behavior",
            data_schema=_build_behavior_schema(current),
        )
