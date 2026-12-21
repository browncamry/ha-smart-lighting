# Smart Weather Lighting for Home Assistant

A Home Assistant custom integration for **Philips Hue** (and any Home Assistant `light` entity) that continuously adapts **brightness** and **color temperature (Kelvin)** every minute using **real-time solar PV generation**, **current weather**, **hourly weather forecasts**, and **sun elevation (circadian curve)**.

## Why PV + Weather Forecast Together?

- **Real-time rooftop PV generation** acts as a free, hyper-local outdoor irradiance sensor right on your house, updating every minute (even when a weather station 20 km away still reports stale conditions).
- **Current weather + hourly forecast** provides context at low sun angles (when roof/tree shading affects PV) and proactively anticipates incoming clouds, rain, or clearing skies over the next 2 hours.
- **EMA cloud-flicker smoothing + smooth Hue transitions** prevent abrupt strobing when passing cumulus clouds temporarily dip solar output.

## Lighting Behavior (Daylight Compensation + Circadian)

| Condition / Time | Sky Clarity | Default Brightness | Default Color Temp |
| --- | --- | --- | --- |
| **Sunny Day** (High PV / Clear) | ~100% | `40%` (dims down to complement natural window light) | `5000 K` (crisp daylight white) |
| **Partly Cloudy Day** | ~50% | `68%` | `4600 K` |
| **Overcast / Stormy Day** (Low PV) | ~10% | `90–95%` (overcast boost compensates for gloomy skies) | `4200 K` (bright neutral white) |
| **Dawn / Dusk** | Smooth sun-elevation (`-6°` to `28°`) & evening clock ramp (`18:00–19:30`) | Smooth blend between daytime & evening | Early golden-hour shift toward warm white |
| **Evening** (After Sunset or `19:30+`) | Evening / Night | `65%` | `2400 K` (cozy warm Hue glow) |
| **Late Night** (Default `22:00–06:30`, 30m ramp) | Night | `25%` | `2100 K` (ultra-warm candlelight glow) |

All brightness percentages, Kelvin anchors, schedules, transition speeds, and PV vs. weather weights are fully configurable in the Home Assistant UI — and you can create **multiple instances** (e.g., *Living Room*, *Home Office*, *Bedroom*) with different targets! You also get a live **Brightness Level** (`1–5`) multiplier slider (`1 = 1.00×`, `2 = 1.25×`, `3 = 1.50×`, `4 = 1.75×`, `5 = 2.00×`) that automatically resets back to `1` every morning at **3:00 AM**.

## Hue-Friendly Control Guarantees

1. **Never turns lights on or off:** Only adjusts lights that are already `on`.
2. **Instant adaptation on turn-on:** Listens directly to `off -> on` state events and smoothly transitions your Hue light (`1.5s` default) the moment you flip a Hue dimmer switch or turn it on in HA — no waiting up to 60 seconds.
3. **Zero-fight manual override:** Manually adjust brightness, color temperature, or activate a Hue color scene via the Hue app, wall dimmer, or HA, and auto-control automatically pauses for that light until you turn it **off and back on** (or an optional cooldown expires, or you press **Reset Manual Overrides**).
4. **Hue quantization & transition grace:** Ignores intermediate Hue transition updates and mired-to-Kelvin rounding so it never falsely triggers manual override on its own commands.
5. **Hardware-aware:** Automatically clamps Kelvin to each Hue bulb's `[min_color_temp_kelvin, max_color_temp_kelvin]` and sends brightness-only updates to Hue White (non-ambiance) bulbs.

## Installation

### Via HACS (Custom Repository)
1. Open **HACS -> Integrations -> ⋮ -> Custom repositories**.
2. Add this repository URL with category **Integration**.
3. Install **Smart Weather Lighting** and restart Home Assistant.

### Manual Installation
1. Copy `custom_components/smart_lighting` into your Home Assistant `config/custom_components/smart_lighting` directory.
2. Restart Home Assistant.
3. Go to **Settings -> Devices & Services -> Add Integration -> Smart Weather Lighting**.

## Tips for Philips Hue

- **Hue Room/Zone groups vs. individual bulbs:** Both work seamlessly! If you have 8+ Hue bulbs in one room, targeting the **Hue Room/Zone light entity** (from the official Philips Hue integration) uses native Zigbee group broadcasting — faster, synchronized transitions with far less Zigbee traffic. Target individual bulbs if you want per-bulb manual override independence.
- **Try Dry Run Mode first:** Enable the **Dry Run Mode** switch to inspect calculated targets (`Target Brightness`, `Target Color Temperature`, `Sky Clarity Index`) and planned actions before letting the integration adjust your lights.

## Running Tests

```bash
pytest -v
```
