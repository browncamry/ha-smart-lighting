"""Constants and defaults for Smart Weather Lighting."""

from __future__ import annotations

from enum import StrEnum

DOMAIN = "smart_lighting"
NAME = "Smart Weather Lighting"
VERSION = "0.1.0"

PLATFORMS: tuple[str, ...] = ("sensor", "binary_sensor", "switch", "number", "button")

# Config & option keys
CONF_NAME = "name"
CONF_TARGET_LIGHTS = "target_lights"
CONF_WEATHER_ENTITY = "weather_entity"
CONF_PV_POWER_SENSOR = "pv_power_sensor"
CONF_PV_PEAK_KW = "pv_peak_kw"
CONF_SUN_ENTITY = "sun_entity"

# Curve settings
CONF_SUNNY_DAY_BRIGHTNESS_PCT = "sunny_day_brightness_pct"
CONF_OVERCAST_DAY_BRIGHTNESS_PCT = "overcast_day_brightness_pct"
CONF_EVENING_BRIGHTNESS_PCT = "evening_brightness_pct"
CONF_NIGHT_BRIGHTNESS_PCT = "night_brightness_pct"

CONF_SUNNY_DAY_KELVIN = "sunny_day_kelvin"
CONF_OVERCAST_DAY_KELVIN = "overcast_day_kelvin"
CONF_EVENING_KELVIN = "evening_kelvin"
CONF_NIGHT_KELVIN = "night_kelvin"

CONF_MIN_BRIGHTNESS_PCT = "min_brightness_pct"
CONF_MAX_BRIGHTNESS_PCT = "max_brightness_pct"

# Behavior & timing settings
CONF_SCAN_INTERVAL_SECONDS = "scan_interval_seconds"
CONF_TRANSITION_SECONDS = "transition_seconds"
CONF_TURN_ON_TRANSITION_SECONDS = "turn_on_transition_seconds"
CONF_PV_WEIGHT_PCT = "pv_weight_pct"
CONF_FORECAST_LOOKAHEAD_HOURS = "forecast_lookahead_hours"
CONF_SMOOTHING_ALPHA = "smoothing_alpha"
CONF_PV_PEAK_ELEVATION_DEG = "pv_peak_elevation_deg"
CONF_FULL_DAY_ELEVATION_DEG = "full_day_elevation_deg"

# Manual override & Hue tuning
CONF_MANUAL_OVERRIDE_TIMEOUT_MIN = "manual_override_timeout_min"
CONF_BRIGHTNESS_TOLERANCE = "brightness_tolerance"
CONF_KELVIN_TOLERANCE = "kelvin_tolerance"
CONF_MIN_BRIGHTNESS_STEP = "min_brightness_step"
CONF_MIN_KELVIN_STEP = "min_kelvin_step"
CONF_ADAPT_ON_TURN_ON = "adapt_on_turn_on"
CONF_RESPECT_COLOR_SCENES = "respect_color_scenes"

# Evening & late-night time-of-day schedules
CONF_EVENING_SCHEDULE_ENABLED = "evening_schedule_enabled"
CONF_EVENING_START = "evening_start"
CONF_EVENING_RAMP_MINUTES = "evening_ramp_minutes"
CONF_NIGHT_MODE_ENABLED = "night_mode_enabled"
CONF_NIGHT_START = "night_start"
CONF_NIGHT_END = "night_end"
CONF_NIGHT_RAMP_MINUTES = "night_ramp_minutes"

# Runtime controls
CONF_AUTOMATION_ENABLED = "automation_enabled"
CONF_DRY_RUN = "dry_run"
CONF_BRIGHTNESS_OFFSET_PCT = "brightness_offset_pct"
CONF_BRIGHTNESS_LEVEL = "brightness_level"
CONF_COLOR_TEMP_OFFSET_KELVIN = "color_temp_offset_kelvin"

# Defaults
DEFAULT_NAME = "Smart Weather Lighting"
DEFAULT_SUN_ENTITY = "sun.sun"
DEFAULT_PV_PEAK_KW = 6.6

DEFAULT_SUNNY_DAY_BRIGHTNESS_PCT = 40
DEFAULT_OVERCAST_DAY_BRIGHTNESS_PCT = 95
DEFAULT_EVENING_BRIGHTNESS_PCT = 65
DEFAULT_NIGHT_BRIGHTNESS_PCT = 25

DEFAULT_SUNNY_DAY_KELVIN = 5000
DEFAULT_OVERCAST_DAY_KELVIN = 4200
DEFAULT_EVENING_KELVIN = 2400
DEFAULT_NIGHT_KELVIN = 2100

DEFAULT_MIN_BRIGHTNESS_PCT = 5
DEFAULT_MAX_BRIGHTNESS_PCT = 100

DEFAULT_SCAN_INTERVAL_SECONDS = 60
DEFAULT_TRANSITION_SECONDS = 15.0
DEFAULT_TURN_ON_TRANSITION_SECONDS = 1.5
DEFAULT_PV_WEIGHT_PCT = 65
DEFAULT_FORECAST_LOOKAHEAD_HOURS = 2
DEFAULT_SMOOTHING_ALPHA = 0.45
DEFAULT_PV_PEAK_ELEVATION_DEG = 45.0
DEFAULT_FULL_DAY_ELEVATION_DEG = 28.0
DEFAULT_TWILIGHT_ELEVATION_DEG = -6.0

DEFAULT_MANUAL_OVERRIDE_TIMEOUT_MIN = 0  # 0 = stay paused until turned off & back on
DEFAULT_BRIGHTNESS_TOLERANCE = 8  # out of 255 (~3.1%)
DEFAULT_KELVIN_TOLERANCE = 120  # absorbs Hue mired <-> kelvin rounding
DEFAULT_MIN_BRIGHTNESS_STEP = 4  # out of 255 (~1.5%)
DEFAULT_MIN_KELVIN_STEP = 50
DEFAULT_ADAPT_ON_TURN_ON = True
DEFAULT_RESPECT_COLOR_SCENES = True

DEFAULT_EVENING_SCHEDULE_ENABLED = True
DEFAULT_EVENING_START = "18:00"
DEFAULT_EVENING_RAMP_MINUTES = 90
DEFAULT_NIGHT_MODE_ENABLED = True
DEFAULT_NIGHT_START = "22:00"
DEFAULT_NIGHT_END = "06:30"
DEFAULT_NIGHT_RAMP_MINUTES = 30

DEFAULT_AUTOMATION_ENABLED = True
DEFAULT_DRY_RUN = False
DEFAULT_BRIGHTNESS_OFFSET_PCT = 0
DEFAULT_BRIGHTNESS_LEVEL = 1
MIN_BRIGHTNESS_LEVEL = 1
MAX_BRIGHTNESS_LEVEL = 5
BRIGHTNESS_LEVEL_STEP_MULTIPLIER = 0.25  # 1=1.0x, 2=1.25x, 3=1.5x, 4=1.75x, 5=2.0x
BRIGHTNESS_LEVEL_RESET_HOUR = 3
DEFAULT_COLOR_TEMP_OFFSET_KELVIN = 0

WEATHER_FORECAST_CACHE_MINUTES = 5
OVERRIDE_GRACE_BUFFER_SECONDS = 5.0
OVERCAST_BOOST_CLARITY_THRESHOLD = 0.55

# Services
SERVICE_FORCE_EVALUATE = "force_evaluate"
SERVICE_RESET_OVERRIDE = "reset_override"
SERVICE_PAUSE_LIGHT = "pause_light"


class LightingPhase(StrEnum):
    """High-level lighting regime reported as a diagnostic sensor."""

    SUNNY_DAY = "sunny_day"
    PARTLY_CLOUDY_DAY = "partly_cloudy_day"
    OVERCAST_DAY = "overcast_day"
    DAWN = "dawn"
    DUSK = "dusk"
    EVENING = "evening"
    NIGHT = "night"


# Mapping of Home Assistant weather condition strings to clear-sky daylight clarity (0..1)
WEATHER_CONDITION_CLARITY: dict[str, float] = {
    "sunny": 1.00,
    "clear-night": 0.00,
    "windy": 0.80,
    "partlycloudy": 0.70,
    "windy-variant": 0.60,
    "cloudy": 0.38,
    "fog": 0.32,
    "snowy": 0.28,
    "exceptional": 0.25,
    "rainy": 0.22,
    "snowy-rainy": 0.20,
    "hail": 0.15,
    "pouring": 0.12,
    "lightning": 0.12,
    "lightning-rainy": 0.08,
}
