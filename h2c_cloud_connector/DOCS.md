# H2C Cloud Connector

## Current status (0.6.1)

- Home Assistant ingress panel and Bambu Cloud account sign-in.
- Email verification-code sign-in has been confirmed on the user's Home Assistant installation.
- Read-only printer discovery through Bambu Cloud.
- Optional read-only Cloud MQTT telemetry for a selected bound printer. The MQTT account UID is retrieved from Bambu's account-preference API, not inferred from the access token.
- MQTT reports are merged incrementally so AMS and print fields are retained between partial updates.
- The panel now displays each AMS unit and its filament slots as visual cards, including color, material, filament label, spool weight (when available), and reported remaining percentage.
- No print, motion, calibration, or other control commands are implemented.

## Setup

1. Install or update the add-on from the H2C Cloud Connector repository.
2. Start the add-on and open the **H2C Cloud** panel.
3. Sign in with the Bambu account if not already connected.
4. Select **Drucker in der Cloud suchen**.
5. Under the detected printer, select **Live-Status und AMS lesen**.
6. Allow a short time for the cloud MQTT connection and first status report.

Choose the global region for accounts outside mainland China. Use china only for a mainland-China Bambu account.

## Security notes

- Never paste a Bambu password, access token, or verification code into a chat, GitHub issue, or screenshot.
- The panel is served through Home Assistant ingress; port 8099 is not published directly.
- Password and one-time code are not persisted by this add-on.
- The access token is stored locally under /data/bambu_token.json with owner-only permissions.
- Cloud MQTT uses TLS and the account access token. The connector subscribes only to the selected printer's report topic.
- It sends only a status refresh request (pushall); no print or motion commands are sent.
- Bambu Cloud endpoints and MQTT authentication are undocumented/reverse-engineered and may change.
- H2C and AMS 2 Pro live data still need confirmation on the user's actual printer. If the broker rejects the session, check the add-on log for a safe connection error.

## API

- GET /health — service health
- GET /api/devices — read-only bound-device discovery
- GET /api/status?device_id=SERIAL — starts/read snapshot of read-only cloud MQTT telemetry
- POST /api/auth/login — start Bambu Cloud sign-in
- POST /api/auth/verify — submit email verification code
