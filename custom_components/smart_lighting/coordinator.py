"""DataUpdateCoordinator, PV/weather ingestion, Hue state tracking, and safe light dispatch."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    BRIGHTNESS_LEVEL_RESET_HOUR,
    CONF_ADAPT_ON_TURN_ON,
    CONF_AUTOMATION_ENABLED,
    CONF_BRIGHTNESS_LEVEL,
    CONF_BRIGHTNESS_OFFSET_PCT,
    CONF_BRIGHTNESS_TOLERANCE,
    CONF_COLOR_TEMP_OFFSET_KELVIN,
    CONF_DRY_RUN,
    CONF_EVENING_BRIGHTNESS_PCT,
    CONF_EVENING_KELVIN,
    CONF_EVENING_RAMP_MINUTES,
    CONF_EVENING_SCHEDULE_ENABLED,
    CONF_EVENING_START,
    CONF_FORECAST_LOOKAHEAD_HOURS,
    CONF_FULL_DAY_ELEVATION_DEG,
    CONF_KELVIN_TOLERANCE,
    CONF_MANUAL_OVERRIDE_TIMEOUT_MIN,
    CONF_MAX_BRIGHTNESS_PCT,
    CONF_MIN_BRIGHTNESS_PCT,
    CONF_MIN_BRIGHTNESS_STEP,
    CONF_MIN_KELVIN_STEP,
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
    DEFAULT_AUTOMATION_ENABLED,
    DEFAULT_BRIGHTNESS_LEVEL,
    DEFAULT_BRIGHTNESS_OFFSET_PCT,
    DEFAULT_BRIGHTNESS_TOLERANCE,
    DEFAULT_COLOR_TEMP_OFFSET_KELVIN,
    DEFAULT_DRY_RUN,
    DEFAULT_EVENING_BRIGHTNESS_PCT,
    DEFAULT_EVENING_KELVIN,
    DEFAULT_EVENING_RAMP_MINUTES,
    DEFAULT_EVENING_SCHEDULE_ENABLED,
    DEFAULT_EVENING_START,
    DEFAULT_FORECAST_LOOKAHEAD_HOURS,
    DEFAULT_FULL_DAY_ELEVATION_DEG,
    DEFAULT_KELVIN_TOLERANCE,
    DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN,
    DEFAULT_MAX_BRIGHTNESS_PCT,
    DEFAULT_MIN_BRIGHTNESS_PCT,
    DEFAULT_MIN_BRIGHTNESS_STEP,
    DEFAULT_MIN_KELVIN_STEP,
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
    MAX_BRIGHTNESS_LEVEL,
    MIN_BRIGHTNESS_LEVEL,
    OVERRIDE_GRACE_BUFFER_SECONDS,
    WEATHER_FORECAST_CACHE_MINUTES,
)
from .engine import SmartLightingEngine
from .models import (
    ForecastPoint,
    LightCommand,
    LightingConfig,
    LightingDecision,
    LightingSnapshot,
    LightState,
    parse_hhmm,
)

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1

_COLOR_SCENE_MODES = frozenset({"hs", "rgb", "rgbw", "rgbww", "xy"})
_BRIGHTNESS_CAPABLE_MODES = frozenset(
    {"brightness", "color_temp", "hs", "rgb", "rgbw", "rgbww", "xy", "white"}
)


@dataclass
class LightControlRecord:
    """Per-light runtime tracking for manual override detection and echo suppression."""

    has_been_adapted: bool = False
    last_applied_brightness: int | None = None
    last_applied_kelvin: int | None = None
    last_command_at: datetime | None = None
    grace_until: datetime | None = None
    manual_override_active: bool = False
    manual_override_at: datetime | None = None
    manual_override_until: datetime | None = None
    manual_override_reason: str | None = None

    def clear_for_off(self) -> None:
        self.has_been_adapted = False
        self.last_applied_brightness = None
        self.last_applied_kelvin = None
        self.last_command_at = None
        self.grace_until = None
        self.manual_override_active = False
        self.manual_override_at = None
        self.manual_override_until = None
        self.manual_override_reason = None

    def clear_override(self) -> None:
        self.manual_override_active = False
        self.manual_override_at = None
        self.manual_override_until = None
        self.manual_override_reason = None
        self.has_been_adapted = False


class SmartLightingCoordinator(DataUpdateCoordinator[LightingDecision]):
    """Coordinates 1-minute weather/PV lighting evaluations and instant Hue turn-on adaptation."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.engine = SmartLightingEngine()
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}_{entry.entry_id}")

        scan_interval = int(self._get_setting(CONF_SCAN_INTERVAL_SECONDS, DEFAULT_SCAN_INTERVAL_SECONDS))
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=max(15, scan_interval)),
        )

        # Runtime overrides controlled via HA switches/numbers (persisted across restarts)
        self._automation_enabled: bool = bool(
            self._get_setting(CONF_AUTOMATION_ENABLED, DEFAULT_AUTOMATION_ENABLED)
        )
        self._dry_run: bool = bool(self._get_setting(CONF_DRY_RUN, DEFAULT_DRY_RUN))
        self._adapt_on_turn_on: bool = bool(
            self._get_setting(CONF_ADAPT_ON_TURN_ON, DEFAULT_ADAPT_ON_TURN_ON)
        )
        self._night_mode_enabled: bool = bool(
            self._get_setting(CONF_NIGHT_MODE_ENABLED, DEFAULT_NIGHT_MODE_ENABLED)
        )
        self._brightness_level: int = max(
            MIN_BRIGHTNESS_LEVEL,
            min(
                MAX_BRIGHTNESS_LEVEL,
                int(self._get_setting(CONF_BRIGHTNESS_LEVEL, DEFAULT_BRIGHTNESS_LEVEL)),
            ),
        )
        self._last_brightness_level_reset_date: str | None = _reset_boundary_date(dt_util.now())
        self._brightness_offset_pct: float = float(
            self._get_setting(CONF_BRIGHTNESS_OFFSET_PCT, DEFAULT_BRIGHTNESS_OFFSET_PCT)
        )
        self._color_temp_offset_kelvin: int = int(
            self._get_setting(CONF_COLOR_TEMP_OFFSET_KELVIN, DEFAULT_COLOR_TEMP_OFFSET_KELVIN)
        )
        self._pv_weight_pct: float = float(
            self._get_setting(CONF_PV_WEIGHT_PCT, DEFAULT_PV_WEIGHT_PCT)
        )
        self._manual_override_timeout_min: int = int(
            self._get_setting(CONF_MANUAL_OVERRIDE_TIMEOUT_MIN, DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN)
        )

        # Per-light runtime control records
        self._light_records: dict[str, LightControlRecord] = {}
        self._unsub_state_listener: Any = None
        self._unsub_daily_reset_listener: Any = None

        # Cached hourly forecast
        self._cached_forecast: tuple[ForecastPoint, ...] = ()
        self._forecast_fetched_at: datetime | None = None

        # Recent actions log for diagnostics
        self.last_actions: list[str] = []

    def _get_setting(self, key: str, default: Any = None) -> Any:
        if key in self.entry.options:
            return self.entry.options[key]
        if key in self.entry.data:
            return self.entry.data[key]
        return default

    @property
    def instance_name(self) -> str:
        return str(self._get_setting(CONF_NAME, DEFAULT_NAME))

    @property
    def target_lights(self) -> list[str]:
        raw = self._get_setting(CONF_TARGET_LIGHTS, [])
        if isinstance(raw, str):
            return [raw] if raw else []
        return [str(e) for e in (raw or []) if e]

    @property
    def weather_entity(self) -> str | None:
        val = self._get_setting(CONF_WEATHER_ENTITY)
        return str(val) if val else None

    @property
    def pv_power_sensor(self) -> str | None:
        val = self._get_setting(CONF_PV_POWER_SENSOR)
        return str(val) if val else None

    @property
    def sun_entity(self) -> str:
        return str(self._get_setting(CONF_SUN_ENTITY, DEFAULT_SUN_ENTITY) or DEFAULT_SUN_ENTITY)

    @property
    def automation_enabled(self) -> bool:
        return self._automation_enabled

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @property
    def adapt_on_turn_on(self) -> bool:
        return self._adapt_on_turn_on

    @property
    def night_mode_enabled(self) -> bool:
        return self._night_mode_enabled

    @property
    def brightness_level(self) -> int:
        return self._brightness_level

    @property
    def brightness_offset_pct(self) -> float:
        return self._brightness_offset_pct

    @property
    def color_temp_offset_kelvin(self) -> int:
        return self._color_temp_offset_kelvin

    @property
    def pv_weight_pct(self) -> float:
        return self._pv_weight_pct

    @property
    def manual_override_timeout_min(self) -> int:
        return self._manual_override_timeout_min

    @property
    def overridden_lights(self) -> list[str]:
        return [
            entity_id
            for entity_id in self.target_lights
            if (rec := self._light_records.get(entity_id)) is not None and rec.manual_override_active
        ]

    def _record_for(self, entity_id: str) -> LightControlRecord:
        if entity_id not in self._light_records:
            self._light_records[entity_id] = LightControlRecord()
        return self._light_records[entity_id]

    def build_config(self) -> LightingConfig:
        """Assemble the immutable LightingConfig from entry settings and live controls."""
        return LightingConfig(
            pv_peak_kw=float(self._get_setting(CONF_PV_PEAK_KW, DEFAULT_PV_PEAK_KW)),
            sunny_day_brightness_pct=float(
                self._get_setting(CONF_SUNNY_DAY_BRIGHTNESS_PCT, DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT)
            ),
            overcast_day_brightness_pct=float(
                self._get_setting(CONF_OVERCAST_DAY_BRIGHTNESS_PCT, DEFAULT_OVERCAST_DAY_BRIGHTNESS_PCT)
            ),
            evening_brightness_pct=float(
                self._get_setting(CONF_EVENING_BRIGHTNESS_PCT, DEFAULT_EVENING_BRIGHTNESS_PCT)
            ),
            night_brightness_pct=float(
                self._get_setting(CONF_NIGHT_BRIGHTNESS_PCT, DEFAULT_NIGHT_BRIGHTNESS_PCT)
            ),
            sunny_day_kelvin=int(self._get_setting(CONF_SUNNY_DAY_KELVIN, DEFAULT_SUNNY_DAY_KELVIN)),
            overcast_day_kelvin=int(
                self._get_setting(CONF_OVERCAST_DAY_KELVIN, DEFAULT_OVERCAST_DAY_KELVIN)
            ),
            evening_kelvin=int(self._get_setting(CONF_EVENING_KELVIN, DEFAULT_EVENING_KELVIN)),
            night_kelvin=int(self._get_setting(CONF_NIGHT_KELVIN, DEFAULT_NIGHT_KELVIN)),
            min_brightness_pct=float(
                self._get_setting(CONF_MIN_BRIGHTNESS_PCT, DEFAULT_MIN_BRIGHTNESS_PCT)
            ),
            max_brightness_pct=float(
                self._get_setting(CONF_MAX_BRIGHTNESS_PCT, DEFAULT_MAX_BRIGHTNESS_PCT)
            ),
            pv_weight_pct=self._pv_weight_pct,
            forecast_lookahead_hours=float(
                self._get_setting(CONF_FORECAST_LOOKAHEAD_HOURS, DEFAULT_FORECAST_LOOKAHEAD_HOURS)
            ),
            smoothing_alpha=float(self._get_setting(CONF_SMOOTHING_ALPHA, DEFAULT_SMOOTHING_ALPHA)),
            pv_peak_elevation_deg=float(
                self._get_setting(CONF_PV_PEAK_ELEVATION_DEG, DEFAULT_PV_PEAK_ELEVATION_DEG)
            ),
            full_day_elevation_deg=float(
                self._get_setting(CONF_FULL_DAY_ELEVATION_DEG, DEFAULT_FULL_DAY_ELEVATION_DEG)
            ),
            transition_seconds=float(
                self._get_setting(CONF_TRANSITION_SECONDS, DEFAULT_TRANSITION_SECONDS)
            ),
            turn_on_transition_seconds=float(
                self._get_setting(CONF_TURN_ON_TRANSITION_SECONDS, DEFAULT_TURN_ON_TRANSITION_SECONDS)
            ),
            manual_override_timeout_min=self._manual_override_timeout_min,
            brightness_tolerance=int(
                self._get_setting(CONF_BRIGHTNESS_TOLERANCE, DEFAULT_BRIGHTNESS_TOLERANCE)
            ),
            kelvin_tolerance=int(self._get_setting(CONF_KELVIN_TOLERANCE, DEFAULT_KELVIN_TOLERANCE)),
            min_brightness_step=int(
                self._get_setting(CONF_MIN_BRIGHTNESS_STEP, DEFAULT_MIN_BRIGHTNESS_STEP)
            ),
            min_kelvin_step=int(self._get_setting(CONF_MIN_KELVIN_STEP, DEFAULT_MIN_KELVIN_STEP)),
            adapt_on_turn_on=self._adapt_on_turn_on,
            respect_color_scenes=bool(
                self._get_setting(CONF_RESPECT_COLOR_SCENES, DEFAULT_RESPECT_COLOR_SCENES)
            ),
            evening_schedule_enabled=bool(
                self._get_setting(
                    CONF_EVENING_SCHEDULE_ENABLED, DEFAULT_EVENING_SCHEDULE_ENABLED
                )
            ),
            evening_start=parse_hhmm(
                self._get_setting(CONF_EVENING_START, DEFAULT_EVENING_START)
            ),
            evening_ramp_minutes=int(
                self._get_setting(CONF_EVENING_RAMP_MINUTES, DEFAULT_EVENING_RAMP_MINUTES)
            ),
            night_mode_enabled=self._night_mode_enabled,
            night_start=parse_hhmm(self._get_setting(CONF_NIGHT_START, DEFAULT_NIGHT_START)),
            night_end=parse_hhmm(self._get_setting(CONF_NIGHT_END, DEFAULT_NIGHT_END)),
            night_ramp_minutes=int(
                self._get_setting(CONF_NIGHT_RAMP_MINUTES, DEFAULT_NIGHT_RAMP_MINUTES)
            ),
            brightness_level=self._brightness_level,
            brightness_offset_pct=self._brightness_offset_pct,
            color_temp_offset_kelvin=self._color_temp_offset_kelvin,
        )

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    async def async_load_persisted_state(self) -> None:
        """Restore live toggles, offsets, and EMA state from HA storage."""
        stored = await self._store.async_load()
        if not isinstance(stored, dict):
            return

        if "automation_enabled" in stored:
            self._automation_enabled = bool(stored["automation_enabled"])
        if "dry_run" in stored:
            self._dry_run = bool(stored["dry_run"])
        if "adapt_on_turn_on" in stored:
            self._adapt_on_turn_on = bool(stored["adapt_on_turn_on"])
        if "night_mode_enabled" in stored:
            self._night_mode_enabled = bool(stored["night_mode_enabled"])
        if "brightness_level" in stored:
            self._brightness_level = max(
                MIN_BRIGHTNESS_LEVEL,
                min(MAX_BRIGHTNESS_LEVEL, int(stored["brightness_level"])),
            )
        if "last_brightness_level_reset_date" in stored and stored["last_brightness_level_reset_date"]:
            self._last_brightness_level_reset_date = str(stored["last_brightness_level_reset_date"])
        if "brightness_offset_pct" in stored:
            self._brightness_offset_pct = float(stored["brightness_offset_pct"])
        if "color_temp_offset_kelvin" in stored:
            self._color_temp_offset_kelvin = int(stored["color_temp_offset_kelvin"])
        if "pv_weight_pct" in stored:
            self._pv_weight_pct = float(stored["pv_weight_pct"])
        if "manual_override_timeout_min" in stored:
            self._manual_override_timeout_min = int(stored["manual_override_timeout_min"])

        self.engine.restore_state(
            smoothed_sky_clarity=stored.get("smoothed_sky_clarity"),
            last_daylight_factor=float(stored.get("last_daylight_factor", 0.0)),
        )
        self._maybe_reset_brightness_level_for_3am(dt_util.now())

    async def _async_save_persisted_state(self) -> None:
        await self._store.async_save(
            {
                "automation_enabled": self._automation_enabled,
                "dry_run": self._dry_run,
                "adapt_on_turn_on": self._adapt_on_turn_on,
                "night_mode_enabled": self._night_mode_enabled,
                "brightness_level": self._brightness_level,
                "last_brightness_level_reset_date": self._last_brightness_level_reset_date,
                "brightness_offset_pct": self._brightness_offset_pct,
                "color_temp_offset_kelvin": self._color_temp_offset_kelvin,
                "pv_weight_pct": self._pv_weight_pct,
                "manual_override_timeout_min": self._manual_override_timeout_min,
                "smoothed_sky_clarity": self.engine.smoothed_sky_clarity,
                "last_daylight_factor": self.engine.last_daylight_factor,
            }
        )

    # ------------------------------------------------------------------
    # Live runtime control setters (switches, numbers, buttons, services)
    # ------------------------------------------------------------------

    async def async_set_automation_enabled(self, enabled: bool) -> None:
        self._automation_enabled = bool(enabled)
        await self._async_save_persisted_state()
        await self.async_request_refresh()

    async def async_set_dry_run(self, dry_run: bool) -> None:
        self._dry_run = bool(dry_run)
        await self._async_save_persisted_state()
        await self.async_request_refresh()

    async def async_set_adapt_on_turn_on(self, enabled: bool) -> None:
        self._adapt_on_turn_on = bool(enabled)
        await self._async_save_persisted_state()
        self.async_set_updated_data(self.data)

    async def async_set_night_mode_enabled(self, enabled: bool) -> None:
        self._night_mode_enabled = bool(enabled)
        await self._async_save_persisted_state()
        await self.async_request_refresh()

    async def async_set_brightness_level(self, level: int) -> None:
        clamped = max(MIN_BRIGHTNESS_LEVEL, min(MAX_BRIGHTNESS_LEVEL, int(round(level))))
        self._brightness_level = clamped
        self._last_brightness_level_reset_date = _reset_boundary_date(dt_util.now())
        await self._async_save_persisted_state()
        await self.async_force_apply(transition_override=0.0, clear_overrides=True)

    async def async_set_brightness_offset(self, offset_pct: float) -> None:
        self._brightness_offset_pct = max(-30.0, min(30.0, float(offset_pct)))
        await self._async_save_persisted_state()
        await self.async_force_apply(transition_override=0.0, clear_overrides=True)

    async def async_set_color_temp_offset(self, offset_kelvin: int) -> None:
        self._color_temp_offset_kelvin = max(-1000, min(1000, int(offset_kelvin)))
        await self._async_save_persisted_state()
        await self.async_force_apply(transition_override=0.0, clear_overrides=True)

    async def async_set_pv_weight(self, weight_pct: float) -> None:
        self._pv_weight_pct = max(0.0, min(100.0, float(weight_pct)))
        await self._async_save_persisted_state()
        await self.async_request_refresh()

    async def async_set_manual_override_timeout(self, minutes: int) -> None:
        self._manual_override_timeout_min = max(0, min(480, int(minutes)))
        await self._async_save_persisted_state()
        self.async_set_updated_data(self.data)

    async def async_reset_override(self, entity_id: str | None = None) -> None:
        """Clear manual override for one light (or all lights) and immediately re-adapt."""
        targets = [entity_id] if entity_id else list(self.target_lights)
        for light_id in targets:
            if light_id in self._light_records:
                self._light_records[light_id].clear_override()
        await self.async_force_apply(transition_override=self.build_config().turn_on_transition_seconds)

    async def async_pause_light(self, entity_id: str, minutes: int | None = None) -> None:
        """Explicitly pause auto-control for a managed light."""
        if entity_id not in self.target_lights:
            return
        now = dt_util.now()
        rec = self._record_for(entity_id)
        rec.manual_override_active = True
        rec.manual_override_at = now
        rec.manual_override_reason = "service_pause"
        timeout = minutes if minutes is not None else self._manual_override_timeout_min
        rec.manual_override_until = (
            now + timedelta(minutes=timeout) if timeout and timeout > 0 else None
        )
        if self.data is not None:
            self.async_set_updated_data(self.data)

    async def async_force_apply(
        self,
        transition_override: float | None = 0.0,
        *,
        clear_overrides: bool = False,
    ) -> None:
        """Force immediate re-evaluation and apply to all active managed lights."""
        if clear_overrides:
            for light_id in self.target_lights:
                if light_id in self._light_records:
                    self._light_records[light_id].clear_override()
        decision = await self._async_evaluate_and_dispatch(
            force_commands=True,
            transition_override=transition_override,
        )
        self.async_set_updated_data(decision)

    # ------------------------------------------------------------------
    # State listeners for instant Hue turn-on adaptation & override detection
    # ------------------------------------------------------------------

    def async_start_listeners(self) -> None:
        """Subscribe to managed light state changes and the daily 03:00 brightness reset."""
        self.async_stop_listeners()
        lights = self.target_lights
        if lights:
            self._unsub_state_listener = async_track_state_change_event(
                self.hass,
                lights,
                self._async_handle_light_state_change,
            )
        self._unsub_daily_reset_listener = async_track_time_change(
            self.hass,
            self._async_handle_daily_3am_reset,
            hour=BRIGHTNESS_LEVEL_RESET_HOUR,
            minute=0,
            second=0,
        )

    def async_stop_listeners(self) -> None:
        """Unsubscribe from managed light state changes and scheduled timers."""
        if self._unsub_state_listener is not None:
            self._unsub_state_listener()
            self._unsub_state_listener = None
        if self._unsub_daily_reset_listener is not None:
            self._unsub_daily_reset_listener()
            self._unsub_daily_reset_listener = None

    @callback
    def _async_handle_daily_3am_reset(self, _now: datetime) -> None:
        """Reset brightness level multiplier back to 1 every morning at 03:00 local time."""
        local_now = dt_util.now()
        if self._maybe_reset_brightness_level_for_3am(local_now):
            self.hass.async_create_task(self.async_force_apply())

    def _maybe_reset_brightness_level_for_3am(self, now: datetime) -> bool:
        """Ensure brightness_level resets to 1 once a new 03:00 local day boundary is crossed."""
        current_boundary = _reset_boundary_date(now)
        if self._last_brightness_level_reset_date is None:
            self._last_brightness_level_reset_date = current_boundary
            return False
        if current_boundary == self._last_brightness_level_reset_date:
            return False

        self._last_brightness_level_reset_date = current_boundary
        if self._brightness_level != DEFAULT_BRIGHTNESS_LEVEL:
            prev = self._brightness_level
            self._brightness_level = DEFAULT_BRIGHTNESS_LEVEL
            self._record_action(
                f"Daily 03:00 reset: brightness level {prev} -> {DEFAULT_BRIGHTNESS_LEVEL} (1.00x)"
            )
            _LOGGER.info(
                "Smart Weather Lighting daily 03:00 reset: brightness level %s -> %s",
                prev,
                DEFAULT_BRIGHTNESS_LEVEL,
            )
            return True
        return False

    @callback
    def _async_handle_light_state_change(self, event: Event) -> None:
        """Handle real-time state changes on managed Hue lights."""
        entity_id = event.data.get("entity_id")
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if not entity_id or new_state is None:
            return

        old_val = old_state.state if old_state is not None else None
        new_val = new_state.state
        now = dt_util.now()
        rec = self._record_for(entity_id)

        # Light turned OFF -> clear override & applied history so next turn-on adapts fresh
        if new_val != "on":
            if rec.manual_override_active or rec.has_been_adapted:
                rec.clear_for_off()
                if self.data is not None:
                    self.async_set_updated_data(self.data)
            return

        # Light transitioned OFF -> ON: immediately adapt if enabled!
        if old_val != "on" and new_val == "on":
            rec.clear_for_off()
            if self._automation_enabled and self._adapt_on_turn_on:
                self.hass.async_create_task(self._async_adapt_single_light_on_turn_on(entity_id))
            elif self.data is not None:
                self.async_set_updated_data(self.data)
            return

        # Light stayed ON and attributes changed -> check for manual user adjustment
        if old_val == "on" and new_val == "on":
            config = self.build_config()
            if self._check_manual_override(entity_id, new_state, now, config) and self.data is not None:
                self.async_set_updated_data(self.data)

    async def _async_adapt_single_light_on_turn_on(self, entity_id: str) -> None:
        """Immediately apply current target brightness/color temp to a newly turned-on light."""
        config = self.build_config()
        now = dt_util.now()

        # Ensure we have a fresh target decision
        decision = self.data
        if decision is None:
            decision = await self._async_evaluate_and_dispatch(force_commands=False)
            self.async_set_updated_data(decision)
            return

        light_state = self._read_light_state(entity_id, now, config)
        if light_state is None or not light_state.is_on or light_state.manual_override:
            return

        cmd = self.engine._plan_light_command(
            light=light_state,
            target_brightness_255=decision.target_brightness_255,
            target_kelvin=decision.target_color_temp_kelvin,
            config=config,
            force=True,
            transition_override=config.turn_on_transition_seconds,
            phase=decision.phase,
        )
        if cmd is not None:
            await self._async_dispatch_command(cmd, now)
            # Notify HA entities immediately without advancing the 1-minute EMA filter
            self.async_set_updated_data(decision)

    # ------------------------------------------------------------------
    # Periodic 1-minute Coordinator Update
    # ------------------------------------------------------------------

    async def _async_update_data(self) -> LightingDecision:
        return await self._async_evaluate_and_dispatch(force_commands=False)

    async def _async_evaluate_and_dispatch(
        self,
        *,
        force_commands: bool = False,
        transition_override: float | None = None,
    ) -> LightingDecision:
        now = dt_util.now()
        self._maybe_reset_brightness_level_for_3am(now)
        config = self.build_config()

        sun_elev, sun_rising = self._read_sun_state()
        pv_kw = self._read_pv_power_kw()
        weather_cond, cloud_pct = self._read_weather_state()
        forecast_points = await self._async_get_hourly_forecast(now)

        lights: list[LightState] = []
        for entity_id in self.target_lights:
            ls = self._read_light_state(entity_id, now, config)
            if ls is not None:
                lights.append(ls)

        snapshot = LightingSnapshot(
            now=now,
            sun_elevation_deg=sun_elev,
            sun_rising=sun_rising,
            pv_power_kw=pv_kw,
            weather_condition=weather_cond,
            weather_cloud_coverage_pct=cloud_pct,
            forecast_points=forecast_points,
            lights=tuple(lights),
        )

        decision = self.engine.evaluate(
            snapshot,
            config,
            force_commands=force_commands,
            transition_override=transition_override,
        )

        if self._automation_enabled:
            for cmd in decision.commands:
                await self._async_dispatch_command(cmd, now)

        await self._async_save_persisted_state()
        return decision

    # ------------------------------------------------------------------
    # Sensor & Weather Readers
    # ------------------------------------------------------------------

    def _read_sun_state(self) -> tuple[float | None, bool | None]:
        state = self.hass.states.get(self.sun_entity)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None, None
        elev = _safe_float(state.attributes.get("elevation"))
        rising = state.attributes.get("rising")
        return elev, (bool(rising) if rising is not None else None)

    def _read_pv_power_kw(self) -> float | None:
        entity_id = self.pv_power_sensor
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        val = _safe_float(state.state)
        if val is None:
            return None

        unit = str(state.attributes.get("unit_of_measurement", "")).strip().lower()
        if unit in ("w", "watt", "watts"):
            val = val / 1000.0
        elif unit in ("mw", "megawatt", "megawatts"):
            val = val * 1000.0
        elif unit in ("kw", "kilowatt", "kilowatts"):
            pass
        elif abs(val) > 50.0:
            # Heuristic: missing unit and large number -> likely Watts
            val = val / 1000.0

        return max(0.0, val)

    def _read_weather_state(self) -> tuple[str | None, float | None]:
        entity_id = self.weather_entity
        if not entity_id:
            return None, None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None, None
        condition = str(state.state).strip().lower() if state.state else None
        cloud = _safe_float(
            state.attributes.get("cloud_coverage", state.attributes.get("clouds"))
        )
        return condition, cloud

    async def _async_get_hourly_forecast(self, now: datetime) -> tuple[ForecastPoint, ...]:
        entity_id = self.weather_entity
        if not entity_id:
            return ()

        if (
            self._forecast_fetched_at is not None
            and (now - self._forecast_fetched_at) < timedelta(minutes=WEATHER_FORECAST_CACHE_MINUTES)
        ):
            return self._cached_forecast

        raw_items: list[dict[str, Any]] = []
        try:
            response = await self.hass.services.async_call(
                "weather",
                "get_forecasts",
                {"entity_id": entity_id, "type": "hourly"},
                blocking=True,
                return_response=True,
            )
            if isinstance(response, dict):
                entity_resp = response.get(entity_id)
                if isinstance(entity_resp, dict) and isinstance(entity_resp.get("forecast"), list):
                    raw_items = entity_resp["forecast"]
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Hourly weather.get_forecasts failed for %s: %s", entity_id, err)

        # Fallback to legacy attributes.forecast on older weather integrations
        if not raw_items:
            state = self.hass.states.get(entity_id)
            if state is not None and isinstance(state.attributes.get("forecast"), list):
                raw_items = state.attributes["forecast"]

        parsed: list[ForecastPoint] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            ts = _parse_forecast_dt(item.get("datetime"))
            if ts is None:
                continue
            cond = item.get("condition")
            cloud = _safe_float(item.get("cloud_coverage", item.get("clouds")))
            precip_prob = _safe_float(item.get("precipitation_probability"))
            parsed.append(
                ForecastPoint(
                    timestamp=ts,
                    condition=str(cond).strip().lower() if cond else None,
                    cloud_coverage_pct=cloud,
                    precipitation_probability_pct=precip_prob,
                )
            )

        self._cached_forecast = tuple(parsed)
        self._forecast_fetched_at = now
        return self._cached_forecast

    # ------------------------------------------------------------------
    # Hue Light Inspection & Manual Override Detection
    # ------------------------------------------------------------------

    def _read_light_state(
        self,
        entity_id: str,
        now: datetime,
        config: LightingConfig,
    ) -> LightState | None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None

        rec = self._record_for(entity_id)
        is_on = state.state == "on"

        if not is_on:
            rec.clear_for_off()
            return LightState(entity_id=entity_id, is_on=False)

        # Check manual override expiry or drift
        self._check_manual_override(entity_id, state, now, config)

        attrs = state.attributes
        brightness = _safe_int(attrs.get("brightness"))
        kelvin = _extract_kelvin(attrs)
        min_k, max_k = _extract_kelvin_bounds(attrs)
        supports_brightness, supports_color_temp = _extract_capabilities(attrs)
        color_mode = str(attrs.get("color_mode")).lower() if attrs.get("color_mode") else None
        hs_sat = _extract_hs_saturation(attrs)

        return LightState(
            entity_id=entity_id,
            is_on=True,
            brightness=brightness,
            color_temp_kelvin=kelvin,
            min_color_temp_kelvin=min_k,
            max_color_temp_kelvin=max_k,
            supports_brightness=supports_brightness,
            supports_color_temp=supports_color_temp,
            color_mode=color_mode,
            hs_saturation=hs_sat,
            has_been_adapted=rec.has_been_adapted,
            manual_override=rec.manual_override_active,
        )

    def _check_manual_override(
        self,
        entity_id: str,
        state: Any,
        now: datetime,
        config: LightingConfig,
    ) -> bool:
        """Detect manual user changes to a Hue light or clear an expired timeout.

        Returns True if a new manual override was just detected.
        """
        rec = self._record_for(entity_id)

        # If currently overridden, check whether an optional timeout has expired
        if rec.manual_override_active:
            if rec.manual_override_until is not None and now >= rec.manual_override_until:
                _LOGGER.debug("Manual override timeout expired for %s; resuming auto-control", entity_id)
                rec.clear_override()
            return False

        # Never flag override if we haven't adapted this light yet or we are in transition grace
        if not rec.has_been_adapted:
            return False
        if rec.grace_until is not None and now < rec.grace_until:
            return False

        attrs = state.attributes
        actual_brightness = _safe_int(attrs.get("brightness"))
        actual_kelvin = _extract_kelvin(attrs)
        color_mode = str(attrs.get("color_mode")).lower() if attrs.get("color_mode") else None
        hs_color = _extract_hs_color(attrs)

        override_reason: str | None = None

        if (
            rec.last_applied_brightness is not None
            and actual_brightness is not None
            and abs(actual_brightness - rec.last_applied_brightness) > config.brightness_tolerance
        ):
            override_reason = (
                f"manual_brightness_change ({actual_brightness} vs {rec.last_applied_brightness})"
            )
        elif (
            config.respect_color_scenes
            and rec.last_applied_kelvin is not None
            and _is_genuine_color_scene(color_mode, hs_color, rec.last_applied_kelvin)
        ):
            hue, sat = hs_color if hs_color is not None else (0.0, 0.0)
            override_reason = f"manual_color_scene ({color_mode}, hue={hue:.0f}°, sat={sat:.0f}%)"
        elif (
            rec.last_applied_kelvin is not None
            and actual_kelvin is not None
            and color_mode in (None, "color_temp")
            and abs(actual_kelvin - rec.last_applied_kelvin) > config.kelvin_tolerance
        ):
            override_reason = (
                f"manual_color_temp_change ({actual_kelvin}K vs {rec.last_applied_kelvin}K)"
            )

        if override_reason is None:
            return False

        rec.manual_override_active = True
        rec.manual_override_at = now
        rec.manual_override_reason = override_reason
        if config.manual_override_timeout_min > 0:
            rec.manual_override_until = now + timedelta(minutes=config.manual_override_timeout_min)
        else:
            rec.manual_override_until = None

        self._record_action(f"Paused {entity_id}: {override_reason}")
        _LOGGER.info("Smart Weather Lighting paused %s due to %s", entity_id, override_reason)
        return True

    # ------------------------------------------------------------------
    # Safe Hue Light Dispatch
    # ------------------------------------------------------------------

    async def _async_dispatch_command(self, cmd: LightCommand, now: datetime) -> None:
        """Send light.turn_on safely (never turning on a light that is off)."""
        current_state = self.hass.states.get(cmd.entity_id)
        if current_state is None or current_state.state != "on":
            return

        service_data: dict[str, Any] = {"entity_id": cmd.entity_id}
        if cmd.brightness is not None:
            service_data["brightness"] = cmd.brightness
        if cmd.color_temp_kelvin is not None:
            service_data["color_temp_kelvin"] = cmd.color_temp_kelvin
        service_data["transition"] = 0 if cmd.transition_seconds <= 0 else round(cmd.transition_seconds, 1)

        if self._dry_run:
            self._record_action(
                f"[DRY RUN] {cmd.entity_id}: brightness={cmd.brightness}, "
                f"kelvin={cmd.color_temp_kelvin}, transition={cmd.transition_seconds:.1f}s"
            )
            return

        rec = self._record_for(cmd.entity_id)
        rec.has_been_adapted = True
        rec.last_applied_brightness = cmd.brightness
        rec.last_applied_kelvin = cmd.color_temp_kelvin
        rec.last_command_at = now
        rec.grace_until = now + timedelta(
            seconds=cmd.transition_seconds + OVERRIDE_GRACE_BUFFER_SECONDS
        )

        try:
            await self.hass.services.async_call(
                "light",
                "turn_on",
                service_data,
                blocking=True,
            )
            self._record_action(
                f"Updated {cmd.entity_id}: brightness={cmd.brightness}, "
                f"kelvin={cmd.color_temp_kelvin}, transition={cmd.transition_seconds:.1f}s"
            )
        except Exception as err:  # noqa: BLE001
            # Some mixed Hue groups reject color_temp_kelvin; retry brightness-only so they still update
            if cmd.brightness is not None and "color_temp_kelvin" in service_data:
                fallback_data = {
                    "entity_id": cmd.entity_id,
                    "brightness": cmd.brightness,
                    "transition": service_data["transition"],
                }
                try:
                    await self.hass.services.async_call(
                        "light",
                        "turn_on",
                        fallback_data,
                        blocking=True,
                    )
                    rec.last_applied_kelvin = None
                    self._record_action(
                        f"Updated {cmd.entity_id} (brightness fallback): "
                        f"brightness={cmd.brightness}, transition={cmd.transition_seconds:.1f}s"
                    )
                    return
                except Exception as fallback_err:  # noqa: BLE001
                    _LOGGER.warning(
                        "Failed to update light %s (including brightness fallback): %s",
                        cmd.entity_id,
                        fallback_err,
                    )
                    return
            _LOGGER.warning("Failed to update light %s: %s", cmd.entity_id, err)

    def _record_action(self, message: str) -> None:
        ts = dt_util.now().strftime("%H:%M:%S")
        self.last_actions.append(f"{ts} {message}")
        if len(self.last_actions) > 20:
            self.last_actions = self.last_actions[-20:]


# ------------------------------------------------------------------
# Pure helper functions for HA attribute normalization
# ------------------------------------------------------------------


def _reset_boundary_date(now: datetime) -> str:
    """Return the YYYY-MM-DD date of the most recent 03:00 local boundary."""
    if now.hour >= BRIGHTNESS_LEVEL_RESET_HOUR:
        return now.date().isoformat()
    return (now.date() - timedelta(days=1)).isoformat()


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    val = _safe_float(value)
    return round(val) if val is not None else None


def _parse_forecast_dt(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(text)
        except ValueError:
            return None
    return None


def _extract_kelvin(attrs: dict[str, Any]) -> int | None:
    kelvin = _safe_int(attrs.get("color_temp_kelvin"))
    if kelvin is not None and kelvin > 0:
        return kelvin
    mireds = _safe_float(attrs.get("color_temp"))
    if mireds is not None and mireds > 0:
        return round(1_000_000.0 / mireds)
    return None


def _extract_kelvin_bounds(attrs: dict[str, Any]) -> tuple[int, int]:
    min_k = _safe_int(attrs.get("min_color_temp_kelvin"))
    max_k = _safe_int(attrs.get("max_color_temp_kelvin"))
    if min_k is None:
        max_mireds = _safe_float(attrs.get("max_mireds"))
        min_k = round(1_000_000.0 / max_mireds) if max_mireds and max_mireds > 0 else 2000
    if max_k is None:
        min_mireds = _safe_float(attrs.get("min_mireds"))
        max_k = round(1_000_000.0 / min_mireds) if min_mireds and min_mireds > 0 else 6500
    if min_k > max_k:
        min_k, max_k = max_k, min_k
    return min_k, max_k


def _extract_capabilities(attrs: dict[str, Any]) -> tuple[bool, bool]:
    modes_raw = attrs.get("supported_color_modes")
    if isinstance(modes_raw, (list, tuple, set)) and modes_raw:
        modes = {str(m).lower() for m in modes_raw}
        supports_brightness = bool(modes & _BRIGHTNESS_CAPABLE_MODES)
        supports_color_temp = "color_temp" in modes
        return supports_brightness, supports_color_temp

    # Fallback when supported_color_modes is absent (e.g. minimal templates/groups)
    supports_brightness = True
    supports_color_temp = any(
        attrs.get(k) is not None
        for k in ("color_temp_kelvin", "color_temp", "min_color_temp_kelvin", "max_color_temp_kelvin")
    )
    return supports_brightness, supports_color_temp


def _extract_hs_color(attrs: dict[str, Any]) -> tuple[float, float] | None:
    hs = attrs.get("hs_color")
    if isinstance(hs, (list, tuple)) and len(hs) >= 2:
        hue = _safe_float(hs[0])
        sat = _safe_float(hs[1])
        if hue is not None and sat is not None:
            return hue, sat
    return None


def _extract_hs_saturation(attrs: dict[str, Any]) -> float | None:
    hs = _extract_hs_color(attrs)
    return hs[1] if hs is not None else None


def _is_genuine_color_scene(
    color_mode: str | None,
    hs_color: tuple[float, float] | None,
    last_applied_kelvin: int | None,
) -> bool:
    """Return True only for genuinely colorful Hue scenes, not warm-white reported in xy mode.

    Hue Room/Zone groups and some Color Ambiance bulbs report color_mode='xy' with
    amber HS coordinates (hue ~20-45 deg, sat ~65-90%) when displaying warm white
    (2000K-3200K). Ignoring the white Planckian locus prevents false manual overrides.
    """
    if color_mode not in _COLOR_SCENE_MODES or hs_color is None:
        return False

    hue, sat = hs_color
    if sat <= 25.0:
        return False

    # Warm white sits along hue 15..52 deg; expected saturation rises as Kelvin drops
    if 15.0 <= hue <= 52.0:
        kelvin = last_applied_kelvin if last_applied_kelvin is not None else 2700
        # ~92% sat at 1800K down to ~30% sat at 4500K
        max_white_sat = max(28.0, min(94.0, 92.0 - (kelvin - 1800.0) * 0.023))
        if sat <= max_white_sat + 8.0:
            return False

    return True
