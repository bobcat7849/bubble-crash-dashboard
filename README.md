# Bubble-Crash-Dashboard

Prüft die Schuldenumverteilungs-These empirisch und veröffentlicht den Gefahrenstatus USA als statische Seite auf GitHub Pages. Spezifikation: [docs/requirements.md](docs/requirements.md), Design: [docs/architecture/design.md](docs/architecture/design.md), Begriffe: [docs/glossary.md](docs/glossary.md).

## Setup

### Wizard — einmalige Schritte des Betreibers

1. **Secret `FRED_API_KEY` anlegen.** Der Key liegt bereits im Schwester-Repo `bobcat7849/market-signals`; Secrets sind repo-spezifisch und lassen sich nicht kopieren — der Wert muss neu eingetragen werden:
   - GitHub → Repo `bobcat7849/bubble-crash-dashboard` → Settings → Secrets and variables → Actions → New repository secret: Name `FRED_API_KEY`, Wert aus `bobcat7849/market-signals`.
   - oder per CLI: `gh secret set FRED_API_KEY --repo bobcat7849/bubble-crash-dashboard`.
   Fehlt das Secret, läuft die Pipeline keyless über `fredgraph.csv` und weist abgewiesene Serien als Datenlücke aus (Design D-02). CI und Tests brauchen kein Secret.
2. **Secret `ALPHA_VANTAGE_API_KEY` anlegen (Fallback für KI-Firmendaten).** Kostenloser Key bei Alpha Vantage (E-Mail, keine Kreditkarte) als Repository-Secret setzen:
   - GitHub → Repo `bobcat7849/bubble-crash-dashboard` → Settings → Secrets and variables → Actions → New repository secret: Name `ALPHA_VANTAGE_API_KEY`.
   - oder per CLI: `gh secret set ALPHA_VANTAGE_API_KEY --repo bobcat7849/bubble-crash-dashboard`.
   Fehlt das Secret oder weist auch Alpha Vantage ab, bleiben die KI-Größen nach SEC-Abweisung „nicht verfügbar" (FR-004). Lokal liest der CLI-Einstieg zusätzlich eine ignorierte `.env` im Repo-Root (`FRED_API_KEY`, `ALPHA_VANTAGE_API_KEY`); echte Umgebungsvariablen haben Vorrang.
3. **Pages aktivieren — vor dem ersten Deploy.** Ein neues Repo hat Pages nicht aktiviert, sonst scheitert der erste Deploy. Einmalig:
   `gh api -X POST repos/bobcat7849/bubble-crash-dashboard/pages -f build_type=workflow`
   (oder Settings → Pages → Source: GitHub Actions).

### Erster Deploy — Live-Checkliste (TC-3.10)

Voraussetzung: Pages ist aktiviert (Wizard-Schritt 3). Nach dem ersten Push einmal prüfen:

1. Der Mensch pusht (`git push`) — Fleet-Politik: Agenten pushen nie.
2. Der Pages-Run `Dashboard update` in GitHub Actions ist grün.
3. `https://bobcat7849.github.io/bubble-crash-dashboard/` liefert HTTP 200 mit dem gerenderten Dashboard (Primärtest); Fallback-Direkt-URL `https://bobcat7849.github.io/bubble-crash-dashboard/dashboard.html` liefert ebenfalls HTTP 200.
4. `https://bobcat7849.github.io/bubble-crash-dashboard/data/dashboard_data.json` lädt.

Diese Schritte sind live-only; die Offline-Anteile prüft `pytest`.

### Lokal

Python ≥ 3.12 (siehe `pyproject.toml`):

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
```

Offline-Lauf über einen vorhandenen Cache (ohne Netz; weist jede fehlende Serie aus):

```sh
python -m scripts.update_dashboard --from-cache cache --as-of 2026-12-01
```

Abruf-Lauf, der den Cache füllt (FRED keyed mit `FRED_API_KEY`, sonst keyless; Yahoo/Stooq; KI-Firmendaten SEC EDGAR primär, Alpha Vantage als Fallback bei `ALPHA_VANTAGE_API_KEY`):

```sh
python -m scripts.update_dashboard --from-cache cache --as-of 2026-12-01 --refresh
```

## Layout

`core/` Kernlogik, `engines/` Backtest, `generators/` Dashboard-Render, `scripts/` nur CLI-Einstiegspunkte, `cache/` Rohdaten (nie committet), `data/` nur die veröffentlichte `dashboard_data.json` und `data/history/` (NFR-006, C-008).
