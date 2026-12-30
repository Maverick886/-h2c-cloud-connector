# H2C Filament Manager 1.18

Eigenständiges Home-Assistant-Add-on für Bambu Lab H2C und zwei AMS 2 Pro.

## Bedienkonzept

- Dunkles, sportliches Cockpit in Carbon und Rot, ohne Markenlogos. Die Titelschrift ist selbst gezeichnet (`tools/build_font.py`).
- Ein Tipp auf AMS 1 oder AMS 2 öffnet die vier Fächer. Dort lassen sich Spulen fest zuordnen und feste Zuordnungen wieder aufheben.
- Letzte Druckaufträge und Systemdiagnose liegen hinter **Druckerübersicht**.
- Getrennte Ansichten: Cockpit, Filamentlager und Spule anlegen.
- Das Anlegen einer Spule erfolgt in einem Schritt.
- Die Eingabemaske enthält ausschließlich **Nummer**, **Hersteller** und **Material**.
- Die Lagerübersicht zeigt die drei Angaben tabellarisch.

## Speicherung und Erkennung

- Lokale SQLite-Datenbank unter `/data/filament_inventory.db`.
- Ein Speichervorgang erzeugt intern einen zusammengehörigen Filament-/Spulendatensatz.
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


## Automatische Fremdfilament-Erkennung

- Jede Spule wird weiterhin mit Nummer, Hersteller und Material angelegt.
- Das AMS liefert `tray_info_idx` als Profilkennung, sofern das Profil diese Kennung übermittelt.
- Eine neue Profilkennung kann einmalig einer bereits angelegten Spule zugeordnet werden.
- Die Kennung wird dauerhaft am Spulendatensatz gespeichert und bei späteren AMS-Berichten automatisch erkannt.
- Eine Profilkennung kann nur einer Spule zugeordnet werden. Doppelte Zuordnungen werden abgewiesen.
- Es gibt keine manuelle AMS-Slot-Zuweisung. Ohne passende Kennung bleibt ein Slot als nicht erkannt markiert.
- Profilkennungen identifizieren ein Filamentprofil, nicht zwingend eine einzelne physische Rolle. Zwei Spulen mit identischem Profilcode sind technisch nicht unterscheidbar.


## Excel-Liste importieren (1.12.0)

- **Filamentlager > Excel-Liste importieren**, dann eine `.xlsx`-Datei (max. 2 MB) wählen.
- Spaltenfolge: Nummer, Hersteller, Material, Oberfläche, Farbe, optional Shop-Link. Eine Kopfzeile ist nicht nötig.
- Vor dem Speichern erscheint eine Vorschau. Vorhandene Spulen werden nie überschrieben.
- Zeilen mit Hersteller Bambu Lab und Bambu-Artikelnummer (z. B. 10101) sind standardmäßig abgewählt. Sie werden ohne Nummer mit dem Katalognamen angelegt.
- Das Restgewicht steht nach dem Import auf dem Standardwert 1000 g.


## Verbrauch, Gewicht und Preise (1.13.0)

- Roger fragt alle 3 Minuten die Druckaufträge der Bambu Cloud ab, auch wenn die Oberfläche geschlossen ist. Drucke ohne Cloud-Auftrag (z. B. nur im LAN) werden nicht erfasst.
- Abgezogen wird von der Spule, die während des Drucks im Fach erkannt war. Eine feste Fachzuordnung gilt, bis sie aufgehoben wird oder Roger einen Rollenwechsel bemerkt.
- War Roger beim Druck aus, bleibt der Druck offen.
- **Gewicht:** Im Filamentlager auf „Rest … g“ tippen.
- **Preise:** Menüpunkt **Kosten** > Feste Werte.
- **Nachricht:** In der Add-on-Konfiguration `notify_service` auf den Dienst setzen, z. B. `mobile_app_mein_iphone`. Leer = keine Nachricht. `low_stock_grams` legt die Grenze fest.


## Kostenrechner (1.16.0)

- Selbstkosten = Material + Strom (Druckzeit × Watt × Strompreis) + Verschleiß + Arbeitszeit + Extras. Der Aufschlag kommt am Ende auf alles.
- Leere Felder zählen nicht mit. Fehlt der Einkaufspreis eines Materials, steht ein Hinweis dabei.
- Gramm und Druckzeit aus der Druckhistorie sind Schätzungen vom Slicer. Bei Abbrüchen zählt die echte Laufzeit, die Gramm bitte selbst anpassen.


## Modell-Links und versteckte Kalkulation (1.18.0)

- **MakerWorld:** Gewicht und Zeit je Druckplatte aus dem Druckprofil, bevorzugt für den H2C.
- **Printables:** Werte aus fertigen Druckdateien, falls vorhanden. Einzelne STL-Dateien misst Roger aus und schätzt.
- **Thingiverse, Cults3D, MyMiniFactory und andere:** Diese Seiten sperren automatische Abrufe oder verlangen eine Anmeldung. ZIP oder STL dort herunterladen und auswählen. Die Datei bleibt auf dem Handy.
- Schätzung: 2 Wände, 15 % Füllung, 5 % Verschnitt, ohne Stützen. Die Druckzeit ist nur ein grober Richtwert.
- Die Kalkulation versteckt sich beim Seitenwechsel, beim Weglegen des Handys und nach 3 Minuten wieder. Das ist ein Sichtschutz, kein Passwort.
- MakerWorld und Printables haben keine offizielle Schnittstelle. Ändern sie etwas, geht das Laden per Link eventuell bis zum nächsten Update nicht.


## Strommessung (1.17.0)

- Sensoren in der Add-on-Konfiguration: `energy_sensor` (kWh-Zähler) und `power_sensor` (Watt). Beide leer = keine Messung.
- Der Zähler liefert die Menge, etwa alle 30 Minuten. Die Watt-Kurve teilt die Meldungen auf, in denen ein Druck anfängt oder aufhört.
- Der Wert erscheint bis zu 50 Minuten nach Druckende. Gemessen wird alles an der Steckdose, auch Pausen im Druck und Geräte mit am selben Stecker.
- Nachträglich geht es nur für Drucke der letzten 9 Tage, weil Home Assistant die Einzelwerte danach löscht. Gespeicherte Messungen bleiben.
- War Home Assistant oder die Steckdose zwischendurch weg, steht „unvollständig“ dabei.


## Rollenwechsel (1.15.0)

- Roger merkt sich beim Zuordnen, welche Farbe, welches Material und welches Profil der Drucker für das Fach meldet.
- Weicht das später ab, steht im Fach „GEWECHSELT?“ mit Vorschlägen aus dem Lager. „Nein, weiter …“ behält die bisherige Spule.
- Bestehende Zuordnungen übernehmen beim ersten Start den aktuellen Stand des Druckers.
- **Grenze:** Ohne Chip kennt das AMS die Rolle nicht. Farbe und Material müssen nach dem Wechsel am Drucker oder in Bambu Studio eingestellt werden. Zwei Rollen mit gleichen Angaben sind nicht unterscheidbar.


## Handy-App (1.14.0)

- Menü > **Handy-App einrichten**: PIN festlegen, Adresse öffnen, auf den Home-Bildschirm legen.
- Port 8100 ist für Heimnetz und Tailscale gedacht. **Nicht im Router freigeben und nicht über Tailscale Funnel veröffentlichen**, die Verbindung läuft über HTTP.
- Anmeldungen gelten 180 Tage. Eine neue PIN meldet alle Geräte ab.
- Den Port in der Add-on-Konfiguration leeren, wenn die App nicht gebraucht wird.
