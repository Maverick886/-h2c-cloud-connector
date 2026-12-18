# H2C Cloud Connector

Home Assistant add-on repository for the Bambu Lab H2C, multiple AMS units, and planned Spoolman integration.

## Add this repository to Home Assistant

1. Open **Settings → Apps** (called **Add-ons** on older Home Assistant versions).
2. Open the **App store**.
3. Open the three-dot menu in the top-right and choose **Repositories**.
4. Paste this repository URL:

   `https://github.com/Maverick886/-h2c-cloud-connector`

5. Select **Add** and close the dialog.
6. Find **H2C Cloud Connector** in the store and open it.
7. Select **Install**. The Raspberry Pi builds the container locally on first installation; this can take several minutes.
8. Do not start it until we have checked the add-on configuration together.

## Current development status — 0.3.0

The add-on package is prepared for local installation/build on Home Assistant OS for `aarch64` and `amd64`.

Included:
- Home Assistant add-on metadata and repository metadata
- Dockerfile based on the architecture-specific Home Assistant Python base image
- Health endpoint: `GET /health`
- Initial read-only Bambu Cloud device-list client and endpoint: `GET /api/devices`
- Password-type option for the Bambu Cloud access token

Not yet verified on a real H2C:
- Docker image build on the target Raspberry Pi
- Bambu Cloud authentication and device-list response compatibility
- Live cloud MQTT telemetry
- AMS 2 Pro slot/filament decoding
- Spoolman synchronization

**Important:** Installing the add-on does not mean the Bambu Cloud integration is already proven. We will validate the build and service first, then test cloud access. No printer-control commands are implemented.

## Target environment

- Home Assistant OS on Raspberry Pi 4 (2 GB RAM)
- Bambu Lab H2C
- Two AMS 2 Pro units
- Bambu Cloud as the intended data source
- Spoolman running as a Home Assistant add-on

## Configuration

The add-on has these options:
- Log level
- Bambu Cloud access token (password field)
- Bambu Cloud region

Do not post the access token in GitHub issues, screenshots, or chat messages. Keep it private. Leave it empty for the first installation and health check.

## Local API

The add-on exposes TCP port `8099`.

- `GET /health` — service health and whether a token is configured
- `GET /api/devices` — read-only query of devices bound to the Bambu account

## Development principles

- Cloud-first; no silent LAN-only fallback.
- Never log credentials or return them through the local API.
- Start with read-only discovery and telemetry.
- Add Spoolman write operations only after mapping and usage logic are tested.
- Keep resource usage suitable for a Raspberry Pi 4 with 2 GB RAM.
