# H2C Cloud Connector

## Current status (0.5.0)

- Home Assistant ingress web panel for Bambu Cloud sign-in.
- Email verification-code sign-in has been confirmed on the user's Home Assistant installation.
- Password and one-time code are not written to disk or logs.
- Access token is stored in the add-on's persistent data directory with owner-only file permissions.
- Read-only discovery of printers bound to the Bambu account.
- Device response parsing accepts several common Bambu API response envelopes and field aliases.
- No printer-control commands are implemented.

## Setup

1. Install or update the add-on from the H2C Cloud Connector repository.
2. Start the add-on.
3. Open the **H2C Cloud** panel from the Home Assistant sidebar (ingress).
4. Sign in with the Bambu account.
5. If requested, enter the emailed verification code in the panel.
6. Select **Drucker in der Cloud suchen** to test the read-only device list.

Choose the global region for accounts outside mainland China. Use china only for a mainland-China Bambu account.

## Security notes

- Never paste a Bambu password, access token, or verification code into a chat, GitHub issue, or screenshot.
- The web panel is served through Home Assistant ingress; the add-on does not publish port 8099 directly.
- The password and one-time code are not persisted by this add-on.
- The access token is stored locally under /data/bambu_token.json; it is not included in the repository.
- Bambu Cloud endpoints and authentication are undocumented/reverse-engineered and may change.
- Device discovery is still being verified against the user's live H2C account. A successful login does not guarantee that the bound-device endpoint returns the expected schema.
- AMS slot decoding, MQTT telemetry, Spoolman synchronization, automatic spool assignment, and printer controls are not yet implemented.

## API

- GET /health — service health
- GET /api/devices — read-only Bambu Cloud bound-device discovery (requires successful sign-in)
- POST /api/auth/login — start Bambu Cloud sign-in
- POST /api/auth/verify — submit email verification code
