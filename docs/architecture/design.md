# Solution Design — Bubble-Crash-Dashboard

Stage-2-Design (2026-12-13) auf Basis von `docs/requirements.md` (FR-001–FR-019, NFR-001–NFR-006,
C-001–C-008), `docs/glossary.md` und den am 2026-12-13 gelösten OQ-001–OQ-004
(`docs/open_questions.md`). Bewährte Muster des Schwester-Repos `bobcat7849/market-signals`
(öffentliche Referenz, geprüft 2026-12-13): Source-Ladder (frisch → stale → fehlend), FRED-Auth mit
injizierbarem Transport, deterministische Snapshot-CSVs + `meta.json`, Jinja-Render zu statischem HTML,
Monthly-Workflow mit Pages-Artifact-Deploy, Fixture-Tests ohne Shipped-Data-Assertions. Dieses Projekt
ist ein **eigenes Repo**, kein zweites Dashboard in market-signals (Nutzerentscheidung).

**Namens-Festlegungen (Vorschlag, vom Nutzer überschreibbar):** Repo
`bobcat7849/bubble-crash-dashboard`, Pages <https://bobcat7849.github.io/bubble-crash-dashboard/>,
Composite-Indikator **Schuldendruck-Index (SDI)** — benennt genau, was die Gewichte kodieren
(Schuldenaufbau als Druck vor der Umverteilung); weicht glossar-gemäß „Gefahrenscore" aus.

**Spezifikations-Flagge (eine Zeile):** Der Wortlaut von FR-002/C-001 („keyloser CSV-Endpunkt") widerspricht
der gelösten OQ-001-Antwort (Key-Betrieb); Re-Pin-Vorschlag liegt dem Orchestrator vor, hier NICHT angewendet.
Alle übrigen OQ-Antworten sind Werte-Pins, die die Spezifikation ausdrücklich an die Design-Zeit delegiert
(FR-013 → OQ-002, FR-012 → OQ-003, FR-014 → OQ-004) — dafür gilt: keine Anforderung geändert.

## 1. Problem

Die Schuldenumverteilungs-These soll empirisch geprüft und zum Frühwarnsystem werden: Indikatoren aus
Schulden-, Kredit- und Zinsdaten werden gegen die Referenzkrisen seit 1970 backgetestet (ehrliche
Falsifikation, FR-016), und ein monatlich aktualisierter Gefahrenstatus je Land wird als statisches
Dashboard auf GitHub Pages veröffentlicht — ohne Server, ohne Kosten, ohne Blackbox (C-001, C-008).

## 2. Lösungsübersicht und Datenfluss

Ein GitHub-Actions-Workflow (monatlicher Cron + manueller Dispatch) läuft eine Python-Pipeline; der
Betreiber kann dieselbe Pipeline lokal über `scripts/` starten (NFR-001: ein Lauf genügt).

```
cron "23 5 1 * *" + workflow_dispatch (run_date-Override)
  → Actions-Job (ubuntu, Python 3.12):
      core/fetch_fred.py    REST-API mit FRED_API_KEY (primär)
                            → ohne Key: fredgraph.csv keyless + Retry (D-02)
      core/fetch_market.py  Yahoo-Chart-API primär, Stooq keyless Fallback (D-05)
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

## 3. Verifizierte Datenquellen (Design-Zeit-Prüfung 2026-12-13, gegen FRED-Seiten)

| Indikator | Quelle / Serie | Frequenz | Verfügbar ab | Status |
|---|---|---|---|---|
| Credit-Gap US | BIS via FRED (Release 325), adjusted for Breaks | Quartal | Q4 1945 | verifiziert (Release-Seite) |
| Credit-Gap JP | BIS via FRED **unadjusted** `CRDQJPAPUBIS` / `CRDQJPANUBIS` | Quartal | Q4 1964 | verifiziert (Tag-Seiten); adjusted-Varianten beginnen erst ~1997 — deshalb unadjusted mit Breaks-Ausweis (Schlüsselfund für Japan 1990, C-003) |
| Haushalts-/Unternehmensquote | BIS via FRED, %-of-GDP-Varianten je Land | Quartal | US 1945 / JP 1964 | Serienfamilie verifiziert; exakte IDs je Sektor/Land: Ticket 2 live verifizieren |
| DSR US | FRED `TDSP` (Haushalts-DSR, Fed-Release) | Quartal | 1980-Q1 | verifiziert |
| Margin Debt US | FRED `BOGZ1FL663067003Q` (Z.1, Brokers Margin-Receivables); Marktkap `NCBEILQ027S` (im Schwester-Repo verifiziert, 1945-Q4+) | Quartal | ~ab Z.1-Historie | Proxy-Serie verifiziert; Grobheit per C-007 ausgewiesen |
| Bankausfälle US | FRED `BNKTTLA641N` (FDIC Failures and Assistance Transactions) | Jährlich | 1934 | verifiziert |
| Yield US | `T10Y3M` (ab 1982-04), `T10Y2Y` (ab 1976-06) | Täglich | s. Spalte | verifiziert (T10Y3M auch im Schwester-Repo) |
| Yield JP | FRED-Japan-Zinsserien nach Verfügbarkeit | monatlich | Ticket 2 | offen; sonst „nicht verfügbar" (FR-011 erlaubt das) |
| Referenzindizes | Yahoo `^GSPC`, `^IXIC`, `^N225`; Fallback Stooq keyless | Täglich | Spans je Symbol in config gepinnt; gegen Endpunkt verifizieren (Ticket 2/6) | Schwester-Muster D-21: gepinnte Epoch-Spans, Browser-UA, Density-Guard (≥ 200 Bars/Jahr, sonst ehrlicher Abbruch), nie `range=max` |
| FRED-Auth | REST `api.stlouisfed.org/fred/series/observations` mit `FRED_API_KEY`; ohne Secret: `fredgraph.csv` + Retry + Lücken-Ausweis | — | — | Nutzerentscheidung OQ-001; Secret-Kopie = Nutzer-Wizard-Schritt |

Anfrage-Budget: ~25–30 Serienabrufe + 3 Indexabrufe pro Kaltlauf — weit unter NFR-002 (≤ 10 min).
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
  Referenzkrisen: 1987, Japan 1990, Dotcom 2000, 2008, COVID 2020; 2022 über Config-Flag
  `include_2022: true` aufgenommen (OQ-007 bleibt offen, Reading (a) als Default, Berichts-Zusatz:
  Inflations-/Zinsschock, kein Schuldenereignis im Sinne der These).
- **D-07 BIS-Methodik lokal (C-002):** Credit-to-GDP-Gap = Kredit/BIP abzüglich einseitigem
  HP-Trend (λ = 1600, Quartal), Warm-up 40 Quartale; einseitig = kein Lookahead (NFR-003/§ 9 Canary).
  US: Gap ab ~1956, JP: ab ~1974 — beide decken alle Referenzkrisen. Japan nutzt unadjusted-Serien
  mit dokumentierten Breaks (§ 3). Trade-off: leichte Abweichung von BIS-Publikationsgaps; dokumentiert
  in der Methodik-Sektion.
- **D-08 SDI thesenfest (OQ-003-Antwort, FR-012/FR-017):** Gewichte direkt aus der These —
  Schulden-/Kreditfamilie 0,80, Bestätigung 0,20 (Tabelle § 5), zentral dokumentiert, NIE am
  Backtest kalibriert. Fehlende Indikatoren: Renormierung nur innerhalb der Schulden-Familie —
  die Familie trägt immer genau 0,80, solange ein Mitglied verfügbar ist (Formel § 5); fehlt sie
  komplett, gibt es keinen SDI-Wert und keine Gefahrenstufe, und die Yield Curve bleibt
  Bestätigungs-Overlay (FR-011, QA-Pin 2026-12-13). Abdeckungsgrad nominal ausgewiesen, „nie
  still grün" per Alarmlogik-Regel (§ 5). Stufenwechsel-Datum wird
  aus der monatlichen SDI-Historie zurückgerechnet — kein gespeicherter Zustand (NFR-003).
- **D-09 Absolute Literatur-Schwellen (OQ-004-Antwort, FR-014):** Tabelle § 5; jede Schwelle nennt
  ihre Quelle in der Methodik-Sektion. DSR- und Margin-Endwerte werden im Indikatoren-Ticket gegen
  die historische Spanne der Serie verifiziert und als Konstante gepinnt — Größenordnungs-Verifikation,
  ausdrücklich keine Backtest-Optimierung.
- **D-10 Bankausfälle beobachten, nie warnen (FR-010, These-Struktur):** Ausfälle sind das
  Umverteilungs-**Ergebnis** (koinaldent, nicht führend) — sie erscheinen als eigener
  Beobachtungs-Indikator und als „Umverteilung im Gang"-Kennzeichen (> 10/Jahr), gehen aber NICHT in
  den SDI ein. Trade-off: der these-nächste Indikator hebt den Gefahrenstatus nie — bewusst, denn er
  kann per Definition nicht vorauseilen.
- **D-11 Backtest-Mechanik (FR-014–FR-016):** monatliches Raster je Land, Release-Lag-Gating je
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
  Pfade relativ.
- **D-15 Determinismus (NFR-003):** sortierte JSON-Keys, feste Iterationsordnung, feste
  Dezimalprägung; einzige Uhrzeit im Output ist der Erzeugungszeitstempel; zwei Läufe über
  denselben Cache sind byte-identisch (Test § 9).

## 5. SDI: Gewichte, Schwellen, Alarmlogik (FR-012, FR-017; OQ-003/004-Antworten)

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
| Yield 10y−3m | ≤ 0 pp (Inversion) | Konvention; nur bestätigend (FR-011) |
| Bankausfälle (Beobachtung, D-10) | > 10/Jahr = „Umverteilung im Gang" | S&W-/GFC-Krisenjahre klar getrennt von Ruhejahren (0–5) |

**SDI** = 100 × (Σ renormierte Familiengewichte der alarmierenden Schulden-/Kreditindikatoren
+ 0,20 × Yield-Alarm) / (0,80 + 0,20 × [Yield verfügbar]). **Renormierung nur innerhalb der
Schulden-Familie (QA-Pin 2026-12-13, FR-011):** fehlen Familienmitglieder (Gap, Haushalt,
Unternehmen, DSR, Margin), werden die verfügbaren Familiengewichte proportional auf genau 0,80
reskaliert (w̃ᵢ = wᵢ × 0,80 / Σ Familie); das Yield-Gewicht wird nie hochskaliert und fließt nie
in die Familie. Fehlt nur die Yield Curve, zählt der Nenner 0,80. **Kein SDI-Wert, wenn die
Schulden-Familie komplett fehlt (FR-011 „nie allein alarmgebend"):** dann weder Score noch
Gefahrenstufe, sondern Ausweis „keine Schulden-/Kredit-Basis"; die Yield Curve bleibt als
bestätigendes Overlay sichtbar (Inversion ja/nein), ohne Stufe. Beispiel: fehlt der DSR, trägt
der Gap 0,30 × 0,80/0,70 = 0,3428…; nur Gap alarmiert → SDI 34,29 → gelb. Der Abdeckungsgrad
erscheint nominal (Σ verfügbarer Gewichte, z. B. 0,90), unabhängig von der internen
Renormierung. **Gefahrenstatus:** grün [0, 25), gelb [25, 50), orange [50, 75), rot [75, 100];
Treiberliste = alarmierende Indikatoren; Datum des letzten Stufenwechsels per monatlicher
Rückrechnung. **Alarmlogik („nie still grün"):** fehlt der Credit-Gap oder sind ≥ 2
Schulden-/Kreditindikatoren nicht verfügbar, trägt der Status den Zusatz „eingeschränkte
Datenbasis" und bleibt höchstens gelb — Unvollständigkeit kann nie grün aussehen. Composite-Signal für den Backtest: SDI ≥ 50 (D-11).

## 6. Backtest-Design (FR-013–FR-016; OQ-002-Antwort)

1. **Fenster je Referenzkrise (D-06):** aus Tageskursen des Referenzindex abgeleitet, mit dem
   config-Anker abgeglichen; Abweichung/Nicht-Qualifikation wird gemeldet, nie still korrigiert.
2. **Raster & Lag:** monatliches Raster je Land; Indikatorwerte nur aus Beobachtungen, deren
   `Datum + Release-Lag ≤ Rastermonat` (kein Lookahead, C-006-Limitation ausgewiesen).
3. **Signale:** Indikator über Schwelle (§ 5) im Rastermonat; aufeinanderfolgende Monate kollabieren
   zu einer Episode.
4. **Treffer/Lead Time (FR-014):** je (Krise, Indikator) — Episode im Signal-Window? Lead Time =
   Window-Beginn minus Episoden-Beginn (Monate).
5. **Fehlalarm (FR-016):** Episode ohne Window-Beginn binnen 12 Monaten — einzeln gelistet mit
   Zeitraum, je Indikator und gesamt.
6. **Precision/Recall (FR-015):** Precision = Treffer-Episoden / alle Episoden; Recall = Krisen mit
   ≥ 1 Signal / prüfbare Krisen; je Indikator und für den SDI (Composite-Signal D-11); „nicht
   prüfbare" Krisen eigene Zeile, nicht in Recall (D-11).
7. **Falsifikationsbericht:** Fehlalarm- und Auslassungslisten, Kennzahlen, ein ungeschönter
   Gesamt-Satz zur These (gestärkt/abgeschwächt/widerlegt), Limitationen (C-002 lokal berechneter Gap,
   C-003 reduzierte Indikatorzahl je Episode — ausgewiesen, C-006 revidierte Endstände, C-007
   Margin-Proxy-Grobheit, exogene Schocks 2020/2022-Zusatz). Die These darf verlieren — der Bericht
   formuliert das Ergebnis, nichts anderes.

## 7. Deployment (FR-019, NFR-005, NFR-006, C-008)

Workflow `update.yml` (Schwester-`monthly.yml`-Form): Cron `23 5 1 * *` + `workflow_dispatch`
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
(TC-3.10). Lokal:
`scripts/update_dashboard.py` (Kaltlauf ≤ 10 min, NFR-002); `--publish` bereitet den
Snapshot-Commit vor und meldet den ausstehenden Push (Fleet-Politik, C-008).

## 8. Repo-Layout

```
bubble-crash-dashboard/
├── .github/workflows/update.yml   # Cron + Dispatch → Pipeline → Artifact-Deploy → Snapshot-Commit
├── scripts/update_dashboard.py    # CLI-Einstiegspunkt/Orchestrierungs-Shim (keine Businesslogik)
├── core/                           # Kernlogik (reine Funktionen + Fetch-Schicht)
│   ├── config.py                   # Serien, Lags, Schwellen, Gewichte, Krisenliste, Alarmlogik-Konstanten
│   ├── fetch_fred.py               # REST mit Key + keyless-Degrad; injizierbarer Transport
│   ├── fetch_market.py             # Yahoo primär, Stooq-Fallback; Quellenwahl je Abruf
│   ├── source_ladder.py            # frisch → stale → fehlend (D-04)
│   ├── cache.py                    # cache/-CSV + meta.json schreiben/lesen (Format-Eigentümer)
│   ├── indicators.py                # (cache, Stichtag) → Indikatorwerte, -status, Signale
│   └── composite.py                # SDI + Gefahrenstatus + Treiber + Stufenwechsel-Datum
├── engines/backtest.py             # Crash-Window, Signale, Precision/Recall, Falsifikationsbericht
├── generators/render.py            # Jinja → site/dashboard.html + byteidentisches site/index.html + site/data/dashboard_data.json
├── templates/dashboard.html.j2     # single-file, CSS inline, Methodik-Sektion aus config gerendert
├── tests/                          # Fixtures (synthetisch), offline CLI, gefaktes Transport
├── data/dashboard_data.json        # veröffentlichte Daten-JSON (monatlich ersetzt committet)
├── data/history/YYYY-MM.json       # monatliche Auditspur (Drossel NFR-006)
└── cache/                          # Rohdaten-Cache, git-ignored (FR-003)
```

Modul-Hygiene: eine Verantwortlichkeit, ein Eigentümer (config hält jede Konstante, die die
Methodik-Seite zeigt; fetch berührt das Netz; alles nach cache ist rein und offline testbar;
`scripts/` nur Einstiegspunkt).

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
  Stufe bei komplett fehlender Schulden-Familie (FR-011, Yield bleibt Overlay),
  „nie still grün"-Regel, Stufenwechsel-Rückrechnung, Determinismus (byte-identisch).
- **Backtest:** Mini-Historien → exakte Windows, Treffer, Lead Times, Fehlalarme,
  Precision/Recall; gelistete Krise ohne Qualifikation → Meldung; „nicht prüfbar"-Ausweis;
  2022-Flag an/aus; Shift-Canary (um 12 Monate verschobene Serie muss andere Ergebnisse liefern).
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
(Nummerierung bei Anlage).

| # | Ticket | Liefert (Ende-zu-Ende) | FR/NFR/C | Blockiert von | Test-Design-Hinweise (DoR) |
|---|---|---|---|---|---|
| 1 | **Repo-Setup & Secrets-Wizard** | Öffentliches Repo `bobcat7849/bubble-crash-dashboard` mit Skelett (`core/`, `engines/`, `generators/`, `scripts/`, `tests/`, pyproject, CI), Offline-CLI-Stub über leeren Cache, README; Wizard-Schritte NUR für den Nutzer: Repo-Create, `FRED_API_KEY`-Secret aus market-signals kopieren (OQ-001-Antwort), Pages aktivieren | C-008, OQ-001-Antwort, NFR-002 (Infra) | — | Skelett-Suite grün; Offline-Stub über leeren Cache → vollständige Lückenliste, Exit 0 (FR-004-Form vorgezogen); CI läuft |
| 2 | **Datenpipeline (FRED + Märkte + Cache + Lücken)** | Ein Lauf holt alle Serien (FRED keyed primär, keyless-Retry-Degrad) und die drei Indizes (Yahoo primär, Stooq best-effort), schreibt `cache/` (CSV + meta.json mit Quelle/Serie/Abrufzeitpunkt), dokumentiert Quellenwahl je Abruf, Lücken-Ausweis, Exit-Code-Regeln | FR-001, FR-002, FR-003, FR-004; NFR-002, NFR-004; C-001, C-005 | 1 | Fake-Transport-Familie (200 JSON/CSV, 403, Müll, Timeout); Ladder frisch/stale/fehlend; Retry-dann-Lücke keyless; meta.json-Form-Pins; keine Netzzugriffe in CI; Live-Verifikation bleibt Ticket 6 |
| 3 | **Indikatoren-Engine + SDI** | Offline-Lauf über Fixture-Cache erzeugt je Land alle Indikatoren (Gap lokal nach BIS-Methodik, Quoten mit 3 J/5 J-Wachstum, DSR, Margin-Debt-Verhältnis, Bankausfälle, Yield), Signale nach § 5, SDI + Gefahrenstatus + Treiber + Stufenwechsel-Datum + Abdeckungsausweis | FR-005–FR-012, FR-017; OQ-003/004-Antworten; C-002, C-003, C-007 | 2 | Handgerechnete Mini-Serien; Schwellenkanten halboffen; einseitiger-HP-Canary; Renormierung + „nie still grün"; Determinismus-Pins; DSR/Margin-Schwellen-Endwerte hier verifizieren und pinnen |
| 4 | **Backtest-Engine** | Offline-Lauf liefert je Referenzkrise das abgeleitete Crash-Window (mit Ankerabgleich/Meldung), je Indikator Treffer + Lead Time, Fehlalarm-Episoden, Precision/Recall (je Indikator + SDI), „nicht prüfbar"-Zeilen und den Falsifikationsbericht | FR-013–FR-016; OQ-002-Antwort; C-003, C-006 | 3 | Mini-Historien mit handgerechneten Windows/Signals/Kennzahlen; Nicht-Qualifikation → Meldung; 2022-Flag; Shift-Canary; Episoden-Kollaps-Pins |
| 5 | **Dashboard-Render + Pages-Deploy** | `generators/render.py` erzeugt Single-File-`dashboard.html` (CSS inline, alle FR-018-Inhalte incl. Erzeugungszeitstempel) + byteidentisches `index.html` (Root-URL, Nutzerentscheidung 2026-12-13) + `dashboard_data.json` (monatliche Auflösung, ≤ 500 KB); Workflow mit Cron + Dispatch, Artifact-Deploy, monatlichem Snapshot-Commit, Deploy-Verifikation; lokaler `--publish`-Pfad | FR-018, FR-019; NFR-001, NFR-005, NFR-006; C-008 | 3, 4 | Render-Pins aus Fixture-Cache (JSON-Struktur, deutsche Strings, Methodik aus config); Seitengewicht; Artifact-Inhalts-Pin: nur `dashboard.html` + byteidentisches `index.html` + `data/` — keine Rohdaten; Snapshot-Commit in tmp-git (ersetzt + hängt an); Workflow-Statik-Pins; `--publish` meldet Push |
| 6 | **Test-Härtung & Live-Verifikation** | Full-Suite + einmalige Full-Repo-Gates (pyright, ruff, ruff format --check, lint-imports); erster dispatchter Live-Lauf verifiziert FRED-keyed vom Runner, Yahoo-Spans je Symbol, antwortende Rungen, echte Lücken; FR-Abdeckungs-Matrix; Modus- und Rungen-Dokumentation | NFR-002, NFR-003, NFR-005 (Verifikation); alle FR (Abdeckung) | 2, 3, 4, 5 | Coverage-Matrix je FR aus der requirements-Tabelle; Live-Lauf-Protokoll als Nachweis; keine neuen Netzzugriffe in CI |

## 11. Traceability

| Anforderung | Erfüllt in |
|---|---|
| FR-001 Marktdaten | D-05, § 3 Indizes |
| FR-002 FRED | D-02, § 3 |
| FR-003 Rohdaten-Cache | D-03, § 8 cache/ |
| FR-004 Lücken | D-04, § 9 Ladder |
| FR-005–FR-011 Indikatoren | D-07, § 3, § 5 |
| FR-012 Composite | D-08, § 5 |
| FR-013 Krisenliste/Window | D-06, § 6.1 |
| FR-014 Signale/Lead Time | § 6.3–4 |
| FR-015 Precision/Recall | § 6.6 |
| FR-016 Falsifikationsbericht | § 6.7 |
| FR-017 Gefahrenstatus | § 5 Alarmlogik |
| FR-018 Dashboard | D-14, Ticket 5 |
| FR-019 Deploy | D-12, § 7 |
| NFR-001–NFR-006 | D-15; § 2 Budget; § 9 Canary; § 7; D-12/D-03 |
| C-001–C-008 | D-02 (C-001 Wortlaut-Flagge); § 3/D-07 (C-002); § 3/§ 6 (C-003); D-10/§ 3 (C-004); D-05 (C-005); § 6.7 (C-006); § 3 (C-007); D-12/§ 7 (C-008) |

## 12. Offene Design-Risiken

- **OQ-009 / C-005 Stooq-vs-Yahoo:** Yahoo-Chart-Endpunkt ist inoffiziell und rate-limit-gefährdet;
  Stooq keyless ist seit 2026-12 hinter Anti-Bot-Wand praktisch tot (Fallevidenz market-signals #8).
  Design nimmt die OQ-009-Annahme (Yahoo primär); der erste Live-Lauf (Ticket 6) entscheidet
  endgültig. Fallback-Kette endet ehrlich bei „nicht verfügbar" — Drawdown-Windows blieben dann
  ausstehend und würden als Lücke ausgewiesen.
- **Abdeckung vor 1990 (C-003):** Entschärft durch den Fund der unadjusted-BIS-Serien ab Q4 1964
  (Japan) — aber: TDSP (DSR) erst ab 1980, T10Y3M ab 1982, Margin-Proxy-Zeitraum offen → Japan 1990
  und 1987 laufen mit reduzierter, ausgewiesener Indikatorzahl; exakte Spans verifiziert Ticket 2/6.
- **Margin-Debt-Proxy (C-007):** Z.1-Receivables enthält „andere Forderungen"; Schwelle 2,0 % ist
  bis zur Ticket-3-Verifikation vorläufig — dann Konstante mit dokumentierter Herkunft.
- **Revidierte Daten (C-006):** Backtest auf revidierten Endständen überschätzt die Prognosekraft
  womöglich — als Limitation fix ausgewiesen; keine Echtzeit-Vintage in freien Quellen verfügbar.
- **FR-002/C-001 Wortlaut:** widerspricht der gelösten OQ-001-Antwort (Key-Betrieb); Re-Pin der
  Stufe 1 ausstehend — bis dahin ist die Anforderungen-Seite in diesem Punkt überholt, die
  OQ-Antwort ist maßgeblich.
- **Offene, nicht-blockierende OQs:** OQ-006 Länderliste (Annahme USA/Japan — config-seitig
  erweiterbar), OQ-007 2022 (Config-Flag, Default an), OQ-008 Snapshot-Takt (monatliche Commits
  erfüllen „höchstens wöchentlich"), OQ-005 Bankausfälle US-only (D-10 folgt der Annahme).
