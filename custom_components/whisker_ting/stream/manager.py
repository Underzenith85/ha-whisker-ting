"""Multi-station management for Ting real-time streams."""

from __future__ import annotations

import asyncio
import logging
import random
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import TypedDict

import aiohttp

from .client import WhiskerWebSocket
from .models import (
    PowerQualityData,
    StationDiagnostics,
    StationState,
    StreamHealth,
    VoltageData,
)

_LOGGER = logging.getLogger(__name__)


class _StreamCredentials(TypedDict):
    """Credentials retained for reconnecting a station stream."""

    api_key: str
    user_id: int


class WhiskerWebSocketManager:
    """Manages WebSocket connections for multiple devices."""

    CONNECT_TIMEOUT = 30

    # Reconnect settings
    RECONNECT_MIN_DELAY = 5
    RECONNECT_MAX_DELAY = 300  # 5 minutes max
    RECONNECT_BACKOFF_FACTOR = 2
    RECONNECT_JITTER_FACTOR = 0.2

    def __init__(
        self,
        session: aiohttp.ClientSession,
        on_voltage_update: Callable[[str, VoltageData], None] | None = None,
        on_power_quality_update: Callable[[str, PowerQualityData], None] | None = None,
        on_availability_update: Callable[[str, bool], None] | None = None,
        on_health_update: Callable[[str, StreamHealth], None] | None = None,
        on_diagnostics_update: (
            Callable[[str, StationDiagnostics], None] | None
        ) = None,
    ) -> None:
        """Initialize the manager."""
        self._session = session
        self._on_voltage_update = on_voltage_update
        self._on_power_quality_update = on_power_quality_update
        self._on_availability_update = on_availability_update
        self._on_health_update = on_health_update
        self._on_diagnostics_update = on_diagnostics_update
        self._connections: dict[str, WhiskerWebSocket] = {}
        self._voltage_data: dict[str, VoltageData] = {}
        self._station_states: dict[str, StationState] = {}
        self._station_diagnostics: dict[str, StationDiagnostics] = {}
        self._credentials: dict[str, _StreamCredentials] = {}
        self._reconnect_tasks: dict[str, asyncio.Task[None]] = {}
        self._reconnect_attempts: dict[str, int] = {}
        self._shutting_down = False
        self._initial_tasks: dict[str, asyncio.Task[None]] = {}
        self._teardown_tasks: set[asyncio.Task[None]] = set()
        self._retry_blocked: set[str] = set()

    def get_station_state(self, station_id: str) -> StationState:
        """Return the independently tracked state for a station."""
        return self._station_states.get(station_id, StationState())

    def get_station_diagnostics(self, station_id: str) -> StationDiagnostics:
        """Return bounded diagnostics retained for the manager lifecycle."""
        return self._station_diagnostics.get(station_id, StationDiagnostics())

    def _set_station_diagnostics(
        self, station_id: str, diagnostics: StationDiagnostics
    ) -> None:
        """Store station diagnostics and publish through the coordinator throttle."""
        self._station_diagnostics[station_id] = diagnostics
        if self._on_diagnostics_update is not None:
            self._on_diagnostics_update(station_id, diagnostics)

    def is_station_available(self, station_id: str) -> bool:
        """Return whether a station has a subscribed, live stream."""
        return self.get_station_state(station_id).available

    def is_station_managed(self, station_id: str) -> bool:
        """Return whether a station is connected or already reconnecting."""
        reconnect = self._reconnect_tasks.get(station_id)
        return (
            station_id in self._connections
            or station_id in self._initial_tasks
            or station_id in self._retry_blocked
            or (reconnect is not None and not reconnect.done())
        )

    def _set_station_state(self, station_id: str, state: StationState) -> None:
        """Store station state and notify only when availability changes."""
        previous = self.get_station_state(station_id)
        self._station_states[station_id] = state
        if (
            previous.available != state.available
            and self._on_availability_update is not None
        ):
            self._on_availability_update(station_id, state.available)
        if previous.health != state.health and self._on_health_update is not None:
            self._on_health_update(station_id, state.health)

    def get_voltage_data(self, station_id: str) -> VoltageData | None:
        """Get the latest voltage data for a station."""
        return self._voltage_data.get(station_id)

    def _handle_voltage_update(self, station_id: str, data: VoltageData) -> None:
        """Handle voltage update from WebSocket."""
        self._voltage_data[station_id] = data
        self._set_station_diagnostics(
            station_id,
            replace(
                self.get_station_diagnostics(station_id),
                last_sample_utc=data.timestamp,
            ),
        )
        # Reset reconnect attempts on successful data
        self._reconnect_attempts[station_id] = 0
        state = self.get_station_state(station_id)
        self._set_station_state(
            station_id,
            StationState(
                connected=state.connected,
                subscribed=state.subscribed,
                live=True,
                health=StreamHealth.RECEIVING,
            ),
        )
        _LOGGER.debug(
            "Voltage update for %s: %.2fV (hi: %.2fV, lo: %.2fV)",
            station_id,
            data.voltage,
            data.voltage_hi,
            data.voltage_lo,
        )
        if self._on_voltage_update:
            self._on_voltage_update(station_id, data)

    def _handle_power_quality_update(
        self, station_id: str, data: PowerQualityData
    ) -> None:
        """Track any valid real-time sample before publishing its metric."""
        self._set_station_diagnostics(
            station_id,
            replace(
                self.get_station_diagnostics(station_id),
                last_sample_utc=data.timestamp,
            ),
        )
        if self._on_power_quality_update:
            self._on_power_quality_update(station_id, data)

    def _handle_health_update(self, station_id: str, health: StreamHealth) -> None:
        """Handle an independently calculated station health transition."""
        state = self.get_station_state(station_id)
        self._set_station_state(
            station_id,
            StationState(
                connected=state.connected,
                subscribed=state.subscribed,
                live=health in (StreamHealth.RECEIVING, StreamHealth.DELAYED)
                and state.live,
                health=health,
            ),
        )

    @staticmethod
    async def _close(ws: WhiskerWebSocket) -> None:
        """Contain transport failures during retirement or shutdown."""
        try:
            await ws.disconnect()
        except (aiohttp.ClientError, TimeoutError):
            _LOGGER.debug("Could not complete SignalR transport close")

    def _close_in_background(self, ws: WhiskerWebSocket) -> None:
        """Close a retired socket outside its receive or ping task."""
        task = asyncio.create_task(self._close(ws))
        self._teardown_tasks.add(task)
        task.add_done_callback(self._teardown_tasks.discard)

    def _handle_disconnect(
        self, station_id: str, ws: WhiskerWebSocket, reason: str, allow_reconnect: bool
    ) -> None:
        """Retire only the socket which owns the station."""
        if self._shutting_down or self._connections.get(station_id) is not ws:
            return
        del self._connections[station_id]
        self._close_in_background(ws)
        self._set_station_diagnostics(
            station_id,
            replace(
                self.get_station_diagnostics(station_id),
                last_reconnect_reason=_sanitize_reconnect_reason(reason),
            ),
        )
        self._set_station_state(
            station_id, StationState(health=StreamHealth.NOT_RECEIVING)
        )
        if not allow_reconnect:
            self._retry_blocked.add(station_id)
            return
        self._schedule_retry(station_id)

    def _schedule_retry(self, station_id: str) -> None:
        """Give each station at most one background retry loop."""
        if self._shutting_down or station_id in self._retry_blocked:
            return
        task = self._reconnect_tasks.get(station_id)
        if task is None or task.done():
            self._reconnect_tasks[station_id] = asyncio.create_task(
                self._reconnect_with_backoff(station_id)
            )

    async def _attempt_connect(
        self, station_id: str, creds: _StreamCredentials
    ) -> bool:
        """Own connect and callback lifetimes together, including during handshake."""

        def voltage(station: str, data: VoltageData) -> None:
            if self._connections.get(station) is ws:
                self._handle_voltage_update(station, data)

        def power_quality(station: str, data: PowerQualityData) -> None:
            if self._connections.get(station) is ws:
                self._handle_power_quality_update(station, data)

        def health(station: str, value: StreamHealth) -> None:
            if self._connections.get(station) is ws:
                self._handle_health_update(station, value)

        ws = WhiskerWebSocket(
            session=self._session,
            api_key=creds["api_key"],
            user_id=creds["user_id"],
            station_id=station_id,
            on_voltage_update=voltage,
            on_power_quality_update=power_quality,
            on_disconnect=lambda station, reason, allow: self._handle_disconnect(
                station, ws, reason, allow
            ),
            on_health_update=health,
        )
        self._connections[station_id] = ws
        connected = False
        try:
            async with asyncio.timeout(self.CONNECT_TIMEOUT):
                connected = await ws.connect()
            if connected and self._connections.get(station_id) is ws:
                state = self.get_station_state(station_id)
                self._set_station_state(
                    station_id,
                    StationState(
                        connected=True,
                        subscribed=True,
                        live=state.live,
                        health=(
                            StreamHealth.RECEIVING
                            if state.live
                            else StreamHealth.DELAYED
                        ),
                    ),
                )
                return True
            return False
        except TimeoutError:
            _LOGGER.debug("SignalR connection timed out for station %s", station_id)
            return False
        finally:
            if not connected and self._connections.get(station_id) is ws:
                del self._connections[station_id]
                self._set_station_state(
                    station_id, StationState(health=StreamHealth.NOT_RECEIVING)
                )
                await self._close(ws)

    def ensure_station(self, api_key: str, user_id: int, station_id: str) -> None:
        """Start initial connection off the REST refresh path."""
        if self._shutting_down or self.is_station_managed(station_id):
            return

        async def connect() -> None:
            try:
                await self.connect_device(api_key, user_id, station_id)
            finally:
                self._initial_tasks.pop(station_id, None)

        self._initial_tasks[station_id] = asyncio.create_task(connect())

    async def _reconnect_with_backoff(self, station_id: str) -> None:
        """Reconnect to a station with exponential backoff."""
        try:
            while not self._shutting_down and station_id not in self._retry_blocked:
                creds = self._credentials.get(station_id)
                if creds is None:
                    _LOGGER.error(
                        "No credentials stored for station %s, cannot reconnect",
                        station_id,
                    )
                    return

                attempts = self._reconnect_attempts.get(station_id, 0)
                base_delay = min(
                    self.RECONNECT_MIN_DELAY
                    * (self.RECONNECT_BACKOFF_FACTOR**attempts),
                    self.RECONNECT_MAX_DELAY,
                )
                jitter = random.uniform(
                    0,
                    min(
                        base_delay * self.RECONNECT_JITTER_FACTOR,
                        self.RECONNECT_MAX_DELAY - base_delay,
                    ),
                )
                delay = base_delay + jitter

                _LOGGER.info(
                    "Reconnecting to station %s in %.1f seconds (attempt %d)",
                    station_id,
                    delay,
                    attempts + 1,
                )
                await asyncio.sleep(delay)
                if self._shutting_down:
                    return

                self._reconnect_attempts[station_id] = attempts + 1
                diagnostics = self.get_station_diagnostics(station_id)
                self._set_station_diagnostics(
                    station_id,
                    replace(
                        diagnostics,
                        reconnect_count=diagnostics.reconnect_count + 1,
                        last_reconnect_utc=datetime.now(UTC),
                    ),
                )
                if await self._attempt_connect(station_id, creds):
                    _LOGGER.info("Reconnected to station %s", station_id)
                    return
                _LOGGER.warning(
                    "Reconnection failed for station %s, will retry", station_id
                )
        finally:
            if self._reconnect_tasks.get(station_id) is asyncio.current_task():
                self._reconnect_tasks.pop(station_id, None)

    async def connect_device(
        self,
        api_key: str,
        user_id: int,
        station_id: str,
    ) -> bool:
        """Connect to a device's WebSocket stream."""
        if self._shutting_down or station_id in self._retry_blocked:
            return False
        if (existing := self._connections.get(station_id)) is not None:
            return existing.connected
        reconnect = self._reconnect_tasks.get(station_id)
        if reconnect is not None and not reconnect.done():
            return False

        creds: _StreamCredentials = {"api_key": api_key, "user_id": user_id}
        self._credentials[station_id] = creds
        self._reconnect_attempts[station_id] = 0
        if await self._attempt_connect(station_id, creds):
            return True
        self._schedule_retry(station_id)
        return False

    async def disconnect_all(self) -> None:
        """Disconnect all WebSocket connections."""
        self._shutting_down = True

        tasks = [*self._initial_tasks.values(), *self._reconnect_tasks.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._initial_tasks.clear()
        self._reconnect_tasks.clear()

        connections = list(self._connections.values())
        self._connections.clear()
        await asyncio.gather(
            *(self._close(ws) for ws in connections), *self._teardown_tasks
        )
        self._retry_blocked.clear()
        self._station_states.clear()
        self._station_diagnostics.clear()
        self._voltage_data.clear()
        self._credentials.clear()
        self._reconnect_attempts.clear()

    async def disconnect_device(self, station_id: str) -> None:
        """Disconnect a specific device."""
        self._retry_blocked.add(station_id)
        tasks = [
            task
            for registry in (self._initial_tasks, self._reconnect_tasks)
            if (task := registry.pop(station_id, None)) is not None
        ]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if (ws := self._connections.pop(station_id, None)) is not None:
            await self._close(ws)
        self._retry_blocked.discard(station_id)
        self._station_states.pop(station_id, None)
        self._station_diagnostics.pop(station_id, None)
        self._voltage_data.pop(station_id, None)
        self._credentials.pop(station_id, None)
        self._reconnect_attempts.pop(station_id, None)

    async def wait_for_data(self, station_id: str, timeout: float = 5.0) -> bool:
        """Wait for first voltage data from a specific station.

        Returns True if data was received, False if timeout or not connected.
        """
        ws = self._connections.get(station_id)
        if ws:
            return await ws.wait_for_data(timeout=timeout)
        return False


def _sanitize_reconnect_reason(reason: str) -> str:
    """Bound and redact credential-shaped values from a reconnect reason."""
    sanitized = " ".join(reason.split())
    sanitized = re.sub(
        r"(?i)(authorization|token|api[_-]?key|password)\s*[:=]\s*\S+",
        r"\1=[redacted]",
        sanitized,
    )
    return sanitized[:160] or "unspecified"
