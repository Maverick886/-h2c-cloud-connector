# H2C Cloud Connector

## Current status (0.8.0)

- Bambu Cloud sign-in and read-only printer discovery.
- The login form is hidden automatically while a saved Bambu Cloud session exists; a sign-out button is shown instead. Signing out clears the locally stored token and stops active telemetry clients.
- TLS Cloud MQTT telemetry for the H2C.
- Visual AMS dashboard for both AMS units and their tray slots.
- Read-only Spoolman inventory connection.
- Slot-to-spool matching: exact RFID UID first; otherwise material, filament name, and color are used to produce suggestions.
- Displays Spoolman spool ID, filament, material, vendor, color and remaining weight for matches/suggestions.
- No Spoolman records are changed and no consumption is reported by this release.

## Spoolman configuration

The connector now discovers the Spoolman add-on through the Home Assistant Supervisor API and connects through its internal add-on DNS name. The optional `spoolman_url` setting can override auto-discovery if needed.

The connector reads:
- `GET /api/v1/info`
- `GET /api/v1/spool?limit=1000&allow_archived=true`

It does not call any POST, PATCH, PUT or DELETE endpoint.

## Matching rules

1. A slot with an exact non-zero physical `tag_uid` can match a Spoolman spool whose native tag UID or supported extra-field UID is identical.
2. Bambu `tray_uuid` is displayed as a separate Bambu roll identifier and is never treated as a physical NFC/RFID tag.
3. Without an exact tag match, the connector scores candidates using material, filament name and color. A best candidate is shown as a suggestion, not silently assigned.
4. Multiple equal candidates are marked ambiguous. Empty AMS slots are excluded.

Native Spoolman tag lookup/linking is available in Spoolman v0.27.0 and newer. This connector currently only reads existing tag metadata; it never creates or links tags automatically.

## Setup

1. Update/install the add-on.
2. Check the `spoolman_url` setting under add-on configuration.
3. Start the add-on and open **H2C Cloud**.
4. Sign in if needed, find the H2C, then select **Live-Status und AMS lesen**.
5. The AMS overview is followed by a read-only Spoolman matching section.

## Security and safety

- Never share Bambu passwords, access tokens or email codes.
- Cloud MQTT uses TLS and subscribes to the selected printer's report topic.
- The only MQTT publish is a status refresh request; no print or motion commands are sent.
- Spoolman is read-only in this release. No spool, filament, tag, location, weight or consumption values are modified.
- Bambu Cloud and MQTT APIs are undocumented and may change.

## API

- `GET /health`
- `GET /api/devices`
- `GET /api/status?device_id=SERIAL`
- `GET /api/spoolman/match?device_id=SERIAL`

The add-on requires `hassio_api: true` to discover installed add-ons. It uses the Supervisor token only for the read-only add-on listing.
- `POST /api/auth/login`
- `POST /api/auth/verify`
- `GET /api/auth/status`
- `POST /api/auth/logout`


### Supervisor permissions

Automatic discovery reads the installed-app list from the Supervisor API. This requires `hassio_api: true` and `hassio_role: manager`; the connector only performs a GET request to list installed apps and does not start, stop, update, or modify any add-on.
