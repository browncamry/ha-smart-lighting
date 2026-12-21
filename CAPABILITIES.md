# Capabilities & Architecture — Smart Weather Lighting

## Core Engine (`engine.py`)
- **Pure-Python deterministic engine** with zero Home Assistant runtime dependencies.
- **Circadian Solar + Time-of-Day Curve:** Combines `sun.sun` elevation (`-6°` civil twilight to configurable `full_day_elevation_deg`, default `28°`) with an explicit **Evening Warm-Down** clock window (`18:00` + `90 min` ramp by default), taking whichever arrives first so winter sunsets and late summer evenings both transition smoothly into cozy warm light (`2400 K` evening, `2100 K` late night) with a golden-hour warm bias (`daylight_factor^1.35`). PV output never controls sunset and tapers smoothly to `0%` weight below `3°` sun elevation.
- **Clear-Sky PV Normalization:** Normalizes real-time PV generation (auto-converting `W`, `kW`, `MW`) against `pv_peak_kw * sin(elevation) / sin(pv_peak_elevation_deg)`, with an automatic low-elevation shading taper (`3° -> 12°`) to ignore morning/evening roof or tree shading.
- **Weather + Hourly Forecast Fusion:** Combines current weather condition + optional `cloud_coverage` attribute with a proximity-weighted hourly forecast (`weather.get_forecasts`, cached every 5 minutes) including cloud coverage and precipitation probability.
- **Anti-Flicker EMA Filter:** Smooths rapid 1-minute cloud transients (`smoothing_alpha = 0.45` default) while still responding meaningfully on the first minute and re-seeding cleanly at dawn.
- **Late-Night Dimming Window:** Smooth ramp-in and ramp-out (`night_ramp_minutes = 30` default) supporting midnight wrap-around (`22:00` to `06:30`) and automatically yielding to summer morning daylight.
- **Per-Light Planning:** Honors power state (`is_on`), manual override flags, bulb capabilities (brightness-only vs. color-temp), Kelvin hardware bounds, and deadband thresholds (`min_brightness_step = 4/255`, `min_kelvin_step = 50 K`) to avoid redundant Zigbee traffic.

## Home Assistant Entities Created Per Instance

### Sensors
- `Target Brightness` (`%`) — includes rich diagnostic attributes (`phase`, `reason`, `sky_clarity_pct`, `pv_clarity_pct`, `weather_clarity_pct`, `forecast_clarity_pct`, `overridden_lights`, `last_actions`)
- `Target Color Temperature` (`K`)
- `Sky Clarity Index` (`%`)
- `PV Solar Index` (`%`)
- `Lighting Phase` (`sunny_day`, `partly_cloudy_day`, `overcast_day`, `dawn`, `dusk`, `evening`, `night`)
- `Manually Overridden Lights` (count + list of paused entity IDs in attributes)

### Binary Sensors
- `Overcast Boost Active`
- `Manual Override Active`
- `Night Mode Active`

### Switches (Persisted Across Restarts)
- `Automation Enabled`
- `Dry Run Mode`
- `Adapt On Turn-On`
- `Late-Night Dimming`

### Number Controls (Persisted Across Restarts)
- `Brightness Level` (`1` to `5`, step `1` — gradual brightness multiplier: `1 = 1.00×`, `2 = 1.25×`, `3 = 1.50×`, `4 = 1.75×`, `5 = 2.00×`, clamped to max brightness; **automatically resets back to `1` every morning at `03:00` local time**, including across HA restarts)
- `Brightness Offset` (`-30%` to `+30%`)
- `Color Temp Offset` (`-1000 K` to `+1000 K`)
- `PV Generation Weight` (`0%` to `100%`)
- `Manual Override Timeout` (`0` to `480` min; `0` = stay paused until off & back on)

### Buttons
- `Reset Manual Overrides`
- `Force Apply Now`

### Services
- `smart_lighting.force_evaluate`
- `smart_lighting.reset_override` (`entity_id` optional)
- `smart_lighting.pause_light` (`entity_id`, optional `minutes`)
