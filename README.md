# H2C Cloud Connector

Home Assistant add-on for Bambu Lab H2C printers, AMS units, and Spoolman integration (planned).

## Development status — 0.6.0

- Home Assistant ingress panel.
- Bambu Cloud account sign-in with email verification code.
- Locally stored cloud access token.
- Read-only discovery of printers bound to the Bambu account.
- Read-only Cloud MQTT telemetry receiver for the selected printer.
- Visual dashboard for AMS units and filament slots, including colors, material and filament labels.
- No printer-control commands.

Still in development:
- Verify Cloud MQTT authentication and report delivery on the H2C installation.
- Confirm complete AMS 2 Pro slot decoding, especially multi-AMS topology and filament identity fields.
- Spoolman synchronization and automatic spool assignment.
- Durable reconnect/session handling and token refresh.

Bambu's cloud API and MQTT authentication are undocumented and can change. Version 0.6.0 is a development release: printer discovery and Bambu sign-in were confirmed on one Home Assistant installation, but Cloud MQTT and AMS data must still be verified on the actual H2C.

## Installation

1. Add this repository in Home Assistant Apps → App Store → Repositories:
   https://github.com/Maverick886/-h2c-cloud-connector
2. Install or update **H2C Cloud Connector**.
3. Start the add-on and open **H2C Cloud** from the Home Assistant sidebar.
4. Sign in if needed.
5. Select **Drucker in der Cloud suchen**.
6. Select **Live-Status und AMS lesen** for the detected printer.

The MQTT connection uses TLS and subscribes only to the selected printer's report topic. It sends a status refresh request only; it does not start, pause, or stop prints.

Never share passwords, access tokens, or verification codes.
