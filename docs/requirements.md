# Requirements — Bubble-Crash-Dashboard

## Vision

**These (wörtlich, Auftraggeber):** „Jede Wirtschafts- und Börsenblase endet mit einer Umverteilung von Schulden. Schulden können nicht mehr beglichen werden und Banken gehen bankrott."

Das System prüft diese These empirisch und macht sie zum Frühwarnsystem: Es leitet Indikatoren aus ihr ab — Kredit- und Schuldenausweitung, Schuldendienstlast, Bankausfälle, bestätigend die Yield Curve —, backtestet sie gegen die großen Krisen seit 1970 und veröffentlicht einen regelmäßig aktualisierten Gefahrenstatus als statisches Dashboard auf GitHub Pages. Der Backtest ist eine ehrliche Falsifikation: Fehlalarme und Auslassungen werden offengelegt; die These darf abgeschwächt oder widerlegt werden, wenn die Evidenz es verlangt.

**Bestätigte Entscheidungen (verbindlich, Auftraggeber):**

- **Scope:** USA, 1970 bis heute — nur Länder mit ausreichender Datenlage; Japan entfällt, weil DSR und Margin Debt strukturell fehlen (Nutzerentscheidung 2026-12-13). Referenzkrisen, soweit die Datenlage es erlaubt: Oktoberkrach 1987, Dotcom 2000, Finanzkrise 2008, COVID 2020; 2022 optional (OQ-007). 1929 ausgenommen (Datenlage).
- **Deliverable:** statische `dashboard.html` (Hauskonvention: eine Datei, aktualisiert von Python-Skripten unter `scripts/`, Kernlogik unter `core/`, `engines/`, `generators/`), veröffentlicht auf GitHub Pages; das Dashboard lädt clientseitig die committete `data/dashboard_data.json` (FR-018, FR-019, C-008).
- **Datenquellen:** nur freie Quellen — FRED (Schulden-, Kredit-, Zinsdaten, Bankausfälle; mit kostenlosem API-Key als bewusste Ausnahme, Nutzerentscheidung 2026-12-13), Stooq (Marktdaten, keyless), Yahoo Finance (Ergänzung, keyless); Einschränkungen: C-001–C-007.
- **Prüfungsstil:** ehrlich falsifizieren (FR-016).

Abgedeckt sind die USA; weitere Länder werden nur aufgenommen, wenn die freien Quellen die Indikatoren ausreichend tragen (OQ-006). Rollen: Betreiber (führt Skripte aus, veröffentlicht), Analyst (prüft Indikatoren und Backtest), Leser (liest das veröffentlichte Dashboard).

## Funktionale Anforderungen (FR)

| ID | Titel | User Story | Priority | Status |
|---|---|---|---|---|
| FR-001 | Marktdaten abrufen | Als Betreiber will ich die Tageskurse der Referenzindizes (S&P 500, NASDAQ Composite) keyless abrufen — aus Stooq oder Yahoo Finance, je Verfügbarkeit, mit dokumentierter Quellenwahl je Abruf —, damit das Dashboard ohne Zugangsdaten läuft (Zugangsrisiken: C-005, OQ-009). | High | Offen |
| FR-002 | FRED-Serien abrufen | Als Betreiber will ich die benötigten FRED-Serien über die offizielle REST-API mit kostenlosem API-Key (Actions-Secret `FRED_API_KEY`) laden und ohne Key auf den keylosen CSV-Endpunkt `fredgraph.csv` mit Retry degradieren; Abweisungen werden als Datenlücke ausgewiesen (NFR-004, OQ-001-Antwort 2026-12-13), damit der Datenabruf verlässlich läuft und Ausfälle sichtbar bleiben (C-001). | High | Offen |
| FR-003 | Rohdaten cachen | Als Analyst will ich jeden Abruf roh auf Platte gecacht haben (Quelle, Serie, Abrufzeitpunkt), damit Backtests reproduzierbar und offline wiederholbar sind; der Cache wird nie committet (NFR-006). | High | Offen |
| FR-004 | Lücken ausweisen | Als Analyst will ich fehlende oder fehlerhafte Abrufe als „nicht verfügbar" ausgewiesen bekommen statt still interpoliert, damit kein still verfälschtes Bild entsteht. | High | Offen |
| FR-005 | Credit-to-GDP-Gap | Als Leser will ich je Land den Credit-to-GDP-Gap als Quartalsreihe sehen (BIS-Methodik, lokal berechnet nach C-002), damit ich prüfe, ob der Kredit vor den Referenzkrisen über den Historientrend hinauswuchs. | High | Offen |
| FR-006 | Haushaltsschuldenquote | Als Leser will ich je Land die Haushaltsschuldenquote samt Wachstumsraten (3 und 5 Jahre) sehen, damit ich die Kreditausweitung der Haushalte vor einer Blase verfolge. | High | Offen |
| FR-007 | Unternehmensschuldenquote | Als Leser will ich je Land die Unternehmensschuldenquote (nichtfinanzielle Unternehmen) samt Wachstumsraten (3 und 5 Jahre) sehen, damit ich die Kreditausweitung der Unternehmen vor einer Blase verfolge. | High | Offen |
| FR-008 | Debt-Service-Ratio | Als Leser will ich je Land die Debt-Service-Ratio sehen, soweit die freien Quellen sie liefern (fehlende Länder als „nicht verfügbar"), damit ich erkenne, wann Zins- und Tilgungslast die Einkommen überfordert. | Medium | Offen |
| FR-009 | Margin Debt | Als Leser will ich für die USA das Margin Debt relativ zur Marktkapitalisierung sehen, damit ich die Kreditfinanzierung der Aktienblase einordne (Quartalstakt, C-007). | Medium | Offen |
| FR-010 | Bankausfälle | Als Leser will ich die jährliche Anzahl US-Bankausfälle sehen, damit ich das Schuldenumverteilungs-Ereignis der These direkt beobachte (US-only, C-004, OQ-005). | High | Offen |
| FR-011 | Yield Curve | Als Leser will ich die Yield Curve (USA: 10y−3m und 10y−2y; weitere Länder nach Verfügbarkeit) als sekundären Bestätigungsindikator sehen, damit ich ein Vorzeichen neben den Schuldendaten habe, das nie allein alarmgebend ist (OQ-003). | Medium | Offen |
| FR-012 | Composite-Score | Als Leser will ich je Land einen Composite-Score aus den verfügbaren Indikatoren — mindestens ein Schulden-/Kreditindikator muss verfügbar sein, sonst bleibt der Score „nicht verfügbar" und die Yield Curve wirkt nie allein (FR-011) —, damit ich auf einen Blick sehe, wie weit die Schuldenlage dem Muster vor einer Referenzkrise gleicht (Gewichte und Schwellen zentral dokumentiert, OQ-003; unvollständige Indikatorbasis gekennzeichnet, nie still grün). | High | Offen |
| FR-013 | Referenzkrisen und Crash-Window | Als Analyst will ich eine feste, konfigurierbare Liste der Referenzkrisen — je Referenzindex und dokumentiertem Crash-Window (OQ-002; 2022 offen, OQ-007; 1929 ausgenommen) —, damit der Backtest nachvollziehbar und reproduzierbar bleibt. | High | Offen |
| FR-014 | Signale prüfen | Als Analyst will ich je Referenzkrise und Indikator wissen, ob ein Signal vorausging und mit welcher Lead Time, damit ich die Frühwarnkraft der These messe (Signal-Schwellen, OQ-004). | High | Offen |
| FR-015 | Backtest-Kennzahlen | Als Analyst will ich Precision, Recall, Fehlalarme und Auslassungen — gesamt und je Indikator — berechnet bekommen, damit ich die These quantifiziert und nicht nur anekdotisch prüfe. | High | Offen |
| FR-016 | Falsifikationsbericht | Als Leser will ich Fehlalarme und Auslassungen einzeln aufgelistet und eine ungeschönte Gesamtbewertung der These, damit ich dem Gefahrenstatus nicht blind vertraue; die These darf abgeschwächt oder widerlegt werden. | High | Offen |
| FR-017 | Gefahrenstatus | Als Leser will ich je Land den Gefahrenstatus in vier Stufen (grün, gelb, orange, rot) mit Treiberliste und Datum des letzten Stufenwechsels, damit ich sofort sehe, welche Indikatoren alarmieren (Stufen-Schwellen, OQ-003). | High | Offen |
| FR-018 | Dashboard | Als Leser will ich eine statische `dashboard.html`, die clientseitig die committete `data/dashboard_data.json` lädt (CSS/JS inline oder aus dem Repo, kein CDN) und ohne Server läuft, damit ich den Gefahrenstatus ohne Installation verfolge; das Dashboard zeigt aktuelle Indikatorwerte je Land mit Quelle und Datenstand, den Gefahrenstatus, den historischen Signalverlauf mit markierten Crash-Fenstern, die Backtest-Kennzahlen, den Falsifikationsbericht samt Limitationen und den Erzeugungszeitstempel. | High | Offen |
| FR-019 | Deploy auf GitHub Pages | Als Betreiber will ich aktualisierte Daten und Dashboard per Skript (`scripts/`) oder GitHub-Actions-Workflow mit `git push` auf den Pages-Branch bzw. das Pages-Verzeichnis veröffentlichen, damit die Gefahrenlage öffentlich sichtbar wird — zusätzlich enthält das Artifact ein index.html (Kopie von dashboard.html), damit die Pages-Root-URL das Dashboard direkt zeigt (Nutzerentscheidung 2026-12-13) —; veröffentlicht werden nur `dashboard.html`, das `index.html` (Kopie) und die generierte Daten-JSON, keine Rohdaten (NFR-006, C-008). | High | Offen |
| FR-020 | KI-Schulden | Als Leser will ich die Schuldenfinanzierung der KI-Infrastruktur — Hyperscaler, Rechenzentrumsbetreiber und Zweckgesellschaften, Anleihen wie Private Credit — als eigenen Indikator sehen, damit ich prüfe, ob eine KI-Kapitalblase über Schulden statt Eigenkapital finanziert wird (Datenquelle offen, OQ-010); fehlt eine belastbare freie Quelle, wird der Indikator als „nicht verfügbar" ausgewiesen (FR-004), nie geschätzt. | High | Offen |

## Nicht-funktionale Anforderungen (NFR)

| ID | Titel | Requirement | Category | Priority | Status |
|---|---|---|---|---|---|
| NFR-001 | Update-Häufigkeit | Ein einziger Skriptlauf genügt für das Tages-Update: Marktdaten auf den letzten Handelstag, FRED-Serien auf den letzten Veröffentlichungsstand; jede angezeigte Zahl nennt ihren Datenstand. | Availability | High | Offen |
| NFR-002 | Laufzeit | Kaltlauf (alle Abrufe, Indikatoren, Backtest, Dashboard-Erzeugung) dauert ≤ 10 Minuten; Warmlauf aus dem Cache ≤ 60 Sekunden. | Performance | High | Offen |
| NFR-003 | Reproduzierbarkeit | Bei unverändertem Cache liefern Indikatoren, Backtest-Kennzahlen und Composite-Score identische Ergebnisse (Zeitstempel ausgenommen); der Backtest liest ausschließlich Cache-Daten. | Maintainability | High | Offen |
| NFR-004 | Robustheit gegen Datenlücken | Ein fehlender oder abgewiesener Abruf (z. B. HTTP 403, Rate-Limit) bricht den Lauf nicht ab: betroffene Indikatoren werden als „nicht verfügbar" ausgewiesen, der Rest bleibt aktuell; jede Lücke wird mit Serie und Zeitraum gemeldet. | Availability | High | Offen |
| NFR-005 | Veröffentlichungslatenz | Von abgeschlossenem Daten-Refresh bis zur Sichtbarkeit auf GitHub Pages vergehen ≤ 60 Minuten. | Performance | High | Offen |
| NFR-006 | Repo-Größe | Täglicher Update-Betrieb bläht die Git-Historie nicht auf: die aktuelle `data/dashboard_data.json` wird ohne Historienwachstum geführt (z. B. ersetzender Push auf den Pages-Branch), Snapshots der Datenhistorie werden höchstens wöchentlich committet (OQ-008), Rohdaten/Cache nie; Repo-Größe bleibt < 1 GB. | Scalability | High | Offen |

## Constraints (C)

| ID | Titel | Constraint | Category | Source | Priority | Status |
|---|---|---|---|---|---|---|
| C-001 | Freie Quellen | Nur freie Quellen: FRED (mit kostenlosem API-Key als bewusste Ausnahme, Nutzerentscheidung 2026-12-13), Stooq und Yahoo Finance keyless; keine bezahlten APIs. | Technical | FRED Terms of Use / API v2, 2025-11 | High | Offen |
| C-002 | BIS-Spiegelung | Globale BIS-Daten sind ohne BIS-API nicht vollständig erhältlich. FRED spiegelt BIS-Kreditreihen (Total Credit to Non-Financial Sector, rund 40 Volkswirtschaften) nur teilweise: Länder- und Zeitraumabdeckung variieren, viele Serien beginnen um 1990 oder später; die fertige Gap-Serie spiegelt FRED nicht durchgängig — der Credit-to-GDP-Gap wird lokal nach dokumentierter BIS-Methodik berechnet. | Technical | | High | Offen |
| C-003 | Abdeckung vor 1990 | FRED-Serienabdeckung vor ~1990 ist begrenzt; einzelne Backtests (v. a. Oktoberkrach 1987) laufen mit reduzierter Indikatoranzahl, im Dashboard ausgewiesen. | Technical | | High | Offen |
| C-004 | Bankausfälle US-only | Die verfügbare Bankausfall-Statistik (FDIC, via FRED gespiegelt, ab 1934) deckt nur die USA ab; eine freie globale Bankausfall-Reihe existiert nicht — der Umverteilungs-Indikator bleibt US-zentriert (OQ-005). | Technical | | High | Offen |
| C-005 | Stooq/Yahoo-Qualität | Historientiefe variiert je Instrument, Kursbereinigungen (Splits/Dividenden) können revidieren, der Yahoo-Endpunkt ist inoffiziell und rate-limit-gefährdet; Stooqs CSV-Download ist mindestens seit 2026-12 durch eine Anti-Bot-Wand (SHA-256-Challenge) geschützt und blieb laut Fallevidenz vom 2026-12-09 selbst nach gelöster Challenge verweigert, mit API-Key-Seite als Ausweg — deshalb Cache (FR-003) und Quellenwahl je Abruf (FR-001, OQ-009) statt Absturz. | Technical | | High | Offen |
| C-006 | Revidierte Daten | Der Backtest läuft auf revidierten Endständen (FRED-Revisionen), nicht auf den Echtzeitdaten der jeweiligen Epoche — die Prognosekraft kann überschätzt sein; als Limitation im Dashboard ausgewiesen. | Technical | | High | Offen |
| C-007 | Margin-Debt-Takt | Margin-Debt- und Marktkapitalisierungs-Serien auf FRED sind niederfrequent (Quartalswerte, Z.1; Marktkapitalisierung teils jährlich); der Indikator aktualisiert entsprechend selten, die feineren monatlichen FINRA-Rohdaten liegen außerhalb der erlaubten Quellen. | Technical | | Medium | Offen |
| C-008 | GitHub Pages | GitHub Pages hostet nur statische Inhalte — keine Serverkomponente, alles Client-seitige; veröffentlicht werden nur `dashboard.html`, das `index.html` (Kopie) und die generierte Daten-JSON. Nutzungsgrenzen laut Doku: veröffentlichte Site ≤ 1 GB, Bandbreite 100 GB/Monat (Soft-Limit), Repo-Empfehlung < 1 GB; deshalb NFR-006. Pages muss je Repo einmal aktiviert werden, und die Push-Trigger der Deploy-Workflows sind laut Fallevidenz unzuverlässig — der Deploy (FR-019) verifiziert den Workflow-Run und stößt ihn notfalls manuell an. Nach Fleet-Politik pushed der Mensch, nicht der Agent: das Skript bereitet den Publish-Commit vor und meldet den ausstehenden Push. | Technical | GitHub-Pages-Nutzungsgrenzen | High | Offen |

## Glossar und offene Fragen

Domainbegriffe: [glossary.md](glossary.md). Offene Fragen: [open_questions.md](open_questions.md) — offen: OQ-005, OQ-007, OQ-008, OQ-009; OQ-010 blockiert FR-020.
