# ETA Heizung für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/winslus/HA-ETA/actions/workflows/validate.yml/badge.svg)](https://github.com/winslus/HA-ETA/actions/workflows/validate.yml)

Custom-Integration für Heizungen von **ETA Heiztechnik** (Pellets, Hackgut, Scheitholz, Wärmepumpe …) mit ETAtouch-Bedienung. Die Integration spricht lokal die REST-API der Heizung an (`http://<IP>:8080/user/...`) und soll alle verfügbaren Werte als Sensoren und, wenn erlaubt, als steuerbare Entitäten bereitstellen.

> **Status:** frühes Gerüst. Einrichtung und Verbindungstest funktionieren, Entitäten folgen.

## Voraussetzungen

- ETA-Heizung mit ETAtouch-Display
- Webservices am Gerät aktiviert (bzw. über [meinETA](https://www.meineta.at) freigeschaltet)
- Home Assistant 2025.1 oder neuer

## Installation über HACS

1. HACS → ⋮ → *Benutzerdefinierte Repositories* → `https://github.com/winslus/HA-ETA`, Kategorie **Integration**.
2. „ETA Heizung“ installieren und Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → ETA Heizung*.

### Manuell

Ordner `custom_components/eta` nach `config/custom_components/eta` kopieren und Home Assistant neu starten.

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

## English

Home Assistant custom integration for ETA heating systems via the local ETAtouch REST API. Read-only by default; writing values must be explicitly enabled in the integration options.

## Lizenz

MIT
