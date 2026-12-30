# Solution Design — Bubble-Crash-Dashboard

Stage-2-Design (2026-12-13) auf Basis von `docs/requirements.md` (FR-001–FR-004, FR-013–FR-019,
FR-025–FR-030, NFR-001–NFR-006,
C-001–C-008), `docs/glossary.md` und den am 2026-12-13 gelösten OQ-001–OQ-004
(`docs/open_questions.md`). Bewährte Muster des Schwester-Repos `bobcat7849/market-signals`
(öffentliche Referenz, geprüft 2026-12-13): Source-Ladder (frisch → stale → fehlend), FRED-Auth mit
injizierbarem Transport, deterministische Snapshot-CSVs + `meta.json`, Jinja-Render zu statischem HTML,
Monthly-Workflow mit Pages-Artifact-Deploy, Fixture-Tests ohne Shipped-Data-Assertions. Dieses Projekt
ist ein **eigenes Repo**, kein zweites Dashboard in market-signals (Nutzerentscheidung).

Nachtrag 2026-12-16 (Issue #8, OQ-010-Antwort): FR-028/FR-029 (KI-Schulden) und die Bankaktien-Beobachtung
(heute Teil von FR-029) — Entscheidungen D-16/D-17; alle neuen Quellen am 2026-12-16 live
verifiziert (§ 3).

Nachtrag 2026-12-27 (Anforderungsänderung, Nutzerentscheidung): Kapitelstruktur und drei Thesen
(FR-025–FR-027; FR-018/FR-025 angepasst) — Entscheidungen D-20–D-26 in § 13; D-19 (Öffnungszustände,
Sektionsliste) und § 7a (Layout-Pin) dort ersetzt, D-18/§ 5/§ 6 ergänzt. Bestehendes Material wird
recycelt — keine neuen Quellen (C-001), keine neuen Schwellen (OQ-003/OQ-004).

Nachschärfung 2026-12-27 (Issue #13, Nutzerentscheidungen; FR-018/FR-025 fortgeschrieben):
Kapitel 2 nur Zuordnung, Kapitel 3 Backtesting pro These, übrige Blöcke im Anhang, keine
Methodik-Sektion — Entscheidungen D-27–D-32 in § 13; sie ersetzen/ergänzen D-20/D-21/D-23/D-24/
D-25/D-26 wie dort markiert.

Nachschärfung 2026-12-28 (Nutzerentscheidungen): sichtbare Titel/Nav-Labels ohne „Kapitel",
Kapitel 1 nur Titel, Überschrift und die drei Thesen (Ober-These und Lesehilfe entfallen),
Footer entfällt — D-33, § 13. Zweite Runde: Summary-Hinweistexte entfallen, Navigation trägt
die vollen Titel — D-34. Dritte Runde (Ticket #15): Backtesting und Bewertung je These in
einem Kapitel, Stamp-Zeile entfällt — D-35. Review-Fix: Thesen-JSON entschlackt
(SCHEMA_VERSION → 4) — D-36. Vierte Runde (Ticket #16): Thesen und Zuordnung verschmolzen
(5 Sektionen), einheitliche These-Kapitel, Sparklines im Backtest — D-37. Fünfte Runde
(Ticket #17): Backtest-Tabellen vollständig — alle 18 Kapitel-1-Einträge je These,
Erklärungssatz je Zeile, Sparkline-Wiederholung statt Einmaligkeit — D-38.

**Namens-Festlegungen (Vorschlag, vom Nutzer überschreibbar):** Repo
`bobcat7849/bubble-crash-dashboard`, Pages <https://bobcat7849.github.io/bubble-crash-dashboard/>,
Composite-Indikator **Schuldendruck-Index (SDI)** — benennt genau, was die Gewichte kodieren
(Schuldenaufbau als Druck vor der Umverteilung); weicht glossar-gemäß „Gefahrenscore" aus.

Die Antworten zu OQ-002/OQ-003/OQ-004 sind Werte-Pins, die die Spezifikation ausdrücklich an die
Design-Zeit delegiert (FR-013, FR-014) — dafür gilt: keine Anforderung geändert.

## 1. Problem

Die Schuldenumverteilungs-These soll empirisch geprüft und zum Frühwarnsystem werden: Indikatoren aus
Schulden-, Kredit- und Zinsdaten werden gegen die Referenzkrisen seit 1970 backgetestet (ehrliche
Falsifikation), und ein monatlich aktualisierter Gefahrenstatus je Land wird als statisches
Dashboard auf GitHub Pages veröffentlicht — ohne Server, ohne Kosten, ohne Blackbox (C-001, C-008).

## 2. Lösungsübersicht und Datenfluss

Ein GitHub-Actions-Workflow (Push auf `main`, monatlicher Cron + manueller Dispatch) läuft eine
Python-Pipeline; der Betreiber kann dieselbe Pipeline lokal über `scripts/` starten (NFR-001: ein
Lauf genügt).

```
push main (ohne dashboard.html/data/**) + cron "23 5 1 * *" + workflow_dispatch (run_date-Override)
  → Actions-Job (ubuntu, Python 3.12):
      core/fetch_fred.py    REST-API mit FRED_API_KEY (primär)
                            → ohne Key: fredgraph.csv keyless + Retry (D-02)
      core/fetch_market.py  Yahoo-Chart-API primär, Stooq keyless Fallback (D-05)
      core/fetch_sec.py     SEC EDGAR companyfacts keyless (D-16): 6 Korb-Firmen
                            → cache/ je Firma×Tag; jede Ausnahme → Lücke
      core/fetch_alpha.py   Alpha Vantage Fundamentals (Fallback bei SEC-Abweisung,
                            ALPHA_VANTAGE_API_KEY): 2 GETs je Firma (CASH_FLOW/BALANCE_SHEET)
        → cache/            Raw-CSV je Serie + meta.json (Quelle, Serie, Abrufzeitpunkt;
                            nie committet — FR-003, NFR-006)
      core/indicators.py    Credit-Gap, Schuldenquoten, DSR, Margin Debt, Bankausfälle,
                            Yield Curve — release-lag-geprüft, „nicht verfügbar" statt Füllung
      core/composite.py     SDI thesenfest gewichtet → Gefahrenstatus 4 Stufen (D-08)
      engines/backtest.py   Crash-Window ≥ 20 %/12 M → Treffer, Fehlalarm, Lead Time,
                            Precision/Recall, Falsifikationsbericht (D-06, D-11)
      generators/render.py  Jinja → site/dashboard.html + byteidentische site/index.html
                            (Root-URL) + site/data/dashboard_data.json
  → upload-pages-artifact → deploy-pages            (NFR-005: Minuten)
  → monatlicher Snapshot-Commit: dashboard.html (ersetzt), data/dashboard_data.json
    (ersetzt), data/history/YYYY-MM.json (angehängt — Drossel NFR-006)
```

Alles unterhalb von `cache/` ist eine reine Funktion von `(cache, Stichtag)` — die eine Test-Seam
dieses Systems (§ 9); der Backtest liest ausschließlich Cache-Daten (NFR-003).

## 3. Verifizierte Datenquellen (Design-Zeit-Prüfung 2026-12-13; #8-Zeilen live 2026-12-16)

| Indikator | Quelle / Serie | Frequenz | Verfügbar ab | Status |
|---|---|---|---|---|
| Credit-Gap US | BIS via FRED (Release 325), adjusted for Breaks | Quartal | Q4 1945 | verifiziert (Release-Seite) |
| Haushalts-/Unternehmensquote | BIS via FRED, %-of-GDP-Varianten | Quartal | US 1945 | Serienfamilie verifiziert; exakte IDs je Sektor: Ticket 2 live verifizieren |
| DSR US | FRED `TDSP` (Haushalts-DSR, Fed-Release) | Quartal | 2005-Q1 | live verifiziert 2026-12-13: Realbeginn 2005-Q1, ältere Stände nur als ALFRED-Vintages; DSR vor 2005 „nicht verfügbar" → 1987/2000 ohne DSR; 14-%-Schwelle unverändert |
| Margin Debt US | FRED `BOGZ1FL663067003Q` (Z.1, Brokers Margin-Receivables); Marktkap `NCBEILQ027S` (im Schwester-Repo verifiziert, 1945-Q4+) | Quartal | ~ab Z.1-Historie | Proxy-Serie verifiziert; Grobheit per C-007 ausgewiesen |
| Bankausfälle US | FRED `BNKTTLA641N` (FDIC Failures and Assistance Transactions) | Jährlich | 1934 | verifiziert |
| Yield US | `T10Y3M` (ab 1982-04), `T10Y2Y` (ab 1976-06) | Täglich | s. Spalte | verifiziert (T10Y3M auch im Schwester-Repo) |
| Referenzindizes | Yahoo `^GSPC`, `^IXIC`; Fallback Stooq keyless | Täglich | Spans je Symbol in config gepinnt; gegen Endpunkt verifizieren (Ticket 2/6) | Schwester-Muster D-21: gepinnte Epoch-Spans, Browser-UA, Density-Guard (≥ 200 Bars/Jahr, sonst ehrlicher Abbruch), nie `range=max` |
| FRED-Auth | REST `api.stlouisfed.org/fred/series/observations` mit `FRED_API_KEY`; ohne Secret: `fredgraph.csv` + Retry + Lücken-Ausweis | — | — | Nutzerentscheidung OQ-001; Secret-Kopie = Nutzer-Wizard-Schritt |
| KI-Korb (FR-028) | SEC EDGAR `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, keyless, deklarierter User-Agent; 6 Firmen (D-16) | Quartal (XBRL-Fakten) | je Firma ab erster 10-Q (CoreWeave ab 2024-12-31) | live verifiziert 2026-12-16 (EDGAR-Firmenseiten + companyconcept): CIKs und Tag-Matrix s. D-16; 403 Rate-Threshold → Lücke (§ 12) |
| KI-Korb-Fallback (FR-028) | Alpha Vantage Fundamentals API (`CASH_FLOW`, `BALANCE_SHEET`), kostenloser Key `ALPHA_VANTAGE_API_KEY`, 25 Abrufe/Tag, 1 Abruf/Sekunde | Quartal | je Firma verfügbare Historie (live 2026-12-20: 81 Quartale, META 64–67, CRWV 12) | live verifiziert 2026-12-20 für alle 6 Ticker; `longTermDebt` fehlt bei ORCL im neuesten Quartal → `shortLongTermDebtTotal − shortTermDebt` (D-16) |
| Kreditspreads (FR-029) | FRED `BAMLC0A0CM` (US Corporate gesamt), `BAMLC0A4CBBB` (BBB), `BAMLH0A0HYM2` (High Yield) — ICE BofA OAS | Täglich (Close), %, NSA | rollierend ~3 Jahre (ICE liefert FRED seit 2026-04 nur noch 3 Jahre) | live verifiziert 2026-12-16 (Serienseiten; Letztwerte 1,03/1,28/3,91 pp per 2026-12-15); `fredgraph.csv` keyless antwortete nicht (Timeout) — Lauf über die D-02-Ladder |
| Bankenindex (FR-029) | Yahoo `^BKX` (KBW Bank Index); Alternative `KBE` (ETF-Proxy) | Täglich | 1993-02-22 | live verifiziert 2026-12-16 über den Chart-Endpunkt aus `fetch_market.py`: 8 513 Bars, 251,8/Jahr — Density-Guard bestanden; KBE ab 2005-11-15 verifiziert |
| KI-Dealliste (FR-028) | `curated/ki_deals.json` — operator-gepflegt, committet (kein Abruf) | — | — | Inhalt operator-owned; Tests asserten nie den Inhalt, nur Verhalten mit Fixtures (DoR) |

Anfrage-Budget: 22 Abrufe pro Kaltlauf — 13 FRED (10 bestehende + 3 OAS), 3 Yahoo-Indizes
(2 Referenz + `^BKX`), 6 SEC-companyfacts (je ~5–15 MB; die größten Einzeldownloads) — weit unter
NFR-002 (≤ 10 min; die 6 SEC-Downloads mit Parsing bleiben einstellig in Minuten). Nur wenn SEC
abweist und der Alpha-Vantage-Key gesetzt ist, kommen bis zu 12 Alpha-Abrufe hinzu (6 Firmen ×
`CASH_FLOW`/`BALANCE_SHEET`; Free-Limit 25/Tag).
Kunde ich nie: der Cache wird nie committet; veröffentlicht werden nur `dashboard.html`,
`index.html` (byteidentische Kopie, damit die Root-URL das Dashboard zeigt) und
`data/dashboard_data.json` (C-008, NFR-006; Nutzerentscheidung 2026-12-13).

## 4. Entscheidungen

- **D-01 Repo & Name: `bobcat7849/bubble-crash-dashboard`, Pages via offizielle Actions
  (`upload-pages-artifact` + `deploy-pages`), kein gh-pages-Branch.** Rationale: das Schwester-Repo
  beweist das Muster (atomar, letzte Version überlebt fehlgeschlagene Runs). Trade-off: Pages muss je
  Repo einmal auf „GitHub Actions" gestellt werden (Wizard-Schritt, C-008).
- **D-02 FRED mit Key, keyless als Degrad (OQ-001-Antwort):** primär offizielle REST-API mit
  `FRED_API_KEY` (Secret, vom Nutzer aus market-signals kopiert — repo-spezifisch); fehlt das Secret,
  läuft der Lauf keyless über `fredgraph.csv` mit Retry (z. B. 3 Versuche) und weist abgewiesene
  Serien als Datenlücke aus (NFR-004). Ein fehlender Key ist absichtlich KEIN harter Fehler (anders als
  im Schwester-Repo D-02) — der Nutzer will den keylosen Betrieb als Degrad. Der Modus („keyed"/„keyless")
  wird in `meta.json` und im Dashboard-Erzeugungs-Stempel ausgewiesen. Trade-off: ein vergessenes
  Secret fällt erst über den Modus-Ausweis auf, nicht als harter Lauf-Fehler.
- **D-03 Cache statt committeten Rohdaten (FR-003, NFR-006):** `cache/` (git-ignored) statt des
  committeten `data/raw` des Schwester-Repos — die Anforderungen hier verlangen „nie committet".
  **Kanonischer Pfad ist `cache/` (QA-Pin 2026-12-13):** `data/` bleibt exklusiv der
  veröffentlichten JSON vorbehalten (C-008); der Schwester-Name `data/raw/` wird bewusst NICHT
  übernommen — Ticket-Formulierungen mit `data/raw/` sind an `cache/` anzupassen.
  Reproduzierbarkeit (NFR-003) kommt aus der reinen `(cache, Stichtag)`-Funktion und den monatlichen
  JSON-Snapshot-Commits als Auditspur. Trade-off: keine git-Audit-Spur je Beobachtung; monatlicher
  Snapshot ist die kompakte Auditspur.
- **D-04 Source-Ladder (Schwester-§8-Muster, FR-004/NFR-004):** frischer Abruf → gecachte Serie
  („stale" mit Datum und Fehlertext) → „nicht verfügbar" mit Lückenmeldung (Serie + Zeitraum). Jede
  Ausnahme des Fetchers degradiert, nur Totalausfall bricht hart ab (Exit 1). Die Lücke erscheint im
  Lücken-Ausweis des Laufs und im Dashboard.
- **D-05 Marktdaten (FR-001, C-005, OQ-009-Annahme):** Yahoo-Chart-API primär (gepinnte Spans,
  Browser-UA, Density-Guard — Schwester-D-21-Muster), Stooq keyless nur best-effort als Fallback;
  die je Abruf antwortende Quelle wird in `meta.json` dokumentiert (FR-001: „dokumentierte
  Quellenwahl je Abruf"). Trade-off: der inoffizielle Yahoo-Endpunkt kann sich ändern — Drossel ist
  Cache + Ladder + ehrlicher Ausweis, kein Absturz.
- **D-06 Crash-Window (OQ-002-Antwort, FR-013):** Drawdown ≥ 20 % innerhalb von 12 Monaten, je
  Referenzindex. Window-Beginn = erster Schlusskurs, der ≥ 20 % unter dem laufenden Höchststand
  notiert (sofern binnen 12 Monaten nach diesem Höchststand); der Höchststand dient nur der
  Drawdown-Berechnung und bleibt als `peak_date` ausgewiesen; Window-Ende = Episodentief.
  (Re-Pin nach Ratifizierung durch QA TC-6.1, Review 2026-12-13.)
  Die feste, konfigurierbare Krisenliste (config) liefert Anker-Datenzeiträume; die Engine leitet das
  tatsächliche Window aus den Kursen ab und meldet Abweichung oder Nicht-Qualifikation (ehrlich).
  Referenzkrisen: 1987, Dotcom 2000, 2008, COVID 2020; 2022 über Config-Flag
  `include_2022: true` aufgenommen (OQ-007 bleibt offen, Reading (a) als Default, Berichts-Zusatz:
  Inflations-/Zinsschock, kein Schuldenereignis im Sinne der These).
- **D-07 BIS-Methodik lokal (C-002):** Credit-to-GDP-Gap = Kredit/BIP abzüglich einseitigem
  HP-Trend (λ = 1600, Quartal), Warm-up 40 Quartale; einseitig = kein Lookahead (NFR-003/§ 9 Canary).
  US: Gap ab ~1956 — deckt alle Referenzkrisen. Trade-off: leichte Abweichung von
  BIS-Publikationsgaps; dokumentiert in der Methodik-Sektion.
- **D-08 SDI thesenfest (OQ-003-Antwort, FR-017):** Gewichte direkt aus der These —
  Schulden-/Kreditfamilie 0,80, Bestätigung 0,20 (Tabelle § 5), zentral dokumentiert, NIE am
  Backtest kalibriert. Fehlende Indikatoren: Renormierung nur innerhalb der Schulden-Familie —
  die Familie trägt immer genau 0,80, solange ein Mitglied verfügbar ist (Formel § 5); fehlt sie
  komplett, gibt es keinen SDI-Wert und keine Gefahrenstufe, und die Yield Curve bleibt
  Bestätigungs-Overlay (FR-030, QA-Pin 2026-12-13). Abdeckungsgrad nominal ausgewiesen, „nie
  still grün" per Alarmlogik-Regel (§ 5). Stufenwechsel-Datum wird
  aus der monatlichen SDI-Historie zurückgerechnet — kein gespeicherter Zustand (NFR-003).
- **D-09 Absolute Literatur-Schwellen (OQ-004-Antwort, FR-014):** Tabelle § 5; jede Schwelle nennt
  ihre Quelle in der Methodik-Sektion. DSR- und Margin-Endwerte werden im Indikatoren-Ticket gegen
  die historische Spanne der Serie verifiziert und als Konstante gepinnt — Größenordnungs-Verifikation,
  ausdrücklich keine Backtest-Optimierung.
- **D-10 Bankausfälle beobachten, nie warnen (FR-029, These-Struktur):** Ausfälle sind das
  Umverteilungs-**Ergebnis** (koinaldent, nicht führend) — sie erscheinen als eigener
  Beobachtungs-Indikator und als „Umverteilung im Gang"-Kennzeichen (> 10/Jahr), gehen aber NICHT in
  den SDI ein. Trade-off: der these-nächste Indikator hebt den Gefahrenstatus nie — bewusst, denn er
  kann per Definition nicht vorauseilen.
- **D-11 Backtest-Mechanik (FR-014–FR-015):** monatliches Raster je Land, Release-Lag-Gating je
  Serie (config-Konstanten, Schwester-D-11-Muster); Signal-Episoden kollabieren aufeinanderfolgende
  Signalmonate; Signal-Window = 12 Monate vor Window-Beginn; Treffer = Episode beginnt im
  Signal-Window; Lead Time = Monate zwischen Episoden-Beginn und Window-Beginn; Fehlalarm = Episode,
  der kein Window-Beginn binnen 12 Monaten folgt; Assoziation zur nächstfolgenden qualifying window.
  Nicht prüfbare Krisen (Indikator-Abdeckung am Window-Beginn unter Mindestabdeckung, C-003) werden
  als „nicht prüfbar" ausgewiesen und zählen NICHT in den Recall — ehrlicher als eine Auslassung, die
  die These für Datenlücken büßen lässt. § 6.
- **D-12 Deploy & Drosselung (FR-019, NFR-005, NFR-006, C-008):** monatlicher Cron + Dispatch;
  jeder Lauf published per Artifact (NFR-005 ≤ 60 min). Das Artifact enthält genau drei Dateien:
  `dashboard.html`, `index.html` (byteidentische Kopie, damit die Root-URL das Dashboard zeigt)
  und `data/dashboard_data.json` (Nutzerentscheidung 2026-12-13). Commit-Drossel: NUR der monatlich
  geplante Lauf committet `dashboard.html` (ersetzt), `data/dashboard_data.json` (ersetzt) und
  `data/history/YYYY-MM.json` (angehängt, monatliche Auflösung — erfüllt NFR-006 „höchstens
  wöchentlich"); Dispatch-Läufe zwischen den Monaten bleiben artifact-only. Lokaler
  Betreiber-Pfad: `scripts/update_dashboard.py --publish` bereitet den Commit vor und meldet den
  ausstehenden Push (Fleet-Politik: der Mensch pushed); der Workflow verifiziert nach dem Deploy den
  letzten Actions-Run und druckt bei Ausbleiben den Dispatch-Notbefehl (C-008
  Push-Trigger-Unzuverlässigkeit). Trade-off: die committete JSON auf main hängt bis zu einen Monat
  hinter der veröffentlichten Seite nach — sichtbar am Erzeugungszeitstempel; die Auditspur ist der
  monatliche Snapshot.
- **D-13 Repo-Layout (Hauskonvention, Deliverable-Zeile der Anforderungen):** Kernlogik in `core/`,
  Backtest in `engines/`, Dashboard-Render in `generators/`, `scripts/` nur CLI-Einstiegspunkte,
  `templates/` Jinja, `tests/` Fixtures, `data/` nur die veröffentlichte JSON + Historie, `cache/`
  git-ignored. § 8.
- **D-14 Sprache & Single-File (FR-018):** Dashboard deutsch (Anforderungen, Glossar und These sind
  deutsch); EINE `dashboard.html` mit Anker-Sektionen je Land, Backtest, Falsifikationsbericht und
  Methodik (Gewichte/Schwellen/Quellen rendern aus denselben config-Konstanten, mit denen der Code
  rechnet — Schwester-D-06-Muster, Methodik kann nie vom Code abweichen). CSS inline, kein CDN, alle
  Pfade relativ. (Nachschärfung 2026-12-27: die Methodik-Sektion existiert nicht mehr — D-27;
  Gewichte und Schwellen sind nur noch im Code dokumentiert, config D-08/D-09 unverändert. Das
  Prinzip „Anzeige aus config" gilt weiter für die verbleibenden config-gerenderten Blöcke:
  Zuordnung, Regeltexte, Board.)
- **D-15 Determinismus (NFR-003):** sortierte JSON-Keys, feste Iterationsordnung, feste
  Dezimalprägung; einzige Uhrzeit im Output ist der Erzeugungszeitstempel; zwei Läufe über
  denselben Cache sind byte-identisch (Test § 9).
- **D-16 KI-Schulden über einen festen KI-Korb (FR-028/FR-029; OQ-010-Antwort 2026-12-16; C-001):**
  Korb wie BIS-Quartalsbericht Dezember 2026 (Box B): Alphabet (CIK 1652044, FYE 12-31),
  Amazon (1018724, 12-31), Meta (1326801, 12-31), Microsoft (789019, 06-30), Oracle (1341439,
  05-31), CoreWeave (1769628, 12-31, erstes 10-K 2026-03-02) — alle CIKs live verifiziert
  (EDGAR-Firmenseiten, 2026-12-16). **Nvidia (1045810) bleibt draußen:** Chip-Lieferant, kein
  Infrastruktur-Finanzierer im Sinne der Metrik; live-Befund 2026-12-16: NVDA-Schulden
  (`LongTermDebt`) 8,468 → 33,366 → 32,371 Mrd. USD (2026-01-25 / 07-26 / 10-25) — die
  „wenig Schulden"-Prämise ist teilveraltet, aber Nvidias operativer Cashflow überdeckt seine
  Capex bei Weitem; eine Aufnahme würde die aggregierte Finanzierungslücke ins Negative kippen
  und das Signal verwässern. NVDA-Emissionen erfasst stattdessen die kuratierte Dealliste;
  Korb-Mitgliedschaft ist eine dokumentierte config-Änderung, falls NVDA die Nettoverschuldung
  strukturell hält (Review-Trigger).
  **Quelle/ Abruf:** `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, keyless,
  deklarierter User-Agent Pflicht (SEC Fair-Access), 6 Abrufe je Kaltlauf, injizierbarer
  Transport wie FRED; jede Ausnahme → Source-Ladder → Lücke (D-04), nie Abbruch.
  **XBRL-Tag-Matrix (live verifiziert 2026-12-16, companyconcept-Endpunkt):** Capex
  `PaymentsToAcquirePropertyPlantAndEquipment` (MSFT ✓, GOOGL ✓; dort ist ProductiveAssets 404)
  bzw. `PaymentsToAcquireProductiveAssets` (AMZN ✓); OCF `NetCashProvidedByUsedInOperatingActivities`
  (MSFT ✓); Schulden `LongTermDebtNoncurrent` (MSFT ✓, META ✓, CRWV ✓) bzw. `LongTermDebt`
  (NVDA ✓) bzw. **Oracle: beide Kandidaten 404** — dritte Variante, in [#8.2] einmalig aus
  companyfacts gepinnt; Cash `CashAndCashEquivalentsAtCarryingValue` (MSFT ✓). Deshalb trägt die
  config je Firma eine geordnete Tag-Kandidatenliste; der Client löst sie lokal im einen
  companyfacts-Abruf (keine Zusatzrequests), ohne Treffer → „nicht verfügbar" je Firma×Größe.
  **Quartalslogik (aus den Live-Daten abgeleitet):** nur Formen 10-Q/10-K(/A) — 8-K-Rückrechnungen
  (MSFT 2024-12-03) und TTM-Spans (AMZN) werden gefiltert; Cashflow-Tags sind im 10-Q
  fiscal-YTD kumuliert — MSFT/AMZN taggen zusätzlich diskrete Quartale (frame `CYxxxxQn`),
  Alphabet seit ~2022 NUR YTD-Spans → De-Kumulation ist Kernregel: Quartalswert = YTD(n) −
  YTD(n−1) im selben Geschäftsjahr, Q4 = FY − 9-Monats-YTD; Bestandswerte (Schulden, Cash) sind
  Instant-Fakten (frame `…QnI`); Duplikate gleicher Spanne → späteste `filed`-Datei gewinnt.
  Alles reine Funktion über dem Cache, per Hand-Fixture getestet (§ 9).
  **Anzeige-Fenster (NFR-Seitengewicht ≤ 500 KB):** Das Dashboard zeigt je Firma die
  letzten 8 Quartale (abgeleitet aus der vollen Cache-Historie, damit der erste angezeigte
  Emissionswert seine Vorquartalsbasis behält); der Cache bleibt vollständig und uncommittet.
  **Abgeleitete Größen je Firma×Quartal (nie geschätzt, FR-004):** Finanzierungslücke = Capex −
  operativer Cashflow; Nettoverschuldung = Langfristschulden − Cash&Equivalents (bewusst schmale,
  dokumentierte Definition — Kurzfristschulden und Short-Term-Investments bleiben außen vor,
  als Limitation ausgewiesen); Anleiheemissionen = QoQ-Anstieg der Langfristschulden
  (Netto-Neuemission, Tilgungen saldiert — ausgewiesen). Korbaggregate summieren nur verfügbare
  Firmen und listen die fehlenden namentlich; Fiscal-Quartale werden über ihr Enddatum in
  Kalenderquartale gelegt (MSFT/ORCL verschieben um 1–2 Quartale — Limitation). Plausibilitäts-
  Belege der Live-Daten: META `LongTermDebtNoncurrent` 28,8 Mrd. (Q4-2024) → 83,7 Mrd. (Q2-2026);
  CRWV 5,5 → 17,3 Mrd. (Q4-2024 → Q1-2026) — genau die Bewegung, die die Sektion sichtbar macht.
  **Alpha-Vantage-Fallback (C-001, FR-028, Nutzerentscheidung 2026-12-20):** Weist SEC EDGAR
  den Abruf ab (z. B. HTTP 403; live beobachtet 2026-12-20 von VM und GitHub-Runnern), versucht
  die Ladder je Firma `CASH_FLOW` und `BALANCE_SHEET` über die freie Alpha-Vantage-API
  (kostenloser Key, Actions-Secret `ALPHA_VANTAGE_API_KEY`; lokal zusätzlich `.env` im
  Repo-Root, echte Umgebungsvariablen haben Vorrang). Zwei GETs je Firma, 12 Abrufe je Lauf,
  Free-Limit 25/Tag und 1 Abruf/Sekunde (der Client wartet 1,1 s vor jedem Abruf); SEC bleibt
  Primärquelle und ihre Einträge keyless, Alpha-Einträge keyed.
  Felder: `operatingCashflow`, `capitalExpenditures` (positiv), `cashAndCashEquivalentsAtCarryingValue`,
  `longTermDebt`; fehlt `longTermDebt` (Oracle neuestes Quartal 2026-11-30), wird der gemeldete
  Wert `shortLongTermDebtTotal − shortTermDebt` abgeleitet, nie geschätzt. Ist auch Alpha nicht
  verfügbar, bleibt der SEC-Bericht (stale oder Lücke); eine Alpha-Lücke nennt nur die fehlende
  Größe. Meta-URLs speichern nie den API-Key; der Key erscheint auch nicht in Fehlermeldungen.
  Live verifiziert 2026-12-20: alle 6 Ticker liefern Quartalsdaten (GOOGL/AMZN/MSFT/ORCL 81,
  META 64–67, CRWV 12).
  **Kreditspreads (vierte Größe):** FRED `BAMLC0A0CM` / `BAMLC0A4CBBB` / `BAMLH0A0HYM2` (live
  verifiziert, s. § 3); ICE liefert FRED seit 2026-04 nur noch rollierend ~3 Jahre — als
  Datenstands-Note und Risiko (§ 12), nie rückwärts geschätzt. Keine Schwelle, reine Beobachtung.
  **Kuratierte Dealliste:** `curated/ki_deals.json` — operator-gepflegt, committet; NICHT `data/`
  (D-03-QA-Pin hält `data/` exklusiv für veröffentlichte JSON) und nicht `cache/` (git-ignored,
  keine Auditspur). Schema je Eintrag: `emittent`, `betrag_usd`, `datum` (ISO), `quelle` (Beleg);
  ungültige Einträge werden übersprungen und gemeldet, eine fehlende Datei wird als „nicht
  verfügbar" ausgewiesen. Der Inhalt ist operator-owned: Tests asserten nie shipped data (DoR).
  Kein SDI-Beitrag, kein Backtest-Fitting — alle vier Größen sind Beobachtung (§ 5).
- **D-17 Bankindex via Yahoo, Gewicht 0 (FR-029):** Symbol `^BKX` (KBW Bank Index), live
  verifiziert 2026-12-16 (s. § 3): gepinnter Span ab 1993-02-22, Yahoo primär über den bestehenden
  Chart-Endpunkt aus `fetch_market.py` (Browser-UA, Density-Guard bestanden), Stooq nicht
  konfiguriert (ehrlicher „kein Symbol"-Ausweis statt schlechtem Fallback); `KBE` (ab
  2005-11-15) live verifiziert und als dokumentierte Alternative im config-Kommentar gepinnt.
  Behandlung exakt wie Bankausfälle (D-10): `IndicatorSpec` Familie Beobachtung, Gewicht 0,00,
  Zeile in der USA-Tabelle (Wert, Datenstand, Quelle); KEINE Schwelle — die Spezifikation
  definiert keine, und eine erfundene Schwelle wäre eine Anforderungsänderung; Anzeige „—".
  Nie SDI-Treiber (Gewicht 0 + Familien-Filter in `composite.py`), nie Bestätigungs-Overlay.
  **Backtest-Anschluss an die bank_failures-Konvention:** Familie Beobachtung zählt nie in
  `_has_debt_basis` (Krisen bleiben nur mit Schulden-/Kredit-Basis prüfbar) — unverändert. Ein
  dokumentierter Unterschied: `bank_failures` bekommt eine Backtest-Zeile, weil D-10 eine
  dokumentierte Kennzahl-Schwelle (>10/Jahr) definiert; Bankindex und KI-Größen haben keine
  dokumentierte Schwelle → sie werden NICHT als Signalreihe an den Backtest übergeben — eine
  leere Signalreihe würde für jede prüfbare Krise eine Schein-Auslassung listen. Begründung ist
  die D-10-Logik selbst: koinaldent beobachten, nie voraussetzen. Bank-CDS und Loan-Loss-
  Provisionen: „nicht verfügbar" (FR-004), bis eine freie Quelle existiert — als Note ausgewiesen.
- **D-18 Kreditblasen-Board, Staatszinslast und Kreditstress (FR-025, FR-028–FR-030):** Das Board trennt
  Blasengröße (Niveau, Perzentil der eigenen Monatshistorie) und Alarmsignal (absolute Schwellen)
  in vier Lagen — Perzentile/Schwellenabstände sind reine Einordnung („kein Signal, nicht
  kalibriert") und ändern weder SDI-Gewichte noch Schwellen noch Backtest. Schwellenlinien,
  Min/Max-Labels, aktueller Punkt und Tooltip sind reine Anzeige; der SDI-Zeitverlauf nutzt die
  bestehende monatliche Rückrechnung, der Krisenvergleich Monatswerte ≤ 12 Monate vor dem
  Crash-Window-Beginn. Neue Beobachtungsreihen (Gewicht 0, keine Schwelle, keine
  Backtest-Signalreihe): FRED `DRCCLACBS`, `DRBLACBS`, `BAA10Y` über die bestehende FRED-Ladder;
  U.S. Treasury Fiscal Data API (`interest_expense`, `debt_to_penny`) keyless über einen neuen
  injizierbaren Transport `fetch_treasury.py` mit rollierendem Abruf (~14 Monate Zinsausgaben,
  45 Tage Schuldenstand; die API ist bei größeren Fenstern timeout-gefährdet). Die
  Staatszinslast ist die 12-Monats-Summe der Monats-Zinsausgaben auf öffentliche Schulden
  (alle Buchungsgruppen: accrued, amortized discount/premium inkl. Treasury Bills, savings
  bonds, misc; Mrd. USD), die Notiz nennt Anteil am BIP (gegen FRED `GDP`) und effektiven
  Zins (Summe ÷ letzter öffentlich gehaltener Schuldenstand aus `debt_to_penny`); jede
  Lücke bleibt „nicht verfügbar" (FR-004). `IndicatorSpec` trägt dafür `unit_de`,
  `value_decimals` und `has_signal_threshold`. Perzentile erscheinen erst ab 24 Monatswerten,
  sonst „zu kurze Historie"; nicht verfügbare KI-Größen fasst eine gemeinsame Lückenbox mit
  Ursache (z. B. HTTP 403) und einer Firmenliste zusammen. (Ergänzt 2026-12-27: das Board liegt im
  Anhang — Nachschärfung D-27, zuvor Kapitel 2/D-20; die Claims-Tabelle heißt nach D-23 „Übersicht
  der Lage zu den drei Thesen" — § 13.)
- **D-19 Dashboard-Sektionen einklappbar (FR-018):** Alle Top-Level-Sektionen sind native
  `<details>`-Elemente; bei Load offen nur Kreditblasen-Board und Gefahrenstatus USA,
  Backtest, Falsifikationsbericht, Datenbasis und Lücken, KI-Schulden und Methodik
  eingeklappt (der ungeschönte Falsifikations-Gesamtsatz bleibt als
  Summary-Zeile ohne Klick sichtbar). Jede Summary-Zeile trägt eine informative,
  datengetriebene Zusammenfassung aus demselben Render-Dokument (deterministisch,
  D-15); die Sektions-ids wandern auf das `<details>`-Element (Anker, kein
  Fragment-Öffnen-JS — Safari-unabhängig), kein neues JavaScript. Trade-offs: ein
  Zusatzklick nach Ankersprung; Druckausgabe zeigt eingeklappte Sektionen nur als
  Summary-Zeile. (Ersetzt 2026-12-27 in Öffnungszuständen und Sektionsliste durch D-20,
  § 13: offen ist nur noch Kapitel 1; das Summary-Muster und die ids auf den
  `<details>`-Elementen bleiben. Nachschärfung 2026-12-28: auch das Summary-Muster entfällt —
  Summary zeigt nur den Titel; D-34.)
## 5. SDI: Gewichte, Schwellen, Alarmlogik (FR-017; OQ-003/004-Antworten)

(Ergänzt 2026-12-27: Zuordnung der Indikatoren zu den drei Thesen nach D-21, § 13 — Gewichte
und Schwellen bleiben unverändert, keine Kalibrierung (OQ-003/OQ-004).)

**Gewichte (thesenfest, dokumentiert, nie kalibriert):**

| Indikator | Gewicht | Familie |
|---|---|---|
| Credit-to-GDP-Gap | 0,30 | Schulden/Kredit |
| Haushaltsschuldenquote (3 J/5 J) | 0,15 | Schulden/Kredit |
| Unternehmensschuldenquote (3 J/5 J) | 0,15 | Schulden/Kredit |
| Debt-Service-Ratio | 0,10 | Schulden/Kredit |
| Margin Debt / Marktkapitalisierung | 0,10 | Schulden/Kredit |
| Yield Curve (10y−3m) | 0,20 | Bestätigung |

**Schwellen (absolute Literaturwerte):**

| Indikator | Signal-Schwelle | Quellen-Herkunft (Methodik-Seite) |
|---|---|---|
| Credit-to-GDP-Gap | > 10 pp | BIS-Frühwarn-Referenz |
| Haushalts-/Unternehmensquote | 3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp | Boom-Screen-Größenordnung der BIS-Gap-Skala |
| DSR (TDSP) | > 14 % (Endwert in Ticket 3 an Serie verifiziert) | Niveau vor 2008 (Fed-DSR-Release) |
| Margin Debt / Marktkap | > 2,0 % (Endwert in Ticket 3 an Z.1-Serie verifiziert) | historische Boom-Bereiche 2000/2007 |
| Yield 10y−3m | ≤ 0 pp (Inversion) | Konvention; nur bestätigend (FR-030) |
| Bankausfälle (Beobachtung, D-10) | > 10/Jahr = „Umverteilung im Gang" | S&W-/GFC-Krisenjahre klar getrennt von Ruhejahren (0–5) |

**SDI** = 100 × (Σ renormierte Familiengewichte der alarmierenden Schulden-/Kreditindikatoren
+ 0,20 × Yield-Alarm) / (0,80 + 0,20 × [Yield verfügbar]). **Renormierung nur innerhalb der
Schulden-Familie (QA-Pin 2026-12-13, FR-030):** fehlen Familienmitglieder (Gap, Haushalt,
Unternehmen, DSR, Margin), werden die verfügbaren Familiengewichte proportional auf genau 0,80
reskaliert (w̃ᵢ = wᵢ × 0,80 / Σ Familie); das Yield-Gewicht wird nie hochskaliert und fließt nie
in die Familie. Fehlt nur die Yield Curve, zählt der Nenner 0,80. **Kein SDI-Wert, wenn die
Schulden-Familie komplett fehlt (FR-030 „nie allein alarmgebend"):** dann weder Score noch
Gefahrenstufe, sondern Ausweis „keine Schulden-/Kredit-Basis"; die Yield Curve bleibt als
bestätigendes Overlay sichtbar (Inversion ja/nein), ohne Stufe. Beispiel: fehlt der DSR, trägt
der Gap 0,30 × 0,80/0,70 = 0,3428…; nur Gap alarmiert → SDI 34,29 → gelb. Der Abdeckungsgrad
erscheint nominal (Σ verfügbarer Gewichte, z. B. 0,90), unabhängig von der internen
Renormierung. **Gefahrenstatus:** grün [0, 25), gelb [25, 50), orange [50, 75), rot [75, 100];
Treiberliste = alarmierende Indikatoren; Datum des letzten Stufenwechsels per monatlicher
Rückrechnung. **Alarmlogik („nie still grün"):** fehlt der Credit-Gap oder sind ≥ 2
Schulden-/Kreditindikatoren nicht verfügbar, trägt der Status den Zusatz „eingeschränkte
Datenbasis" und bleibt höchstens gelb — Unvollständigkeit kann nie grün aussehen. Composite-Signal für den Backtest: SDI ≥ 50 (D-11).

**Beobachtungs-Indikatoren (Gewicht 0, nie SDI-Treiber; D-10/D-16/D-17):** Bankausfälle
(bestehend, Kennzahl-Schwelle > 10/Jahr), Bankindex `^BKX` (FR-029) sowie die vier KI-Schulden-
Größen und die drei OAS-Kreditspreads (FR-029) erscheinen im Ausweis mit Wert, Datenstand und
Quelle — SDI-Zähler, Nenner, Renormierung, Abdeckungsausweis, Treiberliste und Gefahrenstufen
bleiben von ihnen unberührt. Es gibt keine Signal-Schwellen für die neuen Indikatoren: die
Spezifikation definiert keine, und eine erfundene Schwelle wäre eine Anforderungsänderung,
kein Design-Pin. Einzige Ausnahme bleibt die dokumentierte D-10-Kennzahl der Bankausfälle.
Ohne dokumentierte Schwelle fließt ein Beobachtungs-Indikator auch nicht als (leere)
Signalreihe in den Backtest — Schein-Auslassungen wären unehrlich (D-17).

## 6. Backtest-Design (FR-013–FR-015; OQ-002-Antwort)

(Ergänzt 2026-12-27: Anzeige der Bewertung je Indikator inkl. Beobachtungs-Kennzeichnung nach
D-24, in Kapitel 3 je These fortgeschrieben durch D-29, § 13 — die Engine-Mechanik bleibt
unverändert.)

1. **Fenster je Referenzkrise (D-06):** aus Tageskursen des Referenzindex abgeleitet, mit dem
   config-Anker abgeglichen; Abweichung/Nicht-Qualifikation wird gemeldet, nie still korrigiert.
2. **Raster & Lag:** monatliches Raster je Land; Indikatorwerte nur aus Beobachtungen, deren
   `Datum + Release-Lag ≤ Rastermonat` (kein Lookahead, C-006-Limitation ausgewiesen).
3. **Signale:** Indikator über Schwelle (§ 5) im Rastermonat; aufeinanderfolgende Monate kollabieren
   zu einer Episode.
4. **Treffer/Lead Time (FR-014, D-49):** je (Krise, Indikator) — Episode beginnt 3 bis 24 Monate
   vor dem Window-Beginn; Lead Time = Window-Beginn minus Episoden-Beginn (Monate). Vorlauf 0–2
   oder über 24 Monate ist kein Treffer.
5. **Fehlalarm (FR-015, D-49):** Episode ohne gültigen Treffer — einzeln gelistet mit
   Zeitraum, je Indikator und gesamt.
6. **Precision/Recall (FR-015, D-49):** Precision = Treffer-Episoden / alle Episoden; Recall = Krisen
   mit ≥ 1 gültigem Treffer / prüfbare Krisen; exogene Schocks zählen nicht in den Recall; je
   Indikator und für den SDI (Composite-Signal D-11); „nicht prüfbare" Krisen eigene Zeile, nicht
   in Recall (D-11).
7. **Falsifikationsbericht:** Fehlalarm- und Auslassungslisten, Kennzahlen, ein ungeschönter
   Gesamt-Satz zur These (gestärkt/abgeschwächt/widerlegt), Limitationen (C-002 lokal berechneter Gap,
   C-003 reduzierte Indikatorzahl je Episode — ausgewiesen, C-006 revidierte Endstände, C-007
   Margin-Proxy-Grobheit, exogene Schocks 2020/2022-Zusatz). Die These darf verlieren — der Bericht
   formuliert das Ergebnis, nichts anderes.

## 7. Deployment (FR-019, NFR-005, NFR-006, C-008)

Workflow `update.yml` (Schwester-`monthly.yml`-Form): Push auf `main` (ohne
`dashboard.html`/`data/**`) + Cron `23 5 1 * *` + `workflow_dispatch`
(`run_date`-Override); `permissions: contents: write, pages: write, id-token: write`;
`concurrency: group: pipeline`. Schritte: Checkout → Python 3.12 (pip-Cache) → install →
`python -m bubble_crash_update`-Einstieg via `scripts/` (env `FRED_API_KEY`) →
`upload-pages-artifact path: site` → `deploy-pages` → **monatlicher Snapshot-Commit**
(bot-Identität, ersetzt `dashboard.html` + `data/dashboard_data.json`, hängt
`data/history/YYYY-MM.json` an; nur im geplanten Lauf) → **Deploy-Verifikation**
(letzten Run prüfen, sonst Dispatch-Notbefehl drucken). Einmalige Nutzer-Schritte (Wizard,
Ticket 1): Repo anlegen, `FRED_API_KEY` aus market-signals kopieren (Secrets sind
repo-spezifisch — OQ-001-Antwort), Pages auf „GitHub Actions" stellen (C-008). Die
Live-Verifikation nach dem ersten Push folgt der Checkliste „Erster Deploy" im README
(TC-3.11). Lokal:
`scripts/update_dashboard.py` (Kaltlauf ≤ 10 min, NFR-002); `--publish` bereitet den
Snapshot-Commit vor und meldet den ausstehenden Push (Fleet-Politik, C-008).

## 7a. Dashboard-Sektionen (FR-018, FR-028, FR-029)

(Ersetzt 2026-12-27 als Layout-Pin durch die Kapitelstruktur — D-20, nachgeschärft durch
D-27/D-30, § 13; die inhaltlichen Regeln — Bankindex-Zeile in der USA-Tabelle, KI-Sektion,
top-level `ki_schulden`-Objekt, Seitengewicht-Pin — gelten unverändert weiter.)

- **USA-Tabelle:** eine Zeile je Indikator wie bisher, ergänzt um die Zeile Bankindex
  (`^BKX`; Familie Beobachtung, Gewicht 0, „—" statt Schwelle, Wert + Datenstand + Quelle,
  nie SDI-Treiber — D-17). Die Methodik-Tabelle rendet die neue Zeile aus denselben
  config-Konstanten (D-14).
- **Neue Sektion „KI-Schulden (Beobachtung)" (D-16):** die vier Größen als Korb-Quartalswerte —
  Finanzierungslücke, Nettoverschuldung, Anleiheemissionen (je Korbquartal mit Summe über
  verfügbare Firmen und namentlicher Lückenliste) — plus Kreditspreads (drei OAS-Serien mit
  Wert, Verlauf, Datenstand) plus Dealliste als Tabelle (Emittent, Betrag, Datum, Quelle) plus
  ehrliche Notes: Spread-Historie rollierend ~3 Jahre seit 2026-04, CoreWeave ab 2024-12-31,
  Definitionen und Herkünfte aus config gerendert (D-14). Fehlt eine Größe je Firma oder der
  Korb komplett, steht „nicht verfügbar" (FR-004) — nie geschätzt.
- **`dashboard_data.json`:** top-level `ki_schulden`-Objekt (deterministisch, sortierte Keys,
  D-15); der Bankindex fließt durch das bestehende indicators-Array. Seitengewicht-Pin
  ≤ 500 KB bleibt. Sektionen sind bei Load nur teilweise ausgeklappt — einklappbar
  mit informativen Summary-Zeilen (D-19).

## 8. Repo-Layout

```
bubble-crash-dashboard/
├── .github/workflows/update.yml   # Push/Cron/Dispatch → Pipeline → Artifact-Deploy → Snapshot-Commit
├── scripts/update_dashboard.py    # CLI-Einstiegspunkt/Orchestrierungs-Shim (keine Businesslogik)
├── core/                           # Kernlogik (reine Funktionen + Fetch-Schicht)
│   ├── config.py                   # Serien, Lags, Schwellen, Gewichte, Krisenliste, Alarmlogik-Konstanten
│   ├── fetch_fred.py               # REST mit Key + keyless-Degrad; injizierbarer Transport
│   ├── fetch_market.py             # Yahoo primär, Stooq-Fallback; Quellenwahl je Abruf
│   ├── fetch_sec.py                # SEC EDGAR companyfacts, keyless, UA-Pflicht (D-16)
│   ├── fetch_alpha.py              # Alpha Vantage Fundamentals, Free-Key-Fallback (D-16)
│   ├── source_ladder.py            # frisch → stale → fehlend (D-04)
│   ├── cache.py                    # cache/-CSV + meta.json schreiben/lesen (Format-Eigentümer)
│   ├── indicators.py                # (cache, Stichtag) → Indikatorwerte, -status, Signale
│   ├── ai_debt.py                  # (cache, Stichtag) → KI-Korb-Ausweise + Dealliste (rein, D-16)
│   └── composite.py                # SDI + Gefahrenstatus + Treiber + Stufenwechsel-Datum
├── engines/backtest.py             # Crash-Window, Signale, Precision/Recall, Falsifikationsbericht
├── generators/render.py            # Jinja → site/dashboard.html + byteidentisches site/index.html + site/data/dashboard_data.json
├── templates/dashboard.html.j2     # single-file, CSS inline, Methodik-Sektion aus config gerendert
├── tests/                          # Fixtures (synthetisch), offline CLI, gefaktes Transport
├── curated/ki_deals.json           # operator-gepflegte KI-Dealliste (kein Abruf, D-16)
├── data/dashboard_data.json        # veröffentlichte Daten-JSON (monatlich ersetzt committet)
├── data/history/YYYY-MM.json       # monatliche Auditspur (Drossel NFR-006)
└── cache/                          # Rohdaten-Cache, git-ignored (FR-003)
```

Modul-Hygiene: eine Verantwortlichkeit, ein Eigentümer (config hält jede Konstante, die die
Methodik-Seite zeigt; fetch berührt das Netz; alles nach cache ist rein und offline testbar;
`scripts/` nur Einstiegspunkt). Der Schicht-Contract scripts → generators → engines → core bleibt:
`fetch_sec.py` hängt als dritte Quelle in die Source-Ladder (Fehler → Lücke, nie Abbruch), mit
deklariertem User-Agent und 6 Abrufen je Kaltlauf (D-16); `ai_debt.py` liest nur Cache-CSVs und
die operator-Datei, nie das Netz — damit gilt die eine Test-Seam (§ 9) für die KI-Schulden genauso.

## 9. Teststrategie (Fixture-basiert, ohne Shipped-Data-Assertions)

Eine primäre Seam: die **Cache-Grenze** — `scripts/`-Offline-Lauf `--from-cache <dir> --as-of
<date>` treibt das gesamte nachgelagerte System mit synthetischen CSV-Fixtures; Assertions gelten
dem Code-Verhalten, nie dem Inhalt von `data/` (DoR). Sekundäre Seam: Fetcher hinter injizierbarem
Fake-Transport (kein Netz in CI; das erste dispatchte Live-Run verifiziert die echten Endpunkte —
Schwester-Muster). Jedes Ticket liefert seine Tests mit (DoR-Test-Designe stehen je Ticket, § 10).

- **Indikatoren:** handgerechnete Mini-Serien → Gap-Bänder, 3 J/5 J-Fenster, Schwellenkanten
  (halboffen [links, rechts), Besitzer dokumentiert), einseitiger-HP-Canary (später angehängte Werte
  ändern frühere Gaps nicht — Lookahead-Wächter).
- **Composite/Alarmlogik:** familieninterne Renormierung bei fehlenden Indikatoren (Beispiel § 5:
  DSR fehlt → Gap trägt 0,3428…, SDI 34,29), Abdeckungsausweis nominal, kein SDI-Wert und keine
  Stufe bei komplett fehlender Schulden-Familie (FR-030, Yield bleibt Overlay),
  „nie still grün"-Regel, Stufenwechsel-Rückrechnung, Determinismus (byte-identisch).
- **Backtest:** Mini-Historien → exakte Windows, Treffer, Lead Times, Fehlalarme,
  Precision/Recall; gelistete Krise ohne Qualifikation → Meldung; „nicht prüfbar"-Ausweis;
  2022-Flag an/aus; Shift-Canary (um 12 Monate verschobene Serie muss andere Ergebnisse liefern).
- **KI-Schulden (D-16):** synthetische companyfacts-Fixtures (frame-Einträge, YTD-only-Spans,
  Duplikate, 8-K/TTM-Müll) → handgerechnete Quartalswerte inkl. De-Kumulation und Q4 = FY −
  9-M-YTD; fehlender Tag je Firma → „nicht verfügbar" + Korbaggregat nur über verfügbare Firmen
  mit Lückenliste; Deallisten-Validator mit Fixture-Dateien (gültig/ungültig/fehlend) — nie
  Shipped-Data-Assertions (DoR); Bankindex: Zeile ohne Signal, SDI unverändert, keine
  Backtest-Signalreihe (D-17).
- **Ladder/Fetch:** Fake-Transport (200 JSON, 200 CSV, 403, Müll, Timeout) → frisch/stale/fehlend;
  keyless-Retry-dann-Lücke; `meta.json`-Form (Quelle, Serie, Abrufzeitpunkt); Modus-Ausweis
  keyed/keyless.
- **Render/Deploy:** Struktur der `dashboard_data.json`, deutsche Strings, Gewichte/Schwellen aus
  config gerendert (Monkeypatched config ändert die Tabelle — Methodik folgt dem Code), Seitengewicht
  ≤ 500 KB, Artifact-Inhalt nur `dashboard.html` + byteidentisches `index.html` + `data/`
  (Byte-Identität wird getestet; Nutzerentscheidung 2026-12-13), Snapshot-Commit ersetzt/hängt an
  (tmp-git), `--publish` meldet ausstehenden Push.

## 10. Ticket-Zerlegung (GitHub-Issues-Entwurf — Anlage obliegt dem Orchestrator)

Reihenfolge und Blockiervorderungen; jedes Ticket ein vertikaler Tracer-Bullet, für sich demoable
und in ein Kontextfenster passend. Vorgeschlagene Issue-Titel `[<n>.<k>]` gemäß Hauskonvention
(Nummerierung bei Anlage). Nachtrag #8 (2026-12-16): FR-028/FR-029 (KI-Schulden) und die Bankaktien-Beobachtung
(heute Teil von FR-029) werden als Kind-Tickets [#8.1] Bankindex, [#8.2]
SEC/FRED/Dealliste-Datenbeschaffung, [#8.3] KI-Indikatoren +
Dashboard-Sektion umgesetzt (Body-Dateien zur Issue-Anlage; [#8.3] blockiert von [#8.2]).

| # | Ticket | Liefert (Ende-zu-Ende) | FR/NFR/C | Blockiert von | Test-Design-Hinweise (DoR) |
|---|---|---|---|---|---|
| 1 | **Repo-Setup & Secrets-Wizard** | Öffentliches Repo `bobcat7849/bubble-crash-dashboard` mit Skelett (`core/`, `engines/`, `generators/`, `scripts/`, `tests/`, pyproject, CI), Offline-CLI-Stub über leeren Cache, README; Wizard-Schritte NUR für den Nutzer: Repo-Create, `FRED_API_KEY`-Secret aus market-signals kopieren (OQ-001-Antwort), Pages aktivieren | C-008, OQ-001-Antwort, NFR-002 (Infra) | — | Skelett-Suite grün; Offline-Stub über leeren Cache → vollständige Lückenliste, Exit 0 (FR-004-Form vorgezogen); CI läuft |
| 2 | **Datenpipeline (FRED + Märkte + Cache + Lücken)** | Ein Lauf holt alle Serien (FRED keyed primär, keyless-Retry-Degrad) und die drei Indizes (Yahoo primär, Stooq best-effort), schreibt `cache/` (CSV + meta.json mit Quelle/Serie/Abrufzeitpunkt), dokumentiert Quellenwahl je Abruf, Lücken-Ausweis, Exit-Code-Regeln | FR-001, FR-002, FR-003, FR-004; NFR-002, NFR-004; C-001, C-005 | 1 | Fake-Transport-Familie (200 JSON/CSV, 403, Müll, Timeout); Ladder frisch/stale/fehlend; Retry-dann-Lücke keyless; meta.json-Form-Pins; keine Netzzugriffe in CI; Live-Verifikation bleibt Ticket 6 |
| 3 | **Indikatoren-Engine + SDI** | Offline-Lauf über Fixture-Cache erzeugt je Land alle Indikatoren (Gap lokal nach BIS-Methodik, Quoten mit 3 J/5 J-Wachstum, DSR, Margin-Debt-Verhältnis, Bankausfälle, Yield), Signale nach § 5, SDI + Gefahrenstatus + Treiber + Stufenwechsel-Datum + Abdeckungsausweis | FR-017, FR-028–FR-030; OQ-003/004-Antworten; C-002, C-003, C-007 | 2 | Handgerechnete Mini-Serien; Schwellenkanten halboffen; einseitiger-HP-Canary; Renormierung + „nie still grün"; Determinismus-Pins; DSR/Margin-Schwellen-Endwerte hier verifizieren und pinnen |
| 4 | **Backtest-Engine** | Offline-Lauf liefert je Referenzkrise das abgeleitete Crash-Window (mit Ankerabgleich/Meldung), je Indikator Treffer + Lead Time, Fehlalarm-Episoden, Precision/Recall (je Indikator + SDI), „nicht prüfbar"-Zeilen und den Falsifikationsbericht | FR-013–FR-015; OQ-002-Antwort; C-003, C-006 | 3 | Mini-Historien mit handgerechneten Windows/Signals/Kennzahlen; Nicht-Qualifikation → Meldung; 2022-Flag; Shift-Canary; Episoden-Kollaps-Pins |
| 5 | **Dashboard-Render + Pages-Deploy** | `generators/render.py` erzeugt Single-File-`dashboard.html` (CSS inline, alle FR-018-Inhalte incl. Erzeugungszeitstempel) + byteidentisches `index.html` (Root-URL, Nutzerentscheidung 2026-12-13) + `dashboard_data.json` (monatliche Auflösung, ≤ 500 KB); Workflow mit Cron + Dispatch, Artifact-Deploy, monatlichem Snapshot-Commit, Deploy-Verifikation; lokaler `--publish`-Pfad | FR-018, FR-019; NFR-001, NFR-005, NFR-006; C-008 | 3, 4 | Render-Pins aus Fixture-Cache (JSON-Struktur, deutsche Strings, Methodik aus config); Seitengewicht; Artifact-Inhalts-Pin: nur `dashboard.html` + byteidentisches `index.html` + `data/` — keine Rohdaten; Snapshot-Commit in tmp-git (ersetzt + hängt an); Workflow-Statik-Pins; `--publish` meldet Push |
| 6 | **Test-Härtung & Live-Verifikation** | Full-Suite + einmalige Full-Repo-Gates (pyright, ruff, ruff format --check, lint-imports); erster dispatchter Live-Lauf verifiziert FRED-keyed vom Runner, Yahoo-Spans je Symbol, antwortende Rungen, echte Lücken; FR-Abdeckungs-Matrix; Modus- und Rungen-Dokumentation | NFR-002, NFR-003, NFR-005 (Verifikation); alle FR (Abdeckung) | 2, 3, 4, 5 | Coverage-Matrix je FR aus der requirements-Tabelle; Live-Lauf-Protokoll als Nachweis; keine neuen Netzzugriffe in CI |

## 11. Traceability

| Anforderung | Erfüllt in |
|---|---|
| FR-001 Marktdaten | D-05, § 3 Indizes |
| FR-002 FRED | D-02, § 3 |
| FR-003 Rohdaten-Cache | D-03, § 8 cache/ |
| FR-004 Lücken | D-04, § 9 Ladder |
| FR-013 Krisenliste/Window | D-06, § 6.1 |
| FR-014 Signale/Lead Time | § 6.3–4 |
| FR-015 Precision/Recall | § 6.6, D-52 |
| FR-017 Gefahrenstatus | § 5 Alarmlogik |
| FR-018 Dashboard | D-14 (Methodik-Anzeige entfällt — D-27), D-19 (Öffnungszustände ersetzt durch D-20/D-27; Summary-Hinweise entfallen — D-34; Stamp-Zeile entfällt — D-35), D-27, D-30, D-33, D-34, D-35, D-37, D-38, Ticket 5 |
| FR-019 Deploy | D-12, § 7 |
| FR-025 Kapitelstruktur | D-18, D-20 (ersetzt durch D-27), D-21, D-23, D-27, D-28, D-29, D-30, D-33, D-34, D-35, D-37, D-38, D-50 |
| FR-026 Thesen | D-21, D-27, D-33, D-37, D-50 |
| FR-027 Thesen-Bewertung | D-22, D-25, D-31, D-35, D-36, D-37, D-50 |
| FR-028 Indikatoren These 1 | D-07, D-16 (KI-Cashflow-Größen), D-18 (Staatszinslast), D-21, D-51, D-52, D-53, § 3, § 5 |
| FR-029 Indikatoren These 2 | D-10, D-16 (Kreditspreads), D-17, D-18, D-21, D-51, § 3, § 5, § 7a |
| FR-030 Indikatoren These 3 | D-08, D-18 (Staatszinslast), D-21, D-51, § 3, § 5 |
| NFR-001–NFR-006 | D-15; § 2 Budget; § 9 Canary; § 7; D-12/D-03 |
| C-001–C-008 | D-02 (C-001, Re-Pin 2026-12-13), D-16 (C-001, SEC-Neuaufnahme 2026-12-16); § 3/D-07 (C-002); § 3/§ 6 (C-003); D-10/§ 3 (C-004); D-05 (C-005); § 6.7 (C-006); § 3 (C-007); D-12/§ 7 (C-008) |

## 12. Offene Design-Risiken

- **OQ-009 / C-005 Stooq-vs-Yahoo:** Yahoo-Chart-Endpunkt ist inoffiziell und rate-limit-gefährdet;
  Stooq keyless ist seit 2026-12 hinter Anti-Bot-Wand praktisch tot (Fallevidenz market-signals #8).
  Design nimmt die OQ-009-Annahme (Yahoo primär); der erste Live-Lauf (Ticket 6) entscheidet
  endgültig. Fallback-Kette endet ehrlich bei „nicht verfügbar" — Drawdown-Windows blieben dann
  ausstehend und würden als Lücke ausgewiesen.
- **Datenlimitation Abdeckung vor 1990 (C-003; Live-Verifikation 2026-12-13):** TDSP (DSR) beginnt
  real erst 2005-Q1 → DSR vor 2005 „nicht verfügbar", 1987/2000 laufen ohne DSR; T10Y3M ab 1982;
  Margin-Proxy-Span offen → die frühen Episoden laufen mit reduzierter, ausgewiesener Indikatorzahl.
- **Margin-Debt-Proxy (C-007):** Z.1-Receivables enthält „andere Forderungen"; Schwelle 2,0 % ist
  bis zur Ticket-3-Verifikation vorläufig — dann Konstante mit dokumentierter Herkunft.
- **Revidierte Daten (C-006):** Backtest auf revidierten Endständen überschätzt die Prognosekraft
  womöglich — als Limitation fix ausgewiesen; keine Echtzeit-Vintage in freien Quellen verfügbar.
- **Offene, nicht-blockierende OQs:** OQ-007 2022 (Config-Flag, Default an), OQ-008 Snapshot-Takt
  (monatliche Commits erfüllen „höchstens wöchentlich"), OQ-005 Bankausfälle US-only (D-10 folgt der
  Annahme); OQ-006 ist entschieden (USA only, Anforderungsänderung 2026-12-13).
- **SEC-Rate-Limit (D-16):** SEC EDGAR weist programmgesteuerte Abrufe IP-basiert mit 403
  „Request Rate Threshold Exceeded" ab — zur Design-Zeit (2026-12-16) vom Pipeline-Egress
  reproduziert. Der Läufer deklariert einen User-Agent, hält 6 Abrufe je Kaltlauf ein und weist
  403 als Lücke aus (D-04); ein Runner mit frischer IP trifft die Schwelle nicht, getroffen
  degradiert er ehrlich.
- **XBRL-Tag-Vielfalt (D-16):** zwei Capex-Tags, drei Schulden-Tags (Oracles operatives Tag ist
  offen — beide Kandidaten 404, [#8.2] pinnt es einmalig aus companyfacts), YTD-kumulierte 10-Q-
  Spans ohne diskrete Quartale (Alphabet seit ~2022). Kandidatenlisten je Firma, De-Kumulationsregel
  und Firmen-Lücken fangen das auf; die Matrix ist für MSFT/GOOGL/AMZN/META/CRWV live verifiziert.
- **Kurze CoreWeave-Historie (D-16):** XBRL-Fakten erst ab 2024-12-31 (erstes 10-K 2026-03-02) —
  Korbaggregate vor 2025 laufen ohne CoreWeave, namentlich ausgewiesen.
- **FRED-OAS nur rollierend ~3 Jahre (D-16):** ICE-Lizenzänderung seit 2026-04; der Spread-Verlauf
  beginnt ~2023-12, und der Cache konserviert ältere Stände erst, sobald sie einmal geholt wurden —
  als Datenstands-Note ausgewiesen, nie rückwärts geschätzt; keylos antwortete `fredgraph.csv`
  zur Design-Zeit gar nicht (OQ-001-Befund bestätigt).
- **Kuratierte Dealliste ist manuell gepflegt (D-16):** Vollständigkeit und Aktualität sind
  Operator-Verantwortung; die Sektion weist „manuell kuratiert" aus; ungültige Einträge werden
  gemeldet, nicht gerettet. NVDA-Beobachtung: Nvidias 2026er-Emissionen (~+25 Mrd. USD im
  Quartal bis 2026-07-26) gehören in die Dealliste, nicht in den Korb (D-16-Review-Trigger).
- **Urteilsbasis These 3 (D-22):** „Die Blase platzt früher oder später" ist eine Zukunftsbehauptung;
  Ist-Werte können sie nicht urteilen (FR-030: Yield nie allein). Das Urteil stützt sich auf
  den historischen Beleg aus den Werten der Referenzindizes (Crash-Fenster-Bilanz) und trägt
  den Zusatz „historisch belegt"; „widerlegt" ist über das fixe Krisensample strukturell nicht
  erreichbar — beides wird ausgewiesen, nichts geschönt.
- **Zwei Urteilsvokabulare (D-22):** der Backtest-Gesamtsatz behält „nicht bewertbar",
  die Thesen-Bewertung verwendet „nicht beurteilbar" (FR-027-Wortlaut) — bewusst nicht
  vereinheitlicht; eine Umbenennung wäre eine Anforderungsänderung.
- **Test-Churn der Struktur-Pins (D-26/D-32):** TC-3.10/TC-3.4 und die Board-Tests
  (tests/test_bubble_board.py) brechen erwartbar (Sektions-ids, `<details>`-Zahl,
  hints-Schlüssel, Claims-Titel, `TOP_LEVEL_KEYS`, `schema`-Version); die
  Verhaltens-Pins (byte-identisch, Artifact-Inhalt, Seitengewicht, Determinismus) bleiben
  unberührt. Zweite Runde (Nachschärfung #13, D-32): die Struktur-Pins ändern sich erneut
  (7 statt 8 Details, `anhang`, Schema 3), TC-3.2 und alle Methodik-Muster-Prüfungen entfallen
  mit der Sektion, und der JSON-Vertrag verliert Duplikat-Felder.
- **Methodik-Entfall (D-27):** Gewichte und Schwellen-Herkünfte sind nach der
  Nutzerentscheidung 2026-12-27 nur noch im Code dokumentiert (config — D-08/D-09
  unverändert), nicht mehr auf der Seite; OQ-003 „zentral dokumentiert" bleibt über
  config erfüllt. Bewusster Trade-off: Leser sehen die Kalibrierungs-Herkünfte nicht mehr im
  Dashboard.
- **Hint-Entfall (D-34):** Der ungeschönte Falsifikations-Gesamtsatz ist nur noch
  innerhalb des eingeklappten Anhangs sichtbar — die D-19-Auslegung „ohne Klick sichtbar"
  ist mit den Summary-Hinweistexten zurückgenommen (Nutzerentscheidung 2026-12-28).
- **Stamp-Entfall (D-35):** Erzeugungszeitstempel und Datenmodus sind nicht mehr in der
  Kopfzeile sichtbar; der Datenmodus bleibt im Datenbasis-Block des Anhangs, der
  Zeitstempel nur im JSON (`generated_at`). FR-018 passt der PM an (Nutzerentscheidung
  2026-12-28, Ticket #15).
- **Sparkline-Wanderung (D-37):** Die Indikatoren-Tabelle im Anhang zeigt keine Verläufe
  mehr — die Signalverläufe stehen in den Backtest-Tabellen der These-Kapitel (jede
  Sparkline genau einmal, Invariante: ein Indikator, eine Primär-These). Bewusster
  Trade-off der Nutzerentscheidung (Ticket #16); Beobachtungsindikatoren behalten dort
  ihren Verlauf ohne Schwelle. Fünfte Runde (Ticket #17, D-38): die Backtest-Tabellen
  werden vollständig — der Verlauf eines Indikators wiederholt sich in allen drei
  Tabellen; Anhang-Tabelle und Crash-Fenster-Tabelle bleiben einmalig.
- **Vertrags-Restfelder ohne Renderer (D-38):** `cross_reference_de` und
  `thesis_labels_de` auf der margin_debt-Zeile sowie `theses` und `role_de` auf den
  `indicator_ratings`-Zeilen haben seit D-38 keinen Renderer, bleiben aber im
  eingefrorenen Vertrag (SCHEMA_VERSION 4 — Nutzer-Boundary des Tickets #17) —
  `cross_reference_de`, `theses` und `role_de` nur noch von Vertrags-Tests geprüft;
  Entfernen mit der nächsten Vertragsänderung (Schema → 5, D-30/D-36-Muster) — bis dahin
  dokumentierte Ausnahme vom D-36-Prinzip „kein Feld ohne Verbraucher".

## 13. Nachtrag 2026-12-27: Kapitelstruktur und Thesen-Bewertung (FR-025–FR-027)

Anforderungsänderung vom 2026-12-27 (Nutzerentscheidung): drei Thesen (FR-026), Kapitelverlauf
(FR-025), Bewertung der Thesen aus Indikatorwerten (FR-027); FR-018 (Öffnungszustände) und
FR-025 (Claims-Übersicht) angepasst. Prinzip: bestehendes Material wird recycelt — keine neuen
Quellen (C-001), keine neuen Schwellen (OQ-003/OQ-004), keine Backtest-Kalibrierung, keine
stillen Schätzungen; „nicht verfügbar" bleibt sichtbar (FR-004). Jede Anzeige (Tabelle,
Diagramm, Liste) bleibt genau einmal vorhanden; kompakte Zuordnungs- und Belegzeilen (Titel +
Rolle, bei Urteilen Titel + Wert) sind keine zweite Anzeige, und Summary-Zeilen wiederholen
bewusst einen Satz aus dem Kapitelinhalt (D-19-Muster — ihr Zweck; seit D-34 entfallen die
Summary-Hinweistexte). Engine-Mechanik (§ 5, § 6) und Fetcher bleiben unberührt.

- **D-20 Kapitelstruktur (FR-025, FR-018; ersetzt D-19 in Öffnungszuständen und
  Sektionsliste, ersetzt § 7a als Layout-Pin):** Acht Top-Level-`<details>` in fester
  Reihenfolge; ids und Titel aus config (`CHAPTER_KEYS`, `CHAPTER_TITLES_DE`); bei Load offen
  nur Kapitel 1 (`open`), alle weiteren eingeklappt, jede eingeklappte Sektion trägt die
  informative Summary-Zeile nach dem D-19-Muster (ids bleiben auf den `<details>`-Elementen,
  kein Fragment-Öffnen-JS); keine verschachtelten `<details>` innerhalb der Kapitel.

| id | Titel | Load | Inhalt (recycelt) | Summary-Zeile |
|---|---|---|---|---|
| kapitel-1 | Kapitel 1: Die Thesen | offen | Schuldenumverteilungs-These (Vision) wörtlich (`UMBRELLA_THESIS_STATEMENT_DE`), die drei Thesen wörtlich (FR-026, `THESIS_STATEMENTS_DE`) und eine Lesehilfe zu Kapitel 2–6 (`THESES_READING_GUIDE_DE`); statisch aus config | — |
| kapitel-2 | Kapitel 2: Indikatoren für die Thesen | zu | Zuordnungsblöcke je These (D-21) · Kreditblasen-Board: Lage-Satz, vier Lagen, „Übersicht der Lage zu den drei Thesen", Bankkontext (D-18/D-23) · „Gefahrenstatus USA": SDI-Karte, SDI-Verlauf, Indikatoren-Tabelle mit Sparklines, Krisenvergleich (bestehende JS-Sektion unverändert) · KI-Schulden-Sektion samt Lückenbox (bestehend) | Lage-Satz des Boards |
| kapitel-3 | Kapitel 3: Backtesting der Indikatoren und Bewertung | zu | Crash-Fenster-Tabelle, Kennzahlen je Signalreihe inkl. Composite (bestehend) · Bewertungszeile je Indikator (D-24) · Falsifikationsbericht: Fehlalarme, Auslassungen, nicht prüfbare Krisen, Limitationen, ungeschönter Gesamtsatz (bestehend) | Falsifikations-Gesamtsatz (ohne Klick sichtbar — D-19-Regel übernommen) |
| kapitel-4 | Kapitel 4: Bewertung von These 1 — „Die Kreditausweitung hat eine Kreditblase gebildet." | zu | Urteil + Belegzeilen (D-22) | Urteilssatz These 1 |
| kapitel-5 | Kapitel 5: Bewertung von These 2 — „Die Schuldenlast wird auf die Banken abgewälzt." | zu | Urteil + Belegzeilen (D-22) | Urteilssatz These 2 |
| kapitel-6 | Kapitel 6: Bewertung von These 3 — „Die Blase platzt früher oder später." | zu | Urteil + Belegzeilen (D-22) | Urteilssatz These 3 |
| datenbasis | Datenbasis und Lücken | zu | unverändert | unverändert (Lückenzahl) |
| methodik | Methodik | zu | unverändert, ergänzt um Zuordnungs- und Regeltexte aus config (D-21/D-22) | unverändert |

  Migration der bestehenden Sektionen: `kreditblase` + `laender` + `ki-schulden` → Kapitel 2
  (h3-Blöcke in der Reihenfolge Board → Gefahrenstatus USA → KI-Schulden);
  `backtest` + `falsifikation` → Kapitel 3; `datenbasis`/`methodik` bleiben (Anhang). Die
  JS-Container-ids (`laender-inhalt`, `backtest-inhalt`, `falsifikation-inhalt`,
  `datenbasis-inhalt`) bleiben — nur die umgebenden `<details>` und Anker ändern sich. Die
  Navigation listet Kapitel 1–6, Datenbasis und Methodik (Labels aus config); die alten Anker
  (`#kreditblase`, `#laender`, `#backtest`, `#falsifikation`, `#ki-schulden`) entfallen, der
  bisherige Falsifikations-Link aus dem Backtest wird zum Textverweis innerhalb von Kapitel 3.
  Trade-off: Anker-URLs ändern sich einmalig; Single-File, kein CDN, byteidentische
  `index.html`-Kopie und der feedback.js-Ausnahme-Pin (TC-3.3) bleiben unberührt.
  (Nachschärfung 2026-12-27: Struktur, Kapitelinhalte, Navigation und Hints ersetzt durch
  D-27; Kapitel-2-Inhalt durch D-28, Kapitel-3-Inhalt durch D-29 — die Tabelle oben ist
  damit überholt.)

- **D-21 Thesen und Zuordnung Indikator → These (FR-026, FR-025):** Die drei Thesen stehen
  wörtlich als config-Konstanten (`THESIS_STATEMENTS_DE`, keys `these_1`…`these_3`, feste
  Reihenfolge). Die Zuordnung ist zentraler config-Bestand — `THESIS_THRESHOLDED_INDICATORS`
  (Urteilsbasis je These), `THESIS_OBSERVATION_INDICATORS` (Beobachtungs-Kontext je These),
  `THESIS_CROSS_CUTTING_INDICATORS` (thesenübergreifend) — nicht im Template verstreut.
  Zuordnung ist Design, keine Kalibrierung: nur bestehende dokumentierte Schwellen (§ 5) und
  Rollen (D-10/D-16/D-17/D-18) werden benannt, keine Schwelle erfunden; Mehrfachzuordnung ist
  erlaubt. Die thesenfesten SDI-Gewichte (D-08) bleiben unverändert.

| Indikator (config-Key) | Rolle / dokumentierte Schwelle | These(n) |
|---|---|---|
| credit_gap | Schulden/Kredit; > 10 pp (§ 5) | 1 |
| household_debt | Schulden/Kredit; 3-J > 10 pp / 5-J > 15 pp (§ 5) | 1 |
| corporate_debt | Schulden/Kredit; 3-J > 10 pp / 5-J > 15 pp (§ 5) | 1 |
| margin_debt | Schulden/Kredit; > 2,0 % (§ 5) — Blasentreibstoff und zugleich Last | 1 und 2 |
| debt_service | Schulden/Kredit; > 14 % (§ 5) — Last, die Ausfälle auslöst | 2 |
| bank_failures | Beobachtung mit D-10-Kennzahl (> 10/Jahr = „Umverteilung im Gang") | 2 |
| bank_index | Beobachtung ohne Schwelle (D-17) | 2 (Kontext) |
| credit_card_delinquency, business_delinquency, baa_spread | Beobachtung ohne Schwelle (D-18) | 2 (Kontext) |
| KI-OAS-Spreads (3 Serien, angezeigt in der KI-Sektion) | Beobachtung ohne Schwelle (D-16) | 2 (Kontext) |
| KI-Größen (Finanzierungslücke, Nettoverschuldung, Emissionen) + Dealliste | Beobachtungsgruppe ohne Schwelle (D-16) | 1 (Kontext) |
| yield_curve | Bestätigung; ≤ 0 pp (§ 5, FR-030) | 3 (nur bestätigender Kontext, nie Urteilsbasis) |
| gov_interest (Staatszinslast) | Beobachtung ohne Schwelle (D-18) | thesenübergreifend/Anhang |
| SDI/Gefahrenstatus | thesenfest gewichtet (D-08, § 5) | thesenübergreifend |

  Kapitel 2 rendert je These einen Zuordnungsblock aus genau diesen Konstanten (Titel, Rolle,
  Schwellen- bzw. Beobachtungsvermerk — ohne Werte; die Werte stehen einmal im Board und in der
  Tabelle desselben Kapitels) und die thesenübergreifenden Größen (Staatszinslast, SDI) als
  eigene Gruppe. Die Methodik-Sektion rendert die Regeltexte aus denselben Konstanten
  (D-14-Muster: config-Patch ändert die Seite). (Nachschärfung 2026-12-27: Zuordnungsblöcke
  bleiben in Kapitel 2, Blockköpfe nur These-Label und Werteverweis auf den Anhang — D-28; die
  Regeltexte erscheinen nur noch in Kapitel 4–6, nicht in einer Methodik-Sektion — D-31.)

- **D-22 Thesen-Bewertung, deterministisch (FR-027; FR-004):** Neues reines Modul
  `core/theses.py` — Eingabe: die aktuellen `IndicatorReading`s eines Landes (aus
  `composite.build_report`) plus die Crash-Fenster-Qualifikationen als schlichte Datensätze
  (`generators/render.py` adaptiert `backtest.CrashWindow` dorthin; `core` importiert nie
  `engines` — Schicht-Contract § 8). Ausgabe je These: Urteil, Urteils- und Belegzeilen (Titel,
  Wert, Signalstatus, Schwellenabstand — alles bestehende Felder), namentliche Liste der
  „nicht verfügbaren" Indikatoren (FR-004, mit Verweis auf „Datenbasis und Lücken"),
  Regeltext aus config. Reine Funktion von (Cache, Stichtag) — NFR-003/D-15 unverändert.
  Urteilsvokabular aus config (`VERDICT_GESTAERKT_DE`, `VERDICT_ABGESCHWAECHT_DE`,
  `VERDICT_WIDERLEGT_DE`, `VERDICT_NICHT_BEURTEILBAR_DE` — FR-027-Wortlaut).

  Urteilsregel für These 1 und 2 (Wiederverwendung der `_verdict`-Semantik aus
  `engines/backtest.py`: nur die Extreme sind fest, jede Mischung schwächt ab):

  - „gestärkt": alle zugeordneten Schwellen-Indikatoren sind verfügbar und alle signalisieren.
  - „widerlegt": alle zugeordneten Schwellen-Indikatoren sind verfügbar und keines signalisiert.
  - „abgeschwächt": jedes andere Muster mit mindestens einem verfügbaren Indikator — Mischung
    aus Signal/kein Signal oder unvollständige Basis (mit oder ohne Signal).
  - „nicht beurteilbar": kein zugeordneter Schwellen-Indikator verfügbar.

  Basis These 1 = {credit_gap, household_debt, corporate_debt, margin_debt}; Basis These 2 =
  {debt_service, margin_debt, bank_failures} — bank_failures über die dokumentierte D-10-
  Kennzahl; es bleibt Gewicht 0 im SDI (die Thesen-Bewertung ist nicht der SDI). Jede
  Urteilszeile nennt ihre Basis („X von Y Schwellen-Indikatoren verfügbar, Z signalisieren:
  …"), fehlende Indikatoren namentlich; das Urteil gilt ausdrücklich zum heutigen Datenstand
  (config-Notiz) — die These behauptet das Blasen-Ende, nicht jeden Tag. Bewusste Abweichung
  von `_verdict` (dort löst recall 0 schon bei einer einzigen prüfbaren Krise „widerlegt"
  aus): hier setzt „widerlegt" die vollständige Basis voraus, denn für eine Ist-Zustands-
  behauptung ist fehlender Nachweis kein Nachweis des Fehlens — der Backtest löst dasselbe
  Problem analog über „nicht prüfbare Krisen zählen nicht in den Recall" (D-11). Trade-off:
  „gestärkt" und „widerlegt" werden seltener — gewollt, ehrliche Falsifikation
  verlangt eindeutige Extreme.

  These 3 „Die Blase platzt früher oder später." ist eine Zukunftsbehauptung: Ist-Werte der Schwellen-
  Indikatoren können sie nicht urteilen, und die Yield Curve darf nie allein urteilen
  (FR-030). Urteilsbasis ist deshalb ausdrücklich die Crash-Fenster-Bilanz aus Kapitel 3 —
  abgeleitet aus den Werten der Referenzindex-Serien (`^GSPC`, `^IXIC`), also aus Werten
  geladener Datenreihen, und damit im Sinn von FR-027 („aufgrund der Werte der Indikatoren")
  die einzige urteilsfähige Basis:

  - „gestärkt": alle aktiven Referenzkrisen qualifizieren als Crash-Fenster (D-06) — der
    Urteilssatz trägt den Zusatz „historisch belegt"; die Zukunft bleibt ausdrücklich
    außerhalb der Daten.
  - „abgeschwächt": mindestens eine aktive Referenzkrise qualifiziert nicht (benannt).
  - „nicht beurteilbar": keine qualifizierenden Kursdaten.
  - „widerlegt": über das fixe Krisensample strukturell nicht erreichbar (eine Widerlegung
    bräuchte eine beobachtete Blase, die nie platzte — im Sample nicht definiert); dieser
    Umstand wird ausgewiesen, nicht verschwiegen. Exogene Schocks (2020/2022) zählen zum
    Platzen-Befund und tragen ihren Zusatztext (D-06), belegen aber keinen Schuldenmechanismus.

  QA-Pin 2026-12-27 — aktive Referenzkrise, Qualifikation, Grenzfall: „Aktive Referenzkrise"
  ist exakt die Backtest-Krisenliste: `config.active_crises()` (das 2022-`optional_flag` folgt
  dem D-06/OQ-007-Default, derzeit an) eingeschränkt auf Krisen mit `anchor_start ≤ Stichtag` —
  dieselbe Eingrenzung, die `run_backtest` macht; Krisen nach dem Stichtag haben keine
  Windowdaten und zählen nicht. „Qualifiziert" bestimmt allein das bestehende
  `CrashWindow.qualifies` aus `derive_crash_window` (D-06) — keine zweite Qualifikationslogik.
  Der Fenster-Datensatz für `core/theses.py` trägt `crisis_key`, `title_de`, `qualifies`,
  `kursdaten` (Adapter: `peak_date` ist nicht None — genau dann hat die Engine Kurse im
  Anker-Zeitraum) und `note_de`. Urteilsregeln deterministisch: Nenner N = aktive Krisen mit
  Kursdaten. N = 0 — auch bei leerer aktiver Menge (Stichtag vor allen Ankern) — ergibt „nicht
  beurteilbar", nie „gestärkt" aus 0/0 (Vacuum-Verbot). Alle N qualifizieren → „gestärkt", der
  Urteilssatz trägt Zusatz `THESIS_3_HISTORICAL_SUFFIX_DE` („historisch belegt") und die
  Zählung „N/N"; mindestens eine der N qualifiziert nicht → „abgeschwächt" (Krise benannt);
  kursdatenlose Krisen zählen nicht in den Nenner und werden namentlich als Datenlücke
  ausgewiesen (FR-004) — analog D-11 („nicht prüfbare Krisen zählen nicht in den Recall").

  Kontext ohne Urteil in Kapitel 6: Yield-Inversion ja/nein (bestätigend) und SDI-Stufe, als
  Verweis auf Kapitel 2/3. Der Backtest-Gesamtsatz behält sein Vokabular („nicht bewertbar");
  die Thesen-Bewertung folgt dem FR-027-Wortlaut („nicht beurteilbar") — keine stille
  Vereinheitlichung. (Nachschärfung 2026-12-27: der Kontextverweis in Kapitel 6 lautet „siehe
  Anhang und Kapitel 3" — die Werte stehen nach D-27/D-28 im Anhang, der Backtest in Kapitel 3;
  config-Konstante `THESIS_3_CONTEXT_REFERENCE_DE`. Nachschärfung 2026-12-28:
  `THESIS_3_CONTEXT_REFERENCE_DE` = „siehe Anhang und Backtest"; die Basisnennung läuft über
  `THESIS_3_BASIS_DE` — D-33.)

  QA-Pin 2026-12-27 — Land der Bewertung: top-level `theses` speist das erste (und derzeit
  einzige) Land aus `config.COUNTRIES`, die USA — dasselbe Vorbild wie `bubble_board`
  (D-18/D-25). Begründung: OQ-006 (nur USA) und C-004/D-10 (die Bankausfall-Kennzahl als
  These-2-Basis ist US-only). Das Objekt trägt das Feld `country` (Wert `config.COUNTRIES[0]`),
  und Kapitel 4–6 weisen das Bewertungsland in einer Zeile aus. Eine spätere
  Mehr-Länder-Erweiterung (OQ-006-Gate „nur bei ausreichender Datenlage") wäre eine bewusste
  Schema-Änderung hin zu je-Land-Bewertungen — kein stilles Umcoden des Felds.
  (Nachschärfung 2026-12-27: Urteilslogik und beide QA-Pins unverändert; Anzeige-Heimat der
  Regeltexte und Label-only-Kapiteltitel nach D-31.)

- **D-23 Board-Claims → „Übersicht der Lage zu den drei Thesen" (FR-025):**
  `BUBBLE_BOARD_CLAIMS_TITLE_DE` wird umgepinnt auf „Übersicht der Lage zu den drei Thesen"
  (Spaltenkopf „These / Lage" statt „Teilbehauptung"). Die drei bestehenden D-18-Zeilen —
  „Schulden wachsen übermäßig", „Schulden nicht mehr bedienbar", „Banken gehen bankrott" —
  bleiben mit Statuslogik und Detailzeilen unverändert; ihre erste Spalte zeigt zusätzlich das
  These-Label aus config (Zeile 1 → These 1; Zeile 2 → These 2, Vorlauf; Zeile 3 → These 2,
  Ereignis). Eine vierte Zeile ergänzt These 3 aus bestehenden Feldern — Titel aus der neuen
  Konstante `BUBBLE_BOARD_CLAIM_BURST_DE` („Die Blase platzt früher oder später"): Status „historisch
  belegt (N/N Crash-Fenster)" aus den Window-Qualifikationen (bzw. „keine Kursdaten"), Detail
  nennt die Yield-Lage (bestätigend) und verweist auf Kapitel 3/6 — `_bubble_board` erhält
  dafür die Windows als Eingabe. Lage-Satz, Lagen-Karten, Bankkontext, Perzentile und Notizen
  bleiben unberührt; das Board bleibt reine Einordnung — die formalen Urteile stehen in
  Kapitel 4–6. (Nachschärfung 2026-12-27: Board-Heimat ist der Anhang — D-27; Claims-Tabelle
  und vierte Zeile bleiben. Nachschärfung 2026-12-28: der Verweis der vierten Zeile nennt
  kein „Kapitel" — `BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE` = „siehe Backtest und Bewertung
  von These 3" — D-33.)

- **D-24 Kapitel 3: Bewertung je Indikator (FR-025 Kapitel 3; D-17):** Je Indikator
  eine Bewertungszeile: Signalreihen (inkl. bank_failures über die D-10-Kennzahl) mit
  Episoden, Treffern, Fehlalarmen, Auslassungen, Precision/Recall und „nicht prüfbaren"
  Krisen — alles bestehende Backtest-Felder; Beobachtungsindikatoren ohne Signalreihe als
  Zeile mit dem config-Marker „keine Signalreihe (Beobachtung)"
  (`BACKTEST_NO_SIGNAL_ROW_DE`) — ohne Auslassungen und Fehlalarme: keine Schein-Auslassungen
  (D-17). `generators/render.py` baut die vereinte Liste deterministisch
  (`backtest.countries[].indicator_ratings`: key, title_de, kind „signalreihe"/„beobachtung",
  Metrikfelder bzw. Marker); das Client-JS rendert sie als eine Tabelle (bleibt dummy, D-15).
  Backtest-Engine und bestehendes `signals`-Array bleiben unverändert.

  QA-Pin 2026-12-27 — Zeilen-Menge (deterministisch, prüfbar): `indicator_ratings` enthält je
  Land EXAKT eine Zeile je `INDICATOR_SPECS`-Key in config-Reihenfolge (derzeit 12:
  credit_gap, household_debt, corporate_debt, debt_service, margin_debt, yield_curve,
  bank_failures, bank_index, credit_card_delinquency, business_delinquency, baa_spread,
  gov_interest), danach als letzte Zeile das SDI-Composite — key und Titel aus der bestehenden
  Backtest-Composite-Zeile („sdi" bzw. „SDI-Composite"), kind „signalreihe". KI-Größen und
  OAS-Spreads sind KEINE `INDICATOR_SPECS`-Keys und bekommen KEINE eigenen Zeilen — keine
  Pseudo-Keys erfunden; unter der Tabelle steht stattdessen die config-Verweiszeile
  `BACKTEST_KI_REFERENCE_DE` („KI-Größen und OAS-Kreditspreads: Beobachtung ohne
  Signalreihe — siehe KI-Schulden-Sektion in Kapitel 2."). Tests prüfen Reihenfolge und Menge
  gegen `config.INDICATOR_SPECS` plus den Composite-Key — Code gegen Code, keine
  Shipped-Data-Assertion (DoR). (Nachschärfung 2026-12-27: die Anzeige-Logik ersetzt durch
  D-29 — Kapitel 3 gruppiert die Zeilen je These und enthält den Falsifikationsbericht nicht;
  der Zeilen-Menge-Pin oben bleibt gültig, Verweiszeilen jetzt `BACKTEST_KI_REFERENCE_DE`
  in der These-1-Gruppe und `BACKTEST_OAS_REFERENCE_DE` in der These-2-Gruppe.)

- **D-25 Datenvertrag und Rendering-Pfad (FR-018; NFR-003, NFR-006; C-001/C-008):**
  `dashboard_data.json` (SCHEMA_VERSION → 2, additive Felder) erhält top-level `theses`
  (Vorbild `bubble_board`): Feld `country` (D-22-QA-Pin) und je These key/nr, statement_de,
  verdict_de, Urteils- und Belegzeilen (signalisierende, stille, fehlende Indikatoren;
  Kontext-Beobachtungen), rule_de, note_de — feste Reihenfolge these_1…these_3, sortierte
  Keys, deutsche Strings aus config (D-14); plus `backtest.countries[].indicator_ratings`
  (D-24). Berechnung: Urteilslogik in
  `core/theses.py` (rein, offline testbar), Sicht-Assembly in `generators/render.py` (wie
  `_indicator_view`), Board-These-3-Zeile in `_bubble_board`. Rendering: Kapitel 1 und die
  Zuordnungsblöcke statisch aus config; Board, KI-Sektion und Kapitel 4–6 statisch via Jinja
  aus dem Dokument (klein, deterministisch, ohne JSON-Fetch sichtbar — Board-Vorbild);
  „Gefahrenstatus USA" und Kapitel 3 weiterhin Client-JS. Summary-Zeilen
  (`_collapsible_hints`, Kapitel-Keys): kapitel-2 = Lage-Satz, kapitel-3 =
  Falsifikations-Gesamtsatz, kapitel-4/5/6 = Urteilssätze, datenbasis/methodik unverändert.
  Keine neuen Datenquellen, keine Netzabfragen im Render; Seitengewicht-Pin ≤ 500 KB bleibt
  (TC-3.5); zwei Läufe über denselben Cache bleiben byte-identisch (TC-3.7). (Nachschärfung
  2026-12-27: SCHEMA_VERSION → 3 statt 2 und Feld-Dedupe nach D-30; Hints und Rendering-Split
  nach D-27/D-29 — der Vertragsabsatz oben ist damit überholt.)

- **D-26 Test-Design (DoR) und bestehende Anpassungen:** Erwartet brechen (strukturell):
  `tests/test_dashboard_render.py` TC-3.10 — SECTION_TITLES (7 → 8, neue ids/Titel),
  OPEN_SECTIONS = {"kapitel-1"}, `html.count("<details") == 7` → 8, hints-Schlüssel
  (backtest/falsifikation/ki-schulden → kapitel-2/3; der Falsifikations-Satz wandert in den
  kapitel-3-Hint), TOP_LEVEL_KEYS += "theses", `data["schema"] == 1` → 2; TC-3.4 — der
  Anker-Link `#falsifikation` (wird Textverweis in Kapitel 3; „Gefahrenstatus USA" bleibt als
  h3 in Kapitel 2); die Board-Tests (tests/test_bubble_board.py) — Claims-Titel und -Liste
  (These-Labels plus vierte Zeile), `'id="kreditblase"'` → `id="kapitel-2"`. Neue
  Verhaltensprüfungen, fixture-basiert (keine Shipped-Data-Assertions, DoR): Config-Invariante
  (jeder INDICATOR_SPECS-Key ist zugeordnet — These oder thesenübergreifend; Urteilsbasen
  bestehen nur aus Specs mit dokumentierter Schwelle/Kennzahl); Urteilsregel je These aus
  handgebauten Readings (alle signalisieren → gestärkt; Mischung → abgeschwächt;
  vollständige Basis ohne Signal → widerlegt; keine Basis → nicht beurteilbar; unvollständige
  Basis ohne Signal → abgeschwächt; fehlende Indikatoren namentlich im Ausweis); These 3
  (alle Windows qualifizieren → gestärkt mit Zusatz; eine Krise qualifiziert nicht →
  abgeschwächt; keine Kursdaten → nicht beurteilbar); Kapitelstruktur (8 Top-Level-details,
  nur kapitel-1 offen, nav-Anker, hints == dokumentierte Sätze — TC-3.10-Muster); Kapitel 3
  (Beobachtungszeilen mit „keine Signalreihe (Beobachtung)" und ohne Auslassungen/Fehlalarme;
  bank_failures behält die Signalzeile — Muster der bestehenden Board-Tests); Methodik folgt
  dem Code (gepatchte Regel-/Zuordnungskonstante erscheint auf der Seite — TC-3.2-Muster).
  (Nachschärfung 2026-12-27: fortgeschrieben durch D-32 — Struktur-Pins ändern sich erneut,
  und die Methodik-Muster-Prüfung entfällt mit der Sektion.)

Nachschärfung 2026-12-27 (Issue #13, Nutzerentscheidungen — FR-018/FR-025 fortgeschrieben,
Vision-Entscheidung): Kapitel 2 nur Zuordnung, Kapitel 3 Backtesting pro These, übrige Blöcke im
Anhang, keine Methodik-Sektion, jede Information genau einmal. D-27–D-32; sie ersetzen/ergänzen
D-20–D-26 wie oben markiert. Das Genau-einmal-Prinzip gilt verschärft auch für den Datenvertrag
(D-30); Urteilslogik und QA-Pins (D-22) bleiben unverändert.

- **D-27 Struktur nachgeschärft: Kapitel 1–6 + Anhang, keine Methodik (FR-025, FR-018;
  ersetzt D-20 in Struktur, Kapitelinhalten, Navigation und Hints):** Sieben Top-Level-
  `<details>`: `kapitel-1` offen, `kapitel-2`…`kapitel-6` und `anhang` eingeklappt
  (ids auf den `<details>`-Elementen, kein Fragment-Öffnen-JS, keine verschachtelten
  `<details>`; Summary zeigt nur den Titel — Nachschärfung D-34 ersetzt die informative
  Summary-Zeile des D-19-Musters). Navigation: Kapitel 1–6 + Anhang (Linktexte sind die
  vollen Titel aus config, D-34); die alten ids `datenbasis`/`methodik` und alle früheren
  Anker entfallen.

| id | Titel | Load | Inhalt |
|---|---|---|---|
| kapitel-1 | 1: Die Thesen | offen | nur die Überschrift „Die drei Thesen" und die drei Thesen wörtlich (FR-026, `THESIS_STATEMENTS_DE`) — Ober-These-Balken und Lesehilfe entfallen (D-33) |
| kapitel-2 | 2: Zuordnung der Indikatoren zu den Thesen | zu | nur Zuordnungsblöcke je These + thesenübergreifend (D-28); Blockköpfe nur These-Label; keine Werte, kein Board, kein Gefahrenstatus, keine KI-Sektion |
| kapitel-3 | 3: Backtesting pro These | zu | Gesamtzeile je Land; je These die Backtestzeilen ihrer Indikatoren; These 3 zusätzlich Crash-Fenster-Tabelle, Yield- und SDI-Composite-Zeile (D-29); kein Falsifikationsbericht |
| kapitel-4 | 4: Bewertung von These 1 | zu | Urteil + Belegzeilen + Regeltext (D-31/D-22) |
| kapitel-5 | 5: Bewertung von These 2 | zu | Urteil + Belegzeilen + Regeltext (D-31/D-22) |
| kapitel-6 | 6: Bewertung von These 3 | zu | Urteil + Belegzeilen + Regeltext (D-31/D-22) |
| anhang | Anhang | zu | h3-Blöcke in dieser Reihenfolge: „Kreditblase USA" (Jinja, `bubble_board`) · „Gefahrenstatus USA" (JS-Container `laender-inhalt`) · KI-Schulden (bestehende Sektion, Jinja) · „Falsifikationsbericht" (JS-Container `falsifikation-inhalt`) · „Datenbasis und Lücken" (JS-Container `datenbasis-inhalt`) |

  Kapitel-Titel nennen nur das These-Label („Bewertung von These 1"), nie das Statement — das
  steht genau einmal in Kapitel 1. Anhang-Reihenfolge wie in FR-025 aufgezählt: Einordnung
  (Board) → Werte (Gefahrenstatus USA) → Beobachtungsgruppe (KI-Schulden) → ehrliche
  Gesamtbewertung (Falsifikationsbericht) → Datenlücken (Datenbasis). **Methodik-Sektion
  entfällt vollständig** (Nutzerentscheidung): Template-Blöcke, `hints["methodik"]` und alle
  `METHODIK_*`-Anzeigen weg; `_methodik_context()` wird durch einen schlanken config-Export
  ersetzt, der genau die zwei JS-Konstanten liefert, die das Client-JS weiterhin braucht —
  `stage_bounds` (Stufenlegende im Gefahrenstatus-Block) und `composite_threshold`
  (Composite-Linie im SDI-Verlauf) — und keine weiteren Felder. Die Limitationen erscheinen
  nur noch im Falsifikationsbericht (bisher standen sie dort UND in der Methodik — Dedupe).
  Trade-off: Gewichte-/Schwellen-Herkünfte sind nicht mehr im Dashboard sichtbar, nur noch im
  Code dokumentiert (config, D-08/D-09 unverändert — Nutzerentscheidung; § 12).
  (Nachschärfung 2026-12-28: sichtbare Titel und Nav-Labels ohne das Wort „Kapitel",
  Kapitel-1-Inhalt entschlankt, Footer entfällt — D-33; die Tabelle oben ist bereits
  angepasst. Zweite Runde (D-34): Summary-Hinweistexte entfallen — die Summary-Spalte ist
  aus der Tabelle entfernt; Nav-Linktexte sind die vollen Titel. Dritte Runde (Ticket #15,
  D-35): Struktur ersetzt — 6 Top-Level-Details, Backtesting und Bewertung je These in
  einem Kapitel, `kapitel-6` entfällt; die Tabelle oben ist damit überholt. Vierte Runde
  (Ticket #16, D-37): Struktur erneut ersetzt — 5 Top-Level-Details, Thesen und Zuordnung
  in Kapitel 1 verschmolzen, `kapitel-5` entfällt.)

- **D-28 Kapitel 2: nur die Zuordnung (FR-025; ersetzt den Kapitel-2-Inhalt aus D-20/D-21):**
  Inhalt sind ausschließlich die Zuordnungsblöcke aus den D-21-Konstanten — je These ein
  Block, Blockkopf nur das These-Label (kein Statement), Zeilen: Titel des Indikators/der
  Gruppe + Rolle (SDI-Treiber, Beobachtung, Bestätigung) + Schwelle als Text (bestehende
  `_threshold_display`-Logik bzw. config-`threshold_de`; Gewicht-Zahlen bewusst weg), plus
  ein Block „thesenübergreifend" (Staatszinslast, SDI). Keine Indikatorwerte, kein Board,
  kein Gefahrenstatus, keine KI-Sektion, keine Sparklines. Die Mehrfachzuordnung margin_debt
  bleibt in beiden Blöcken sichtbar — die Zuordnung ist die Information; die Backtestzeile
  dazu steht nur einmal (D-29). Kapitel 2 ist reine config-Darstellung (statisch, kein
  JSON-Konsum); der Runden-1-Hint (Lage-Satz des Boards) weicht der Zuordnungszählung.
  (Nachschärfung 2026-12-28, vierte Runde — Ticket #16: die Zuordnungsblöcke wandern
  unverändert als Karten in Kapitel 1; kein separates Zuordnungs-Kapitel mehr — D-37.)

- **D-29 Kapitel 3: Backtesting pro These (FR-025 Kapitel 3, FR-013–FR-015; ersetzt D-24 in
  der Anzeige-Logik — Zeilen-Menge-Pin aus D-24 bleibt):** Reihenfolge: Gesamtzeile je Land
  („Gesamt: Precision … · Recall …" aus `backtest.countries[].overall_*`), dann drei
  These-Abschnitte. Gruppierung: jede Bewertungszeile aus `indicator_ratings` trägt ein Feld
  `theses` (aus der config-Zuordnung, geordnet); angezeigt wird sie genau einmal — in der
  Gruppe ihres ersten Eintrags (primäre These; margin_debt primär These 1), die jeweilige
  zweite Gruppe zeigt nur eine config-Querverweiszeile („Margin Debt / Marktkapitalisierung:
  Signalreihe bei These 1"). Thesenübergreifende Zeilen ohne These-Eintrag (gov_interest)
  erscheinen nicht in Kapitel 3 — ihre Anzeige bleibt die Indikatoren-Tabelle im Anhang.
  Zeileninhalt wie D-24: Metriken für Signalreihen, Marker „keine Signalreihe (Beobachtung)"
  für Beobachtungen, keine Schein-Auslassungen (D-17); je Gruppe eine config-Verweiszeile
  für beobachtende Gruppen ohne Zeile (These 1: KI-Größen `BACKTEST_KI_REFERENCE_DE`,
  These 2: OAS-Spreads `BACKTEST_OAS_REFERENCE_DE` — beide verweisen in den Anhang).
  These 3 zeigt: die Crash-Fenster-Tabelle aus `backtest.crises` — genau einmal im
  Dashboard; Begründung: sie ist das Backtest-Ergebnis der These 3 (Qualifikationsbilanz
  nach D-06), während der Falsifikationsbericht im Anhang die Fehlalarm-/Auslassungslisten
  trägt und die Tabelle nicht braucht —, die Yield-Zeile (als Bestätigung markiert,
  FR-030) und die SDI-Composite-Zeile (key „sdi", `theses = ["these_3"]` als
  Anzeige-Gruppierung; Begründung: das dokumentierte Composite-Signal SDI ≥ 50, D-11, misst
  als einzige Reihe, ob der Druckindex dem Platzen vorausging — die naheliegendste
  Backtest-Frage zu These 3; die D-21-Klassifikation des SDI als thesenübergreifend bleibt
  unberührt). Kein Falsifikationsbericht in Kapitel 3 — die Einzellisten stehen nur im
  Anhang. Genau eine Metrik-Darstellung im Dashboard: das bisherige
  `metricsTable`-Rendering (zweite Kopie derselben Zeilen) fällt weg. (Nachschärfung
  2026-12-28, dritte Runde — Ticket #15: die drei These-Gruppen sind eigene Kapitel mit je
  einem Backtest- und einem Bewertungs-Block, die Gesamtzeile wandert in den Anhang — D-35;
  Zeileninhalt, Zeilen-Menge und Dedupe bleiben.)

- **D-30 Datenvertrag-Dedupe, SCHEMA_VERSION → 3 (FR-018, NFR-003, NFR-006; ersetzt D-25s
  Vertragsliste, Rendering-Split bleibt):** Das JSON trägt jede Metrik-Datenmenge genau
  einmal; kanonische Quellen und entfallende Duplikat-Felder:

| Datensatz | Kanonisch (bleibt) | Entfällt (Duplikat) |
|---|---|---|
| Metrikzeilen je Indikator + Composite | `backtest.countries[].indicator_ratings` (mit `theses`-Feld, D-29) | `backtest.countries[].signals`, `backtest.countries[].composite` |
| Fehlalarme, Auslassungen, nicht prüfbare Krisen, Gesamtsatz | `backtest.falsification.*` | `backtest.countries[].false_alarms`, `.omissions`, `.non_checkable`, `.summary_de` |
| Limitationen | `backtest.falsification.limitations` | `backtest.limitations` |
| Crash-Fenster | `backtest.crises` | `document.countries[].crash_windows` (JS liest die qualifizierenden Fenster aus `backtest.crises`) |
| Spread-Note | `ki_schulden.spreads.note_de` | Spread-Note aus `ki_schulden.notes` (übrige Notes bleiben) |

  `backtest.countries[]` behält `country`, `overall_precision`, `overall_recall` und
  `indicator_ratings` (Gesamtzeile, Kapitel-3-Hint, kanonische Metrikzeilen); die
  Duplikatfelder entfallen. SCHEMA_VERSION → 3 (statt des in D-25 gepinnten 2).
  Konsumenten: Kapitel-3-JS (Gruppen aus `indicator_ratings`, Fenster-Tabelle aus `crises`,
  Sparkline-/SDI-Chart-Bänder aus den qualifizierenden `crises`), Falsifikations-JS und
  Anhang-Hint aus `falsification`, Datenbasis-JS unverändert, Jinja unverändert (Board,
  KI-Sektion, Kapitel 4–6 aus `theses`, Kapitel 2 aus config). `build_document` gibt die
  Limitationen nicht mehr separat zurück — der einzige Consumer war die Methodik-Sektion.
  Grenze des Genau-einmal-Prinzips: komponierte Anzeige-Strings (Board-Kacheln, Lage-Satz,
  Urteils-Belegzeilen, Summary-Hints) sind Zusammenfassungen, keine zweiten Datensätze; die
  beiden nutzerförmig verschiedenen Ausweise — Board-Lage (FR-025) und Indikatoren-Tabelle
  (FR-018) — bleiben beide gefordert. Backtest-Engine unberührt (Dedupe nur in der
  render-Sicht); keine Shipped-Data-Assertions.

- **D-31 Kapitel 4–6: unveränderte Logik, genau einmal (FR-027; ergänzt D-22 — Urteilslogik
  und beide QA-Pins unverändert):** Je Kapitel: Urteil (Badge), Belegzeilen,
  Bewertungsland-Zeile (D-22-QA-Pin) und Regeltext (`THESIS_RULES_DE`) — die Regeltexte
  stehen nur hier (der D-21-Pin „Methodik rendert Regeltexte" entfällt mit der Sektion).
  Kapitel-Titel nur These-Label (D-27); das Statement steht nur in Kapitel 1, keine
  Wiederholung in Karten oder Zwischenüberschriften. Die Belegzeilen bleiben kompakt (Titel,
  Wert, Signalstatus, Schwellenabstand — dieselben Felder wie D-22); die zugehörigen
  Detailtabellen stehen im Anhang, Zusammenfassung-vs-Detail nach dem D-19-Muster.
  (Nachschärfung 2026-12-28: der Regeltext zu These 3 nennt die Basis „(Backtest)" statt
  „(Kapitel 3)" — D-33. Dritte Runde — Ticket #15: der Bewertungs-Block (Urteil, Belegzeilen,
  Bewertungsland-Zeile, Regeltext) wandert inhaltlich unverändert als zweiter h3-Block in das
  jeweilige These-Kapitel — D-35. Vierte Runde — Ticket #16: einheitliche Slot-Folge
  (Land · Urteil · Beleg · Kontext · Regel · Hinweis) in allen These-Kapiteln — D-37.)

- **D-32 Test-Fortschreibung (DoR; ergänzt D-26):** Zusätzlich zu D-26 brechen erwartbar:
  Top-Level-Zahl und -ids (8 → 7: `kapitel-1`…`kapitel-6`, `anhang`; alte ids/Anker weg),
  SECTION_TITLES/OPEN_SECTIONS, hints-Schlüssel (kapitel-2 = Zuordnungszählung statt
  Lage-Satz; kapitel-3 = Precision/Recall statt Falsifikations-Satz — der Gesamtsatz
  wandert in den anhang-Hint; `hints["methodik"]` entfällt), `data["schema"] == 1` → 3,
  TC-3.2 (Methodik-Tabelle entfällt komplett) samt Methodik-Mustern (z. B.
  `test_d26_methodik_follows_patched_thesis_constants` → prüft stattdessen die
  Kapitel-4/5-Regeltexte und die Kapitel-2-Zuordnung), Board-Tests (`id="kreditblase"` →
  `id="anhang"`), JSON-Vertrags-Tests (`signals`/`composite`/`false_alarms`/`omissions`/
  `non_checkable`/`summary_de` je Land, `backtest.limitations`,
  `document.countries[].crash_windows` entfallen; `indicator_ratings.theses` neu). Neue
  fixture-basierte Prüfungen: Kapitel 2 zeigt ausschließlich Zuordnung (keine Werte,
  keine Sparkline im Block; gepatchte Zuordnungskonstante erscheint); Kapitel 3 je These
  ohne Falsifikationsinhalt (keine „Fehlalarme"-Überschrift, keine Einzellisten;
  margin_debt genau einmal als Zeile plus Querverweis in These 2; Crash-Fenster-Tabelle
  nur hier); Anhang enthält die fünf Blöcke in gepinner Reihenfolge; „Methodik" erscheint
  nirgends (Überschrift, Gewichte-Tabelle), während Stufenlegende und Composite-Linie
  weiter funktionieren; keine doppelte Metrik-Tabelle (Metrik-Marker genau einmal);
  JSON-Dedupe (kanonische Mengen genau einmal, Duplikat-Felder abwesend, Spread-Note nur
  in `spreads.note_de`); Hints nach D-27; Determinismus byte-identisch; Seitengewicht
  ≤ 500 KB. (Nachschärfung 2026-12-28: alle Hint-bezogenen Erwartungen entfallen mit
  D-34 — Summary zeigt nur den Titel, keine Hint-Vergleiche; Nav-Linktext-Assertions
  prüfen die vollen Titel inklusive „Anhang". Dritte Runde — Ticket #15 (D-35): 6 statt
  7 Details, These-Kapitel statt separates Backtest-Kapitel, kein `#modus`/„Lauf vom"/
  `stamp` im HTML, JS ohne `getElementById("modus")`, Gesamtzeile im Anhang. Vierte Runde
  — D-37: 5 Details, Merge-Assertions für Kapitel 1, Sparklines in den Backtest-Tabellen,
  Anhang ohne Sparkline/Zeitachse.)

- **D-33 Titel ohne „Kapitel", Kapitel 1 entschlankt, Footer entfällt (Nutzerentscheidungen
  2026-12-28; ergänzt D-22/D-23/D-27/D-31; DOM-ids und hrefs bleiben unverändert — Stand
  D-35: `kapitel-1`…`kapitel-5` und `anhang`, `kapitel-6` entfällt):** Sichtbare Sektions-Titel führen das Wort „Kapitel" nicht
  mehr — „1: Die Thesen", „2: Zuordnung der Indikatoren zu den Thesen", „3: Backtesting pro
  These", „4: Bewertung von These 1", „5: Bewertung von These 2", „6: Bewertung von These 3",
  „Anhang" (`CHAPTER_TITLES_DE`); die Navigation trägt nur die Labels „1"–„6" und „Anhang".
  Sichtbare Verweise nennen kein „Kapitel": `BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE` = „siehe
  Backtest und Bewertung von These 3" (vierte Board-Zeile, D-23); `THESIS_3_CONTEXT_REFERENCE_DE`
  = „siehe Anhang und Backtest" (D-22); `THESIS_3_BASIS_DE` = „Crash-Fenster-Bilanz aus dem
  Backtest (aktive Referenzkrisen mit Kursdaten)" — Basisnennung zu These 3 in Urteils- und
  Regeltext, deckt den Nenner-N aus dem D-22-QA-Pin; der Regeltext zu These 3 endet auf
  „(Backtest)" statt „(Kapitel 3)" (D-31). Die übrigen gepinnten Verweis-Strings folgen
  derselben Regel — kein „Kapitel", Ziele heißen „Anhang", „Backtest", „KI-Schulden";
  betroffen `BACKTEST_KI_REFERENCE_DE` und `BACKTEST_OAS_REFERENCE_DE` (D-24/D-29); der
  Querverweis „Signalreihe bei These 1" (D-29) bleibt. Kapitel 1 zeigt nur den Sektions-Titel,
  die Überschrift „Die drei Thesen" (config-String `THESES_HEADING_DE`, D-14) und die drei
  Thesen wörtlich
  (FR-026, `THESIS_STATEMENTS_DE`); der Ober-These-Balken und die Lesehilfe entfallen mit
  ihren Konstanten (`UMBRELLA_THESIS_STATEMENT_DE`, `THESES_READING_GUIDE_DE` — aus
  `core/config.py` entfernt; Wiederholung, Nutzerentscheidung) — die Vision-These ist damit
  nicht mehr Teil der Anzeige. Das Footer-Element samt Text entfällt aus dem Template; die
  Artifact-Regeln (C-008, D-12) bleiben unberührt. Tests: SECTION_TITLES- und Nav-Label-
  Assertions ohne „Kapitel", Abwesenheit von Ober-These/Lesehilfe/Footer im HTML;
  `THESIS_STATEMENTS_DE` bleibt die einzige Statement-Anzeige; fixture-basiert wie gehabt.
  (Nachschärfung 2026-12-28, zweite Runde: die Nav-Labels sind die vollen Titel
  (`CHAPTER_TITLES_DE`), `CHAPTER_NAV_LABELS_DE` entfällt; Summary-Hinweistexte entfallen
  — D-34. Klarstellung: `THESIS_3_HISTORICAL_SUFFIX_DE` — im Datenvertrag
  `historical_suffix_de` — wird im Bewertungs-Block von Kapitel 5 sichtbar gerendert
  (D-22-Zusatz) und bleibt deshalb im Vertrag — D-36.)

- **D-34 Keine Summary-Hinweistexte, Navigation mit vollen Titeln (Nutzerentscheidungen
  2026-12-28, „entferne alle grauen texte neben den titelzeilen" / „füge in die
  navigationslinks oben die gesamte bezeichnung des titels statt nur die nummer"; ersetzt
  die D-19/D-27-Regel der informativen Summary-Zeile — FR-018/FR-025 passt der PM an):**
  Die grauen Hinweiszeilen neben den Titeln (`<span class="muted">` neben den Kapitel-/
  Anhang-Titeln) entfallen vollständig: jede eingeklappte Sektion zeigt nur ihren Titel im
  Summary, Kapitel 1 bleibt offen. `_collapsible_hints` und der `hints`-Kontext verlassen
  den Render-Pfad (render + Template); `CHAPTER_NAV_LABELS_DE` entfällt. Die Navigation
  trägt die vollen Titel als Linktext — „1: Die Thesen", „2: Zuordnung der Indikatoren zu
  den Thesen", „3: Backtesting pro These", „4: Bewertung von These 1", „5: Bewertung von
  These 2", „6: Bewertung von These 3", „Anhang" (aus `CHAPTER_TITLES_DE`) —, DOM-ids/hrefs
  `#kapitel-1`… bleiben unverändert. Zusammenfassungen im Inhalt bleiben unberührt: Board
  „Lage in einem Satz", Gesamtzeile in Kapitel 3, Urteilssätze in Kapitel 4–6. Ausgewiesene
  Folge: der ungeschönte Falsifikations-Gesamtsatz ist nur noch innerhalb des eingeklappten
  Anhangs sichtbar — die D-19-Auslegung „ohne Klick
  sichtbar" ist zurückgenommen (§ 12). Tests (Fortschreibung D-32): alle Hint-Vergleiche
  entfallen, Summary zeigt nur den Titel; Nav-Linktexte == `CHAPTER_TITLES_DE` inklusive
  „Anhang". (Nachschärfung 2026-12-28, dritte Runde — Ticket #15: Titel und Nav folgen D-35 —
  drei kombinierte These-Kapitel, `anhang` bleibt; die ids `kapitel-3`…`kapitel-5` sind neu
  belegt, `kapitel-6` entfällt.)

- **D-35 Backtesting und Bewertung je These in einem Kapitel; Stamp-Zeile entfällt
  (Nutzerentscheidungen 2026-12-28, Ticket #15; ersetzt die D-27/D-29/D-31-Struktur —
  Urteilslogik, Datenvertrag und Dedupe bleiben unverändert):** Sechs Top-Level-`<details>`
  (`kapitel-1` offen, Rest zu; Summary zeigt nur den Titel — D-34; kein Wort „Kapitel" in
  sichtbaren Titeln, Nav trägt die vollen Titel):

| id | Titel | Load | Inhalt |
|---|---|---|---|
| kapitel-1 | 1: Die Thesen | offen | unverändert (D-33): Überschrift „Die drei Thesen" + drei Thesen wörtlich |
| kapitel-2 | 2: Zuordnung der Indikatoren zu den Thesen | zu | unverändert (D-28) |
| kapitel-3 | 3: Backtesting und Bewertung von These 1 | zu | h3 „Backtest": Metrikzeilen der These-1-Indikatoren inkl. `BACKTEST_KI_REFERENCE_DE`-Verweiszeile (JS-Container `these-1-backtest`) · h3 „Bewertung": Urteil, Belegzeilen, Bewertungsland-Zeile, Regeltext (Jinja aus `theses`, D-22/D-31) |
| kapitel-4 | 4: Backtesting und Bewertung von These 2 | zu | entsprechend These 2 (JS `these-2-backtest`; margin_debt-Querverweis, `BACKTEST_OAS_REFERENCE_DE`) |
| kapitel-5 | 5: Backtesting und Bewertung von These 3 | zu | h3 „Backtest": Yield-Zeile (bestätigend), SDI-Composite-Zeile, Crash-Fenster-Tabelle aus `backtest.crises` — genau einmal im Dashboard (JS `these-3-backtest`) · h3 „Bewertung": Urteil mit Zählung (N/N), Verweis auf die Tabelle im selben Kapitel, Kontextverweis (`THESIS_3_CONTEXT_REFERENCE_DE`), Regeltext „(Backtest)" |
| anhang | Anhang | zu | unverändert (D-27): „Kreditblase USA" · „Gefahrenstatus USA" · KI-Schulden · „Falsifikationsbericht" (am Anfang die Gesamtzeile „Gesamt: Precision X % · Recall Y %" je Land) · „Datenbasis und Lücken" |

  Ordnung je These-Kapitel: erst der Backtest-Block (erprobte Aussagekraft der Belege),
  dann der Bewertungs-Block (Urteil) — die FR-025-Erzählfolge „Belege, dann Urteil" und der
  Kapiteltitel nennen Backtesting zuerst; die h3-Labels kommen aus config (D-14). JS:
  der Container `backtest-inhalt` entfällt; ein Fetch-Handler füllt `these-1-backtest`,
  `these-2-backtest`, `these-3-backtest` und die Anhang-Container; die Bewertung bleibt
  Jinja-statisch aus dem Dokument (D-25). Crash-Fenster nur einmal (These 3): die Tabelle
  steht im Backtest-Block (sie ist die Qualifikationsbilanz nach D-06), die Bewertung nennt
  Urteil und Zählung und den entscheidenden Befund in einem Satz (nicht qualifizierende oder
  kursdatenlose Krise) — keine zweite Liste je Krise, Zusammenfassung-vs-Detail nach dem
  D-30-Muster; `backtest.crises` bleibt die kanonische Quelle, der Datenvertrag ist
  unverändert (keine neue Schema-Version). (D-36-Ergänzung 2026-12-28: das `theses`-Objekt
  wird entschlackt, SCHEMA_VERSION → 4 — `backtest.crises` und die Backtest-Felder bleiben
  unverändert.) Gesamtzeile: „Gesamt: Precision X % · Recall Y %"
  je Land (aus `backtest.countries[].overall_*`, Felder bleiben) steht als eine Zeile am
  Anfang des Falsifikationsbericht-Blocks im Anhang — FR-015-Gesamtausweis, keine Dopplung
  zum Falsifikations-Gesamtsatz (der nennt absolute Zahlen); die Kapitel tragen keine
  Gesamtzeile. Kopfzeile: `<p class="stamp">` („Lauf vom … · Datenmodus: … · Datenstände je
  Indikator in der Tabelle") entfällt vollständig samt `#modus`-Span; das Client-JS greift
  nicht mehr auf `#modus` zu (Zeile weg). `generated_at` und `mode` bleiben im JSON; der
  Datenbasis-Block im Anhang zeigt Datenmodus und Abrufzeitpunkt weiterhin. FR-018 passt
  der PM an. Anhang-Inhalte, Reihenfolge und Dedupe (D-30) bleiben; keine Methodik-Sektion.
  Tests (Fortschreibung D-32): 6 statt 7 Top-Level-details; SECTION_TITLES („3: Backtesting
  und Bewertung von These 1" usw.), OPEN_SECTIONS = {"kapitel-1"}; `kapitel-6`-id und die
  alten Einzel-Titel weg; Nav 6 Links mit vollen Titeln; die Struktur-Tests der #13-Umsetzung
  und TC-3.10: kein separates Backtest-Kapitel, These-Gruppen in `these-N-backtest`;
  Crash-Fenster-Tabelle genau einmal (Kapitel 5), Bewertung ohne zweite Krisenzeilen;
  Gesamtzeile nur im Anhang; kein `#modus`, kein „Lauf vom", keine `stamp`-Klasse im HTML,
  JS ohne `getElementById("modus")`; TC-3.4 bricht, die TC-3.1-JSON-Assertionen
  (`generated_at`, `mode`) überleben; Determinismus byte-identisch; Seitengewicht
  ≤ 500 KB. (Nachschärfung 2026-12-28, vierte Runde — Ticket #16: Struktur ersetzt durch
  D-37 — 5 Top-Level-Details, `kapitel-5` entfällt, die Container `these-N-backtest`
  bleiben; Gesamtzeilen- und Stamp-Pins bleiben gültig.)

- **D-36 Thesen-JSON entschlackt — nur Felder mit Verbraucher (Review-Fix 2026-12-28;
  ergänzt D-25/D-35, SCHEMA_VERSION → 4; ersetzt die Schema-Pins aus D-30/D-32, dort → 3):**
  Jedes `theses`-Feld hat genau einen Verbraucher; Duplikate und Felder ohne Renderer
  (Dead Payload) entfallen — Fortsetzung des D-30-Dedupe auf das Thesen-Objekt. Behalten je
  These: `key`, `nr`, `statement_de` (FR-026-Wortlaut als Teil des veröffentlichten
  Datenvertrags), `verdict_de`, `badge_class`, `rule_de`, `note_de`; nur these_1/these_2
  zusätzlich `basis_de`, `missing_note_de`, `evidence`, `context` — Urteilsbasis aus
  Indikatorwerten (D-22); nur these_3 zusätzlich `historical_suffix_de` (sichtbar im
  Bewertungs-Block von Kapitel 5, D-22-Zusatz), `priced_count`, `qualified_count`,
  `non_qualifying`, `without_price_data` — die Crash-Fenster-Bilanz als Zählwerte statt
  Indikatorzeilen (D-22-QA-Pin). Entfallen bei allen Thesen: `summary_de` (war Hint-Payload,
  entfallen mit D-34), `basis_total`, `basis_available`, `basis_signaling` (Zählwerte ohne
  Renderer — die Belegzeilen tragen die Information sichtbar) und `missing` (Liste ohne
  Renderer; `missing_note_de` benennt die Lücke); bei these_3 zusätzlich `basis_de`,
  `missing_note_de`, `evidence`, `context` (These 3 hat keine Indikator-Belegzeilen, ihre
  Basis ist die Fensterbilanz). Engine, Urteilslogik (D-22) und Seitenstruktur (D-35)
  unberührt. Tests (Fortschreibung D-32/D-35): Schema-Assertion → 4; die
  Vertrags-Tests der #13-Umsetzung prüfen die Feldmenge je These (these_3 ohne
  `evidence`/`context`, alle ohne `summary_de`/`basis_*`/`missing`); fixture-basiert,
  keine Shipped-Data-Assertions. (Vierte Runde — Ticket #16: `theses.context` für
  these_3 wird nicht wieder aufgenommen; die Kontext-Mini-Tabelle ist ein reiner
  Render-View nach dem `ki_gap`-Vorbild — D-37; SCHEMA_VERSION bleibt 4.)

- **D-37 Fünf Sektionen: Thesen und Zuordnung verschmolzen, einheitliche These-Kapitel
  (Ticket #16, Nutzerentscheidung 2026-12-28 „1 ok. 2 a. 3 ok." — Episoden-Bilanz als
  eine Spalte, Variante A; ersetzt die D-35-Struktur, ergänzt D-27/D-28/D-31/D-36):** Fünf
  Top-Level-`<details>`; die JS-Container `these-1-backtest`/`these-2-backtest`/
  `these-3-backtest` bleiben an den These-Kapiteln. Navigation trägt die vollen Titel;
  kein „Kapitel" in sichtbaren Titeln/Verweisen, keine Summary-Hinweise; Footer, Lesehilfe,
  Ober-These-Balken, Stamp und Methodik bleiben weg (D-33/D-34/D-35).

| id | Titel | Load | Inhalt |
|---|---|---|---|
| kapitel-1 | 1: Die Thesen und ihre Indikatoren | offen | h3 „Die drei Thesen" (`THESES_HEADING_DE`); je These eine Karte (h4 = These-Label) mit wörtlicher Aussage (genau einmal auf der Seite, `THESIS_STATEMENTS_DE`) und Liste der zugeordneten Indikatoren (Titel, Rolle, Schwelle — bestehende Zuordnungsblöcke, `margin_debt` in These 1 und 2) sowie den thesenübergreifenden Größen (Staatszinslast, SDI) in jedem der drei These-Blöcke — ein eigener Block „thesenübergreifend" entfällt (Nutzerentscheidung 2026-12-28, FR-025); keine Werte, keine Sparklines |
| kapitel-2 | 2: Backtesting und Bewertung von These 1 | zu | h3 „Backtest" (JS `these-1-backtest`; Kennzahlen-Tabelle mit Sparklines, KI-Verweiszeile `BACKTEST_KI_REFERENCE_DE`) · h3 „Bewertung" (Jinja, Slot-Folge s. u.) |
| kapitel-3 | 3: Backtesting und Bewertung von These 2 | zu | entsprechend These 2 (JS `these-2-backtest`; margin_debt-Querverweis „Signalreihe bei These 1" ohne zweite Sparkline, OAS-Verweiszeile `BACKTEST_OAS_REFERENCE_DE`) |
| kapitel-4 | 4: Backtesting und Bewertung von These 3 | zu | h3 „Backtest": zuerst Crash-Fenster-Tabelle aus `backtest.crises` (genau einmal im Dashboard, unverändert), dann Kennzahlen-Tabelle (Yield-Zeile bestätigend; SDI-Composite-Zeile ohne Sparkline, Verweis auf den SDI-Verlauf im Anhang; JS `these-3-backtest`) · h3 „Bewertung" (Kontext als Mini-Tabelle Zinskurve + SDI) |
| anhang | Anhang | zu | unverändert (D-27/D-35): „Kreditblase USA" · „Gefahrenstatus USA" (Indikatoren-Tabelle ohne Sparkline-Spalte und Zeitachsen-Footer) · KI-Schulden · „Falsifikationsbericht" (Gesamtzeile) · „Datenbasis und Lücken" |

  Die alten ids `kapitel-5`/`kapitel-6` entfallen. **Backtest-Block:** Kennzahlen-Tabelle
  je Indikator der These mit den Spalten Rolle · Precision/Recall (verdichtet zu einer
  Spalte) · Episoden-Bilanz „Treffer · Fehlalarme · Auslassungen · prüfbare Krisen" (eine
  Spalte, Variante A) · Signalverlauf-Sparkline in voller Größe — die bestehende
  `sparkline()`-Engine mit gemeinsamer Zeitachse je These-Kapitel (Domain über die
  Sparklines des Kapitels und die Crash-Fenster); die Zeitachse (Jahre) steht als
  Tabelle-Footer unter jeder Kennzahlen-Tabelle; Schwelle gestrichelt, Crash-Fenster-Bänder,
  Signalpunkte und Tooltip unverändert. Beobachtungsindikatoren tragen den Marker „keine
  Signalreihe (Beobachtung)" über den Kennzahl-Spalten und einen Verlauf ohne Schwelle und
  ohne Metriken. **Bewertungs-Block** (Jinja), identische Slot-Folge für alle drei Kapitel:
  1. Bewertungsland · 2. Urteil-Badge (These 3 zusätzlich `historical_suffix_de`
  „historisch belegt") · 3. Beleg (These 1/2: Belegzeilen-Tabelle; These 3:
  Crash-Fenster-Bilanz — N/N, nicht qualifizierende und kursdatenlose Krisen, Verweis auf
  die Tabelle im selben Kapitel) · 4. Kontext (These 1/2: Kontext-Tabelle; These 3:
  Mini-Tabelle mit Zinskurve und SDI) · 5. Regel · 6. Hinweis. These 3 weicht nur im Inhalt
  der Slots Beleg/Kontext und im Backtest-Zusatz ab, nie in der Slot-Folge.
  **Schema-Entscheidung (These-3-Kontext):** SCHEMA_VERSION bleibt 4 — die Mini-Tabelle
  (Zinskurve, SDI) wird als separater Render-View komponiert (Vorbild `ki_gap`, das
  ebenfalls nur dem Template dient und nicht ins JSON geht) aus den kanonischen Feldern
  `countries[].indicators[yield_curve]` und `countries[].sdi`; `theses.context` für
  these_3 wird nicht wieder aufgenommen — kein Feld ohne Verbraucher, keine zweite Kopie
  der Yield-/SDI-Werte im Datenvertrag (D-36-Prinzip). **Signalverläufe:** die Sparklines
  wandern in die Backtest-Tabellen — jeder Indikator mit These-Zuordnung hat genau eine
  Primär-These, also steht jede Sparkline genau einmal (Invariante; `margin_debt` nur bei
  These 1, Composite ohne Sparkline). `gov_interest` ist thesenübergreifend (`theses = []`),
  hat keine Primär-These — sein Signalverlauf entfällt mit der Sparkline-Wanderung
  bewusst (FR-028–FR-030 verlangen nur die Werte, die im Anhang sichtbar bleiben). (Fortschreibung
  2026-12-28 — Ticket #17, D-38: die vollständige Liste je These ersetzt die
  Einmaligkeits-Invariante für die Backtest-Tabellen; `gov_interest` zeigt seinen Verlauf
  in allen drei Tabellen.) Die
  Indikatoren-Tabelle im Anhang verliert Sparkline-Spalte
  und Zeitachsen-Footer und behält Wert, Perzentil, Datenstand, Quelle, Signal und
  Schwellenabstand; SDI-Karte und SDI-Verlauf, Krisenvergleich, Board, KI-Sektion,
  Falsifikationsbericht und Datenbasis bleiben unverändert. Das JS verknüpft
  `indicator_ratings` (Kennzahlen) mit den bestehenden Indikator-Views (`history`,
  `threshold_value`) über den `key` aus demselben JSON; `bindSparkTips` läuft nach dem
  Füllen aller Sparkline-Container. Keine neue Datenquelle, kein Netz.
  Tests (Fortschreibung D-32/D-35/D-36): 5 statt 6 Top-Level-details; ids/Titel/Nav
  („1: Die Thesen und ihre Indikatoren", `kapitel-5`/`kapitel-6` weg); Merge-Assertions
  (These-Aussagen und Zuordnungsblöcke in `kapitel-1`, kein separates
  Zuordnungs-Kapitel); einheitliche Slot-Folge je These-Kapitel; Sparkline-Spalte in den
  Backtest-Tabellen, Anhang-Tabelle ohne Sparkline/Zeitachse; SDI-Composite-Zeile ohne
  Sparkline; These-3-Kontext-Minitabelle; Crash-Fenster genau einmal; Schema bleibt 4;
  Determinismus byte-identisch; Seitengewicht ≤ 500 KB; die Struktur-Tests der
  #13-Umsetzung und TC-3.10 passen sich an; fixture-basiert, keine Shipped-Data-Assertions.

Umsetzung (Reihenfolge; ersetzt den Runden-1-Absatz): 1. `core/config.py` — Kapitel-/Anhang-
Konstanten (Label-Titel; Nav-Linktexte = volle Titel, `CHAPTER_NAV_LABELS_DE` entfällt —
D-34), `BACKTEST_OAS_REFERENCE_DE`, Querverweis-Vorlagen (Hint-Vorlagen entfallen — D-34);
Urteils- und Zuordnungskonstanten wie D-21/D-22 unverändert. 2. `core/theses.py` —
unverändert (D-22). 3. `generators/render.py` — `indicator_ratings` mit `theses`-Feld,
Dedupe nach D-30 (Löschungen in `_country_backtest_view`, `_backtest_document`,
`_country_view`, KI-Notes), Hint-Entfall nach D-34 (`_collapsible_hints`/`hints`-Kontext aus
dem Render-Pfad), `theses`-Entschlackung nach D-36 (Feldmengen je These), SCHEMA_VERSION 4,
schanker config-Export der zwei JS-Konstanten statt `_methodik_context()`; Urteilslogik
unverändert (D-22); den These-3-Kontext-Render-View nach D-37 (Vorbild `ki_gap`).
4. `templates/dashboard.html.j2` — fünf Top-Level-Details plus Anhang (D-37: Kapitel 1 mit
These-Karten samt Zuordnung; einheitliche These-Kapitel mit je Backtest- und
Bewertungs-Block), Navigation, Anhang-Blöcke in gepinner Reihenfolge (Indikatoren-Tabelle
ohne Sparkline/Zeitachse), Methodik- und Footer-Blöcke weg (D-33), Stamp-Zeile und
`#modus`-Zugriff weg (D-35); JS: Kennzahlen je These aus `indicator_ratings` mit Sparklines
aus den Indikator-Views (`key`-Join, `bindSparkTips` zuletzt), Fenster aus `backtest.crises`
nur im These-3-Kapitel, Falsifikation mit vorangestellter Gesamtzeile, Datenbasis
unverändert. 5. Tests nach D-32/D-35/D-36/D-37. Unberührt:
`engines/`, Fetcher, `scripts/`, Workflow, `curated/`.

- **D-38 Backtest-Tabellen vollständig: alle Kapitel-1-Einträge je These, Erklärungssatz
  je Zeile (Ticket #17, Nutzerentscheidung 2026-12-28; ergänzt D-14/D-21/D-27/D-37; ersetzt
  die D-37-Invariante „jede Sparkline genau einmal" und die § 13-Regel „jede Anzeige genau
  einmal" jeweils für die drei Backtest-Tabellen):** Jede der drei Backtest-Tabellen
  (These 1–3) listet dieselben 18 Einträge vollständig — Kapitel 1 dedupliziert: die 12
  `INDICATOR_SPECS` (inkl. `gov_interest`), die 5 Beobachtungsgruppen aus
  `THESIS_OBSERVATION_GROUPS` (Finanzierungslücke, Nettoverschuldung, Anleiheemissionen,
  Kuratierte KI-Dealliste, Kreditspreads (ICE BofA OAS)) und das SDI-Composite. Zeilenfolge
  in allen drei Tabellen identisch: `INDICATOR_SPECS`-Reihenfolge, dann die Gruppen in
  Konfigurationsreihenfolge, SDI zuletzt — die heutige relative Zeilenfolge bleibt erhalten
  (Erweiterung statt Umordnung; bewusster Trade-off: die Folge spiegelt nicht die
  Blattfolge der Kapitel-1-Karten). Die `primaryRows`/`referenceRows`-Trennung entfällt; die
  KI-/OAS-Verweisabsätze nach den Tabellen und die margin_debt-Querverweiszeile gehen in der
  vollständigen Liste auf. Keine neue Signalreihe, kein neuer Datenfluss: SCHEMA_VERSION
  bleibt 4, `dashboard_data.json` unverändert.

  **Zeileninhalte — alles, was es zum Eintrag gibt:** Indikatoren mit Signalreihe zeigen
  Precision/Recall, Episoden-Bilanz und Signalverlauf-Sparkline (Schwelle, Crash-Fenster,
  Signalpunkte — Client-Render aus denselben JSON-Feldern wie D-37), jetzt in jeder der
  drei Tabellen. Beobachtungsindikatoren (inkl. `gov_interest`) tragen den Marker „keine
  Signalreihe (Beobachtung)" über den Kennzahl-Spalten und einen Verlauf ohne Schwelle und
  ohne Metriken — `gov_interest` (thesenübergreifend, `theses = []`) bekommt seinen Verlauf
  damit in allen drei Tabellen (D-37-Entfall zurückgenommen). Beobachtungsgruppen tragen
  denselben Marker; ihre Signal-Zelle zeigt den bestehenden Verweis auf die
  KI-Schulden-Sektion im Anhang (KI-Gruppen `BACKTEST_KI_REFERENCE_DE`, OAS-Gruppe
  `BACKTEST_OAS_REFERENCE_DE`) — Gruppen haben keine Indikator-Views. Die SDI-Composite-
  Zeile zeigt Kennzahlen plus Verweis auf den SDI-Verlauf im Anhang
  (`BACKTEST_SDI_REFERENCE_DE`) in der Signal-Zelle, in allen drei Tabellen — keine
  SDI-Sparkline: der vollständige SDI-Verlauf behält seine Heimat im Anhang (D-27), und der
  Nutzerauftrag verlangt Vollständigkeit der Liste und Erklärung, keine neue Visualisierung;
  eine Sparkline aus `countries[].sdi.history` wäre zwar ohne Schemawechsel möglich, wurde
  aber als neue Sonderbehandlung einer einzigen Zeile verworfen (bewusster Trade-off: die
  SDI-Zeile bleibt die einzige Zeile mit Kennzahlen ohne Verlauf). margin_debt erscheint als
  volle Zeile in allen drei Tabellen; der Querverweisgedanke („Signalreihe bei These 1")
  lebt im Erklärungssatz weiter.

  **Rolle je Zeile (thesenbezogen, nicht global — dieselben Strings wie Kapitel 1):**
  Die Rolle kommt nicht aus `indicator_ratings`: `generators/render.py` komponiert sie
  statisch je Zeile aus der gemeinsamen Zuordnungslogik (`_backtest_role_de` auf
  `_rating_role_de`; bei Mehrfachzuordnung korrekt: margin_debt ist Urteilsbasis in
  beiden seinen Thesen) in die exportierte Zeile. Beobachtungsgruppen
  zeigen „Beobachtung (Kontext, KI-Schulden)" (`THESIS_ROLE_KI_OBSERVATION_DE`);
  `gov_interest` (leeres `theses`) und SDI zeigen „Thesenübergreifend"
  (`THESIS_ROLE_CROSS_CUTTING_DE`); nicht zugeordnete Indikatoren zeigen die neue Konstante
  `BACKTEST_ROLE_NOT_ASSIGNED_DE` („nicht dieser These zugeordnet" — umgesetzt und
  config-getrieben; der Wortlaut-Abgleich mit FR-025 ist erledigt, kein offener
  PM-Punkt).

  **Treffer/Lead Time und Datenstand (Nachtrag 2026-12-28, FR-014/NFR-001):** Die
  Episoden-Bilanz-Zelle nennt bei Treffern zusätzlich Krise und Lead Time aus `hits`
  (`crisis_key`, `lead_months`; Krisentitel aus `backtest.crises`); Backtest-, Bewertungs-
  und Falsifikationsbereich nennen den Datenstand (`backtest.as_of`), Beleg- und
  Kontextzeilen den `data_stand` des Indikators (Render-View, kein neues JSON-Feld).

  **Erklärungssatz je Zeile und These (D-14):** Jede der 18 Zeilen jeder Tabelle trägt
  einen kurzen, allgemein verständlichen Satz zu Kontext und Zusammenhang des Eintrags mit
  der jeweiligen These — als zweite Zeile in der Indikator-Zelle (muted, unter Titel und
  Rolle), nicht als eigene Spalte: die Tabelle bleibt vierspaltig (die Sparkline-Spalte
  behält ihren Raum) und der Satz steht direkt unter dem Namen, den er erklärt; bewusster
  Trade-off: kein eigener Spaltentitel „Kontext und Zusammenhang" — die gleichmäßige
  Präsenz in jeder Zeile macht das Muster selbsterklärend, und FR-025 beschreibt den Satz,
  nicht das Layout (PM). Satzregeln: ein kurzer Satz, einfache Worte; er nennt (a), was der
  Eintrag misst oder ist — nur aus bestehenden Definitionen (Titel, Schwelle, Quelle,
  Glossar) — und (b) seinen Zusammenhang mit dieser These (Urteilsbasis, Kontext, nicht
  zugeordnet/der Vollständigkeit halber, thesenübergreifend); keine neuen Zahlen, Quellen
  oder Behauptungen. 54 Sätze (18 × 3) als `BACKTEST_CONTEXT_SENTENCES_DE` in
  `core/config.py`, geschlüsselt nach (These, Eintrag) mit dem Spec-/Gruppen- bzw.
  SDI-Schlüssel; Wiederholung über die Thesen ist gewollt (Nutzerentscheidung). Tests
  prüfen Struktur und Vorhandensein, nie den Wortlaut.

  **JS-Weg:** Der Client-Render-Pfad aus D-37 bleibt. Die statische Zeilenkomposition —
  Reihenfolge, Titel, Rollenklasse, Satz, Gruppen-Verweis — wird in `generators/render.py`
  aus bestehenden Konstanten zusammengesetzt (keine zweite Wahrheitsquelle neben
  `INDICATOR_SPECS`/`THESIS_OBSERVATION_GROUPS`/Zuordnungen) und über den bestehenden
  `_js_config`-Export (D-27) als dritter Schlüssel (Arbeitsname `backtest_tables`) ins
  Template-JS gegeben; flache sichtbare Strings folgen dem `board_text`-Muster. Das JS
  iteriert die exportierte Liste — die Rolle steht in der exportierten Zeile
  (`row.role_de`; der Rückfall auf `rating.role_de` ist entfallen) — und joint per `key`
  gegen `indicator_ratings` (Kennzahlen, `kind`, `marker_de`) und die Indikator-Views
  (Sparkline) — alles aus derselben `dashboard_data.json`.

  **Sparklines:** Der Verlauf eines Indikators mit Historie erscheint in jeder der drei
  Backtest-Tabellen (12 Sparklines je Tabelle, Laufzeit-SVG ohne Dateigewicht); Domain je
  Tabelle über die dort gezeigten Indikatoren mit Verlauf plus die qualifizierenden
  Crash-Fenster — mit vollständiger Liste identisch in allen drei; `bindSparkTips()` läuft
  nach allen drei Fills; jede Tabelle behält ihre gemeinsame Zeitachse als Footer. Die
  Einmaligkeit gilt weiter, wo sie herkommt: Anhang-Indikatoren-Tabelle ohne
  Sparkline-Spalte und Zeitachsen-Footer (unverändert, D-37), Crash-Fenster-Tabelle genau
  einmal bei These 3.

  **Trade-off Vertrag (D-36-Annotation):** Mit dem Entfall der Querverweiszeilen verlieren
  `cross_reference_de` und `thesis_labels_de` auf der margin_debt-Zeile ihren Renderer;
  mit der statischen Zeilenkomposition ebenso `theses` und mit dem entfallenen
  Rollen-Fallback `role_de` auf den `indicator_ratings`-Zeilen — das JS liest weder
  `rating.theses` noch `rating.role_de`. Alle vier bleiben diese Runde im eingefrorenen
  Vertrag (Nutzer-Boundary: SCHEMA_VERSION 4, keine neuen JSON-Felder); ihr Entfernen wäre
  eine Vertragsänderung (SCHEMA_VERSION → 5 nach D-30/D-36-Muster) und wird auf die
  nächste Schema-Runde verschoben (§ 12). Bis dahin prüfen sie nur noch Vertrags-Tests
  (tc_13_7/tc_13_11/tc_13_14 für `cross_reference_de`, `theses` und `role_de`;
  `thesis_labels_de` ohne eigenen Pin).

  Tests (Fortschreibung D-32/D-35/D-36/D-37 — fünfte Runde, Ticket #17; Test-ids wie die
  Testfunktionen in `tests/test_chapters_theses.py`): Erwartbar brechen nur tc_13_11
  (JS-Quellen-Marker `keys[0] === thesisKey`, `cross_reference_de` im JS), tc_13_12
  (`_js_config`-Schlüsselmenge → drei Schlüssel) und tc_13_15 (referenceRows-Block,
  gov_interest-nicht-Primär-Intent, Filter-Marker, Rollen-Fallback-Pin `rating.role_de`
  entfällt); tc_13_16 und die übrigen
  tc_13_*-Tests bleiben grün — der Datenvertrag ist unberührt (Schema 4,
  `theses`-Feldmengen, `indicator_ratings`; tc_13_3/tc_13_7/tc_13_9/tc_13_14 prüfen ihn
  weiter), Anhang und Bewertungs-Blöcke unverändert. Neue fixture-basierte Prüfungen auf der Composer-Seam
  (`_js_config`) und an JS-Quellen-Markern, ohne Shipped-Data-Assertions und ohne
  Satz-Wortlaut: je These genau die 18 Einträge in gepinner Reihenfolge, identisch in allen
  drei Tabellen (12 Spec-Schlüssel + 5 Gruppen-Schlüssel + SDI); thesenübergreifende
  Einträge (`gov_interest`, SDI) in allen drei Listen; je Eintrag ein nicht-leerer Satz und
  Satz-Map-Schlüssel == die 18 kanonischen Schlüssel je These; Rollen-Regeln wie oben;
  Beobachtungs-/Gruppen-Marker und KI-/OAS-/SDI-Verweise in den Zeilen statt der
  entfallenen Absätze (`BACKTEST_KI_REFERENCE_DE`/`BACKTEST_OAS_REFERENCE_DE` weiterhin
  genau einmal als JS-Definition im HTML); Iteration der exportierten Liste ohne
  primaryRows/referenceRows-Split; `bindSparkTips()` nach allen drei Fills; Crash-Fenster
  genau einmal; Anhang ohne Sparkline/Zeitachse; Determinismus byte-identisch;
  Seitengewicht ≤ 500 KB (HTML wächst um Sätze und Eintragsmetadaten, grob 10 KB bei heute
  62 KB).

  Umsetzung (Reihenfolge): 1. `core/config.py` — `BACKTEST_CONTEXT_SENTENCES_DE` (54 Sätze
  nach den Satzregeln) und `BACKTEST_ROLE_NOT_ASSIGNED_DE`; Zuordnungs-, Urteils- und
  Schwellen-Konstanten unverändert. 2. `generators/render.py` — Zusammensetzung der 18
  Einträge je These aus bestehenden Konstanten; Export über `_js_config` als dritter
  Schlüssel; Datenvertrag und SCHEMA_VERSION unberührt. 3. `templates/dashboard.html.j2` —
  Export- und Rollen-Variablen im JS; `thesisRatingGroup` auf Listen-Iteration umgestellt
  mit `key`-Join wie D-37; zweite Zeile in der Indikator-Zelle;
  `primaryRows`/`referenceRows`, `CROSS_REFERENCE_TEMPLATE`-Variable und die KI-/OAS-Absätze
  entfallen; Domain, Zeitachsen-Footer und `bindSparkTips`-Reihenfolge unverändert; Anhang
  und Kapitel 1 unberührt. 4. Tests nach der D-32-Fortschreibung oben. Unberührt:
  `engines/`, `core/theses.py` (Urteilslogik D-22), Fetcher, `scripts/`, Workflow,
  `curated/`.

- **D-39 Alle Indikatoren einer These tragen Schwellen und bilden das Urteil (Ticket #18,
  Nutzerentscheidung 2026-12-28; ersetzt die D-22-Urteilsregel, die D-37/D-38-Slots
  Beleg/Kontext sowie die §-5/D-17/D-18-Aussagen „keine Schwelle"):** Jede These wird
  ausschließlich aus allen ihr zugeordneten Indikatoren bewertet (`config.thesis_indicator_keys`):
  These 1 = Credit-to-GDP-Gap, Haushalts-/Unternehmensschuldenquote, Margin Debt,
  Finanzierungslücke, Nettoverschuldung, Anleiheemissionen, Kuratierte KI-Dealliste,
  Staatszinslast, SDI; These 2 = Debt-Service-Ratio, Margin Debt, Bankausfälle, Bankenindex,
  Kreditkarten-/Unternehmenskredit-Delinquenz, Baa-Spread, Kreditspreads (ICE BofA OAS),
  Staatszinslast, SDI; These 3 = Yield Curve, Staatszinslast, SDI. Die Crash-Fenster-Bilanz
  bleibt ausschließlich Backtest-Inhalt (FR-025), kein Beleg/Kontext-Slot und kein
  „historisch belegt"-Zusatz mehr in der Bewertung; Belegzeilen/Kontext-Trennung entfällt
  vollständig.

  **Schwellen (dokumentiert, nicht backtest-kalibriert):** Bankenindex Rückgang ≥ 20 % vom
  12-Monats-Höchststand; Kreditkarten-Delinquenz > 3,0 %; Unternehmenskredit-Delinquenz
  > 2,0 %; Baa-Spread > 2,0 pp; OAS gesamt > 1,5 pp, BBB > 2,0 pp oder High Yield > 5,0 pp;
  KI-Finanzierungslücke > 0 Mrd. USD; KI-Nettoverschuldung Anstieg > 10 % gegenüber
  Vorjahresquartal; KI-Anleiheemissionen > 0 Mrd. USD; Kuratierte KI-Dealliste mindestens
  eine gelistete Emission in den letzten 12 Monaten; Staatszinslast > 3,0 % des BIP; Yield
  Curve ≤ 0 pp; SDI ≥ 50. Bankindex, Delinquenzen, Baa-Spread und Staatszinslast werden
  dadurch Signalreihen im Backtest (`has_signal_threshold`), KI-Gruppen/OAS bleiben
  Referenzzeilen ohne eigene Monatsreihe und werden für die Bewertung aus dem
  `ki_schulden`-Dokument abgeleitet.

  **Urteilsregel (einheitlich für alle drei Thesen):** gestärkt, wenn alle Indikatoren
  verfügbar sind und alle signalisieren; widerlegt, wenn alle verfügbar sind und keines
  signalisiert; abgeschwächt bei Mischung oder unvollständiger Basis mit mindestens einem
  verfügbaren Indikator; nicht beurteilbar, wenn kein Indikator verfügbar ist. Die
  Bewertung zeigt eine einheitliche Indikatorenliste (Wert, Signal, Schwellenabstand,
  Datenstand) für alle Indikatoren der These; eine Regel-/Hinweiszeile wird nicht
  angezeigt. Das Kreditblasen-Board samt „Übersicht der Lage zu den drei Thesen" wird im
  Anhang nicht mehr gerendert (Nutzerentscheidung 2026-12-28); die Anhang-Blöcke beginnen
  mit dem Gefahrenstatus USA.

- **D-41 Backtest je These nur mit den thesen-eigenen Indikatoren (FR-025/FR-027,
  Nutzerentscheidung 2026-12-28; ersetzt D-38s „alle 18 Einträge in jeder Tabelle"):** Der
  Backtest jeder These listet und bewertet dieselben Indikatoren wie die Bewertung
  (`config.thesis_indicator_keys(thesis_key)`): These 1 10 Zeilen, These 2 10 Zeilen, These 3
  3 Zeilen; die vollständige 18er-Liste aus Kapitel 1 erscheint nicht mehr in jedem Backtest.
  Die Erklärungssätze bleiben für die enthaltenen Einträge; Gruppen-/SDI-Verweise und der
  key-Join im JS bleiben unverändert. Tests prüfen die Listen 10/10/3 statt 18/18/18.
  Tests: Bewertung aus allen Indikatoren (These 1/2/3), Kanten der neuen Schwellen,
  Gruppen-/SDI-Signale, einheitliche Indikatorenliste ohne Beleg/Kontext, These 3 ohne
  Crash-Fenster-Urteil; Fixture-basiert, kein Shipped-Data-Assertion.

- **D-42 Anhang aufgelöst: Inhalte in den These-Kapiteln (FR-025, Nutzerentscheidung
  2026-12-28; ersetzt D-27/D-37-Anhang):** Vier Top-Level-Details (`kapitel-1`…`kapitel-4`),
  kein `anhang` mehr; Navigation vier Kapitel. Kapitel 2 (These 1) enthält nach der Bewertung
  „Gefahrenstatus USA" (`laender-inhalt`) und KI-Schulden samt Größen, Lücke und Dealliste;
  Kapitel 3 (These 2) die Kreditspreads (ICE BofA OAS); Kapitel 4 (These 3) den
  Falsifikationsbericht und „Datenbasis und Lücken" (`falsifikation-inhalt`,
  `datenbasis-inhalt`). Referenztexte entfallen: die SDI-Zeile jeder Backtest-Tabelle zeigt
  ihren SDI-Verlauf als Sparkline (aus `countries[].sdi.history`, Schwelle Composite-Signal),
  KI-/OAS-Zeilen verweisen nur noch auf den Block im selben Kapitel, Bewertungszeilen zeigen
  Werte statt Verweis und keine KI-Sektionsnotiz, `missing_note_de` nennt nur die Lücken.
  Config-Konstanten heißen `GEFAHRENSTATUS_TITLE_DE`, `FALSIFICATION_TITLE_DE`,
  `DATA_BASIS_TITLE_DE`; Datenvertrag (Schema 4) und Urteilslogik unverändert. Tests prüfen
  vier Kapitel, Blockreihenfolge je Kapitel, keine Anhang-Reste und die SDI-Sparkline.

- **D-43 Block „Gefahrenstatus USA" entfernt (Nutzerentscheidung 2026-12-28; ersetzt D-42
  für den Block):** Für den Block gibt es keine Anforderung. `laender-inhalt`, die
  JS-Funktionen `countrySection`, `sdiChart`, `crisisComparisonTable`, `indicatorRow`,
  `stageLegend`, `stageClass`, die zugehörigen CSS-Regeln sowie die nur dort genutzten
  Datenfelder `crisis_comparison`, `sdi_history_title_de`, `sdi_history_note_de` und
  `stage_bounds` in `_js_config` entfallen; Kapitel 2 enthält nach der Bewertung nur noch
  die KI-Schulden-Blöcke. `countries[].sdi` samt `sdi.history` bleibt für Backtest-Sparkline
  und FR-017 unverändert, Schema 4 bleibt. Tests prüfen die Abwesenheit des Blocks
  und die These-3-Kontext-Minitabelle.

- **D-44 KI-Schulden-Kopftext entfernt (Nutzerentscheidung 2026-12-28):** In Kapitel 2
  entfallen der Titel „KI-Schulden (Beobachtung)", die Metazeile „manuell kuratiert ·
  Gewicht … · Reine Beobachtung …" und die vier Notes; die KI-Größen-Karten, Lücke,
  Dealliste und Kreditspreads bleiben unverändert. Die `ki_schulden`-Datenfelder bleiben
  im JSON (Schema 4).

- **D-45 KI-Dealliste als Karte (Nutzerentscheidung 2026-12-28):** Die Kuratierte
  KI-Dealliste steht in einem `<div class="card">` wie die Größen-Karten (Anleiheemissionen,
  Nettoverschuldung, Finanzierungslücke); Inhalt, Tabellen und JSON bleiben unverändert.

- **D-46 Deploy auch bei Push auf `main` (Nutzerentscheidung 2026-12-28):** `update.yml`
  bekommt zusätzlich `on.push.branches: [main]` mit `paths-ignore` für `dashboard.html` und
  `data/**` (der monatliche Snapshot-Commit löst keinen zweiten Lauf aus); Cron und
  `workflow_dispatch` bleiben unverändert.

- **D-47 Falsifikationsbericht-Block entfernt (Nutzerentscheidung 2026-12-28):** In
  Kapitel 4 entfallen `falsifikation-inhalt`, die JS-Funktion `falsificationSection` und
  die Konstante `FALSIFICATION_TITLE_DE`; „Datenbasis und Lücken" bleibt. `backtest.falsification`
  entfällt im Render-JSON, die Engine-Auswertung bleibt für FR-015 unverändert (Schema 4).
  Die zugehörige Anforderung ist aus den Anforderungen gestrichen.

- **D-48 Datenbasis-und-Lücken-Block entfernt (Nutzerentscheidung 2026-12-28):** In
  Kapitel 4 entfallen `datenbasis-inhalt`, die JS-Funktion `dataBasisSection` und die
  Konstante `DATA_BASIS_TITLE_DE`; `gaps`, `mode` und `fetched_at` bleiben im JSON
  (FR-004/NFR-004), Schema 4 bleibt.

- **D-49 Backtest-Methodenkorrektur (Nutzerentscheidungen 2026-12-29; FR-013–FR-015, FR-027;
  ersetzt die 12-Monats-Regeln aus D-11):** (1) Exogene Schocks (COVID 2020, 2022) werden separat
  ausgewiesen und zählen nicht als prüfbare Krisen in Thesen-Backtest, Recall oder Precision;
  2022 ist per Default aus (`INCLUDE_2022 = False`, OQ-007 resolved). (2) Ein Treffer zählt nur,
  wenn die Signal-Episode 3 bis 24 Monate vor dem Crash-Window-Beginn einsetzt (`MIN_LEAD_MONTHS = 3`,
  `SIGNAL_WINDOW_MONTHS = 24`); Vorlauf 0–2 oder über 24 Monate ist kein Treffer, Fehlalarm ist
  eine Episode ohne gültigen Treffer. (3) Kein Beobachtungs-Sonderstatus: Für alle Reihen gilt
  dieselbe Trefferregel; eine Reihe ohne mindestens einen gültigen Treffer ist kein Indikator und
  entfällt aus Thesen-Zuordnung, Bewertung und Backtest-Anzeige. Schwellen und Krisenliste bleiben
  unverändert, keine Kalibrierung auf das Ergebnis.

- **D-50 Kapitel 1 entfernt, ein Kapitel je These (Nutzerentscheidung 2026-12-30; FR-025–FR-027;
  ersetzt D-37/D-42 für die Kapitelstruktur):** Drei Top-Level-Details `kapitel-1`…`kapitel-3`,
  Titel „1: Backtesting und Bewertung von These 1" bis „3: Backtesting und Bewertung von These 3",
  `kapitel-1` offen. Der frühere Kapitel-1-Überblick entfällt: `THESES_HEADING_DE`, die
  Thesen-Karten mit Zuordnungslisten sowie `_thesis_assignment_context`/`thesis_assignments` sind
  entfernt; der wörtliche Thesensatz (FR-026) steht in seinem Kapitel vor dem Backtest. Kapitel 1
  enthält nach der Bewertung weiter die KI-Schulden-Blöcke, Kapitel 2 die Kreditspreads. Tests
  prüfen drei Kapitel, den Aussagesatz je Kapitel und das Fehlen der Übersicht.

- **D-51 Zusätzliche Leading-Indikatoren und BIS-Quelle (Nutzerentscheidung 2026-12-30;
  FR-028–FR-030, C-001):** Neue thresholded Beobachtungs-Indikatoren (Familie Beobachtung,
  Gewicht 0, `has_signal_threshold=True`): These 1 und 2 realer Hauspreis-Gap (`house_price_gap`,
  FRED `QUSR628BIS`, einseitiger HP-Filter λ = 400 000, Warm-up 40 Quartale, Schwelle > 11 %);
  These 2 SLOOS-Kreditstandards C&I große/mittlere Firmen (`sloos_ci`, FRED `DRTSCILM` ab 1990-Q2,
  > 20 pp Netto-Straffung) und BIS-Debt-Service-Ratio (`bis_dsr`, BIS Data Portal `Q.US.P` ab
  1999-Q1, Abweichung vom laufenden Mittel, > 1,4 pp; neue keyless Quelle `core/fetch_bis.py`,
  `SOURCE_BIS`, C-001). These 3 behält die Yield Curve als Urteilsbasis; `yield_10y2y` (FRED
  `T10Y2Y`) erscheint als Robustheitscheck in Backtest-Tabelle und Rating-Zeile, zählt aber nicht
  ins Urteil (`THESIS_ROBUSTNESS_INDICATORS`, `backtest_indicator_keys`,
  `THESIS_ROLE_ROBUSTNESS_DE`). Die neuen Indikatoren sind nicht Teil des SDI (Gewicht 0);
  Datenlücken bleiben „nicht verfügbar" (FR-004). Tests prüfen Schwellenkanten, Gap-/Mittel-
  Ableitung, Lookahead-Wächter, BIS-Fetcher/Ladder und dass der Robustheitscheck nicht
  Urteilsbasis ist.

- **D-52 KI-Größen zählen zu These 1, nicht backtestbar (Nutzerentscheidung 2026-12-30;
  FR-015, FR-028; ändert D-49 für die drei KI-Größen):** Finanzierungslücke (`financing_gap`),
  Nettoverschuldung (`net_debt`) und Anleiheemissionen (`emissions`) werden These 1 als
  `THESIS_OBSERVATION_GROUPS` zugeordnet und zählen nach D-39 in die Bewertung
  (`thesis_indicator_keys`); Schwellen unverändert `AI_GAP_THRESHOLD_USD` (> 0 Mrd. USD),
  `AI_NET_DEBT_GROWTH_THRESHOLD_PERCENT` (> 10 % gegenüber Vorjahresquartal),
  `AI_EMISSIONS_THRESHOLD_USD` (> 0 Mrd. USD). Die Kuratierte Dealliste bleibt außen vor.
  Ihre Historie deckt die Referenzkrisen nicht ab (SEC-XBRL ab ~2009, Alpha-Vantage-Fallback
  ab ~2006, CoreWeave ab 2024): sie bleiben der These zugeordnet und zählen in die Bewertung,
  die Backtest-Tabelle weist sie als „nicht backtestbar (Historie zu kurz)" aus
  (`BACKTEST_NOT_BACKTESTABLE_DE`) — ohne Auslassung, ohne Fehlalarm, ohne Rating-Zeile;
  `BACKTEST_KI_REFERENCE_DE` und `BACKTEST_CONTEXT_SENTENCES_DE["these_1"]` sind entsprechend
  angepasst.

- **D-53 Kuratierte KI-Dealliste entfernt (Nutzerentscheidung 2026-12-30; FR-025, FR-028;
  ändert D-16/D-45):** Die Dealliste hatte seit der FR-028-Bereinigung vom 2026-12-29 keine
  Anforderung mehr und wird ersatzlos gestrichen: `curated/ki_deals.json`,
  `CURATED_DEALS_PATH`, die `AI_DEBT_DEALS_*`/`AI_DEBT_CURATED_LABEL_DE`-Konstanten,
  `load_deals`/`DealsResult`/`DealEntry`, die `ki_schulden.deals`-Sektion samt Karte in
  Kapitel 1, die Deallisten-Erklärsätze und die zugehörigen Tests entfallen;
  `ki_schulden` enthält nur noch `sizes` und `spreads`.
