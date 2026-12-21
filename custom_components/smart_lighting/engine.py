"""Pure-Python weather, PV, forecast, and circadian lighting engine."""

from __future__ import annotations

from datetime import datetime, time
import math
from typing import Any

from .const import (
    BRIGHTNESS_LEVEL_STEP_MULTIPLIER,
    DEFAULT_TWILIGHT_ELEVATION_DEG,
    MAX_BRIGHTNESS_LEVEL,
    MIN_BRIGHTNESS_LEVEL,
    OVERCAST_BOOST_CLARITY_THRESHOLD,
    WEATHER_CONDITION_CLARITY,
    LightingPhase,
)
from .models import (
    ForecastPoint,
    LightCommand,
    LightingConfig,
    LightingDecision,
    LightingSnapshot,
    LightState,
)


def brightness_level_to_multiplier(level: int) -> float:
    """Map brightness level 1..10 to a gradual multiplier (1.00x..3.25x)."""
    clamped = int(_clamp(float(level), float(MIN_BRIGHTNESS_LEVEL), float(MAX_BRIGHTNESS_LEVEL)))
    return round(1.0 + (clamped - 1) * BRIGHTNESS_LEVEL_STEP_MULTIPLIER, 2)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _smoothstep(t: float) -> float:
    x = _clamp(t, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def pct_to_brightness(pct: float) -> int:
    """Convert 1..100 percentage into Home Assistant 1..255 brightness."""
    clamped = _clamp(pct, 1.0, 100.0)
    return max(1, min(255, round(clamped * 255.0 / 100.0)))


def brightness_to_pct(value: int | None) -> float | None:
    """Convert Home Assistant 0..255 brightness into 0..100 percentage."""
    if value is None:
        return None
    return round(_clamp(value, 0, 255) * 100.0 / 255.0, 1)


def _minutes_of_day(t: time) -> float:
    return t.hour * 60.0 + t.minute + t.second / 60.0


def _circular_minutes_since(now_min: float, start_min: float) -> float:
    return (now_min - start_min) % 1440.0


def _compute_clock_evening_factor(now: datetime, config: LightingConfig) -> float:
    """Compute smooth 0..1 evening warm-down factor based on local clock time.

    Ensures lights warm up during evening hours (e.g. 18:00 -> 19:30) even during
    long summer evenings when the sun is still above the horizon.
    """
    if not config.evening_schedule_enabled:
        return 0.0

    start_min = _minutes_of_day(config.evening_start)
    end_min = _minutes_of_day(config.night_end)
    now_min = _minutes_of_day(now.time())

    duration = (end_min - start_min) % 1440.0
    if duration <= 0.0:
        return 0.0

    elapsed = _circular_minutes_since(now_min, start_min)
    if elapsed >= duration:
        return 0.0

    ramp_in = float(max(0, config.evening_ramp_minutes))
    ramp_out = float(max(0, config.night_ramp_minutes))

    if ramp_in > 0.0 and elapsed < min(ramp_in, duration / 2.0):
        return _smoothstep(elapsed / min(ramp_in, duration / 2.0))

    remaining = duration - elapsed
    if ramp_out > 0.0 and remaining < min(ramp_out, duration / 2.0):
        return _smoothstep(remaining / min(ramp_out, duration / 2.0))

    return 1.0


def _compute_night_factor(now: datetime, config: LightingConfig) -> float:
    """Compute smooth 0..1 late-night dim factor with ramp-in and ramp-out."""
    if not config.night_mode_enabled:
        return 0.0

    start_min = _minutes_of_day(config.night_start)
    end_min = _minutes_of_day(config.night_end)
    now_min = _minutes_of_day(now.time())

    duration = (end_min - start_min) % 1440.0
    if duration <= 0.0:
        return 0.0

    elapsed = _circular_minutes_since(now_min, start_min)
    if elapsed >= duration:
        return 0.0

    ramp = float(max(0, config.night_ramp_minutes))
    if ramp <= 0.0:
        return 1.0

    # Clamp effective ramp to at most half the window so ramp-in and ramp-out never invert
    eff_ramp = min(ramp, duration / 2.0)
    if elapsed < eff_ramp:
        return _smoothstep(elapsed / eff_ramp)
    remaining = duration - elapsed
    if remaining < eff_ramp:
        return _smoothstep(remaining / eff_ramp)
    return 1.0


def _fallback_sun_elevation(now: datetime) -> tuple[float, bool]:
    """Approximate solar elevation & rising flag from local clock when sun.sun is absent."""
    hour = now.hour + now.minute / 60.0
    # Smooth cosine curve peaking at 12:30 (~45 deg) and troughing at 00:30 (~-35 deg)
    angle = (hour - 12.5) * (2.0 * math.pi / 24.0)
    elev = 5.0 + 40.0 * math.cos(angle)
    rising = 0.5 <= hour < 12.5
    return elev, rising


def _condition_to_clarity(
    condition: str | None,
    cloud_coverage_pct: float | None = None,
    precip_prob_pct: float | None = None,
) -> float | None:
    """Convert a HA weather condition + optional cloud/precip metadata into 0..1 sky clarity."""
    cond_score: float | None = None
    if condition:
        norm = condition.strip().lower()
        cond_score = WEATHER_CONDITION_CLARITY.get(norm)
        if cond_score is None:
            # Handle provider-specific variants gracefully
            if "sunny" in norm or "clear" in norm:
                cond_score = 0.95 if "night" not in norm else 0.0
            elif "partly" in norm:
                cond_score = 0.70
            elif "thunder" in norm or "storm" in norm or "lightning" in norm:
                cond_score = 0.10
            elif "rain" in norm or "shower" in norm:
                cond_score = 0.22
            elif "cloud" in norm or "overcast" in norm:
                cond_score = 0.35
            elif "fog" in norm or "mist" in norm:
                cond_score = 0.32

    cloud_score: float | None = None
    if cloud_coverage_pct is not None:
        cloud_score = 1.0 - _clamp(cloud_coverage_pct, 0.0, 100.0) / 100.0

    if cond_score is not None and cloud_score is not None:
        score = 0.55 * cond_score + 0.45 * cloud_score
    elif cond_score is not None:
        score = cond_score
    elif cloud_score is not None:
        score = cloud_score
    else:
        return None

    # High precipitation probability slightly darkens expected sky clarity
    if precip_prob_pct is not None and precip_prob_pct > 25.0:
        precip_penalty = ((_clamp(precip_prob_pct, 25.0, 100.0) - 25.0) / 75.0) * 0.18
        score = max(0.05, score - precip_penalty)

    return _clamp(score, 0.0, 1.0)


def _compute_forecast_clarity(
    now: datetime,
    forecast_points: tuple[ForecastPoint, ...],
    lookahead_hours: float,
) -> float | None:
    """Compute proximity-weighted average sky clarity over the next N forecast hours."""
    if not forecast_points or lookahead_hours <= 0:
        return None

    weighted_sum = 0.0
    total_weight = 0.0

    for pt in forecast_points:
        ts = pt.timestamp
        # Align tz-awareness safely
        ref_now = now
        if ts.tzinfo is not None and ref_now.tzinfo is None:
            ts = ts.replace(tzinfo=None)
        elif ts.tzinfo is None and ref_now.tzinfo is not None:
            ref_now = ref_now.replace(tzinfo=None)

        delta_hours = (ts - ref_now).total_seconds() / 3600.0
        # Include the current hour slot (up to 45m in the past) through lookahead_hours ahead
        if delta_hours < -0.75 or delta_hours > lookahead_hours + 0.25:
            continue

        pt_clarity = _condition_to_clarity(
            pt.condition,
            pt.cloud_coverage_pct,
            pt.precipitation_probability_pct,
        )
        if pt_clarity is None:
            continue

        # Exponentially decay weight with time ahead so imminent weather has highest influence
        dist = max(0.0, delta_hours)
        weight = math.exp(-0.75 * dist)
        weighted_sum += pt_clarity * weight
        total_weight += weight

    if total_weight <= 0.0:
        return None
    return _clamp(weighted_sum / total_weight, 0.0, 1.0)


def _compute_pv_clarity(
    pv_power_kw: float | None,
    sun_elevation_deg: float,
    config: LightingConfig,
) -> tuple[float | None, float]:
    """Compute clear-sky PV clarity (0..1) and elevation taper (0..1).

    At very low sun angles (< 3 deg), roof/tree shading and inverter startup make
    PV unreliable, so we smoothly taper PV weight from 0 at 3 deg to 1 at 12 deg.
    """
    if pv_power_kw is None or config.pv_peak_kw <= 0.0 or sun_elevation_deg <= 1.0:
        return None, 0.0

    power_kw = max(0.0, pv_power_kw)
    peak_elev = max(15.0, min(85.0, config.pv_peak_elevation_deg))
    sin_elev = math.sin(math.radians(_clamp(sun_elevation_deg, 1.0, 90.0)))
    sin_peak = math.sin(math.radians(peak_elev))
    # Clear-sky expected output scales with sin(elevation), floored at 10% of peak
    expected_clear_sky_kw = config.pv_peak_kw * _clamp(sin_elev / sin_peak, 0.10, 1.0)

    pv_clarity = _clamp(power_kw / expected_clear_sky_kw, 0.0, 1.0)
    taper = _smoothstep((sun_elevation_deg - 3.0) / 9.0)
    return pv_clarity, taper


class SmartLightingEngine:
    """Stateful (EMA-smoothed) pure-Python adaptive lighting decision engine."""

    def __init__(self) -> None:
        self._smoothed_sky_clarity: float | None = None
        self._last_daylight_factor: float = 0.0

    def reset_smoothing(self) -> None:
        """Reset internal EMA state (e.g. after major config changes)."""
        self._smoothed_sky_clarity = None
        self._last_daylight_factor = 0.0

    def restore_state(self, smoothed_sky_clarity: float | None, last_daylight_factor: float = 0.0) -> None:
        """Restore persisted EMA state after HA restart."""
        if smoothed_sky_clarity is not None:
            self._smoothed_sky_clarity = _clamp(float(smoothed_sky_clarity), 0.0, 1.0)
        self._last_daylight_factor = _clamp(float(last_daylight_factor), 0.0, 1.0)

    @property
    def smoothed_sky_clarity(self) -> float | None:
        return self._smoothed_sky_clarity

    @property
    def last_daylight_factor(self) -> float:
        return self._last_daylight_factor

    def evaluate(
        self,
        snapshot: LightingSnapshot,
        config: LightingConfig,
        *,
        force_commands: bool = False,
        transition_override: float | None = None,
    ) -> LightingDecision:
        """Compute target brightness, color temperature, and per-light commands."""
        # 1. Solar geometry / daylight factor
        if snapshot.sun_elevation_deg is not None:
            sun_elev = float(snapshot.sun_elevation_deg)
            sun_rising = snapshot.sun_rising
            sun_source = "sun_entity"
        else:
            sun_elev, sun_rising = _fallback_sun_elevation(snapshot.now)
            sun_source = "clock_fallback"

        twilight = DEFAULT_TWILIGHT_ELEVATION_DEG
        full_day = max(twilight + 5.0, config.full_day_elevation_deg)
        solar_daylight_factor = _smoothstep((sun_elev - twilight) / (full_day - twilight))

        # Combine solar elevation with local time-of-day evening warm-down so
        # whichever arrives first (winter sunset OR evening clock time) warms the lights
        clock_evening_factor = _compute_clock_evening_factor(snapshot.now, config)
        daylight_factor = min(solar_daylight_factor, 1.0 - clock_evening_factor)

        # 2. Late-night dim factor (attenuated by daylight_factor so bright summer mornings win)
        raw_night_factor = _compute_night_factor(snapshot.now, config)
        night_factor = raw_night_factor * (1.0 - daylight_factor)

        # 3. Weather + forecast clarity
        current_weather_clarity = _condition_to_clarity(
            snapshot.weather_condition,
            snapshot.weather_cloud_coverage_pct,
        )
        # During daytime, if weather condition says 'clear-night' due to stale station, treat as unknown
        if daylight_factor > 0.25 and snapshot.weather_condition == "clear-night":
            current_weather_clarity = None

        forecast_clarity = _compute_forecast_clarity(
            snapshot.now,
            snapshot.forecast_points,
            config.forecast_lookahead_hours,
        )

        if current_weather_clarity is not None and forecast_clarity is not None:
            combined_weather_clarity = 0.70 * current_weather_clarity + 0.30 * forecast_clarity
        elif current_weather_clarity is not None:
            combined_weather_clarity = current_weather_clarity
        elif forecast_clarity is not None:
            combined_weather_clarity = forecast_clarity
        else:
            combined_weather_clarity = None

        # 4. Real-time PV clarity
        pv_clarity, pv_taper = _compute_pv_clarity(snapshot.pv_power_kw, sun_elev, config)
        base_pv_weight = _clamp(config.pv_weight_pct / 100.0, 0.0, 1.0)
        effective_pv_weight = base_pv_weight * pv_taper

        # 5. Fuse PV + Weather/Forecast into raw sky clarity
        if daylight_factor <= 0.001:
            raw_sky_clarity = 0.0
            effective_pv_weight = 0.0
        elif pv_clarity is not None and combined_weather_clarity is not None:
            raw_sky_clarity = (
                effective_pv_weight * pv_clarity
                + (1.0 - effective_pv_weight) * combined_weather_clarity
            )
        elif pv_clarity is not None:
            effective_pv_weight = 1.0
            raw_sky_clarity = pv_clarity
        elif combined_weather_clarity is not None:
            effective_pv_weight = 0.0
            raw_sky_clarity = combined_weather_clarity
        else:
            effective_pv_weight = 0.0
            raw_sky_clarity = 0.5

        raw_sky_clarity = _clamp(raw_sky_clarity, 0.0, 1.0)

        # 6. EMA smoothing to prevent rapid cloud-flicker strobing on 1-minute updates
        alpha = _clamp(config.smoothing_alpha, 0.05, 1.0)
        entering_day = self._last_daylight_factor < 0.05 and daylight_factor >= 0.05
        if daylight_factor <= 0.001:
            smoothed_sky_clarity = 0.0
        elif self._smoothed_sky_clarity is None or entering_day or force_commands:
            smoothed_sky_clarity = raw_sky_clarity
        else:
            smoothed_sky_clarity = alpha * raw_sky_clarity + (1.0 - alpha) * self._smoothed_sky_clarity

        smoothed_sky_clarity = _clamp(smoothed_sky_clarity, 0.0, 1.0)
        self._smoothed_sky_clarity = smoothed_sky_clarity
        self._last_daylight_factor = daylight_factor

        # 7. Daylight Compensation + Circadian target brightness
        # High sky_clarity (sunny / high PV) -> lower indoor brightness (sunny_day_brightness_pct)
        # Low sky_clarity (overcast / storm / low PV) -> boost indoor brightness (overcast_day_brightness_pct)
        day_brightness = _lerp(
            config.overcast_day_brightness_pct,
            config.sunny_day_brightness_pct,
            smoothed_sky_clarity,
        )
        base_evening_brightness = _lerp(
            config.evening_brightness_pct,
            config.night_brightness_pct,
            night_factor,
        )
        raw_target_brightness = _lerp(base_evening_brightness, day_brightness, daylight_factor)
        clamped_level = int(
            _clamp(
                float(config.brightness_level),
                float(MIN_BRIGHTNESS_LEVEL),
                float(MAX_BRIGHTNESS_LEVEL),
            )
        )
        brightness_multiplier = brightness_level_to_multiplier(clamped_level)
        scaled_brightness = raw_target_brightness * brightness_multiplier
        target_brightness_pct = round(
            _clamp(
                scaled_brightness + config.brightness_offset_pct,
                config.min_brightness_pct,
                config.max_brightness_pct,
            )
        )
        target_brightness_255 = pct_to_brightness(target_brightness_pct)

        # 8. Circadian + Weather target color temperature (Kelvin)
        # Apply a gentle warm bias during dusk/golden hour (power > 1 shifts color warm
        # slightly ahead of brightness dimming for a cozy sunset feel)
        day_kelvin = _lerp(
            float(config.overcast_day_kelvin),
            float(config.sunny_day_kelvin),
            smoothed_sky_clarity,
        )
        base_evening_kelvin = _lerp(
            float(config.evening_kelvin),
            float(config.night_kelvin),
            night_factor,
        )
        kelvin_daylight_factor = daylight_factor**1.35 if daylight_factor > 0.0 else 0.0
        raw_target_kelvin = _lerp(base_evening_kelvin, day_kelvin, kelvin_daylight_factor)
        # Clamp safely within realistic Hue physical bounds (1800K..6500K)
        target_kelvin = round(_clamp(raw_target_kelvin + config.color_temp_offset_kelvin, 1800.0, 6500.0))

        # 9. Classify lighting phase & overcast boost
        phase = _classify_phase(daylight_factor, night_factor, smoothed_sky_clarity, sun_rising)
        overcast_boost_active = (
            daylight_factor >= 0.35 and smoothed_sky_clarity < OVERCAST_BOOST_CLARITY_THRESHOLD
        )

        # 10. Build per-light commands (ONLY for active, non-overridden lights)
        commands = tuple(
            cmd
            for light in snapshot.lights
            if (
                cmd := self._plan_light_command(
                    light=light,
                    target_brightness_255=target_brightness_255,
                    target_kelvin=target_kelvin,
                    config=config,
                    force=force_commands,
                    transition_override=transition_override,
                    phase=phase,
                )
            )
            is not None
        )

        reason = _build_reason(
            phase=phase,
            sun_elev=sun_elev,
            sky_clarity=smoothed_sky_clarity,
            pv_clarity=pv_clarity,
            weather_clarity=current_weather_clarity,
            forecast_clarity=forecast_clarity,
            target_brightness_pct=target_brightness_pct,
            target_kelvin=target_kelvin,
            overcast_boost=overcast_boost_active,
            brightness_level=clamped_level,
            brightness_multiplier=brightness_multiplier,
        )

        diagnostics: dict[str, Any] = {
            "sun_source": sun_source,
            "sun_elevation_deg": round(sun_elev, 2),
            "solar_daylight_factor": round(solar_daylight_factor, 3),
            "clock_evening_factor": round(clock_evening_factor, 3),
            "daylight_factor": round(daylight_factor, 3),
            "night_factor": round(night_factor, 3),
            "brightness_level": clamped_level,
            "brightness_multiplier": brightness_multiplier,
            "raw_sky_clarity_pct": round(raw_sky_clarity * 100.0, 1),
            "sky_clarity_pct": round(smoothed_sky_clarity * 100.0, 1),
            "pv_power_kw": round(snapshot.pv_power_kw, 3) if snapshot.pv_power_kw is not None else None,
            "pv_clarity_pct": round(pv_clarity * 100.0, 1) if pv_clarity is not None else None,
            "weather_condition": snapshot.weather_condition,
            "weather_clarity_pct": (
                round(current_weather_clarity * 100.0, 1) if current_weather_clarity is not None else None
            ),
            "forecast_clarity_pct": (
                round(forecast_clarity * 100.0, 1) if forecast_clarity is not None else None
            ),
            "effective_pv_weight_pct": round(effective_pv_weight * 100.0, 1),
            "overcast_boost_active": overcast_boost_active,
            "managed_lights_count": len(snapshot.lights),
            "active_lights_count": sum(1 for light in snapshot.lights if light.is_on),
            "overridden_lights": [light.entity_id for light in snapshot.lights if light.manual_override],
            "planned_commands_count": len(commands),
        }

        return LightingDecision(
            target_brightness_pct=target_brightness_pct,
            target_brightness_255=target_brightness_255,
            target_color_temp_kelvin=target_kelvin,
            phase=phase,
            daylight_factor=daylight_factor,
            night_factor=night_factor,
            sky_clarity=smoothed_sky_clarity,
            raw_sky_clarity=raw_sky_clarity,
            pv_clarity=pv_clarity,
            weather_clarity=current_weather_clarity,
            forecast_clarity=forecast_clarity,
            effective_pv_weight=effective_pv_weight,
            overcast_boost_active=overcast_boost_active,
            commands=commands,
            reason=reason,
            diagnostics=diagnostics,
        )

    def _plan_light_command(
        self,
        *,
        light: LightState,
        target_brightness_255: int,
        target_kelvin: int,
        config: LightingConfig,
        force: bool,
        transition_override: float | None,
        phase: LightingPhase,
    ) -> LightCommand | None:
        """Plan a command for a single light, obeying power, override, capabilities, and deadband."""
        if not light.is_on or light.manual_override:
            return None

        desired_brightness = target_brightness_255 if light.supports_brightness else None
        desired_kelvin: int | None = None
        if light.supports_color_temp:
            desired_kelvin = int(
                _clamp(
                    float(target_kelvin),
                    float(light.min_color_temp_kelvin),
                    float(light.max_color_temp_kelvin),
                )
            )

        if desired_brightness is None and desired_kelvin is None:
            return None

        # Always adapt immediately if not yet adapted since turning on or when forced
        needs_update = force or not light.has_been_adapted

        if not needs_update and desired_brightness is not None:
            if light.brightness is None or abs(desired_brightness - light.brightness) >= config.min_brightness_step:
                needs_update = True

        if not needs_update and desired_kelvin is not None:
            if (
                light.color_temp_kelvin is None
                or abs(desired_kelvin - light.color_temp_kelvin) >= config.min_kelvin_step
            ):
                needs_update = True

        if not needs_update:
            return None

        transition = (
            transition_override
            if transition_override is not None
            else (
                config.turn_on_transition_seconds
                if not light.has_been_adapted
                else config.transition_seconds
            )
        )

        return LightCommand(
            entity_id=light.entity_id,
            brightness=desired_brightness,
            color_temp_kelvin=desired_kelvin,
            transition_seconds=max(0.0, float(transition)),
            reason=f"{phase.value} ({target_brightness_255}/255, {desired_kelvin or 'n/a'}K)",
        )


def _classify_phase(
    daylight_factor: float,
    night_factor: float,
    sky_clarity: float,
    sun_rising: bool | None,
) -> LightingPhase:
    if daylight_factor <= 0.05:
        if night_factor >= 0.5:
            return LightingPhase.NIGHT
        return LightingPhase.EVENING
    if daylight_factor < 0.75:
        return LightingPhase.DAWN if sun_rising else LightingPhase.DUSK
    if sky_clarity >= 0.72:
        return LightingPhase.SUNNY_DAY
    if sky_clarity >= OVERCAST_BOOST_CLARITY_THRESHOLD:
        return LightingPhase.PARTLY_CLOUDY_DAY
    return LightingPhase.OVERCAST_DAY


def _build_reason(
    *,
    phase: LightingPhase,
    sun_elev: float,
    sky_clarity: float,
    pv_clarity: float | None,
    weather_clarity: float | None,
    forecast_clarity: float | None,
    target_brightness_pct: int,
    target_kelvin: int,
    overcast_boost: bool,
    brightness_level: int = 1,
    brightness_multiplier: float = 1.0,
) -> str:
    parts = [f"Phase={phase.value}", f"sun={sun_elev:.1f}°", f"clarity={sky_clarity * 100:.0f}%"]
    if pv_clarity is not None:
        parts.append(f"PV={pv_clarity * 100:.0f}%")
    if weather_clarity is not None:
        parts.append(f"weather={weather_clarity * 100:.0f}%")
    if forecast_clarity is not None:
        parts.append(f"forecast={forecast_clarity * 100:.0f}%")
    if overcast_boost:
        parts.append("overcast_boost=ON")
    if brightness_level > 1:
        parts.append(f"level={brightness_level} ({brightness_multiplier:.2f}x)")
    parts.append(f"target={target_brightness_pct}% @ {target_kelvin}K")
    return ", ".join(parts)
