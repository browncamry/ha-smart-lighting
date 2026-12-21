"""Lightweight Home Assistant stubs for running unit tests without HA core installed."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import sys
import types
from typing import Any, Callable


@dataclass
class FakeState:
    """Minimal stand-in for homeassistant.core.State."""

    state: str
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class FakeEvent:
    """Minimal stand-in for homeassistant.core.Event."""

    data: dict[str, Any]


class FakeStateMachine:
    """Minimal stand-in for hass.states with optional state-change listener dispatch."""

    def __init__(self) -> None:
        self._states: dict[str, FakeState] = {}
        self._listeners: list[tuple[set[str], Callable[[FakeEvent], Any]]] = []

    def set(
        self,
        entity_id: str,
        state: str,
        attributes: dict[str, Any] | None = None,
        *,
        fire_event: bool = False,
    ) -> None:
        old_state = self._states.get(entity_id)
        new_state = FakeState(state=state, attributes=dict(attributes or {}))
        self._states[entity_id] = new_state
        if fire_event:
            event = FakeEvent(
                data={
                    "entity_id": entity_id,
                    "old_state": old_state,
                    "new_state": new_state,
                }
            )
            for entities, cb in list(self._listeners):
                if entity_id in entities:
                    cb(event)

    def get(self, entity_id: str) -> FakeState | None:
        return self._states.get(entity_id)

    def add_listener(self, entity_ids: list[str], cb: Callable[[FakeEvent], Any]) -> Callable[[], None]:
        entry = (set(entity_ids), cb)
        self._listeners.append(entry)

        def _unsub() -> None:
            if entry in self._listeners:
                self._listeners.remove(entry)

        return _unsub


class FakeServiceRegistry:
    """Minimal stand-in for hass.services that records calls and optional mock responses."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self._registered: set[tuple[str, str]] = set()
        self.responses: dict[tuple[str, str], Any] = {}

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any],
        blocking: bool = False,
        return_response: bool = False,
    ) -> Any:
        self.calls.append((domain, service, dict(service_data)))
        if return_response:
            return self.responses.get((domain, service))
        return None

    def has_service(self, domain: str, service: str) -> bool:
        return (domain, service) in self._registered

    def async_register(self, domain: str, service: str, handler: Any, schema: Any = None) -> None:
        self._registered.add((domain, service))


class FakeHass:
    """Minimal stand-in for HomeAssistant."""

    def __init__(self) -> None:
        self.states = FakeStateMachine()
        self.services = FakeServiceRegistry()
        self.data: dict[str, Any] = {}
        self.storage: dict[str, Any] = {}
        self.time_change_listeners: list[tuple[dict[str, Any], Callable[[datetime], Any]]] = []
        self._tasks: list[asyncio.Task[Any]] = []

    def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self._tasks.append(task)
        return task

    async def async_block_till_done(self) -> None:
        while self._tasks:
            pending = list(self._tasks)
            self._tasks.clear()
            await asyncio.gather(*pending)


@dataclass
class FakeConfigEntry:
    """Minimal stand-in for homeassistant.config_entries.ConfigEntry."""

    entry_id: str = "test_entry_1"
    data: dict[str, Any] = field(default_factory=dict)
    options: dict[str, Any] = field(default_factory=dict)


def install_ha_stubs(now_fn: Any | None = None) -> None:
    """Install minimal homeassistant stub modules into sys.modules if HA is not installed."""
    if "homeassistant" in sys.modules:
        if now_fn is not None and "homeassistant.util.dt" in sys.modules:
            sys.modules["homeassistant.util.dt"].now = now_fn
        return

    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    if "voluptuous" not in sys.modules:
        try:
            import voluptuous  # noqa: F401
        except ImportError:
            vol = types.ModuleType("voluptuous")
            vol.Schema = lambda x: x
            vol.Required = lambda key, default=None: key
            vol.Optional = lambda key, default=None: key
            vol.All = lambda *args: args
            vol.Range = lambda **kwargs: kwargs
            sys.modules["voluptuous"] = vol

    const = types.ModuleType("homeassistant.const")
    const.STATE_UNKNOWN = "unknown"
    const.STATE_UNAVAILABLE = "unavailable"
    const.PERCENTAGE = "%"
    sys.modules["homeassistant.const"] = const

    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = FakeHass
    core.ServiceCall = object
    core.Event = FakeEvent
    core.callback = lambda fn: fn
    sys.modules["homeassistant.core"] = core

    config_entries = types.ModuleType("homeassistant.config_entries")
    config_entries.ConfigEntry = FakeConfigEntry
    config_entries.ConfigFlow = type("ConfigFlow", (), {})
    config_entries.OptionsFlow = type("OptionsFlow", (), {})
    sys.modules["homeassistant.config_entries"] = config_entries

    helpers = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = helpers

    event_mod = types.ModuleType("homeassistant.helpers.event")

    def _track_state_change_event(
        hass: FakeHass,
        entity_ids: list[str],
        action: Callable[[FakeEvent], Any],
    ) -> Callable[[], None]:
        return hass.states.add_listener(entity_ids, action)

    def _track_time_change(
        hass: FakeHass,
        action: Callable[[datetime], Any],
        hour: int | None = None,
        minute: int | None = None,
        second: int | None = None,
    ) -> Callable[[], None]:
        spec = {"hour": hour, "minute": minute, "second": second}
        entry = (spec, action)
        hass.time_change_listeners.append(entry)

        def _unsub() -> None:
            if entry in hass.time_change_listeners:
                hass.time_change_listeners.remove(entry)

        return _unsub

    event_mod.async_track_state_change_event = _track_state_change_event
    event_mod.async_track_time_change = _track_time_change
    sys.modules["homeassistant.helpers.event"] = event_mod

    coord_mod = types.ModuleType("homeassistant.helpers.update_coordinator")

    class _FakeCoordinator:
        def __init__(self, hass: Any, logger: Any, *, name: str, update_interval: Any = None) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.data = None
            self.updated_count = 0

        def __class_getitem__(cls, _item: Any) -> type:
            return cls

        async def async_request_refresh(self) -> None:
            self.data = await self._async_update_data()

        async def async_config_entry_first_refresh(self) -> None:
            self.data = await self._async_update_data()

        def async_set_updated_data(self, data: Any) -> None:
            self.data = data
            self.updated_count += 1

    coord_mod.DataUpdateCoordinator = _FakeCoordinator
    sys.modules["homeassistant.helpers.update_coordinator"] = coord_mod

    storage_mod = types.ModuleType("homeassistant.helpers.storage")

    class _FakeStore:
        def __init__(self, hass: Any, version: int, key: str) -> None:
            self._hass = hass
            self._key = key

        def __class_getitem__(cls, _item: Any) -> type:
            return cls

        async def async_load(self) -> Any:
            return self._hass.storage.get(self._key)

        async def async_save(self, data: Any) -> None:
            self._hass.storage[self._key] = dict(data)

    storage_mod.Store = _FakeStore
    sys.modules["homeassistant.helpers.storage"] = storage_mod

    util_pkg = types.ModuleType("homeassistant.util")
    dt_mod = types.ModuleType("homeassistant.util.dt")
    dt_mod.now = now_fn if now_fn is not None else datetime.now
    util_pkg.dt = dt_mod
    sys.modules["homeassistant.util"] = util_pkg
    sys.modules["homeassistant.util.dt"] = dt_mod
