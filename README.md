# H2C Cloud Connector

Home Assistant add-on scaffold for connecting a Bambu Lab H2C printer to cloud-backed status and filament workflows.

## Current status

This is the initial project structure. The add-on currently provides a small local health endpoint only. Bambu Cloud authentication, printer discovery, AMS handling, and Spoolman synchronization are **not implemented yet**.

## Target environment

- Home Assistant OS
- Raspberry Pi 4 (2 GB RAM)
- Bambu Lab H2C
- One or more AMS 2 Pro units
- Bambu Cloud as the intended data source
- Spoolman running as a Home Assistant add-on

## Repository layout

```text
h2c_cloud_connector/
  config.yaml
  Dockerfile
  run.sh
  requirements.txt
  app/
    main.py
```

## Installation

The repository is not ready for installation yet. Once the first working release is available, add this GitHub repository URL to **Home Assistant → Settings → Add-ons → Add-on Store → ⋮ → Repositories**.

## Development principles

- Cloud-first; do not silently fall back to LAN-only operation.
- Keep credentials out of source control and logs.
- Make printer and AMS discovery read-only initially.
- Add Spoolman write operations only after the mapping and usage logic have been tested.
- Keep resource usage suitable for a Raspberry Pi 4 with 2 GB RAM.
