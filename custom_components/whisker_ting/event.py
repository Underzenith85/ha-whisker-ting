"""Expose new Ting notifications as native Home Assistant events."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import TingEvent
from .coordinator import WhiskerDataUpdateCoordinator
from .entity import WhiskerEntity

EVENT_DESCRIPTION = EventEntityDescription(
    key="alerts",
    translation_key="alerts",
    event_types=[
        "power_outage",
        "power_restored",
        "generator_on",
        "generator_off",
        "voltage_sag",
        "voltage_swell",
        "no_grounding",
        "grounding_restored",
        "power_quality_problem",
        "power_quality_restored",
        "high_temperature",
        "low_temperature",
        "fire_event",
        "utility_fire_event",
        "device_online",
        "device_offline",
        "unknown",
    ],
)
_HISTORY_WINDOW = timedelta(days=30)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add one Alerts entity to each Ting device."""
    coordinator = entry.runtime_data
    async_add_entities(
        WhiskerAlerts(coordinator, device_id) for device_id in coordinator.data
    )


class WhiskerAlerts(WhiskerEntity, EventEntity):
    """Emit only newly observed device notifications from REST polling."""

    entity_description: EventEntityDescription

    def __init__(
        self, coordinator: WhiskerDataUpdateCoordinator, device_id: str
    ) -> None:
        """Seed existing IDs and prevent late-loaded startup history replay."""
        super().__init__(coordinator, device_id, EVENT_DESCRIPTION)
        device_state = self.device_state
        self._ignore_through = (
            device_state.last_rest_update_utc if device_state else None
        ) or datetime.now(UTC)
        self._seen: dict[tuple[str, ...], datetime] = {}
        if device_state is not None:
            for note in device_state.events:
                self._seen[_notification_key(note)] = datetime.fromisoformat(
                    note.timestamp_utc
                )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Publish each new notification, including distinct equal-time IDs."""
        device_state = self.device_state
        if not self.available or device_state is None:
            super()._handle_coordinator_update()
            return

        # Bound retained IDs to the same horizon as the notification feed.
        history_floor = datetime.now(UTC) - _HISTORY_WINDOW
        self._ignore_through = max(self._ignore_through, history_floor)
        self._seen = {
            key: time for key, time in self._seen.items() if time > history_floor
        }
        # API history is newest first. Emit an entire new batch oldest first.
        for note in reversed(device_state.events):
            time = datetime.fromisoformat(note.timestamp_utc)
            key = _notification_key(note)
            if key in self._seen or time <= self._ignore_through:
                continue
            self._seen[key] = time
            kind = note.event_kind
            self._trigger_event(
                kind if kind is not None and kind in self.event_types else "unknown",
                {
                    "notification_id": note.event_id,
                    "source_timestamp": note.timestamp_utc,
                    "raw_event_type": note.event_type,
                    "category": note.category,
                },
            )
            # Publish each delivery rather than collapsing a poll to its last event.
            self.async_write_ha_state()
        super()._handle_coordinator_update()


def _notification_key(note: TingEvent) -> tuple[str, ...]:
    """Use the provider ID or the parser's identity within this device scope."""
    if note.event_id is not None:
        return ("id", note.event_id)
    return ("content", note.event_type, note.timestamp_utc)
