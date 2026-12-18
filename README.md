# H2C Cloud Connector

Home Assistant add-on for cloud-first monitoring of a Bambu Lab H2C printer and its AMS units, with planned Spoolman integration.

## Current status: 0.2.0

Implemented:
- Home Assistant add-on scaffold for `aarch64` and `amd64`
- Read-only Bambu Cloud device-list client
- Health endpoint: `GET /health`
- Device discovery endpoint: `GET /api/devices`
- Access token is configured as a password option and is not logged or returned

Not implemented yet:
- Bambu Cloud MQTT real-time telemetry
- AMS slot/filament normalization
- Spoolman synchronization
- Printer control commands

## Target environment

- Home Assistant OS
- Raspberry Pi 4 (2 GB RAM)
- Bambu Lab H2C
- One or more AMS 2 Pro units
- Bambu Cloud as the intended data source
- Spoolman running as a Home Assistant add-on

## Configuration

The add-on configuration accepts a Bambu Cloud access token and region. Do not post the token in GitHub issues, screenshots, or chat messages. The token is a credential: keep it private.

## Local API

The add-on exposes port `8099/tcp`.

- `GET /health` — service health and whether a token is configured
- `GET /api/devices` — read-only list of printers bound to the Bambu account

## Installation

The project is under active development and is not yet a validated release. Do not install it as a production add-on until the Docker build and Home Assistant installation have been tested.

## Development principles

- Cloud-first; no silent LAN-only fallback.
- Never log credentials or return them through the local API.
- Start with read-only discovery and telemetry.
- Add Spoolman write operations only after mapping and usage logic are tested.
- Keep resource usage suitable for a Raspberry Pi 4 with 2 GB RAM.
