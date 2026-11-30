"""Verify native Ting Alerts through the Home Assistant config entry."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.whisker_ting.api import DeviceState, FrozenPipeData, TingEvent
from custom_components.whisker_ting.const import (
    CONF_API_KEY,
    CONF_REFRESH_TOKEN,
    CONF_USER_ID,
    CONF_USERNAME,
    DOMAIN,
)
from custom_components.whisker_ting.event import EVENT_DESCRIPTION


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_alerts_deliver_new_device_events_and_ignore_startup_history(
    hass: HomeAssistant,
) -> None:
    """Two equal-time IDs produce two state changes, even after repeat polls."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Fixture account",
        data={
            CONF_USERNAME: "person@example.invalid",
            CONF_REFRESH_TOKEN: "fixture-refresh-token",
            CONF_USER_ID: 42,
            CONF_API_KEY: None,
        },
        version=2,
        minor_version=1,
    )
    entry.add_to_hass(hass)
    device_id = "SYNTHETIC-DEVICE"
    now = datetime.now(UTC)

    def device_states() -> dict[str, DeviceState]:
        return {device_id: DeviceState(device_id, "Fixture sensor", "FireSensor", 1)}

    def note(
        when: datetime,
        note_id: str | None,
        event_type: str = "PowerOutage",
        kind: str | None = "power_outage",
    ) -> TingEvent:
        return TingEvent(
            event_type,
            when.isoformat(),
            serial_number=device_id,
            event_kind=kind,
            event_id=note_id,
            category="Fixture",
            title="Do not put free-form content in the event entity",
            message="Synthetic sensitive content",
        )

    backlog = note(now - timedelta(minutes=2), "backlog")
    client = MagicMock(
        test_connection=AsyncMock(return_value=True),
        refresh_token="fixture-refresh-token",
        user_id=42,
        api_key=None,
        get_all_device_states=AsyncMock(side_effect=device_states),
        get_event_history=AsyncMock(return_value=[backlog]),
        get_frozen_pipe_data=AsyncMock(side_effect=lambda _: FrozenPipeData()),
        sites={},
    )
    with patch("custom_components.whisker_ting.WhiskerApiClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id(
        "event", DOMAIN, f"{device_id}_alerts"
    )
    assert entity_id is not None
    initial = hass.states.get(entity_id)
    assert initial is not None and initial.state == STATE_UNKNOWN

    deliveries: list[tuple[object, object]] = []

    @callback
    def listen(event: Event) -> None:
        if event.data["entity_id"] != entity_id:
            return
        state = event.data["new_state"]
        if state is not None and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            deliveries.append(
                (state.attributes["event_type"], state.attributes["notification_id"])
            )

    unsubscribe = hass.bus.async_listen(EVENT_STATE_CHANGED, listen)
    coordinator = entry.runtime_data
    event_time = now + timedelta(minutes=1)
    one = note(event_time, "one")
    two = note(event_time, "two")
    late_backlog = note(now - timedelta(minutes=1), "late-backlog")
    client.get_event_history.return_value = [two, one, late_backlog, backlog]
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert deliveries == [("power_outage", "one"), ("power_outage", "two")]
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["source_timestamp"] == event_time.isoformat()
    assert state.attributes["raw_event_type"] == "PowerOutage"
    assert state.attributes["category"] == "Fixture"
    assert "message" not in state.attributes
    assert "title" not in state.attributes

    # A record briefly missing from the REST window must not re-fire on return.
    client.get_event_history.return_value = []
    await coordinator.async_refresh()
    fallback = note(event_time, None, "FutureType", None)
    client.get_event_history.return_value = [fallback, two, one]
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert deliveries == [
        ("power_outage", "one"),
        ("power_outage", "two"),
        ("unknown", None),
    ]

    unsubscribe()
    coordinator.async_set_updated_data({})
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None and state.state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_alert_event_type_translations_match_declared_types() -> None:
    """Every supported type has a label in both translation files."""
    root = Path(__file__).parents[1] / "custom_components" / DOMAIN
    for path in (root / "strings.json", root / "translations" / "en.json"):
        alerts = json.loads(path.read_text())["entity"]["event"]["alerts"]
        assert set(alerts["state_attributes"]["event_type"]["state"]) == set(
            EVENT_DESCRIPTION.event_types or ()
        )
