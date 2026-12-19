# H2C Filament Manager 1.1

Eigenständiges Home-Assistant-Add-on für Bambu Lab H2C und zwei AMS 2 Pro.

## Bedienkonzept

- Lamborghini-inspirierte dunkle Oberfläche mit gelb-grünem Akzent.
- Getrennte Ansichten: Cockpit, Filamentlager und Spule anlegen.
- Das Anlegen einer Spule erfolgt in einem Schritt.
- Die Eingabemaske enthält ausschließlich **Nummer**, **Hersteller** und **Material**.
- Die Lagerübersicht zeigt die drei Angaben tabellarisch.
- Gewichtsverwaltung, Farbe und zusätzliche Stammdaten sind in dieser Version nicht Teil der Eingabemaske.

## Speicherung und Erkennung

- Lokale SQLite-Datenbank unter `/data/filament_inventory.db`.
- Ein Speichervorgang erzeugt intern einen zusammengehörigen Filament-/Spulendatensatz.
- Das interne Gewicht wird vorläufig mit Standardwerten initialisiert und nicht in der Oberfläche angezeigt.
- Manuelle AMS-Slot-Zuordnung bleibt möglich.
- Bambu Cloud und MQTT-Telemetrie bleiben Bestandteil des Cockpits.

## Keine Spoolman-Verbindung

Diese Version enthält keine Spoolman-URL, keine Spoolman-API-Aufrufe und benötigt keine Supervisor-Manager-Berechtigung.

## Installation

1. Im Home Assistant Add-on-Store das Repository aktualisieren.
2. Add-on auf die neue Version aktualisieren und neu starten.
3. Im Add-on die Ansichten **Cockpit**, **Filamentlager** und **Spule anlegen** verwenden.


## Spulen bearbeiten und löschen (1.2.0)

- In der Filamentlager-Liste kann jede Spule über **Bearbeiten** geändert werden.
- Bearbeitet werden Nummer, Hersteller und Material.
- **Löschen** fragt vor der endgültigen Entfernung nach.
- Beim Löschen werden die Spule, ihr nicht mehr verwendeter Filament-Stammdatensatz und alle manuellen AMS-Slot-Zuordnungen entfernt.
