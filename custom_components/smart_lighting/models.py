"""Pure-Python data models for Smart Weather Lighting."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any

from .const import (
    DEFAULT_ADAPT_ON_TURN_ON,
    DEFAULT_BRIGHTNESS_LEVEL,
    DEFAULT_BRIGHTNESS_OFFSET_PCT,
    DEFAULT_BRIGHTNESS_TOLERANCE,
    DEFAULT_COLOR_TEMP_OFFSET_KELVIN,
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
    DEFAULT_SMOOTHING_ALPHA,
    DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT,
    DEFAULT_SUNNY_DAY_KELVIN,
    DEFAULT_TRANSITION_SECONDS,
    DEFAULT_TURN_ON_TRANSITION_SECONDS,
    LightingPhase,
)


def parse_hhmm(value: str | time) -> time:
    """Parse an HH:MM or HH:MM:SS string (or time) into a datetime.time object."""
    if isinstance(value, time):
        return value
    parts = [int(p) for p in str(value).strip().split(":")]
    if len(parts) >= 2:
        return time(hour=parts[0] % 24, minute=parts[1] % 60, second=parts[2] % 60 if len(parts) > 2 else 0)
    raise ValueError(f"Invalid HH:MM time value: {value!r}")


@dataclass(frozen=True)
class ForecastPoint:
    """A single hourly forecast sample from Home Assistant's weather entity."""

    timestamp: datetime
    condition: str | None = None
    cloud_coverage_pct: float | None = None
    precipitation_probability_pct: float | None = None


@dataclass(frozen=True)
class LightState:
    """Normalized state of a single managed Hue/HA light entity."""

    entity_id: str
    is_on: bool
    brightness: int | None = None  # 0..255
    color_temp_kelvin: int | None = None
    min_color_temp_kelvin: int = 2000
    max_color_temp_kelvin: int = 6500
    supports_brightness: bool = True
    supports_color_temp: bool = True
    color_mode: str | None = None
    hs_saturation: float | None = None
    has_been_adapted: bool = False
    manual_override: bool = False


@dataclass(frozen=True)
class LightingConfig:
    """User-configurable parameters for the adaptive lighting engine."""

    pv_peak_kw: float = DEFAULT_PV_PEAK_KW
    sunny_day_brightness_pct: float = DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT
    overcast_day_brightness_pct: float = DEFAULT_OVERCAST_DAY_BRIGHTNESS_PCT
    evening_brightness_pct: float = DEFAULT_EVENING_BRIGHTNESS_PCT
    night_brightness_pct: float = DEFAULT_NIGHT_BRIGHTNESS_PCT

    sunny_day_kelvin: int = DEFAULT_SUNNY_DAY_KELVIN
    overcast_day_kelvin: int = DEFAULT_OVERCAST_DAY_KELVIN
    evening_kelvin: int = DEFAULT_EVENING_KELVIN
    night_kelvin: int = DEFAULT_NIGHT_KELVIN

    min_brightness_pct: float = DEFAULT_MIN_BRIGHTNESS_PCT
    max_brightness_pct: float = DEFAULT_MAX_BRIGHTNESS_PCT

    pv_weight_pct: float = DEFAULT_PV_WEIGHT_PCT
    forecast_lookahead_hours: float = DEFAULT_FORECAST_LOOKAHEAD_HOURS
    smoothing_alpha: float = DEFAULT_SMOOTHING_ALPHA
    pv_peak_elevation_deg: float = DEFAULT_PV_PEAK_ELEVATION_DEG
    full_day_elevation_deg: float = DEFAULT_FULL_DAY_ELEVATION_DEG

    transition_seconds: float = DEFAULT_TRANSITION_SECONDS
    turn_on_transition_seconds: float = DEFAULT_TURN_ON_TRANSITION_SECONDS

    manual_override_timeout_min: int = DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN
    brightness_tolerance: int = DEFAULT_BRIGHTNESS_TOLERANCE
    kelvin_tolerance: int = DEFAULT_KELVIN_TOLERANCE
    min_brightness_step: int = DEFAULT_MIN_BRIGHTNESS_STEP
    min_kelvin_step: int = DEFAULT_MIN_KELVIN_STEP
    adapt_on_turn_on: bool = DEFAULT_ADAPT_ON_TURN_ON
    respect_color_scenes: bool = DEFAULT_RESPECT_COLOR_SCENES

    evening_schedule_enabled: bool = DEFAULT_EVENING_SCHEDULE_ENABLED
    evening_start: time = field(default_factory=lambda: parse_hhmm(DEFAULT_EVENING_START))
    evening_ramp_minutes: int = DEFAULT_EVENING_RAMP_MINUTES

    night_mode_enabled: bool = DEFAULT_NIGHT_MODE_ENABLED
    night_start: time = field(default_factory=lambda: parse_hhmm(DEFAULT_NIGHT_START))
    night_end: time = field(default_factory=lambda: parse_hhmm(DEFAULT_NIGHT_END))
    night_ramp_minutes: int = DEFAULT_NIGHT_RAMP_MINUTES

    brightness_level: int = DEFAULT_BRIGHTNESS_LEVEL
    brightness_offset_pct: float = DEFAULT_BRIGHTNESS_OFFSET_PCT
    color_temp_offset_kelvin: int = DEFAULT_COLOR_TEMP_OFFSET_KELVIN


@dataclass(frozen=True)
class LightingSnapshot:
    """All sensory inputs gathered for a single evaluation cycle."""

    now: datetime
    sun_elevation_deg: float | None = None
    sun_rising: bool | None = None
    pv_power_kw: float | None = None
    weather_condition: str | None = None
    weather_cloud_coverage_pct: float | None = None
    forecast_points: tuple[ForecastPoint, ...] = ()
    lights: tuple[LightState, ...] = ()


@dataclass(frozen=True)
class LightCommand:
    """A concrete light.turn_on adjustment planned for a single active light."""

    entity_id: str
    brightness: int | None  # 1..255
    color_temp_kelvin: int | None
    transition_seconds: float
    reason: str


@dataclass(frozen=True)
class LightingDecision:
    """Output of a single lighting engine evaluation."""

    target_brightness_pct: int
    target_brightness_255: int
    target_color_temp_kelvin: int
    phase: LightingPhase
    daylight_factor: float  # 0..1
    night_factor: float  # 0..1
    sky_clarity: float  # 0..1 (smoothed)
    raw_sky_clarity: float  # 0..1 (instantaneous)
    pv_clarity: float | None  # 0..1
    weather_clarity: float | None  # 0..1
    forecast_clarity: float | None  # 0..1
    effective_pv_weight: float  # 0..1
    overcast_boost_active: bool
    commands: tuple[LightCommand, ...] = ()
    reason: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)
