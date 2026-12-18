# H2C Cloud Connector

Home Assistant add-on for the Bambu Lab H2C, two AMS 2 Pro units, and Spoolman.

## Development status — 0.5.0

- Home Assistant ingress panel.
- Bambu Cloud account sign-in with email verification code.
- Locally stored access token; password and one-time code are not persisted.
- Read-only discovery of printers bound to the Bambu account.
- More tolerant parsing of Bambu's varying device-list response envelopes.
- Unit tests for device-response parsing.

Still in development:
- Live H2C account/device response verification.
- H2C-specific AMS 2 Pro mapping and decoding.
- MQTT telemetry and live status.
- Spoolman synchronization and automatic spool assignment.
- Printer control.

Bambu's cloud API is undocumented and can change. Version 0.5.0 is a development release: successful sign-in has been confirmed on one Home Assistant installation, but device discovery must still be verified against the actual account and printer.

## Installation

1. Add this repository in Home Assistant Apps → App Store → Repositories:
   https://github.com/Maverick886/-h2c-cloud-connector
2. Install or update **H2C Cloud Connector**.
3. Start the add-on.
4. Open **H2C Cloud** from the Home Assistant sidebar.
5. Sign in with the Bambu account.
6. Select **Drucker in der Cloud suchen**.

Never send passwords, access tokens, or verification codes in chat or screenshots.

See [add-on documentation](h2c_cloud_connector/DOCS.md).
