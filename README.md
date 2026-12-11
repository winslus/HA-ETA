# ETA Heizung für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/winslus/HA-ETA/actions/workflows/validate.yml/badge.svg)](https://github.com/winslus/HA-ETA/actions/workflows/validate.yml)

Custom-Integration für Heizungen von **ETA Heiztechnik** (Pellets, Hackgut, Scheitholz, Wärmepumpe …) mit ETAtouch-Bedienung. Die Integration spricht lokal die REST-API der Heizung an (`http://<IP>:8080/user/...`) und soll alle verfügbaren Werte als Sensoren und, wenn erlaubt, als steuerbare Entitäten bereitstellen.

> **Status:** frühe Version. Einrichtung, Sensoren und (optional) schreibbare Entitäten sind vorhanden.

## Voraussetzungen

- ETA-Heizung mit ETAtouch-Display
- Webservices am Gerät aktiviert (bzw. über [meinETA](https://www.meineta.at) freigeschaltet)
- Home Assistant 2025.1 oder neuer

## Installation über HACS

1. HACS → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/winslus/HA-ETA`, Kategorie **Integration**.
2. „ETA Heizung“ installieren und Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → ETA Heizung*.

### Manuell

Ordner `custom_components/eta_heiztechnik` nach `config/custom_components/eta_heiztechnik` kopieren und Home Assistant neu starten.

## Konfiguration

| Feld | Beschreibung |
| --- | --- |
| Host | IP-Adresse oder Hostname der Heizung |
| Port | Port der REST-API, Standard `8080` |

### Optionen

| Option | Standard | Beschreibung |
| --- | --- | --- |
| Schreiben erlauben | aus | Nur wenn aktiviert, darf die Integration Werte (Sollwerte, Betriebsarten, Schalter) in die Heizung schreiben. Sonst ist sie rein lesend. |
| Abfrageintervall | 60 s | Wie oft Werte abgefragt werden |

## Entitäten

Beim Start liest die Integration einmal das Menü der Heizung (`/user/menu`) und zu jedem Eintrag die Metadaten (`/user/varinfo`). Daraus entstehen automatisch die passenden Entitäten, deshalb funktioniert das mit jedem ETA-Modell. Jedes Modul der Heizung (Kessel, Puffer, Heizkreis, Warmwasser …) wird ein eigenes Gerät.

| Variable in der Heizung | Nur lesen (Standard) | Mit „Schreiben erlauben“ und schreibbar |
| --- | --- | --- |
| Zahlenwert (Temperatur, Leistung, Gewicht …) | `sensor` mit Einheit | `number` mit Min/Max aus der Heizung |
| Ein/Aus, Ja/Nein | `binary_sensor` | `switch` |
| Auswahl (z. B. Betriebsart) | `sensor` (Aufzählung) | `select` |
| Text, Zeitfenster | `sensor` (Zeitfenster standardmäßig deaktiviert) | `sensor`, schreibbar über den Dienst `eta_heiztechnik.set_value` |

Dazu kommen `binary_sensor` *Störung* und `sensor` *Aktive Störungen* aus `/user/errors`. Jede Entität hat das Attribut `uri`.

### Dienst `eta_heiztechnik.set_value`

Nur vorhanden, wenn bei mindestens einer Heizung „Schreiben erlauben“ aktiv ist.

```yaml
service: eta_heiztechnik.set_value
data:
  uri: /120/10101/12113/0/1082   # oder entity_id: ...
  value: 21                      # Anzeigewert, bei Auswahlen der Text
  begin: "06:00"                 # nur für Zeitfenster
  end: "22:00"
```

Werte werden vor dem Schreiben gegen Min/Max der Heizung geprüft. Mit `raw: true` wird der Wert unverändert gesendet.

## English

Home Assistant custom integration for ETA heating systems via the local ETAtouch REST API. Read-only by default; writing values must be explicitly enabled in the integration options.

## Lizenz

MIT
