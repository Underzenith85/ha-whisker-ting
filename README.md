# Whisker Ting Integration for Home Assistant

[![Tests](https://github.com/Underzenith85/ha-whisker-ting/actions/workflows/tests.yml/badge.svg)](https://github.com/Underzenith85/ha-whisker-ting/actions/workflows/tests.yml)

An unofficial Home Assistant integration for monitoring [Whisker Labs Ting](https://www.tingfire.com/) electrical fire safety sensors.

> [!WARNING]
> This is an independent community project. It is not created, maintained, affiliated with, authorized by, or endorsed by Whisker Labs, Inc. Ting and Whisker Labs are trademarks of their respective owner.

The integration provides read-only access to Ting account, device, hazard, frozen-pipe, notification, current-condition, and real-time electrical data. Integration version 1.3.1 is aligned with the Ting 3.0.4 service behavior.

> [!IMPORTANT]
> This integration is not currently included in HACS's default repository list. Add
> it as a HACS custom repository using the instructions below.

## Features

- AWS Cognito authentication with automatic access-token refresh
- Multiple Ting devices under one account
- Real-time voltage, frequency, and total harmonic distortion (THD) streaming over SignalR WebSockets
- Current site temperature and bounded outage-risk diagnostics
- Explicit electrical-fire and power-quality hazard states
- Frozen-pipe risk, temperature, location, and current-history data
- Read-only notification history scoped to each device
- Per-device stream-health diagnostics
- Opt-in, bounded voltage-history import into Home Assistant long-term statistics
- Configurable REST polling interval

The account password is used to complete initial authentication and is not saved in the Home Assistant config entry. Home Assistant stores the renewable refresh token, Ting user ID, and API key needed for subsequent updates.

## Installation

### HACS custom repository (recommended)

1. Open **HACS** in Home Assistant and select **Integrations**.
2. Open the three-dot menu in the upper-right corner and select **Custom repositories**.
3. Enter `https://github.com/Underzenith85/ha-whisker-ting` as the repository.
4. Select **Integration** as the category, then select **Add**.
5. Find **Whisker Ting** in HACS and select **Download**.
6. Restart Home Assistant.

This installs and tracks the integration through HACS, but it does not mean the
project is published in or endorsed by HACS's default repository catalog.

### Manual installation (fallback)

1. Download or clone [this repository](https://github.com/Underzenith85/ha-whisker-ting).
2. Copy `custom_components/whisker_ting` into your Home Assistant configuration directory:

   ```text
   config/custom_components/whisker_ting
   ```

3. Restart Home Assistant.
4. Clear the browser cache if Whisker Ting does not appear in the integration picker.

## Configuration

1. Open **Settings → Devices & services**.
2. Select **Add integration**.
3. Search for **Whisker Ting**.
4. Enter the email address and password used by the Ting application.

One config entry represents one Ting account. Every supported device returned for that account is created as a separate Home Assistant device.

### Options

The REST polling interval can be configured from the integration options. Valid values are 30–3600 seconds, with a default of 60 seconds.

Real-time voltage, frequency, and THD are delivered separately over a WebSocket and are not limited by the REST polling interval. Entity updates from the high-frequency streams are published to Home Assistant at most once per second.

Current temperature, outage risk, hazard state, and other device conditions are refreshed through the configured REST polling interval.

## Entities

Some diagnostic entities are disabled by default and can be enabled from the device page.

Each stable Ting site is represented as a separate Home Assistant device. Ting sensor
devices are linked beneath their site device. Site names may change without changing
registry identity, and precise coordinates and street addresses are not exposed.

### Sensors

| Entity | Default | Description |
| --- | --- | --- |
| Current voltage | Enabled | Latest real-time voltage reading |
| Voltage high | Enabled | High value from the latest voltage sample |
| Voltage low | Enabled | Low value from the latest voltage sample |
| Average peaks max | Disabled | Average peak value from the stream |
| Frequency | Enabled | Latest real-time line-frequency reading |
| THD minimum | Disabled | Latest minimum total harmonic distortion reading |
| THD average | Enabled | Latest average total harmonic distortion reading |
| THD maximum | Disabled | Latest maximum total harmonic distortion reading |
| Hazard status | Enabled | Normalized overall hazard state |
| Hazard message | Enabled | Account-provided overall hazard message |
| Electrical fire hazard status | Enabled | Raw modeled EFH status |
| Electrical fire hazard message | Enabled | EFH status message |
| Electrical fire hazard level | Enabled | EFH diagnostic level; not treated as a boolean |
| Unverified fire hazard status | Enabled | Raw modeled UFH status |
| Unverified fire hazard message | Enabled | UFH status message |
| Frozen pipe risk level | Enabled | Detailed frozen-pipe risk level when supported |
| Frozen pipe outdoor temperature | Disabled | Outdoor temperature associated with frozen-pipe evaluation |
| Current outdoor temperature | Enabled | Current temperature on the associated Ting site device |
| Current outage risk | Disabled | Bounded outage-risk status and diagnostics on the Ting site device |
| Frozen pipe detected location | Disabled | Conditioned, unconditioned, or unknown-space classification |
| Frozen pipe last event | Disabled | Latest modeled frozen-pipe event timestamp |
| Latest event | Enabled | Latest read-only Ting notification for the device |
| Last power outage/restoration | Disabled | Newest matching outage and restoration timestamps |
| Last generator start/stop | Disabled | Newest matching generator transition timestamps |
| Last voltage sag/swell | Disabled | Newest matching voltage excursion timestamps |
| Last no-grounding warning | Disabled | Newest matching grounding-warning timestamp |
| Last grounding restoration | Disabled | Newest explicit grounding-restoration timestamp |
| Last power-quality problem/restoration | Disabled | Newest recurring power-quality transition timestamps |
| Last high/low-temperature alert | Disabled | Newest matching temperature-alert timestamps |
| Last fire/utility-fire event | Disabled | Newest matching fire-event timestamps |
| Last device online/offline | Disabled | Newest matching device-connectivity timestamps |
| Stream health | Enabled | Health of the device's live voltage stream |
| REST API health | Enabled | REST polling health independent of the live stream |
| Last successful REST update | Enabled | Timestamp of the last complete REST snapshot |
| Last device observation | Disabled | Latest validated device/cloud observation timestamp |
| Last real-time sample | Enabled | Timestamp carried by the newest valid voltage sample |
| Real-time sample age | Disabled | Seconds since the newest valid voltage sample |
| Stream reconnect count | Disabled | Reconnect attempts during the current integration load |
| Last stream reconnect | Disabled | Timestamp of the latest reconnect attempt |
| Last stream reconnect reason | Disabled | Bounded, credential-redacted disconnect reason |
| Hazard severity level | Disabled | Ting hazard workflow severity value |
| Device type | Enabled | Ting device type |
| Firmware version | Disabled | Device firmware version |
| Wi-Fi MAC address | Disabled | Device Wi-Fi address |
| Bluetooth MAC address | Disabled | Device Bluetooth address |
| Serial number | Disabled | Ting serial number |
| Group | Disabled | Ting account group name |
| Voltage condition | Enabled | `sag` or `swell` from the newest explicit voltage event |

### Hazard status values

The overall hazard-status sensor reports one of:

- `no_hazards`
- `fire_hazard`
- `power_quality_hazard`
- `elevated_suspicious`
- `reviewed_not_fire`
- `learning`
- `unknown`

Hazards are derived from explicit Ting EFH and UFH status values. A positive numeric level alone does not activate a hazard.

### Stream health values

- `receiving` — live data is arriving normally
- `delayed` — the last valid reading is retained, but no new data has arrived for approximately five seconds
- `not_receiving` — no data has arrived for approximately ten seconds and reconnection is attempted
- `stopped` — the stream was intentionally stopped

Only real-time voltage, frequency, and THD entities become unavailable when the stream is no longer receiving data. REST-backed hazard and diagnostic entities remain available while REST updates continue succeeding.

REST health and real-time stream health are tracked independently. Connectivity
diagnostics retain the last successful timestamps during a failure so users can
distinguish a cloud polling failure, a stale stream, and a device-specific outage.
Reconnect counts are per device and reset when the integration entry is reloaded.
Reconnect reasons are whitespace-normalized, limited to 160 characters, and redact
credential-shaped values.

### Binary sensors

| Entity | Default | Description |
| --- | --- | --- |
| Fire hazard | Enabled | Ting account reports an active fire condition |
| Electrical fire hazard | Enabled | EFH status is elevated, possible fire, or hazard found |
| Power quality hazard | Enabled | UFH status reports a power-quality hazard |
| Frozen pipe risk | Enabled | Detailed frozen-pipe risk, falling back to the account flag |
| Learning mode | Enabled | Device is learning the home's electrical environment |
| HVAC verified | Disabled | Ting reports HVAC verification complete |
| Is owner | Disabled | Account is marked as the device owner |
| Power outage | Enabled | On after an outage event and off after an explicit restoration |
| Generator running | Enabled | On after generator start and off after generator stop |
| Recurring power-quality problem | Enabled | On until an explicit problem-cleared event |
| No grounding | Enabled | On until an explicit grounding-restored event |
| Device online | Enabled | Latest explicit device online/offline transition |

Event-derived conditions may appear on a Ting sensor or site device according to
the ownership ID supplied by Ting. They remain unknown until a recognized transition
exists in the bounded notification-history window. An unknown future event never
activates or clears a condition. Voltage sag and swell are represented as an enum and
timestamps rather than a durable fault because the service data does not provide a
corresponding normal transition.

### Alerts event entity

The **Alerts** event entity on each Ting sensor fires when the integration
discovers a new device notification during REST polling. It does not replay
startup history, modify notifications in Ting, or send notifications on its
own. Site-wide events without an explicit sensor association remain on their
existing site entities.

To automate on an outage, use a state trigger for the Alerts entity without
limiting it to the `event_type` attribute, then check that `event_type` is
`power_outage` and that either `notification_id` or `source_timestamp` differs
from the previous state. That allows repeated outage alerts and separate
notifications with equal timestamps to trigger independently, while ignoring
availability changes. `source_timestamp` is the time reported by Ting, not the
time Home Assistant discovered the alert. Unrecognized event types use
`unknown` and retain their original type in `raw_event_type`. Keep the official
Ting app and notifications enabled; this is not an emergency alert channel.

## Latest-event attributes

When notification history is available, the latest-event sensor can expose:

- Event ID
- Event category
- UTC timestamp
- Title and message
- Number of retained events in the current history window

Notification history is read-only. The integration does not acknowledge, clear, or alter Ting notifications.

Known event types are also exposed as disabled-by-default timestamp entities on
their explicitly associated Ting sensor or site device. Unknown future event types
remain visible through **Latest event**. Events without a valid sensor or site ID are
not assigned heuristically.

## Historical voltage statistics

Historical voltage is not fetched during normal polling. To backfill Recorder, call
`whisker_ting.import_voltage_history` from **Developer tools → Actions**, select the
loaded config entry, enter a serial number from that entry, and provide timezone-aware
start and end values. Each call is limited to 31 days, makes sequential requests of at
most 24 hours, and returns the number of source points and imported hourly statistics.

The service imports hourly voltage minimum, maximum, and mean values plus coverage
when Ting supplies enough information to calculate it. Repeating an overlapping
window updates the matching statistic timestamps rather than creating duplicates.
Home Assistant derives daily and longer views from the hourly statistics according
to Recorder retention. An empty or interrupted request writes nothing, and history
failures do not affect current entities or coordinator availability.

Backfills can increase Recorder database size. Import only the range you need and
configure Recorder retention separately for your installation. The integration does
not schedule history imports and does not fall back to an unverified older API.

For example, after enabling **Last power outage** on a site device, an automation can
react whenever Ting reports a newer outage:

```yaml
triggers:
  - trigger: state
    entity_id: sensor.home_last_power_outage
conditions:
  - condition: template
    value_template: >-
      {{ trigger.from_state is not none and
         trigger.to_state.state not in ['unknown', 'unavailable'] and
         trigger.to_state.state != trigger.from_state.state }}
actions:
  - action: notify.notify
    data:
      message: "Ting reported a power outage at home."
```

## Limitations

- Ting is a cloud service; an internet connection and working Ting services are required.
- The cloud APIs are not documented as a public third-party integration API and may change without notice.
- Historical power-quality time series other than voltage are not currently imported.
- Site-level events without a reliable device serial number are not assigned to a device.
- The integration does not register for mobile push notifications.
- BLE/Wi-Fi provisioning, device setup and reset, billing, subscriptions, surveys, contractor scheduling, and notification-management writes are intentionally unsupported.
- This integration does not replace Ting or emergency-safety guidance. Do not rely on Home Assistant as the sole notification path for a fire or electrical hazard.

## Troubleshooting

### Real-time electrical data is unknown after startup

The integration waits for the SignalR connection, subscription acknowledgement, and first valid data packet. Voltage uses the primary stream; frequency and THD use optional secondary streams and can remain unknown when those streams are unavailable for an account. Check the stream-health sensor if voltage remains unknown.

### Stream health is delayed or not receiving

Confirm that the Ting device is online and the Home Assistant host can reach Ting's cloud services. The integration automatically attempts reconnection when data stops arriving.

### Authentication failed

Use the same email address and password used by the Ting application. If the refresh token is rejected, Home Assistant starts a reauthentication flow so the account can be connected again.

### Temperature, outage-risk, frozen-pipe, or event entities are unknown

These are optional account/device capabilities. Unsupported or unauthorized optional endpoints do not prevent the rest of the integration from loading.

### Collecting diagnostics

Enable debug logging temporarily:

```yaml
logger:
  logs:
    custom_components.whisker_ting: debug
```

Debug output must not be shared without reviewing it for account or device information. Never publish passwords, tokens, API keys, serial numbers, MAC addresses, addresses, or unsanitized API responses.

### Repairs

Home Assistant Repairs provides deduplicated guidance for authentication that needs
attention, sustained real-time stream failures, a device repeatedly reported offline,
persistent absence of valid live samples, and optional capabilities explicitly denied
by Ting. Authentication failures also start Home Assistant's reauthentication flow.

Ordinary reconnect attempts and temporary endpoint failures do not create Repairs.
Device and stream conditions must persist across three successful REST updates before
a Repair appears, and they clear on the first recovered update. Explicit authorization
failures create a capability Repair immediately; unsupported endpoints do not. All
Repairs are scoped to the config entry and, where applicable, the individual device.

## Development

Python 3.12 and [uv](https://docs.astral.sh/uv/) are required for development.
From a clean checkout, create the locked development environment and run the
checks with:

```bash
uv sync --locked
uv run --no-sync pytest
uv run --no-sync python scripts/check_coverage.py coverage.json
uv run --no-sync ruff check custom_components tests
uv run --no-sync mypy custom_components/whisker_ting
uv run --no-sync python -m compileall -q custom_components tests
```

Home Assistant continues to install the integration's runtime dependencies from
`custom_components/whisker_ting/manifest.json`; the uv environment is only for
development and CI.

Tests must mock Ting and Cognito traffic. Never commit account credentials, tokens, device identifiers, or unsanitized API responses.

The integration keeps REST transport, errors, validated models, and untrusted-response
parsing in `custom_components/whisker_ting/api/`. Parser-focused tests live in
`tests/api/`; sanitized response fixtures remain in `tests/fixtures/`.

SignalR framing and the Ting-specific real-time client, parsers, models, and manager
surface live in `custom_components/whisker_ting/stream/`. Stream protocol tests live
in `tests/stream/` and remain fully offline.

Cognito network orchestration and pure SRP-6a calculations are separated under
`custom_components/whisker_ting/auth/`. SRP uses Cognito's required SHA-256 protocol
primitive; it does not store password hashes. No additional authentication dependency
is used.

## Support

Report integration problems through the [issue tracker](https://github.com/Underzenith85/ha-whisker-ting/issues).

Do not contact Whisker Labs for support with this Home Assistant integration. For Ting device, account, or safety-service support, use Whisker Labs' official support channels.

## Attribution

This software is an independent, unofficial integration and is not affiliated with or endorsed by Whisker Labs, Inc. Product and company names are used only to identify compatibility.

## License

MIT License — see [LICENSE](LICENSE).
