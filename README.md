# H2C Cloud Connector

Home Assistant add-on for the Bambu Lab H2C, two AMS 2 Pro units, and Spoolman.

## Current development status — 0.4.0

The add-on now has a Home Assistant ingress panel for Bambu Cloud sign-in. The password and email verification code are submitted to Bambu Cloud but are not stored by the add-on. The resulting access token is stored locally in the add-on data directory.

The current implementation is deliberately read-only and supports only:
- Home Assistant ingress web panel
- Bambu Cloud sign-in attempt with email verification-code flow
- Read-only discovery of printers bound to the Bambu account

Not implemented yet:
- H2C-specific AMS mapping and decoding
- Telemetry/MQTT updates
- Spoolman synchronization
- Automatic spool assignment for the two AMS 2 Pro units
- Printer control

Bambu's cloud API is undocumented and reverse-engineered. Authentication and device responses must be tested against a real account before the connector can be considered operational.

## Installation

1. Add this repository in Home Assistant Apps → App Store → Repositories:
   https://github.com/Maverick886/-h2c-cloud-connector
2. Install or update **H2C Cloud Connector**.
3. Start the add-on.
4. Open **H2C Cloud** from the Home Assistant sidebar.
5. Sign in there. Do not send credentials or verification codes in chat.

See the add-on documentation at h2c_cloud_connector/DOCS.md.
