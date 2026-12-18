# H2C Cloud Connector

Home Assistant add-on for the Bambu Lab H2C, two AMS 2 Pro units and Spoolman.

## Development status — 0.8.6

The 0.8.6 release refreshes the mobile dashboard layout, simplifies printer discovery and presents AMS and print metrics in a more compact view.

- Bambu Cloud sign-in and read-only printer discovery.
- Cloud MQTT telemetry over TLS.
- Visual AMS and eight-slot overview.
- Read-only Spoolman inventory import.
- Exact RFID UID matching where Spoolman has a linked tag.
- Fallback spool suggestions based on filament name, material and color.
- Shows manufacturer/vendor and remaining spool weight.
- No automatic assignment or Spoolman write operations.

## Installation

Repository: https://github.com/Maverick886/-h2c-cloud-connector

Install/update **H2C Cloud Connector** from the Home Assistant App Store. Configure `spoolman_url` if the default `http://192.168.2.101:7912` is not the correct address for your Spoolman instance.

After starting the add-on, open **H2C Cloud**, find the printer and choose **Live-Status und AMS lesen**. The page shows the AMS slots and a read-only Spoolman comparison.

The connector never writes to Spoolman in this release. Suggestions are not assignments; ambiguous matches require review.
