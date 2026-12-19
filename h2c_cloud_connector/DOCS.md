# H2C Filament Manager 1.0

Eigenständiges Home-Assistant-Add-on für Bambu Lab H2C und zwei AMS 2 Pro.

## Was Version 1.0 enthält

- Bambu-Cloud-Anmeldung und Druckererkennung.
- TLS-MQTT-Live-Telemetrie und AMS-Slot-Übersicht.
- Eigenes lokales Filamentlager in SQLite unter `/data/filament_inventory.db`.
- Verwaltung von Filament-Stammdaten und einzelnen Spulen.
- Fremdfilamente werden über die Inventarnummer geführt.
- Bambu-Spulen können über die exakte `tray_info_idx`-Profilkennung erkannt werden.
- Optionale exakte RFID-UID-Zuordnung für Spulen, wenn eine UID erfasst wurde.
- Manuelle Slot-Zuordnung als Fallback.
- Datenbank und Bambu-Sitzung bleiben im Add-on-Konfigurationsspeicher erhalten.

## Keine Spoolman-Verbindung

Diese Version enthält keine Spoolman-URL, keine Spoolman-API-Aufrufe und benötigt keine Supervisor-Manager-Berechtigung. Die frühere Spoolman-Implementierung ist nicht mehr Bestandteil des aktiven Programmpfads.

## Installation

1. Im Home Assistant Add-on-Store das Add-on aktualisieren.
2. Bambu Cloud wie bisher verbinden.
3. Drucker auswählen und Live-Status/AMS laden.
4. Unter **Eigenes Filamentlager** zuerst Filamente und anschließend die zugehörigen Spulen anlegen.

## Erkennung

1. Eine erfasste physische RFID-UID wird exakt verglichen.
2. Bambu-Profilkennungen werden nur exakt und eindeutig zugeordnet.
3. Fremdfilamente bleiben über die Inventarnummer identifizierbar; eine Slot-Zuordnung kann manuell vorgenommen werden.
4. Unklare oder unbekannte Slots werden nicht automatisch einer Spule zugeordnet.

Hinweis: Die Bambu-Profilkennung ist nicht automatisch eine eindeutige Spulen-ID. Wenn mehrere Spulen dasselbe Profil verwenden, ist eine manuelle Zuordnung erforderlich.

## Lokale API

- `GET /api/inventory`
- `GET /api/inventory/match?device_id=SERIAL`
- `POST /api/inventory/filament`
- `POST /api/inventory/spool`
- `POST /api/inventory/assign`
- `POST /api/inventory/unassign`
- `GET /api/devices`
- `GET /api/status?device_id=SERIAL`
- `GET /api/diagnostics`

## Sicherheit und Grenzen

- Zugangsdaten und Tokens werden nicht in Diagnoseantworten ausgegeben.
- Bambu MQTT wird über TLS genutzt.
- Die Anwendung sendet keine Druck- oder Bewegungsbefehle.
- Datenbankdatei liegt im Add-on-Konfigurationsspeicher.
- Bambu Cloud/MQTT-Schnittstellen sind nicht offiziell stabil zugesichert und können sich ändern.
