# Änderungen

## 1.18.1
- Stromkosten stehen immer im Ergebnis, auch bei versteckter Kalkulation. Fehlt der Strompreis, sagt Roger Bescheid.
- Strompreis wieder auf 0,2173 €/kWh gesetzt, falls er leer war.
- Hinweis, wenn beim Einkauf offenbar der Preis pro Gramm statt pro Kilo steht.
- Die Zeile „Zum Vergleich: nach Grammpreis“ ist weg.
- Nach einem Update lädt sich die Seite selbst neu.

## 1.18.0
- Kosten: Link von MakerWorld oder Printables einfügen, Teile auswählen, Preis ablesen. Bei MakerWorld nimmt Roger die Werte für den H2C, wenn es sie gibt.
- Thingiverse, Cults3D und alle anderen Seiten: Dateien dort herunterladen, ZIP oder STL wählen, Teile antippen. Roger schätzt Gewicht und Druckzeit.
- Einkaufspreise, Aufschlag, Selbstkosten und feste Werte sind versteckt. Sichtbar ist nur der Verkaufspreis, bis der Schieberegler nach rechts gezogen wird.
- Ohne eigenen Watt-Wert rechnet Roger mit dem Durchschnitt der gemessenen Drucke.

## 1.17.0
- Strom wird gemessen: Roger speichert Start und Ende jedes Drucks und holt den Verbrauch dieser Zeit aus der Steckdose in Home Assistant.
- Der Kostenrechner übernimmt die gemessenen kWh beim Auswählen eines Drucks. Ohne Messung rechnet er weiter mit Watt mal Druckzeit.
- Bei „Letzte Drucke“ stehen Verbrauch und Stromkosten dabei.
- Strompreis einmalig auf 0,2173 €/kWh gesetzt, änderbar unter Kosten.

## 1.16.0
- Neuer Menüpunkt „Kosten“: rechnet Material, Strom, Verschleiß, Arbeitszeit, Extras und Aufschlag zu Selbstkosten und Verkaufspreis zusammen.
- Einen der letzten Drucke auswählen, dann sind Gramm, Material und Druckzeit schon ausgefüllt. Mehrere Materialien sind möglich.
- Preise und feste Werte stehen jetzt dort statt in der Druckerübersicht. Bisherige Preise bleiben erhalten.

## 1.15.0
- Rollenwechsel: Ändern sich Farbe, Material oder Filamentprofil in einem fest zugeordneten Fach, fragt Roger „Andere Rolle eingelegt?“ und schlägt passende Spulen vor.
- Bis zur Antwort wird von diesem Fach nichts abgezogen. Drucke bleiben so lange offen.
- Rollen mit bekanntem Bambu-Chip oder mit Nummer in der Druckerbezeichnung werden ohne Nachfrage übernommen.

## 1.14.1
- Filamentlager: Der Gewichtsknopf steht jetzt immer unter dem Farbnamen.

## 1.14.0
- Roger als eigene App: Adresse mit Port 8100 öffnen und auf den Home-Bildschirm legen. Einrichtung über das Menü > „Handy-App einrichten“.
- Der Zugang ist aus, bis in Home Assistant eine PIN festgelegt wird. Nach 5 falschen Versuchen ist er 5 Minuten gesperrt.
- Bambu-Anmeldung und PIN lassen sich nur in Home Assistant ändern.

## 1.13.0
- Fertige Drucke werden automatisch von der Fremdspule im AMS-Fach abgezogen (Slicer-Menge). Mit „Rückgängig“ lässt sich jede Buchung zurücknehmen.
- Abgebrochene Drucke und Fächer ohne erkannte Spule bleiben offen und werden von Hand entschieden. Drucke von vor dem Update werden nicht abgezogen.
- Gewicht eintragen: Waage minus Leerspule. Das Leergewicht wird je Hersteller vorgeschlagen.
- Bambu-Spulen behalten ihr zuletzt gemessenes Gewicht, auch wenn sie nicht im AMS stecken.
- Suche und Filter nach Material, Hersteller, „Gerade im AMS“ und „Fast leer“.
- Warnung bei wenig Filament (Standard 150 g) mit Link zum Nachbestellen. Optional als Nachricht über Home Assistant.
- Preisrechner und Preise je Material; Preise stehen auch bei den letzten Drucken.
- Neue Berechtigung: Zugriff auf die Home-Assistant-API, nur für die Nachricht.

## 1.12.0
- Neu im Filamentlager: „Excel-Liste importieren“ (.xlsx) mit Vorschau vor dem Speichern.
- Vorhandene Spulen bleiben unverändert, nur fehlende Nummern kommen dazu.
- Bambu-Farben sind optional. Sie bekommen keine Nummer und werden beim Anlegen über „Bambu-Spule“ per RFID ergänzt statt doppelt gespeichert.

## 1.11.1
- AMS-Abfrage repariert: Roger wartet jetzt auf die echten AMS-Daten und fragt bei Bedarf erneut nach.
- „Aktualisieren“ fordert einen neuen Bericht vom Drucker an (höchstens einmal pro Minute, wenn schon Daten da sind).
- „Verbunden“ erscheint erst, wenn AMS-Daten angekommen sind.
- Navigation auf dem Handy: Beschriftungen haben mehr Platz.

## 1.11.0
- Neues Cockpit-Design in Carbon und Rot, ohne Markenlogos.
- AMS 1 und AMS 2 lassen sich antippen und zeigen alle vier Fächer.
- Feste Fachzuordnungen lassen sich wieder aufheben.
