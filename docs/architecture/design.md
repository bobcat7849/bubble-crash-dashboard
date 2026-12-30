# Solution Design — Bubble-Crash-Dashboard

Stand: 2026-12-30. Grundlage: [requirements.md](../requirements.md) (FR/NFR/C),
[glossary.md](../glossary.md), [open_questions.md](../open_questions.md).
Entscheidungs-IDs (D-01…D-59) sind im Register (§ 10) nachgeschlagen.

## 1. Ziel und Scope

Das System prüft die Schuldenumverteilungs-These empirisch: Aus drei Thesen (FR-026) leitet es
Indikatoren ab (FR-028–FR-030), backtestet sie gegen die Referenzkrisen (FR-013–FR-015), bewertet
jede These aus ihren Indikatoren (FR-017) und veröffentlicht das Ergebnis als statisches Dashboard
auf GitHub Pages (FR-018, FR-019). Es gelten nur freie Quellen (C-001), nichts wird geschätzt,
Lücken erscheinen als „nicht verfügbar" (FR-004). Datenraum: USA, 1970 bis heute.

## 2. Systemüberblick und Datenfluss

```
update.yml (Push auf main ohne site/data, Cron, workflow_dispatch)
  → fetch_fred.py      FRED-REST mit FRED_API_KEY; ohne Key fredgraph.csv + Retry (D-02)
  → fetch_market.py    Yahoo-Chart-API primär, Stooq best-effort (D-05)
  → fetch_sec.py       SEC EDGAR companyfacts, 6 KI-Korb-Firmen, keyless (D-16)
  → fetch_alpha.py     Alpha-Vantage-Fundamentals als Fallback bei SEC-Abweisung (D-16)
  → fetch_treasury.py  U.S. Treasury Fiscal Data API, keyless (D-18)
  → fetch_bis.py       BIS Data Portal Q.US.P, keyless (D-51)
  → source_ladder.py   frisch → stale → fehlend (D-04) → cache/ (CSV + meta.json, git-ignored)
  → indicators.py      (cache, Stichtag) → Indikator-Readings und Signal-Historien
  → ai_debt.py         KI-Korb-Größen (Finanzierungslücke, Nettoverschuldung, Emissionen)
  → theses.py          Bewertung (Gefahrenstatus) je These: Urteil und Stufe (FR-017)
  → backtest.py        Crash-Fenster, Treffer, Fehlalarme, Precision/Recall (FR-013–FR-015)
  → render.py          site/dashboard.html + site/index.html + site/data/dashboard_data.json
  → Pages-Artifact → deploy-pages → monatlicher Snapshot-Commit (D-12, D-46)
```

Alles ab `cache/` ist eine reine Funktion von `(cache, Stichtag)`; der Backtest liest
ausschließlich Cache-Daten (NFR-003). Einzige Uhrzeit im Output ist der Stichtag (`generated_at`,
D-15).

## 3. Datenquellen

| Zweck | Quelle / Serie | Frequenz, ab | Hinweise |
|---|---|---|---|
| Credit-to-GDP-Gap | FRED `QUSPAM770A` (BIS, adjusted, % BIP) | Q, ab 1945-Q4 | Gap lokal nach BIS-Methodik (D-07) |
| Haushalts-/Unternehmensschuldenquote | FRED `QUSHAM770A`, `QUSNAM770A` | Q, ab 1945-Q4 | 3-J-/5-J-Wachstum |
| Debt-Service-Ratio Haushalte | FRED `TDSP` | Q, ab 2005-Q1 | davor „nicht verfügbar" (C-003) |
| Margin Debt / Marktkapitalisierung | FRED `BOGZ1FL663067003Q`, `NCBEILQ027S` | Q, ab 1945-Q4 | Proxy-Grobheit C-007 |
| Realer Hauspreis-Gap | FRED `QUSR628BIS` | Q, ab 1970 | einseitiger HP-Filter λ = 400 000, Warm-up 40 Q (D-51) |
| SLOOS-Kreditstandards C&I | FRED `DRTSCILM` | Q, ab 1990-Q2 | D-51 |
| BIS-Debt-Service-Ratio | BIS Data Portal `Q.US.P` (WS_DSR 1.0) | Q, ab 1999-Q1 | `fetch_bis.py`, keyless (D-51) |
| Bankausfälle | FRED `BNKTTLA641N` (FDIC) | jährlich, ab 1934 | US-only (C-004) |
| Zinsdifferenzen | FRED `T10Y3M` (ab 1982-04), `T10Y2Y` (ab 1976-06) | täglich | 10y−2y nur Robustheitscheck (D-51) |
| Delinquenzraten | FRED `DRCCLACBS` (ab 1991), `DRBLACBS` (ab 1987) | Q | Fed |
| Baa-Spread | FRED `BAA10Y` | täglich, ab 1986 | Moody's Baa minus 10y Treasury |
| Staatszinslast | U.S. Treasury Fiscal Data API (`interest_expense`, `debt_to_penny`) + FRED `GDP` | monatlich, rollierend ~14 Monate / 45 Tage | `fetch_treasury.py`, keyless (D-18) |
| Referenzindizes | Yahoo `^GSPC`, `^IXIC`; Stooq `^spx`, `^ndq` als Fallback | täglich | gepinnte Spans, Browser-UA, Density-Guard (D-05) |
| Bankindex | Yahoo `^BKX` | täglich, ab 1993-02-22 | kein Stooq-Symbol (D-17) |
| KI-Korb | SEC EDGAR `data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, 6 Firmen | Q, ab ~2009 | Tag-Matrix und Quartalslogik s. § 5.3; Alpha-Vantage-Fallback |

FRED keyed primär, keyless nur Degrad mit Lücken-Ausweis (D-02). Marktdaten Yahoo primär,
Stooq best-effort; die antwortende Quelle steht je Abruf in `meta.json` (D-05). Kaltlauf-Budget:
22 Serien (15 FRED, 3 Yahoo, 1 BIS, 3 Treasury) plus 6 SEC-companyfacts, dazu bis zu 12
Alpha-Abrufe nur im Fallback (NFR-002).
`cache/` wird nie committet; veröffentlicht werden nur `dashboard.html`, `index.html` und
`data/dashboard_data.json` (C-008, NFR-006).

## 4. Module und Schichten

```
bubble-crash-dashboard/
├── .github/workflows/update.yml   # Push/Cron/Dispatch → Pipeline → Pages-Deploy → Snapshot-Commit
├── .github/workflows/ci.yml       # pytest
├── scripts/update_dashboard.py    # CLI-Einstieg (--from-cache, --as-of, --out, --refresh, --publish)
├── core/                          # Kernlogik, reine Funktionen + Fetch-Schicht
│   ├── config.py                  # Serien, Schwellen, Gewichte, Zuordnungen, Kapitel-/Anzeige-Strings
│   ├── fetch_fred.py / fetch_market.py / fetch_sec.py / fetch_alpha.py
│   ├── fetch_treasury.py / fetch_bis.py
│   ├── source_ladder.py           # frisch → stale → fehlend (D-04)
│   ├── cache.py                   # cache/-CSV + meta.json (Format-Eigentümer)
│   ├── indicators.py              # (cache, Stichtag) → Readings, Signale, Signal-Historien
│   ├── ai_debt.py                 # KI-Korb-Größen und ihre Quartalsstände (rein, D-16)
│   └── theses.py                  # Bewertung (Gefahrenstatus) FR-017: Urteil und Stufe (rein)
├── engines/backtest.py            # Crash-Window, Signale, Precision/Recall, Ratings
├── generators/render.py           # Jinja → site/dashboard.html, site/index.html, site/data/dashboard_data.json
├── templates/dashboard.html.j2    # Single-File: CSS inline, etwas Client-JS für Backtest/Snapshots
├── tests/                         # Fixtures synthetisch, offline, keine Shipped-Data-Assertions
├── site/                          # generierte Artefakte (Dashboard + data/)
├── data/                          # monatliche Snapshots (nur nach --publish / Workflow)
└── cache/                         # Rohdaten-Cache, git-ignored
```

Schicht-Contract (lint-imports): `scripts → generators → engines → core`; in `core` liegen
`config`/`cache` unten, darauf die Fetcher und `indicators`. Ein Fetch-Fehler wird zur
Lücke, nie zum Abbruch; nur ein Totalausfall beendet den Lauf mit Exit 1 (D-04).

## 5. Regeln

### 5.1 Indikatoren und Schwellen

`config.INDICATOR_SPECS` hält jeden Indikator mit Schwelle und Quelle (`IndicatorSpec`);
Schwellen sind absolute Literaturwerte, nie am Backtest kalibriert (D-09).

| Key | Titel | Signal-Schwelle |
|---|---|---|
| `credit_gap` | Credit-to-GDP-Gap | > 10 pp |
| `household_debt` | Haushaltsschuldenquote (3 J/5 J) | 3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp |
| `corporate_debt` | Unternehmensschuldenquote (3 J/5 J) | wie Haushalte |
| `debt_service` | Debt-Service-Ratio | > 14 % |
| `margin_debt` | Margin Debt / Marktkapitalisierung | > 2,0 % |
| `yield_curve` | Yield Curve (10y−3m) | ≤ 0 pp (Inversion) |
| `bank_failures` | Bankausfälle USA | > 10/Jahr = „Umverteilung im Gang" |
| `bank_index` | Bankindex (^BKX) | Rückgang ≥ 20 % vom 12-Monats-Höchststand |
| `credit_card_delinquency` | Kreditkarten-Delinquenzrate | > 3,0 % |
| `business_delinquency` | Unternehmenskredit-Delinquenzrate | > 2,0 % |
| `baa_spread` | Kreditspread Baa | > 2,0 pp |
| `gov_interest` | Staatszinslast 12 Monate | > 3,0 % des BIP |
| `house_price_gap` | Realer Hauspreis-Gap (BIS) | > 11 % |
| `sloos_ci` | SLOOS-Kreditstandards C&I | > 20 pp Netto-Straffung |
| `bis_dsr` | BIS-Debt-Service-Ratio | > 1,4 pp über langfristigem Mittel |
| `yield_10y2y` | Zinsdifferenz 10y−2y | ≤ 0 pp (Inversion); nur Robustheitscheck |

KI-Gruppen aus dem `ki_schulden`-Dokument (keine `IndicatorSpec`, kein Monatsraster):
`financing_gap` (> 0 Mrd. USD), `net_debt` (Anstieg > 10 % gegenüber Vorjahresquartal),
`emissions` (> 0 Mrd. USD). `DEBT_BASIS_KEYS` (credit_gap, household_debt, corporate_debt,
debt_service, margin_debt) spannt die monatliche Historie auf und bestimmt, ab wann eine Krise
prüfbar ist.

### 5.2 Thesen, Zuordnung, Bewertung (Gefahrenstatus)

Die Zuordnung lebt zentral in `config` (D-21); Mehrfachzuordnung ist erlaubt.
`thesis_indicator_keys(thesis_key)` ist die Bewertungsbasis, `backtest_indicator_keys` ergänzt
Robustheitschecks für die Backtest-Anzeige.

| These | Bewertungsbasis (FR-017) | Robustheitscheck |
|---|---|---|
| 1 — Die Kreditausweitung hat eine Kreditblase gebildet. | `margin_debt`, `house_price_gap`, `financing_gap`, `net_debt`, `emissions` | — |
| 2 — Die Schuldenlast wird auf die Banken abgewälzt. | `margin_debt`, `bank_failures`, `bank_index`, `business_delinquency`, `baa_spread`, `sloos_ci`, `bis_dsr`, `house_price_gap` | — |
| 3 — Die Blase platzt früher oder später. | `yield_curve` | `yield_10y2y` |

Nicht zugeordnet (weiter berechnet, im JSON): `credit_gap`, `household_debt`, `corporate_debt`,
`debt_service`, `credit_card_delinquency`, `gov_interest`. Die drei KI-Größen hängen als
`THESIS_OBSERVATION_GROUPS["these_1"]` an These 1 und werden je Quartal aus dem KI-Korb
berechnet (`render._ki_context_row`).

**Bewertung (Gefahrenstatus)** (FR-017, `core/theses.py`, für alle Thesen gleich): die Bewertung
wird als Gefahrenstatus über alle zugeordneten Indikatoren gebildet; ein Urteil-Badge gibt es
nicht (D-59). Rot, wenn alle Basis-Indikatoren verfügbar sind und alle signalisieren; grün, wenn
alle verfügbar sind und keines signalisiert; gelb, wenn weniger als die Hälfte der
Basis-Indikatoren verfügbar sind („eingeschränkte Datenbasis", nie still grün) oder weniger als
die Hälfte der verfügbaren Indikatoren signalisieren; orange bei mindestens einem verfügbaren
Indikator in allen übrigen Fällen (Mischung oder unvollständige Basis); keine Stufe, wenn kein
Indikator verfügbar ist. Treiberliste = signalisierende Indikatoren; `theses.danger_stage`
liefert Stufe, Treiber und limited.
„Verfügbar/signalisiert" je KI-Gruppe: `_ki_context_row` prüft die Aggregatswerte gegen die
Gruppen-Schwellen; fehlt eine Zelle, gilt die Gruppe als nicht verfügbar (FR-004).
`last_stage_change` und der Bewertungsverlauf kommen aus derselben monatlichen Rückrechnung
(`_thesis_stage_history`: monatliches Raster aus `country_history.monthly`, KI-Gruppen mit ihrem
Quartalsstand fortgeschrieben). Das Dashboard zeigt je These die letzten 12 Monatsstände
(`DANGER_HISTORY_MONTHS = 12`; `month` JJJJ-MM, `stage_de` — `null` ohne Stufe, `badge_class`)
chronologisch als Bewertungsverlauf; der jüngste Stand entspricht der aktuellen Bewertung.
Kürzere Historien zeigen nur die vorhandenen Monatsstände; nichts wird geschätzt.

**Indikator vs. Beobachtung vs. Robustheitscheck** (FR-015): Ein Indikator ist eine der These
zugeordnete Größe mit dokumentierter Schwelle und zählt in die Bewertung (Gefahrenstatus); ein
Robustheitscheck wird nur zusätzlich ausgewiesen; eine Beobachtung hat keine Schwelle,
signalisiert nie und zählt nirgends. Indikatoren, deren Datenhistorie die Referenzkrisen nicht
abdeckt (die drei KI-Größen, D-52), bleiben zugeordnet und zählen in die Bewertung; der
Backtest weist sie als „nicht backtestbar (Historie zu kurz)" aus (`BACKTEST_NOT_BACKTESTABLE_DE`)
— ohne Auslassung, ohne Fehlalarm, ohne Rating-Zeile.

### 5.3 KI-Korb

**Korb** (D-16, ohne Nvidia): Alphabet (CIK 1652044, FYE 12-31), Amazon (1018724, 12-31),
Meta (1326801, 12-31), Microsoft (789019, 06-30), Oracle (1341439, 05-31), CoreWeave (1769628,
12-31, ab 2024-12-31). Je Firma eine geordnete XBRL-Tag-Kandidatenliste in `config` (Capex:
`PaymentsToAcquirePropertyPlantAndEquipment`/`PaymentsToAcquireProductiveAssets`; OCF:
`NetCashProvidedByUsedInOperatingActivities`; Schulden: `LongTermDebtNoncurrent`/`LongTermDebt`
u. a.; Cash: `CashAndCashEquivalentsAtCarryingValue`). Quartalslogik: nur 10-Q/10-K(/A),
TTM-Spans und 8-K-Rückrechnungen gefiltert, Cashflow-Tags YTD-dekumuliert
(Q = YTD(n) − YTD(n−1) im Geschäftsjahr, Q4 = FY − 9-Monats-YTD), Bestandswerte als
Instant-Fakten, Duplikate: späteste `filed`-Datei gewinnt. Ohne Tag-Treffer → „nicht verfügbar"
je Firma×Größe. SEC-Abweisung (403) → Alpha-Vantage-Fallback (`CASH_FLOW`/`BALANCE_SHEET`,
Felder `operatingCashflow`, `capitalExpenditures`, `cashAndCashEquivalentsAtCarryingValue`,
`longTermDebt`; fehlt `longTermDebt`, wird `shortLongTermDebtTotal − shortTermDebt` abgeleitet,
nie geschätzt); der Key erscheint nie in URLs/Meldungen.

**Abgeleitete Größen je Firma×Quartal** (nie geschätzt): Finanzierungslücke = Capex − operativer
Cashflow; Nettoverschuldung = Langfristschulden − Cash & Equivalente (schmale Definition,
Limitation ausgewiesen); Anleiheemissionen = QoQ-Anstieg der Langfristschulden (nur
benachbarte Kalenderquartale, sonst „—"). Korbaggregate summieren nur verfügbare Firmen und
nennen fehlende namentlich; Fiscal-Quartale liegen über ihr Enddatum im Kalenderquartal.
Das Dashboard zeigt je Firma die letzten 8 Quartale (`AI_DEBT_HISTORY_QUARTERS`).
`ai_debt.size_quarter_states` liefert je Größe die Quartalsstände (Datum, verfügbar, Signal)
für die monatliche Stufengeschichte.

### 5.4 Backtest (FR-013–FR-015)

- **Crash-Fenster** (D-06): aus Tageskursen des Referenzindex abgeleitet — Drawdown ≥ 20 %
  innerhalb von 12 Monaten (OQ-002); Window-Beginn = erster Schlusskurs ≥ 20 % unter dem
  laufenden Höchststand, Window-Ende = Episodentief; der Anker aus `config.CRISES` dient dem
  Abgleich, Abweichung/Nicht-Qualifikation wird gemeldet, nie still korrigiert.
- **Krisen** (`config.CRISES`): 1987, Dotcom 2000, 2008; COVID 2020 und 2022 sind exogene
  Schocks (`exogenous_shock=True`) und zählen nicht als prüfbare Krisen in Recall/Precision;
  2022 ist per Default aus (`INCLUDE_2022 = False`, OQ-007).
- **Raster/Lag**: monatliches Raster je Land; nur Beobachtungen mit `Datum + Release-Lag ≤
  Rastermonat` (kein Lookahead, C-006 als Limitation).
- **Signale/Episoden**: Indikator über Schwelle im Rastermonat; aufeinanderfolgende Monate
  kollabieren zu einer Episode.
- **Treffer/Lead Time** (D-49): Treffer nur, wenn die Episode 3 bis 24 Monate vor dem
  Window-Beginn beginnt (`MIN_LEAD_MONTHS = 3`, `SIGNAL_WINDOW_MONTHS = 24`); Lead Time in
  Monaten; alles andere ist kein Treffer.
- **Fehlalarm/Precision/Recall**: Fehlalarm = Episode ohne gültigen Treffer; Precision =
  Treffer-Episoden / alle Episoden; Recall = Krisen mit ≥ 1 gültigem Treffer / prüfbare
  Krisen; nicht prüfbare Krisen (keine Signalreihe deckt den Window-Beginn ab, C-003) sind
  eine eigene Zeile und zählen nicht in den Recall.
- **Streichregel** (D-49, mit Ausnahme D-52): Eine Reihe ohne mindestens einen gültigen
  Treffer entfällt aus Zuordnung, Bewertung und Backtest; die KI-Größen sind davon
  ausgenommen (§ 5.2).

### 5.5 Datenvertrag `dashboard_data.json`

`render.SCHEMA_VERSION = 7`; deterministisch (sortierte Keys, feste Dezimalprägung, D-15).
Top-Level-Schlüssel:

| Schlüssel | Inhalt |
|---|---|
| `schema` | 7 |
| `generated_at`, `mode`, `fetched_at` | Stichtag (ISO), Datenmodus (`keyed`/`keyless`), Abrufzeitpunkt |
| `gaps` | Lücken je Serie: `series`, `period_start`, `period_end`, `reason`, `line` |
| `countries[]` | `country`, `indicators[]` (Wert, Signal, Schwelle, Abstand, Perzentil, Verlauf, Datenstand, Quelle) |
| `backtest` | `as_of`, `crises[]` (Qualifikation, Fenster, Anker, Abweichung), `countries[].overall_precision/recall`, `indicator_ratings[]` |
| `ki_schulden` | `sizes` (je Größe: Aggregat, Firmen, Lücke, Quelle, Definition), `notes`, Hinweise |
| `theses` | `country`, `these_1`…`these_3` (Statement, Bewertung als Urteil und Gefahrenstufe, Basis, Belegzeilen, Lücken, Regel, Hinweis, Bewertungsverlauf) |

`backtest.countries[].indicator_ratings` ist die kanonische Metrik-Menge (je Zeile `key`,
`title_de`, `kind`, `theses`, Kennzahlen, `hits`/`false_alarms`/`omissions`/`checkable_crises`);
Duplikate wie `signals`, `composite`, `false_alarms`, `omissions`, `summary_de` je Land gibt es
nicht (D-30). Jedes `theses`-Feld hat einen Verbraucher (D-36): je These `key`, `nr`,
`statement_de`, `basis_de`, `missing_note_de`, `evidence`
(Belegzeilen der Bewertungsbasis), `rule_de`, `note_de`, `danger_stage_de`, `danger_badge_class`,
`danger_drivers_de`, `danger_limited_data`, `danger_last_change_de`, `danger_history` (je Monat
`month`, `stage_de` — `null` ohne Stufe, `badge_class`; chronologisch, höchstens 12 Monatsstände;
D-57); dazu `country`.
Mit Schema 5 entfallen `bubble_board` und `countries[].sdi`; `ki_schulden` führt nur noch
`sizes` (D-54/D-55/D-56). Schema 6 ergänzt `danger_history`; Schema 7 entfernt `verdict_de` und
`badge_class` (Urteil-Badge, D-59). Der Vertrag steht unter Regressionsschutz; Änderungen erhöhen
`SCHEMA_VERSION`.

## 6. Dashboard (FR-018, FR-025)

Eine statische, deutsche `dashboard.html` (CSS inline, kein CDN, relative Pfade), dazu die
byteidentische Kopie `index.html` für die Root-URL; die Daten lädt Client-JS aus
`data/dashboard_data.json`. Drei Top-Level-`<details>` (`kapitel-1`…`kapitel-3`, Titel
„These: <Thesensatz>" aus `CHAPTER_TITLES_DE`), `kapitel-1` offen, Summary zeigt nur den Titel;
Navigation mit den vollen Kapiteltiteln. Kein Methodik-Bereich, kein Footer, keine Stamp-Zeile.

Je Kapitel: These wörtlich (FR-026); `h3 Backtest` (JS füllt `these-N-backtest`); `h3 Bewertung`
(Jinja: Bewertungsland, Datenstand, Basiszeile, Lücken-Note, Gefahrenstatus (Stufe, Treiber,
letzter Stufenwechsel, ggf. „eingeschränkte Datenbasis"), Indikatorentabelle mit
Indikator/Wert/Signal/Schwellenabstand und Datenstand; im Bewertungsblock der
Bewertungsverlauf der letzten 12 Monate — je Monat Monat + Gefahrenstufen-Badge, chronologisch,
`THESIS_DANGER_HISTORY_TITLE_DE`). Danach:

- **Kapitel 1**: KI-Schulden-Blöcke — Lückenbox (`ki_gap`), je Größe eine Karte mit
  Definition, Herkunft, Korbquartal-Tabelle (Wert, Datenstand, Quelle, fehlende Firmen,
  Balken) und bei `financing_gap` die Capex/OCF-Brücke je Firma (D-16).

**Backtest-Tabelle** (JS `thesisRatingGroup`): Zeilen aus `backtest_tables` (config-Komposition,
D-38/D-41), Spalten Rolle · Precision/Recall · Episoden-Bilanz · Signalverlauf; `hits` mit Krise
und Lead Time; Crash-Fenster-Tabelle nur in These 3; KI-Gruppenzeilen „nicht backtestbar
(Historie zu kurz)" (`BACKTEST_KI_REFERENCE_DE`); Sparkline-Domain je Tabelle über Indikatoren
und qualifizierende Fenster; `bindSparkTips()` läuft nach allen Fills. Jede Backtest-Zeile
trägt einen Erklärungssatz aus `BACKTEST_CONTEXT_SENTENCES_DE`.

Seitengewicht ≤ 500 KB (NFR-006/TC-3.5). Die sichtbaren Strings kommen aus `config` (D-14).

## 7. Deployment und Betrieb (FR-019, NFR-005/006, C-008)

- `.github/workflows/update.yml`: Trigger Push `main` (paths-ignore `dashboard.html`, `data/**`),
  Cron `23 5 1 * *`, `workflow_dispatch` mit `run_date`-Override (D-46); Python 3.12, Secrets
  `FRED_API_KEY` und `ALPHA_VANTAGE_API_KEY`; Lauf über `scripts/update_dashboard.py`, dann
  `upload-pages-artifact` (nur `site/`) und `deploy-pages`.
- Monatlicher Snapshot-Commit nur im geplanten Lauf: ersetzt `dashboard.html` und
  `data/dashboard_data.json`, hängt `data/history/YYYY-MM.json` an (D-12, NFR-006); danach
  Deploy-Verifikation mit Dispatch-Notbefehl bei ausgebliebenem Run.
- Lokal: `scripts/update_dashboard.py --from-cache cache --as-of YYYY-MM-DD [--refresh] [--out site]`;
  `--publish` bereitet den Snapshot-Commit vor und meldet den ausstehenden Push (der Mensch
  pusht, C-008).
- CI (`.github/workflows/ci.yml`) läuft `pytest`; die Spezifikations-/Doku-Gates laufen lokal
  vor Commits (Docs-Gate, § 8).

## 8. Teststrategie

Primäre Seam ist die Cache-Grenze: der Offline-Lauf über `cache/` mit synthetischen CSV-Fixtures
treibt das gesamte nachgelagerte System; Assertions gelten dem Verhalten, nie den Inhalten von
`data/` (DoR). Sekundäre Seam sind die Fetcher hinter injizierbarem
Fake-Transport (kein Netz in CI).

- **Indikatoren/Kanten**: handgerechnete Mini-Serien, Schwellenkanten (halboffen), einseitiger
  HP-Canary, Hauspreis-Gap λ = 400 000, BIS-DSR-Mittel, Lookahead-Wächter.
- **Thesen**: Bewertung (Gefahrenstatus) aus handgebauten Readings (rot/grün/gelb/orange/keine
  Stufe; unvollständige Basis nie rot/grün), kein Urteil-Badge, „nie still grün" und
  Stufenwechsel-Datum, Monatsverlauf (12 Monatsstände des Gefahrenstatus chronologisch, letzter
  = aktuelle Bewertung, Stufenwechsel über die Monatshistorie), Zuordnungs-Invarianten,
  KI-Gruppenschwellen, Robustheitscheck nicht Bewertungsbasis.
- **Backtest**: Crash-Fenster, Treffer/Lead-Time (3–24), Fehlalarm, Auslassung, nicht prüfbare
  und exogene Krisen, `include_2022`-Flag, Shift-Canary.
- **KI-Korb**: synthetische companyfacts-Fixtures (YTD-only-Spans, 8-K/TTM-Müll, Duplikate),
  De-Kumulation, Q4 = FY − 9-Monats-YTD, Alpha-Grenzfälle, Aggregate über verfügbare Firmen.
- **Ladder/Fetcher**: 200/403/Müll/Timeout, keyless-Retry → Lücke, `meta.json`-Form, Modus.
- **Render/Vertrag**: deterministische JSON-Struktur und Feldmengen (Schema 6), deutsche
  Strings aus config (gepatchte Konstanten erscheinen), `<details>`-Struktur, Seitengewicht,
  Artifact nur `site/`, Snapshot-Commit in tmp-git, `--publish`-Meldung.
- **Hygiene**: `test_hardening` prüft FR-Matrix gegen `docs/traceability.md` (jede FR hat
  Ticket und existierenden TC), FR-Anzahl und Repo-Größe; `docs_gate.py` prüft Links/Anker/IDs.

## 9. Offene Risiken

- **Datenlagen**: FRED/BIS vor ~1990 begrenzt (C-003), DSR real erst ab 2005, T10Y3M ab 1982,
  Margin-Proxy grob (C-007), revidierte Endstände (C-006), CoreWeave ab 2024, XBRL-Tag-Vielfalt
  mit Kandidatenlisten.
- **SEC-Rate-Limit** (403): Ladder degradiert zur Lücke, Alpha Vantage als Fallback (Limit 25/Tag,
  1 Abruf/s). **Stooq** ist praktisch tot (C-005); Yahoo primär, inoffiziell und rate-limitiert.
- **Datenqualität der KI-Größen**: schmale Nettoverschuldungs-Definition, Fiscal-Quartale 1–2
  Quartale verschoben, Aggregat nur über verfügbare Firmen — als Limitation notiert.

## 10. Entscheidungsregister

| ID | Entscheidung | Status |
|---|---|---|
| D-01 | Repo `bobcat7849/bubble-crash-dashboard`, Pages über offizielle Actions, kein gh-pages-Branch | gültig |
| D-02 | FRED primär REST mit Key, keyless nur Degrad (Retry, Lücken-Ausweis), Modus in meta/JSON | gültig |
| D-03 | Rohdaten nur in `cache/` (git-ignored), `data/` nur veröffentlichte JSON/Snapshots | gültig |
| D-04 | Source-Ladder frisch → stale → fehlend; nur Totalausfall bricht ab | gültig |
| D-05 | Marktdaten Yahoo primär (Spans, UA, Density-Guard), Stooq best-effort, Quelle je Abruf | gültig |
| D-06 | Crash-Window: Drawdown ≥ 20 % in 12 Monaten aus Kursen, Ankerabgleich statt stiller Korrektur | gültig |
| D-07 | Credit-Gap lokal nach BIS: einseitiger HP-Filter λ = 1600, Warm-up 40 Quartale | gültig |
| D-08 | SDI thesenfest: Schulden/Kredit 0,80, Yield 0,20; Stufen, Renormierung, „nie still grün" | abgelöst durch D-54 |
| D-09 | Absolute Literatur-Schwellen, nicht am Backtest kalibriert | gültig |
| D-10 | Bankausfälle als Ergebnis-Kennzahl (> 10/Jahr), nie SDI-Treiber | gültig |
| D-11 | Backtest-Mechanik: Monatsraster, Release-Lag, Episoden, Fehlalarm | teilweise abgelöst durch D-49 |
| D-12 | Deploy Cron+Dispatch; Artifact mit genau drei Dateien; monatlicher Snapshot; `--publish` meldet Push | gültig (D-46 ergänzt) |
| D-13 | Repo-Layout core/engines/generators/scripts/templates/tests | gültig |
| D-14 | Deutsch, eine `dashboard.html` mit CSS inline, relative Pfade, Anzeige aus config | gültig (Methodik-Sektion entfallen) |
| D-15 | Determinismus: sortierte Keys, feste Dezimalprägung, byte-identisch über denselben Cache | gültig |
| D-16 | KI-Korb (6 Firmen), SEC-Tag-Matrix, Quartalslogik, abgeleitete Größen, Alpha-Fallback | gültig (Dealliste D-53, OAS D-55 entfernt; Schwellen/Urteil D-39/D-52) |
| D-17 | Bankindex `^BKX` über Yahoo | gültig (Schwelle durch D-39) |
| D-18 | Kreditblasen-Board, Staatszinslast (Treasury API), Kreditstress-Reihen, Perzentil ab 24 Monaten | teilweise (Board durch D-56 entfernt) |
| D-19 | Ein-/ausklappbare `<details>`-Sektionen | abgelöst (D-20/D-27/D-34/D-50) |
| D-20 | Kapitelstruktur mit Übersicht | abgelöst (D-27/D-37/D-50) |
| D-21 | Thesen-Zuordnung zentral in config, Mehrfachzuordnung erlaubt | Konzept gültig; Zuordnungen durch D-49/D-51/D-52 ersetzt |
| D-22 | Bewertung deterministisch in `core/theses.py` | Konzept gültig; Regel durch D-39/D-58 ersetzt |
| D-23 | Board-Claims-Tabelle „Übersicht der Lage zu den drei Thesen" | abgelöst (Board nicht gerendert) |
| D-24 | Bewertung je Indikator im Backtest-Bereich | abgelöst (D-29/D-41/D-50) |
| D-25 | Datenvertrag mit `theses` und Rendering-Pfad | abgelöst (D-30/D-36) |
| D-26 | Test-Design-Fortschreibung | abgelöst durch spätere Test-Updates |
| D-27 | Kapitel-Nachschärfung, Anhang, keine Methodik-Sektion | abgelöst (D-37/D-42/D-50) |
| D-28 | Zuordnungskapitel nur Zuordnung | abgelöst (D-37/D-50) |
| D-29 | Backtest pro These | abgelöst (D-35/D-41/D-50) |
| D-30 | Datenvertrag-Dedupe (Schema 3) | Prinzip gültig; Schema durch D-36 auf 4 |
| D-31 | Bewertungskapitel je These | abgelöst (D-35/D-50) |
| D-32 | Test-Fortschreibung der Struktur-Pins | abgelöst |
| D-33 | Titel ohne „Kapitel", Kapitel 1 entschlankt, Footer entfällt | teilweise (Titel/Footer gültig, Kapitel 1 entfällt D-50) |
| D-34 | Keine Summary-Hinweistexte; Nav mit vollen Titeln | gültig |
| D-35 | Backtest und Bewertung je These in einem Kapitel; keine Stamp-Zeile | gültig (3 Kapitel seit D-50) |
| D-36 | Thesen-JSON entschlackt, SCHEMA_VERSION 4, kein Feld ohne Verbraucher | gültig (Schema 5 durch D-54) |
| D-37 | Fünf Sektionen, verschmolzene Thesen-Karten | abgelöst (D-42/D-50) |
| D-38 | Backtest-Tabellen vollständig (18 Einträge je These) | abgelöst (D-41/D-49) |
| D-39 | Alle zugeordneten Indikatoren tragen Schwellen und bilden die Bewertung (einheitliche Regel) | Bewertungsregel gültig; Zuordnungen durch D-49/D-51/D-52 geändert |
| D-41 | Backtest je These nur mit den theseneigenen Indikatoren | gültig |
| D-42 | Anhang in die These-Kapitel aufgelöst | abgelöst (D-43–D-48, D-50) |
| D-43 | Block „Gefahrenstatus USA" entfernt | gültig |
| D-44 | KI-Schulden-Kopftext (Titel, Meta, Notes) entfernt | gültig |
| D-45 | KI-Dealliste als Karte | abgelöst (D-53: gelöscht) |
| D-46 | Deploy auch bei Push auf `main` (paths-ignore `dashboard.html`, `data/**`) | gültig |
| D-47 | Falsifikationsbericht-Block entfernt | gültig |
| D-48 | Datenbasis-und-Lücken-Block entfernt | gültig |
| D-49 | Treffer 3–24 Monate vor Window; exogene Schocks separat; Reihen ohne gültigen Treffer kein Indikator | gültig (Ausnahme KI-Größen: D-52) |
| D-50 | Kapitel 1 entfernt, drei These-Kapitel | gültig |
| D-51 | Leading-Indikatoren Hauspreis-Gap, SLOOS, BIS-DSR; BIS-Quelle; Robustheitscheck 10y−2y | gültig |
| D-52 | KI-Größen (Finanzierungslücke, Nettoverschuldung, Emissionen) zählen zu These 1; nicht backtestbar | gültig |
| D-53 | Kuratierte KI-Dealliste entfernt | gültig |
| D-54 | FR-017 umgesetzt: Gefahrenstatus je These (Anteil signalisierender Basis-Indikatoren, Treiber, Stufendatum); SDI-Legacy entfernt, Schema 5 | gültig |
| D-55 | OAS-Kreditspreads ohne Anforderung entfernt (Serien, Abschnitt, Anzeige, Tests) | gültig |
| D-56 | `bubble_board` ohne Anzeige entfernt (Renderer, JSON-Feld, Konstanten, Tests) | gültig |
| D-57 | FR-017 monatlich: Bewertung (Gefahrenstatus), Bewertungsverlauf der letzten 12 Monate im Dashboard; Schema 6 (`danger_history`) | gültig |
| D-58 | FR-017 führt Bewertung und Gefahrenstatus als eine Anforderung: Urteil und Stufe aus derselben Regel (`STAGE_VERDICT_DE`), unvollständige Basis nie grün/rot; frühere Thesen-Bewertung aufgelöst | teilweise abgelöst durch D-59 |
| D-59 | Urteil-Badge entfernt: Bewertung = Gefahrenstatus (Stufe, Treiber, Stufenwechsel, Indikatorenliste, Lücken-Ausweis, Verlauf); `verdict_de`/`badge_class` und Urteilsregel entfernt, Schema 7 | gültig |

Historische Fassungen und Begründungen stehen in der Git-Historie; dieses Register führt nur den
aktuellen Charakter jeder Entscheidung.
