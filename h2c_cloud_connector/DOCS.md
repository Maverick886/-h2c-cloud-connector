# H2C Cloud Connector

## Current status (0.4.0)

- Home Assistant ingress web panel for Bambu Cloud sign-in.
- Bambu account password is submitted only for the login request and is not written to disk or logs.
- Email verification challenge is supported through Bambu's observed API login flow. TOTP authenticator challenges are detected but not yet supported.
- Access token is stored in the add-on's persistent data directory with owner-only file permissions.
- Read-only bound-device discovery endpoint.
- No printer-control commands are implemented.

## Setup

1. Install or update the add-on from the H2C Cloud Connector repository.
2. Start the add-on.
3. Open the **H2C Cloud** panel from the Home Assistant sidebar (ingress).
4. Sign in with the Bambu account email and password.
5. If requested, enter the emailed verification code in the panel.
6. Select **Drucker in der Cloud suchen** to test the read-only device list.

Choose the global region for accounts outside mainland China. Use china only for a mainland-China Bambu account.

## Security notes

- Never paste a Bambu password, access token, or verification code into a chat, GitHub issue, or screenshot.
- The web panel is served through Home Assistant ingress; the add-on no longer publishes port 8099 directly.
- The password and one-time code are not persisted by this add-on.
- The access token is stored locally under /data/bambu_token.json; it is not included in the repository.
- Bambu Cloud endpoints and authentication are undocumented/reverse-engineered and may change. Authentication has not yet been verified against the user's account.
- Only device discovery is implemented. AMS slot decoding, MQTT telemetry, Spoolman synchronization, and printer controls are not yet implemented.

## API

- GET /health — service health
- GET /api/devices — read-only Bambu Cloud bound-device discovery (requires successful sign-in)
- POST /api/auth/login — start Bambu Cloud sign-in
- POST /api/auth/verify — submit email verification code
