# Bubble-Crash-Dashboard

Prüft die Schuldenumverteilungs-These empirisch und veröffentlicht den Gefahrenstatus je Land als statische Seite auf GitHub Pages. Spezifikation: [docs/requirements.md](docs/requirements.md), Design: [docs/architecture/design.md](docs/architecture/design.md), Begriffe: [docs/glossary.md](docs/glossary.md).

## Setup

### Wizard — einmalige Schritte des Betreibers

1. **Secret `FRED_API_KEY` anlegen.** Der Key liegt bereits im Schwester-Repo `bobcat7849/market-signals`; Secrets sind repo-spezifisch und lassen sich nicht kopieren — der Wert muss neu eingetragen werden:
   - GitHub → Repo `bobcat7849/bubble-crash-dashboard` → Settings → Secrets and variables → Actions → New repository secret: Name `FRED_API_KEY`, Wert aus `bobcat7849/market-signals`.
   - oder per CLI: `gh secret set FRED_API_KEY --repo bobcat7849/bubble-crash-dashboard`.
   Fehlt das Secret, läuft die Pipeline keyless über `fredgraph.csv` und weist abgewiesene Serien als Datenlücke aus (Design D-02). CI und Tests brauchen kein Secret.
2. **Pages aktivieren — vor dem ersten Deploy.** Ein neues Repo hat Pages nicht aktiviert, sonst scheitert der erste Deploy. Einmalig:
   `gh api -X POST repos/bobcat7849/bubble-crash-dashboard/pages -f build_type=workflow`
   (oder Settings → Pages → Source: GitHub Actions).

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

Abruf-Lauf, der den Cache füllt (FRED keyed mit `FRED_API_KEY`, sonst keyless; Yahoo/Stooq):

```sh
python -m scripts.update_dashboard --from-cache cache --as-of 2026-12-01 --refresh
```

## Layout

`core/` Kernlogik, `engines/` Backtest, `generators/` Dashboard-Render, `scripts/` nur CLI-Einstiegspunkte, `cache/` Rohdaten (nie committet), `data/` nur die veröffentlichte `dashboard_data.json` und `data/history/` (NFR-006, C-008).
