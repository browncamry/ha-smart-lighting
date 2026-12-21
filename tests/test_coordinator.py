"""Async coordinator tests covering Hue state tracking, manual overrides, PV units, and caching."""

from __future__ import annotations

from datetime import datetime, timedelta
import pytest

from tests.ha_stubs import FakeConfigEntry, FakeHass, install_ha_stubs

_CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)


def _fake_now() -> datetime:
    return _CURRENT_TIME


install_ha_stubs(now_fn=_fake_now)

from custom_components.smart_lighting.const import (  # noqa: E402
    CONF_DRY_RUN,
    CONF_MANUAL_OVERRIDE_TIMEOUT_MIN,
    CONF_NAME,
    CONF_PV_PEAK_KW,
    CONF_PV_POWER_SENSOR,
    CONF_TARGET_LIGHTS,
    CONF_TRANSITION_SECONDS,
    CONF_TURN_ON_TRANSITION_SECONDS,
    CONF_WEATHER_ENTITY,
)
from custom_components.smart_lighting.coordinator import SmartLightingCoordinator  # noqa: E402


def _make_hass_and_coordinator(
    *,
    lights: list[str] | None = None,
    dry_run: bool = False,
    override_timeout_min: int = 0,
) -> tuple[FakeHass, SmartLightingCoordinator]:
    hass = FakeHass()
    target_lights = lights or ["light.hue_living_1", "light.hue_living_2"]

    hass.states.set("sun.sun", "above_horizon", {"elevation": 48.0, "rising": False})
    hass.states.set(
        "weather.home",
        "sunny",
        {"cloud_coverage": 5},
    )
    hass.states.set(
        "sensor.solar_pv_power",
        "6200",
        {"unit_of_measurement": "W"},
    )
    hass.services.responses[("weather", "get_forecasts")] = {
        "weather.home": {
            "forecast": [
                {
                    "datetime": (_CURRENT_TIME + timedelta(hours=1)).isoformat(),
                    "condition": "sunny",
                    "cloud_coverage": 10,
                }
            ]
        }
    }

    entry = FakeConfigEntry(
        entry_id="living_room_1",
        data={
            CONF_NAME: "Living Room Hue",
            CONF_TARGET_LIGHTS: target_lights,
            CONF_WEATHER_ENTITY: "weather.home",
            CONF_PV_POWER_SENSOR: "sensor.solar_pv_power",
            CONF_PV_PEAK_KW: 6.6,
            CONF_DRY_RUN: dry_run,
            CONF_MANUAL_OVERRIDE_TIMEOUT_MIN: override_timeout_min,
            CONF_TRANSITION_SECONDS: 15.0,
            CONF_TURN_ON_TRANSITION_SECONDS: 1.5,
        },
    )
    coordinator = SmartLightingCoordinator(hass, entry)
    return hass, coordinator


@pytest.mark.asyncio
async def test_only_adjusts_on_lights_and_normalizes_watts_to_kw() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator()
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 255,
            "color_temp_kelvin": 2700,
            "min_color_temp_kelvin": 2000,
            "max_color_temp_kelvin": 6500,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
    )
    hass.states.set("light.hue_living_2", "off", {})

    await coord.async_config_entry_first_refresh()

    assert coord.data is not None
    assert coord.data.diagnostics["pv_power_kw"] == 6.2

    light_calls = [c for c in hass.services.calls if c[0] == "light"]
    assert len(light_calls) == 1
    domain, service, payload = light_calls[0]
    assert domain == "light"
    assert service == "turn_on"
    assert payload["entity_id"] == "light.hue_living_1"
    assert payload["brightness"] == coord.data.target_brightness_255
    assert payload["color_temp_kelvin"] == coord.data.target_color_temp_kelvin
    assert payload["transition"] == 1.5


@pytest.mark.asyncio
async def test_instant_adaptation_when_hue_light_turns_on() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator(lights=["light.hue_living_1"])
    hass.states.set("light.hue_living_1", "off", {})

    await coord.async_config_entry_first_refresh()
    coord.async_start_listeners()

    # Initially off -> zero light calls
    assert [c for c in hass.services.calls if c[0] == "light"] == []

    # User flips Hue switch ON!
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 250,
            "color_temp_kelvin": 2700,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
        },
        fire_event=True,
    )
    await hass.async_block_till_done()

    light_calls = [c for c in hass.services.calls if c[0] == "light"]
    assert len(light_calls) == 1
    assert light_calls[0][2]["entity_id"] == "light.hue_living_1"
    assert light_calls[0][2]["transition"] == 1.5

    coord.async_stop_listeners()


@pytest.mark.asyncio
async def test_manual_override_detection_grace_period_and_off_on_reset() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator(lights=["light.hue_living_1"])
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 250,
            "color_temp_kelvin": 2700,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
    )

    await coord.async_config_entry_first_refresh()
    coord.async_start_listeners()

    applied_brightness = coord.data.target_brightness_255
    applied_kelvin = coord.data.target_color_temp_kelvin

    # 2 seconds later (inside grace period): Hue reports intermediate transition state -> NO override!
    _CURRENT_TIME += timedelta(seconds=2)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 190,
            "color_temp_kelvin": 3500,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
        fire_event=True,
    )
    assert coord.overridden_lights == []

    # 20 seconds later (past grace period): Hue reports slightly rounded value within tolerance -> NO override!
    _CURRENT_TIME += timedelta(seconds=20)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": applied_brightness + 2,
            "color_temp_kelvin": applied_kelvin - 40,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
        fire_event=True,
    )
    assert coord.overridden_lights == []

    # User manually cranks light to 100% brightness on Hue Dimmer!
    _CURRENT_TIME += timedelta(seconds=10)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 255,
            "color_temp_kelvin": applied_kelvin,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
        fire_event=True,
    )
    assert coord.overridden_lights == ["light.hue_living_1"]

    # Next 1-minute weather change (storm rolls in!) MUST NOT overwrite overridden light
    calls_before = len([c for c in hass.services.calls if c[0] == "light"])
    _CURRENT_TIME += timedelta(minutes=1)
    hass.states.set("weather.home", "pouring", {"cloud_coverage": 100})
    hass.states.set("sensor.solar_pv_power", "200", {"unit_of_measurement": "W"})
    await coord.async_request_refresh()

    calls_after = len([c for c in hass.services.calls if c[0] == "light"])
    assert calls_after == calls_before

    # User turns light OFF, then back ON -> override clears and light immediately adapts!
    hass.states.set("light.hue_living_1", "off", {}, fire_event=True)
    assert coord.overridden_lights == []

    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 255,
            "color_temp_kelvin": 2700,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
        fire_event=True,
    )
    await hass.async_block_till_done()

    assert len([c for c in hass.services.calls if c[0] == "light"]) == calls_before + 1
    coord.async_stop_listeners()


@pytest.mark.asyncio
async def test_hue_color_scene_triggers_manual_override() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator(lights=["light.hue_living_1"])
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 105,
            "color_temp_kelvin": 5000,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "color_temp",
        },
    )
    await coord.async_config_entry_first_refresh()
    coord.async_start_listeners()

    # After grace period, user triggers purple Hue scene in xy mode with high saturation
    _CURRENT_TIME += timedelta(seconds=30)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": coord.data.target_brightness_255,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "xy",
            "hs_color": (285.0, 88.0),
        },
        fire_event=True,
    )
    assert coord.overridden_lights == ["light.hue_living_1"]
    coord.async_stop_listeners()


@pytest.mark.asyncio
async def test_manual_override_timeout_auto_resumes() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator(
        lights=["light.hue_living_1"],
        override_timeout_min=30,
    )
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 150,
            "color_temp_kelvin": 4000,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
        },
    )
    await coord.async_config_entry_first_refresh()

    # Past grace period -> manual brightness override
    _CURRENT_TIME += timedelta(seconds=30)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 255,
            "color_temp_kelvin": 4000,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
        },
    )
    await coord.async_request_refresh()
    assert coord.overridden_lights == ["light.hue_living_1"]

    # 31 minutes later -> timeout expires and auto-control resumes!
    calls_before = len([c for c in hass.services.calls if c[0] == "light"])
    _CURRENT_TIME += timedelta(minutes=31)
    await coord.async_request_refresh()

    assert coord.overridden_lights == []
    assert len([c for c in hass.services.calls if c[0] == "light"]) == calls_before + 1


@pytest.mark.asyncio
async def test_forecast_caching_and_dry_run_and_persistence() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 6, 15, 12, 30, 0)

    hass, coord = _make_hass_and_coordinator(lights=["light.hue_living_1"], dry_run=True)
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 255,
            "color_temp_kelvin": 2700,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
        },
    )

    await coord.async_config_entry_first_refresh()
    # Dry run never sends light.turn_on
    assert [c for c in hass.services.calls if c[0] == "light"] == []
    assert any("[DRY RUN]" in msg for msg in coord.last_actions)

    # Forecast was called once; 1 minute later it must use cache!
    forecast_calls_1 = len([c for c in hass.services.calls if c[0] == "weather"])
    assert forecast_calls_1 == 1

    _CURRENT_TIME += timedelta(minutes=1)
    await coord.async_request_refresh()
    forecast_calls_2 = len([c for c in hass.services.calls if c[0] == "weather"])
    assert forecast_calls_2 == 1

    # 6 minutes later -> cache expires and refreshes forecast
    _CURRENT_TIME += timedelta(minutes=6)
    await coord.async_request_refresh()
    forecast_calls_3 = len([c for c in hass.services.calls if c[0] == "weather"])
    assert forecast_calls_3 == 2

    # Test persistence across restart
    await coord.async_set_brightness_offset(10)
    await coord.async_set_color_temp_offset(-300)
    await coord.async_set_pv_weight(80)

    coord2 = SmartLightingCoordinator(hass, coord.entry)
    await coord2.async_load_persisted_state()
    assert coord2.brightness_offset_pct == 10.0
    assert coord2.color_temp_offset_kelvin == -300
    assert coord2.pv_weight_pct == 80.0
    assert coord2.dry_run is True


@pytest.mark.asyncio
async def test_brightness_level_multiplier_and_daily_3am_reset() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 12, 21, 22, 30, 0)

    hass, coord = _make_hass_and_coordinator(lights=["light.hue_living_1"])
    hass.states.set(
        "light.hue_living_1",
        "on",
        {
            "brightness": 80,
            "color_temp_kelvin": 2400,
            "supported_color_modes": ["color_temp"],
            "color_mode": "color_temp",
        },
    )
    await coord.async_config_entry_first_refresh()
    coord.async_start_listeners()

    # Evening/night base -> bump brightness level to 8 (2.75x) at 22:30
    calls_before = len([c for c in hass.services.calls if c[0] == "light"])
    await coord.async_set_brightness_level(8)
    assert coord.brightness_level == 8
    assert coord.data.diagnostics["brightness_level"] == 8
    assert coord.data.diagnostics["brightness_multiplier"] == 2.75

    # Changing brightness level must apply immediately (transition == 0) without needing Force Apply
    light_calls = [c for c in hass.services.calls if c[0] == "light"]
    assert len(light_calls) == calls_before + 1
    assert light_calls[-1][2]["transition"] == 0
    assert light_calls[-1][2]["brightness"] == coord.data.target_brightness_255

    # At 01:30 next morning (still before 03:00) -> MUST stay at level 8
    _CURRENT_TIME = datetime(2026, 12, 22, 1, 30, 0)
    await coord.async_request_refresh()
    assert coord.brightness_level == 8

    # At 03:00:00 -> scheduled 3am listener fires and resets back to 1 (1.0x)
    _CURRENT_TIME = datetime(2026, 12, 22, 3, 0, 0)
    assert len(hass.time_change_listeners) == 1
    spec, callback_fn = hass.time_change_listeners[0]
    assert spec == {"hour": 3, "minute": 0, "second": 0}
    callback_fn(_CURRENT_TIME)
    await hass.async_block_till_done()

    assert coord.brightness_level == 1
    assert coord.data.diagnostics["brightness_level"] == 1
    assert coord.data.diagnostics["brightness_multiplier"] == 1.0

    # Verify missed-3am reboot recovery: user sets level 3 at 21:00, HA reboots at 03:15 next day
    _CURRENT_TIME = datetime(2026, 12, 22, 21, 0, 0)
    await coord.async_set_brightness_level(3)
    assert coord.brightness_level == 3

    _CURRENT_TIME = datetime(2026, 12, 23, 3, 15, 0)
    coord_after_reboot = SmartLightingCoordinator(hass, coord.entry)
    await coord_after_reboot.async_load_persisted_state()
    assert coord_after_reboot.brightness_level == 1

    coord.async_stop_listeners()


@pytest.mark.asyncio
async def test_hue_warm_white_in_xy_mode_does_not_false_override_and_force_apply_is_instant() -> None:
    global _CURRENT_TIME
    _CURRENT_TIME = datetime(2026, 12, 21, 23, 30, 0)

    hass, coord = _make_hass_and_coordinator(
        lights=["light.hue_group_1", "light.hue_group_2", "light.hue_off_group"]
    )
    hass.states.set("sun.sun", "below_horizon", {"elevation": -25.0, "rising": False})
    for entity_id in ("light.hue_group_1", "light.hue_group_2"):
        hass.states.set(
            entity_id,
            "on",
            {
                "brightness": 120,
                "color_temp_kelvin": 2700,
                "supported_color_modes": ["color_temp", "xy"],
                "color_mode": "color_temp",
            },
        )
    hass.states.set("light.hue_off_group", "off", {})

    await coord.async_config_entry_first_refresh()
    coord.async_start_listeners()

    # After grace period, Hue group reports our 2100K warm white in xy mode with amber HS (29°, 82%)
    _CURRENT_TIME += timedelta(seconds=30)
    hass.states.set(
        "light.hue_group_1",
        "on",
        {
            "brightness": coord.data.target_brightness_255,
            "supported_color_modes": ["color_temp", "xy"],
            "color_mode": "xy",
            "hs_color": (29.0, 82.0),
        },
        fire_event=True,
    )
    # MUST NOT falsely pause auto-control for warm white reported in xy mode!
    assert coord.overridden_lights == []

    # Even if group 2 was manually paused, Force Apply Now clears overrides and applies instantly (transition=0)
    await coord.async_pause_light("light.hue_group_2")
    assert coord.overridden_lights == ["light.hue_group_2"]

    hass.services.calls.clear()
    await coord.async_force_apply(transition_override=0.0, clear_overrides=True)

    assert coord.overridden_lights == []
    light_calls = [c for c in hass.services.calls if c[0] == "light"]
    updated_ids = {c[2]["entity_id"] for c in light_calls}
    assert updated_ids == {"light.hue_group_1", "light.hue_group_2"}
    assert "light.hue_off_group" not in updated_ids
    assert all(c[2]["transition"] == 0 for c in light_calls)

    coord.async_stop_listeners()
