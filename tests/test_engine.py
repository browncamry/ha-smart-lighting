"""Unit tests for the pure-Python SmartLightingEngine."""

from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.smart_lighting.const import LightingPhase
from custom_components.smart_lighting.engine import (
    SmartLightingEngine,
    brightness_level_to_multiplier,
)
from custom_components.smart_lighting.models import (
    ForecastPoint,
    LightingConfig,
    LightingSnapshot,
    LightState,
)


def _midday() -> datetime:
    return datetime(2026, 6, 15, 12, 30, 0)


def test_sunny_midday_high_pv_dims_down_with_cool_daylight() -> None:
    engine = SmartLightingEngine()
    config = LightingConfig(pv_peak_kw=6.6)
    snapshot = LightingSnapshot(
        now=_midday(),
        sun_elevation_deg=50.0,
        sun_rising=False,
        pv_power_kw=6.4,
        weather_condition="sunny",
        weather_cloud_coverage_pct=5.0,
    )

    decision = engine.evaluate(snapshot, config)

    assert decision.phase == LightingPhase.SUNNY_DAY
    assert decision.overcast_boost_active is False
    assert decision.sky_clarity > 0.92
    assert 40 <= decision.target_brightness_pct <= 45
    assert 4900 <= decision.target_color_temp_kelvin <= 5000


def test_overcast_stormy_midday_low_pv_boosts_brightness() -> None:
    engine = SmartLightingEngine()
    config = LightingConfig(pv_peak_kw=6.6)
    snapshot = LightingSnapshot(
        now=_midday(),
        sun_elevation_deg=45.0,
        sun_rising=False,
        pv_power_kw=0.4,
        weather_condition="pouring",
        weather_cloud_coverage_pct=100.0,
    )

    decision = engine.evaluate(snapshot, config)

    assert decision.phase == LightingPhase.OVERCAST_DAY
    assert decision.overcast_boost_active is True
    assert decision.sky_clarity < 0.12
    assert decision.target_brightness_pct >= 88
    assert 4200 <= decision.target_color_temp_kelvin <= 4350


def test_hourly_forecast_anticipates_incoming_storm() -> None:
    now = _midday()
    config = LightingConfig(pv_peak_kw=6.6, pv_weight_pct=30)

    clear_engine = SmartLightingEngine()
    clear_snap = LightingSnapshot(
        now=now,
        sun_elevation_deg=45.0,
        pv_power_kw=4.5,
        weather_condition="partlycloudy",
        forecast_points=(
            ForecastPoint(timestamp=now + timedelta(minutes=30), condition="sunny", cloud_coverage_pct=10),
            ForecastPoint(timestamp=now + timedelta(hours=1, minutes=30), condition="sunny", cloud_coverage_pct=10),
        ),
    )
    clear_dec = clear_engine.evaluate(clear_snap, config)

    storm_engine = SmartLightingEngine()
    storm_snap = LightingSnapshot(
        now=now,
        sun_elevation_deg=45.0,
        pv_power_kw=4.5,
        weather_condition="partlycloudy",
        forecast_points=(
            ForecastPoint(
                timestamp=now + timedelta(minutes=30),
                condition="lightning-rainy",
                cloud_coverage_pct=98,
                precipitation_probability_pct=90,
            ),
            ForecastPoint(
                timestamp=now + timedelta(hours=1, minutes=30),
                condition="pouring",
                cloud_coverage_pct=100,
                precipitation_probability_pct=95,
            ),
        ),
    )
    storm_dec = storm_engine.evaluate(storm_snap, config)

    assert storm_dec.forecast_clarity is not None
    assert clear_dec.forecast_clarity is not None
    assert storm_dec.forecast_clarity < clear_dec.forecast_clarity
    assert storm_dec.sky_clarity < clear_dec.sky_clarity
    assert storm_dec.target_brightness_pct > clear_dec.target_brightness_pct


def test_pv_generation_overrides_stale_weather_station() -> None:
    now = _midday()
    config = LightingConfig(pv_peak_kw=6.6, pv_weight_pct=70)

    # Weather station still reports cloudy, but rooftop PV is blasting 6.3 kW
    engine_bright = SmartLightingEngine()
    bright_dec = engine_bright.evaluate(
        LightingSnapshot(now=now, sun_elevation_deg=48.0, pv_power_kw=6.3, weather_condition="cloudy"),
        config,
    )

    # Same weather string, but heavy local cloud kills rooftop PV to 0.5 kW
    engine_dark = SmartLightingEngine()
    dark_dec = engine_dark.evaluate(
        LightingSnapshot(now=now, sun_elevation_deg=48.0, pv_power_kw=0.5, weather_condition="cloudy"),
        config,
    )

    assert bright_dec.sky_clarity > 0.75
    assert dark_dec.sky_clarity < 0.25
    assert dark_dec.target_brightness_pct - bright_dec.target_brightness_pct >= 25


def test_low_sun_elevation_tapers_pv_weight_for_roof_shading() -> None:
    now = datetime(2026, 6, 15, 7, 15, 0)
    config = LightingConfig(pv_peak_kw=6.6, pv_weight_pct=70)

    # At 4 deg sun elevation, PV is shaded (0.05 kW) even though sky is sunny
    engine = SmartLightingEngine()
    decision = engine.evaluate(
        LightingSnapshot(
            now=now,
            sun_elevation_deg=4.0,
            sun_rising=True,
            pv_power_kw=0.05,
            weather_condition="sunny",
        ),
        config,
    )

    # PV weight must be heavily tapered near horizon so weather clarity dominates
    assert decision.effective_pv_weight < 0.15
    assert decision.sky_clarity > 0.80
    assert decision.phase == LightingPhase.DAWN


def test_circadian_dusk_to_evening_to_late_night_progression() -> None:
    config = LightingConfig(
        evening_brightness_pct=65,
        evening_kelvin=2400,
        night_brightness_pct=25,
        night_kelvin=2100,
        night_mode_enabled=True,
    )

    # Winter dusk before 18:00 (sun at 5 deg, setting) -> sun elevation drives warming
    dusk_dec = SmartLightingEngine().evaluate(
        LightingSnapshot(
            now=datetime(2026, 6, 15, 17, 15, 0),
            sun_elevation_deg=5.0,
            sun_rising=False,
            weather_condition="sunny",
        ),
        config,
    )
    assert dusk_dec.phase == LightingPhase.DUSK
    # Golden hour warm bias shifts color temperature noticeably warmer than midday
    assert dusk_dec.target_color_temp_kelvin < 3200

    # Evening after civil twilight (sun at -12 deg, 19:30)
    evening_dec = SmartLightingEngine().evaluate(
        LightingSnapshot(
            now=datetime(2026, 6, 15, 19, 30, 0),
            sun_elevation_deg=-12.0,
            sun_rising=False,
            weather_condition="clear-night",
        ),
        config,
    )
    assert evening_dec.phase == LightingPhase.EVENING
    assert evening_dec.target_brightness_pct == 65
    assert evening_dec.target_color_temp_kelvin == 2400

    # Mid-ramp into night mode (22:15 with 30-min ramp starting 22:00)
    ramp_dec = SmartLightingEngine().evaluate(
        LightingSnapshot(
            now=datetime(2026, 6, 15, 22, 15, 0),
            sun_elevation_deg=-30.0,
            sun_rising=False,
            weather_condition="clear-night",
        ),
        config,
    )
    assert 40 <= ramp_dec.target_brightness_pct <= 50
    assert 2200 <= ramp_dec.target_color_temp_kelvin <= 2300

    # Deep late night (01:30 AM)
    night_dec = SmartLightingEngine().evaluate(
        LightingSnapshot(
            now=datetime(2026, 6, 16, 1, 30, 0),
            sun_elevation_deg=-40.0,
            sun_rising=True,
            weather_condition="clear-night",
        ),
        config,
    )
    assert night_dec.phase == LightingPhase.NIGHT
    assert night_dec.target_brightness_pct == 25
    assert night_dec.target_color_temp_kelvin == 2100


def test_summer_time_of_day_evening_warmdown_even_with_late_sunset_and_pv() -> None:
    """In summer when the sun is still up at 19:30, clock-based evening warm-down still warms lights."""
    config = LightingConfig(
        pv_peak_kw=6.6,
        evening_schedule_enabled=True,
        evening_kelvin=2400,
    )
    # 19:30 in December: sun still at 8 deg and PV still generating 1.4 kW
    dec = SmartLightingEngine().evaluate(
        LightingSnapshot(
            now=datetime(2026, 12, 15, 19, 30, 0),
            sun_elevation_deg=8.0,
            sun_rising=False,
            pv_power_kw=1.4,
            weather_condition="sunny",
        ),
        config,
    )
    assert dec.phase == LightingPhase.EVENING
    assert dec.diagnostics["clock_evening_factor"] == 1.0
    assert dec.target_color_temp_kelvin == 2400
    assert dec.target_brightness_pct == 65


def test_ema_smoothing_prevents_abrupt_cloud_flicker() -> None:
    engine = SmartLightingEngine()
    config = LightingConfig(pv_peak_kw=6.6, pv_weight_pct=100, smoothing_alpha=0.4)
    t0 = _midday()

    # Minute 0: bright sun (seeds EMA directly)
    d0 = engine.evaluate(
        LightingSnapshot(now=t0, sun_elevation_deg=50.0, pv_power_kw=6.6),
        config,
    )
    assert d0.sky_clarity == 1.0

    # Minute 1: sudden thick cloud drops PV to 0.0 kW
    d1 = engine.evaluate(
        LightingSnapshot(now=t0 + timedelta(minutes=1), sun_elevation_deg=50.0, pv_power_kw=0.0),
        config,
    )
    # Moves 40% toward 0 -> 0.60, not a jarring instant jump to 0.0
    assert abs(d1.sky_clarity - 0.60) < 0.01
    assert d1.target_brightness_pct > d0.target_brightness_pct

    # Minute 2: cloud persists -> moves further toward dark
    d2 = engine.evaluate(
        LightingSnapshot(now=t0 + timedelta(minutes=2), sun_elevation_deg=50.0, pv_power_kw=0.0),
        config,
    )
    assert abs(d2.sky_clarity - 0.36) < 0.01
    assert d2.target_brightness_pct > d1.target_brightness_pct


def test_light_command_planning_respects_power_override_capabilities_and_deadband() -> None:
    engine = SmartLightingEngine()
    config = LightingConfig(
        pv_peak_kw=6.6,
        min_brightness_step=4,
        min_kelvin_step=50,
        transition_seconds=15.0,
        turn_on_transition_seconds=1.5,
    )

    lights = (
        # OFF light -> MUST NEVER receive command
        LightState(entity_id="light.off_bulb", is_on=False),
        # Manually overridden light -> MUST NEVER receive command
        LightState(
            entity_id="light.overridden_bulb",
            is_on=True,
            brightness=250,
            color_temp_kelvin=2200,
            manual_override=True,
            has_been_adapted=True,
        ),
        # Hue White brightness-only bulb, newly turned on -> gets brightness only & fast transition
        LightState(
            entity_id="light.hue_white",
            is_on=True,
            brightness=255,
            supports_brightness=True,
            supports_color_temp=False,
            has_been_adapted=False,
        ),
        # Hue Color Ambiance already within deadband -> skipped!
        LightState(
            entity_id="light.hue_already_synced",
            is_on=True,
            brightness=103,  # target is ~102 (40%)
            color_temp_kelvin=4980,  # target is 5000K
            min_color_temp_kelvin=2000,
            max_color_temp_kelvin=6500,
            has_been_adapted=True,
        ),
        # Hue filament bulb with narrow Kelvin range (2100K..4500K) -> clamped to 4500K!
        LightState(
            entity_id="light.hue_filament",
            is_on=True,
            brightness=220,
            color_temp_kelvin=2700,
            min_color_temp_kelvin=2100,
            max_color_temp_kelvin=4500,
            has_been_adapted=True,
        ),
    )

    decision = engine.evaluate(
        LightingSnapshot(
            now=_midday(),
            sun_elevation_deg=50.0,
            pv_power_kw=6.6,
            weather_condition="sunny",
            lights=lights,
        ),
        config,
    )

    by_id = {cmd.entity_id: cmd for cmd in decision.commands}
    assert "light.off_bulb" not in by_id
    assert "light.overridden_bulb" not in by_id
    assert "light.hue_already_synced" not in by_id

    assert "light.hue_white" in by_id
    assert by_id["light.hue_white"].brightness == decision.target_brightness_255
    assert by_id["light.hue_white"].color_temp_kelvin is None
    assert by_id["light.hue_white"].transition_seconds == 1.5

    assert "light.hue_filament" in by_id
    assert by_id["light.hue_filament"].color_temp_kelvin == 4500
    assert by_id["light.hue_filament"].transition_seconds == 15.0


def test_missing_all_optional_sensors_degrades_gracefully() -> None:
    engine = SmartLightingEngine()
    config = LightingConfig()
    decision = engine.evaluate(LightingSnapshot(now=_midday()), config)

    assert decision.diagnostics["sun_source"] == "clock_fallback"
    assert 5 <= decision.target_brightness_pct <= 100
    assert 1800 <= decision.target_color_temp_kelvin <= 6500


def test_live_offsets_shift_target_within_bounds() -> None:
    engine = SmartLightingEngine()
    base_cfg = LightingConfig(pv_peak_kw=6.6)
    offset_cfg = LightingConfig(
        pv_peak_kw=6.6,
        brightness_offset_pct=15,
        color_temp_offset_kelvin=-400,
    )
    snap = LightingSnapshot(now=_midday(), sun_elevation_deg=50.0, pv_power_kw=6.6, weather_condition="sunny")

    base_dec = engine.evaluate(snap, base_cfg)
    offset_dec = SmartLightingEngine().evaluate(snap, offset_cfg)

    assert offset_dec.target_brightness_pct == base_dec.target_brightness_pct + 15
    assert offset_dec.target_color_temp_kelvin == base_dec.target_color_temp_kelvin - 400


def test_brightness_level_multiplier_1_to_10_scales_and_clamps() -> None:
    expected_multipliers = {
        1: 1.0,
        2: 1.25,
        3: 1.5,
        4: 1.75,
        5: 2.0,
        6: 2.25,
        7: 2.5,
        8: 2.75,
        9: 3.0,
        10: 3.25,
    }
    for lvl, mult in expected_multipliers.items():
        assert brightness_level_to_multiplier(lvl) == mult

    # Sunny midday baseline is 40% brightness (levels 7..10 clamp at 100%)
    snap = LightingSnapshot(
        now=_midday(),
        sun_elevation_deg=50.0,
        pv_power_kw=6.6,
        weather_condition="sunny",
    )
    results = {}
    for lvl in range(1, 11):
        dec = SmartLightingEngine().evaluate(snap, LightingConfig(pv_peak_kw=6.6, brightness_level=lvl))
        results[lvl] = dec.target_brightness_pct
        assert dec.diagnostics["brightness_level"] == lvl

    assert results == {
        1: 40,
        2: 50,
        3: 60,
        4: 70,
        5: 80,
        6: 90,
        7: 100,
        8: 100,
        9: 100,
        10: 100,
    }

    # Late-night baseline (25%) benefits across all 10 levels (25% -> 81%)
    night_snap = LightingSnapshot(
        now=datetime(2026, 6, 16, 1, 30, 0),
        sun_elevation_deg=-40.0,
        sun_rising=True,
        weather_condition="clear-night",
    )
    lvl10_night = SmartLightingEngine().evaluate(
        night_snap,
        LightingConfig(night_brightness_pct=25, brightness_level=10, night_mode_enabled=True),
    )
    assert lvl10_night.target_brightness_pct == 81
    assert "level=10 (3.25x)" in lvl10_night.reason
