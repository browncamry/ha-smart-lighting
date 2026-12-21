# Dashboard Guide — Smart Weather Lighting

Below is a ready-to-paste Lovelace YAML dashboard view using native Home Assistant cards (no custom HACS frontend cards required). Replace the `smart_weather_lighting_` entity prefix if you named your instance differently (for example `living_room_hue_`).

```yaml
title: Smart Lighting
icon: mdi:lightbulb-auto
cards:
  - type: vertical-stack
    cards:
      - type: entities
        title: Smart Weather Lighting Controls
        show_header_toggle: false
        entities:
          - entity: switch.smart_weather_lighting_automation_enabled
          - entity: switch.smart_weather_lighting_adapt_on_turn_on
          - entity: switch.smart_weather_lighting_late_night_dimming
          - entity: switch.smart_weather_lighting_dry_run_mode
          - entity: number.smart_weather_lighting_brightness_level
          - entity: number.smart_weather_lighting_brightness_offset
          - entity: number.smart_weather_lighting_color_temp_offset
          - entity: number.smart_weather_lighting_pv_generation_weight
          - entity: number.smart_weather_lighting_manual_override_timeout
          - entity: button.smart_weather_lighting_reset_manual_overrides
          - entity: button.smart_weather_lighting_force_apply_now

      - type: grid
        columns: 2
        square: false
        cards:
          - type: tile
            entity: sensor.smart_weather_lighting_target_brightness
            name: Target Brightness
          - type: tile
            entity: sensor.smart_weather_lighting_target_color_temperature
            name: Target Color Temp
          - type: tile
            entity: sensor.smart_weather_lighting_sky_clarity_index
            name: Sky Clarity
          - type: tile
            entity: sensor.smart_weather_lighting_pv_solar_index
            name: PV Solar Index
          - type: tile
            entity: sensor.smart_weather_lighting_lighting_phase
            name: Lighting Phase
          - type: tile
            entity: sensor.smart_weather_lighting_manually_overridden_lights
            name: Paused Lights

      - type: entities
        title: Active States
        entities:
          - entity: binary_sensor.smart_weather_lighting_overcast_boost_active
          - entity: binary_sensor.smart_weather_lighting_manual_override_active
          - entity: binary_sensor.smart_weather_lighting_night_mode_active

      - type: history-graph
        title: Daylight Compensation & PV Clarity (24h)
        hours_to_show: 24
        entities:
          - entity: sensor.smart_weather_lighting_target_brightness
            name: Target Brightness (%)
          - entity: sensor.smart_weather_lighting_sky_clarity_index
            name: Sky Clarity (%)
          - entity: sensor.smart_weather_lighting_pv_solar_index
            name: PV Solar Index (%)

      - type: history-graph
        title: Color Temperature Curve (24h)
        hours_to_show: 24
        entities:
          - entity: sensor.smart_weather_lighting_target_color_temperature
            name: Target Kelvin (K)
```
