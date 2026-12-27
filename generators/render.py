"""Dashboard-Render (design.md D-14, FR-018): single-file HTML, CSS inline, kein CDN.

Der Renderer ist eine reine Funktion von ``(Cache, Stichtag)``: er bildet die
Indikator-/SDI-Ausweise (``core``), leitet daraus die Signal-Historien ab und lässt
die Backtest-Engine (``engines``) laufen. Geschrieben werden
``site/dashboard.html``, die byteidentische Kopie ``site/index.html`` (damit die
Pages-Root-URL das Dashboard zeigt) und ``site/data/dashboard_data.json``
(design.md § 2, D-12, § 8); die Rohdaten und die Historie bleiben außerhalb des
Artifacts (FR-019, NFR-006).

Die Methodik-Sektion (Gewichte, Schwellen, Gefahrenstufen, Backtest-Konstanten) wird
aus denselben ``config``-Konstanten gerendert, mit denen die Engine rechnet (D-14):
wird eine Konstante gepatcht, folgt die Seite. Der einzige Zeitstempel ist der
Stichtag; zwei Läufe über denselben Cache sind byte-identisch (NFR-003, D-15).
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from core import ai_debt, cache, composite, config, indicators, source_ladder
from engines import backtest

TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "templates"
SCHEMA_VERSION = 1
DASHBOARD_NAME = "dashboard.html"
INDEX_NAME = "index.html"
DATA_DIR_NAME = "data"
DATA_NAME = "dashboard_data.json"
VALUE_DECIMALS = 6


@dataclass(frozen=True)
class RenderResult:
    """Die drei geschriebenen Artefakte eines Render-Laufs."""

    html_path: Path
    index_path: Path
    json_path: Path
    document: dict[str, Any]


# --- Deutsche Anzeige-Formate (D-15: feste Dezimalprägung) ------------------


def _de_number(value: float, digits: int) -> str:
    """Feste Dezimalstellen mit deutschem Komma."""

    return f"{value:.{digits}f}".replace(".", ",")


def _de_plain(value: float) -> str:
    """Zahl ohne überflüssige Nullen und mit deutschem Komma (``20``, ``2,5``)."""

    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _weight_display(value: float) -> str:
    """Gewicht mit zwei Dezimalstellen (``0,30``)."""

    return _de_number(value, 2)


def _rounded(value: float) -> float:
    """Eine Zahl mit fester Prägung; ``-0.0`` wird zu ``0.0`` (sauberes JSON)."""

    rounded = round(value, VALUE_DECIMALS)
    return 0.0 if rounded == 0.0 else rounded


def _threshold_display(spec: config.IndicatorSpec) -> str:
    """Signal-Schwelle aus den config-Konstanten, nicht aus einem zweiten String."""

    if spec.key == config.KEY_BANK_INDEX:
        # FR-021/D-17: keine dokumentierte Schwelle — nicht der Bankausfall-Fallback.
        return "—"
    if spec.key == config.KEY_CREDIT_GAP:
        return f"> {_de_plain(config.GAP_SIGNAL_THRESHOLD_PP)} pp"
    if spec.key in (config.KEY_HOUSEHOLD_DEBT, config.KEY_CORPORATE_DEBT):
        return (
            f"3-J-Anstieg > {_de_plain(config.DEBT_GROWTH_3Y_THRESHOLD_PP)} pp "
            f"oder 5-J-Anstieg > {_de_plain(config.DEBT_GROWTH_5Y_THRESHOLD_PP)} pp"
        )
    if spec.key == config.KEY_DEBT_SERVICE:
        return f"> {_de_plain(config.DSR_SIGNAL_THRESHOLD_PERCENT)} %"
    if spec.key == config.KEY_MARGIN_DEBT:
        return f"> {_de_number(config.MARGIN_SIGNAL_THRESHOLD_PERCENT, 1)} %"
    if spec.key == config.KEY_YIELD_CURVE:
        return f"≤ {_de_plain(config.YIELD_INVERSION_THRESHOLD_PP)} pp (Inversion)"
    return f'> {config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR}/Jahr = „Umverteilung im Gang"'


_STAGE_CSS = {"grün": "green", "gelb": "yellow", "orange": "orange", "rot": "red"}


def _stage_rows() -> tuple[dict[str, str], ...]:
    """Gefahrenstufen aus ``STAGE_ORDER``/``STAGE_BOUNDS`` (halboffen, design.md § 5)."""

    rows: list[dict[str, str]] = []
    lower = 0.0
    for index, stage in enumerate(config.STAGE_ORDER):
        if index < len(config.STAGE_BOUNDS):
            upper = config.STAGE_BOUNDS[index]
            span = f"[{_de_plain(lower)}, {_de_plain(upper)})"
            lower = upper
        else:
            span = f"[{_de_plain(lower)}, 100]"
        rows.append({"stage": stage, "css": _STAGE_CSS[stage], "span": span})
    return tuple(rows)


def _methodik_context() -> dict[str, Any]:
    """Alles, was die Methodik-Sektion zeigt — direkt aus ``config`` (D-14)."""

    yield_weight = next(
        spec.weight for spec in config.INDICATOR_SPECS if spec.key == config.KEY_YIELD_CURVE
    )
    return {
        "weights": tuple(
            {
                "title_de": spec.title_de,
                "family": spec.family,
                "weight": _weight_display(spec.weight),
                "threshold": _threshold_display(spec),
                "source_de": spec.source_de,
            }
            for spec in config.INDICATOR_SPECS
        ),
        "stages": _stage_rows(),
        "crises": tuple(
            {
                "title_de": crisis.title_de,
                "index_id": crisis.index_id,
                "anchor_start": crisis.anchor_start.isoformat(),
                "anchor_end": crisis.anchor_end.isoformat(),
                "note_de": crisis.note_de,
            }
            for crisis in config.active_crises()
        ),
        "debt_family_weight": _weight_display(config.SDI_DEBT_FAMILY_WEIGHT),
        "confirmation_weight": _weight_display(yield_weight),
        "drawdown_percent": _de_plain(config.CRASH_DRAWDOWN_PERCENT),
        "drawdown_months": config.CRASH_DRAWDOWN_MONTHS,
        "signal_window_months": config.SIGNAL_WINDOW_MONTHS,
        "composite_threshold": _de_plain(config.SDI_COMPOSITE_SIGNAL_THRESHOLD),
        "hp_lambda": _de_plain(config.HP_FILTER_LAMBDA),
        "hp_warmup": config.HP_FILTER_WARMUP_QUARTERS,
        "stage_bounds": list(config.STAGE_BOUNDS),
    }


# --- Cache-lesende Ausweise (Quelle, Datenstand, Signalverlauf) -------------


def _series_ids(country: str, key: str) -> tuple[str, ...]:
    return config.COUNTRY_SERIES[country].get(key, ())


def _observations(cache_dir: Path, series_id: str, as_of: date) -> list[cache.Observation]:
    return [
        observation
        for observation in cache.read_series_csv(cache.series_path(cache_dir, series_id))
        if observation.date <= as_of
    ]


def _data_stand(cache_dir: Path, series_ids: Sequence[str], as_of: date) -> date | None:
    """Datenstand eines Indikators: der letzte Beobachtungstag seiner Quellserien.

    Bei zusammengesetzten Reihen (Margin Debt / Marktkapitalisierung) zählt der
    jüngste gemeinsame Stand, damit die angezeigte Zahl ehrlich datiert ist.
    """

    dates: list[date] = []
    for series_id in series_ids:
        observations = _observations(cache_dir, series_id, as_of)
        if not observations:
            return None
        dates.append(observations[-1].date)
    return min(dates) if dates else None


def _source_label(
    entries: Mapping[str, Mapping[str, Any]],
    series_ids: Sequence[str],
) -> str:
    """Quelle aus ``meta.json``; ohne Meta der config-Herkunftsname (FR-001)."""

    if not series_ids:
        return "nicht konfiguriert"
    for series_id in series_ids:
        entry = entries.get(series_id)
        if entry is not None:
            source = entry.get("source")
            if isinstance(source, str) and source:
                return source
    for series_id in series_ids:
        series = config.SERIES_BY_ID.get(series_id)
        if series is not None:
            if series.source == config.FRED:
                return config.SOURCE_FRED_REST
            if series.source == config.TREASURY:
                return config.SOURCE_TREASURY
            return config.SOURCE_YAHOO
    return "unbekannt"


def _value_display(reading: indicators.IndicatorReading) -> str:
    spec = config.INDICATOR_BY_KEY[reading.key]
    if reading.value is None:
        return config.BUBBLE_BOARD_NO_DATA_DE
    text = _de_number(reading.value, spec.value_decimals)
    return f"{text} {spec.unit_de}".strip()


def _percentile_view(history: indicators.CountryHistory, key: str) -> dict[str, Any]:
    """Perzentil der Monatshistorie (Einordnung, kein Signal, nicht kalibriert)."""

    values: list[float] = []
    first_year: int | None = None
    for point, readings in history.monthly:
        reading = next(item for item in readings if item.key == key)
        if reading.available and reading.value is not None:
            values.append(reading.value)
            if first_year is None:
                first_year = point.year
    if not values:
        return {"percentile": None, "percentile_display_de": None, "history_start_year": None}
    if len(values) < config.PERCENTILE_MIN_OBSERVATIONS:
        return {
            "percentile": None,
            "percentile_display_de": "zu kurze Historie",
            "history_start_year": first_year,
        }
    latest = values[-1]
    below = sum(1 for value in values if value < latest)
    equal = sum(1 for value in values if value == latest)
    percentile = round((below + 0.5 * equal) / len(values) * 100.0, 1)
    return {
        "percentile": percentile,
        "percentile_display_de": f"{percentile:.0f}. Perzentil",
        "history_start_year": first_year,
    }


def _threshold_meta(key: str) -> float | None:
    if key == config.KEY_CREDIT_GAP:
        return config.GAP_SIGNAL_THRESHOLD_PP
    if key == config.KEY_DEBT_SERVICE:
        return config.DSR_SIGNAL_THRESHOLD_PERCENT
    if key == config.KEY_MARGIN_DEBT:
        return config.MARGIN_SIGNAL_THRESHOLD_PERCENT
    if key == config.KEY_YIELD_CURVE:
        return config.YIELD_INVERSION_THRESHOLD_PP
    if key == config.KEY_BANK_FAILURES:
        return float(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR)
    return None


def _threshold_distance_de(reading: indicators.IndicatorReading) -> str:
    if not reading.available:
        return config.BUBBLE_BOARD_NO_DATA_DE
    if not config.INDICATOR_BY_KEY[reading.key].has_signal_threshold:
        return "keine Schwelle"
    if reading.signal:
        return "über Schwelle (Signal)"
    value = reading.value
    if reading.key == config.KEY_CREDIT_GAP and value is not None:
        remaining = max(config.GAP_SIGNAL_THRESHOLD_PP - value, 0.0)
        return f"noch {_de_number(remaining, 1)} pp bis Schwelle"
    if reading.key == config.KEY_DEBT_SERVICE and value is not None:
        remaining = max(config.DSR_SIGNAL_THRESHOLD_PERCENT - value, 0.0)
        return f"noch {_de_number(remaining, 1)} pp bis Schwelle"
    if reading.key == config.KEY_MARGIN_DEBT and value is not None:
        remaining = max(config.MARGIN_SIGNAL_THRESHOLD_PERCENT - value, 0.0)
        return f"noch {_de_number(remaining, 2)} pp bis Schwelle"
    if reading.key == config.KEY_YIELD_CURVE and value is not None:
        remaining = max(value - config.YIELD_INVERSION_THRESHOLD_PP, 0.0)
        return f"noch {_de_number(remaining, 2)} pp bis Inversion"
    if reading.key == config.KEY_BANK_FAILURES and value is not None:
        remaining = max(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR - value, 0.0)
        return (
            f"noch {_de_number(remaining, 0)} bis "
            f"> {config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR}/Jahr"
        )
    if reading.key in (config.KEY_HOUSEHOLD_DEBT, config.KEY_CORPORATE_DEBT):
        remaining = [
            config.DEBT_GROWTH_3Y_THRESHOLD_PP - reading.change_3y
            if reading.change_3y is not None
            else None,
            config.DEBT_GROWTH_5Y_THRESHOLD_PP - reading.change_5y
            if reading.change_5y is not None
            else None,
        ]
        valid = [value for value in remaining if value is not None]
        if not valid:
            return "nicht verfügbar"
        return f"noch {_de_number(max(min(valid), 0.0), 1)} pp bis Schwelle"
    return "—"


def _growth_display_de(reading: indicators.IndicatorReading) -> str | None:
    if reading.key not in (config.KEY_HOUSEHOLD_DEBT, config.KEY_CORPORATE_DEBT):
        return None
    parts: list[str] = []
    if reading.change_3y is not None:
        parts.append(f"3 J {_de_number(reading.change_3y, 1)} pp")
    if reading.change_5y is not None:
        parts.append(f"5 J {_de_number(reading.change_5y, 1)} pp")
    return " · ".join(parts) if parts else None


def _history_view(history: indicators.CountryHistory, key: str) -> dict[str, Any]:
    """Kompakter Signalverlauf eines Indikators über das monatliche Raster.

    ``values`` trägt nur echte Ausweise (kein Auffüllen, FR-004); ``signal_months``
    markiert die Signalmonate; ``episodes`` kollabiert sie wie die Backtest-Engine.
    """

    values: list[list[Any]] = []
    signal_months: list[str] = []
    for point, readings in history.monthly:
        reading = next(item for item in readings if item.key == key)
        if reading.value is not None:
            values.append([point.isoformat(), _rounded(reading.value)])
        if reading.available and reading.signal:
            signal_months.append(point.isoformat())
    episodes = backtest.collapse_episodes([date.fromisoformat(month) for month in signal_months])
    return {
        "values": values,
        "signal_months": signal_months,
        "episodes": [
            {
                "start": episode.start.isoformat(),
                "end": episode.end.isoformat(),
                "months": episode.months,
            }
            for episode in episodes
        ],
    }


def _indicator_view(
    reading: indicators.IndicatorReading,
    history: indicators.CountryHistory,
    country: str,
    entries: Mapping[str, Mapping[str, Any]],
    cache_dir: Path,
    as_of: date,
) -> dict[str, Any]:
    series_ids = _series_ids(country, reading.key)
    data_stand = _data_stand(cache_dir, series_ids, as_of)
    spec = config.INDICATOR_BY_KEY[reading.key]
    percentile = _percentile_view(history, reading.key)
    return {
        "key": reading.key,
        "title_de": reading.title_de,
        "family": reading.family,
        "weight": reading.weight,
        "available": reading.available,
        "signal": reading.signal,
        "value": reading.value if reading.value is None else _rounded(reading.value),
        "value_display_de": _value_display(reading),
        "unit_de": spec.unit_de,
        "value_decimals": spec.value_decimals,
        "change_3y": reading.change_3y
        if reading.change_3y is None
        else _rounded(reading.change_3y),
        "change_5y": reading.change_5y
        if reading.change_5y is None
        else _rounded(reading.change_5y),
        "growth_display_de": _growth_display_de(reading),
        "note_de": reading.note_de,
        "detail_de": reading.detail_de,
        "percentile": percentile["percentile"],
        "percentile_display_de": percentile["percentile_display_de"],
        "history_start_year": percentile["history_start_year"],
        "threshold_value": _threshold_meta(reading.key),
        "threshold_distance_de": _threshold_distance_de(reading),
        "source": _source_label(entries, series_ids),
        "data_stand": data_stand.isoformat() if data_stand is not None else None,
        "history": _history_view(history, reading.key),
    }


def _sdi_history(history: indicators.CountryHistory) -> list[list[Any]]:
    points: list[list[Any]] = []
    for point, readings in history.monthly:
        score = composite.sdi_from_readings(readings).score
        if score is not None:
            points.append([point.isoformat(), _rounded(score)])
    return points


def _crisis_comparison(
    history: indicators.CountryHistory,
    crises: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    columns: list[dict[str, Any]] = []
    for crisis in crises:
        start_raw = crisis.get("start") or crisis.get("anchor_start")
        if not isinstance(start_raw, str):
            continue
        start = date.fromisoformat(start_raw)
        target = backtest.add_months(backtest.month_of(start), -12)
        columns.append(
            {
                "key": str(crisis["crisis_key"]),
                "year": str(start.year),
                "title_de": str(crisis.get("title_de") or crisis["crisis_key"]),
                "target": target,
            }
        )
    rows: list[dict[str, Any]] = []
    for spec in config.INDICATOR_SPECS:
        values: dict[str, str] = {}
        has_value = False
        for column in columns:
            target = column["target"]
            chosen: float | None = None
            for point, readings in history.monthly:
                if point > target:
                    break
                reading = next(item for item in readings if item.key == spec.key)
                if reading.available and reading.value is not None:
                    chosen = reading.value
            if chosen is None:
                values[str(column["key"])] = "—"
            else:
                has_value = True
                values[str(column["key"])] = _de_number(chosen, spec.value_decimals)
        if not has_value:
            continue
        today = next(item for item in history.current if item.key == spec.key)
        rows.append(
            {
                "key": spec.key,
                "title_de": spec.title_de,
                "unit_de": spec.unit_de,
                "today_display_de": _value_display(today),
                "values": values,
            }
        )
    return {
        "title_de": config.BUBBLE_BOARD_CRISIS_COMPARISON_TITLE_DE,
        "note_de": config.BUBBLE_BOARD_CRISIS_COMPARISON_NOTE_DE,
        "columns": [
            {
                "key": column["key"],
                "year": column["year"],
                "title_de": column["title_de"],
            }
            for column in columns
        ],
        "rows": rows,
    }


def _country_view(
    country: str,
    report: composite.CountryReport,
    history: indicators.CountryHistory,
    entries: Mapping[str, Mapping[str, Any]],
    cache_dir: Path,
    as_of: date,
    windows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    sdi = report.sdi
    return {
        "country": country,
        "crash_windows": [
            {
                "crisis_key": window["crisis_key"],
                "start": window["start"],
                "end": window["end"],
            }
            for window in windows
            if window["start"] is not None and window["end"] is not None
        ],
        "sdi": {
            "score": sdi.score,
            "stage": sdi.stage,
            "coverage": sdi.coverage,
            "limited_data": sdi.limited_data,
            "basis_missing": sdi.basis_missing,
            "drivers": list(sdi.drivers),
            "missing": list(sdi.missing),
            "note_de": sdi.note_de,
            "last_change_date": (
                report.last_change_date.isoformat() if report.last_change_date is not None else None
            ),
            "history": _sdi_history(history),
        },
        "indicators": [
            _indicator_view(reading, history, country, entries, cache_dir, as_of)
            for reading in report.indicators
        ],
        "sdi_history_title_de": config.BUBBLE_BOARD_SDI_HISTORY_TITLE_DE,
        "sdi_history_note_de": config.BUBBLE_BOARD_SDI_HISTORY_NOTE_DE,
        "crisis_comparison": _crisis_comparison(history, windows),
    }


# --- Backtest je Land -------------------------------------------------------


def _prices(cache_dir: Path, as_of: date) -> dict[str, tuple[cache.Observation, ...]]:
    """Die Tageskurse der Referenzindizes aus dem Cache (NFR-003: kein Netz)."""

    prices: dict[str, tuple[cache.Observation, ...]] = {}
    for series in config.SERIES:
        if series.source != config.YAHOO:
            continue
        observations = _observations(cache_dir, series.id, as_of)
        prices[series.id] = tuple(observations)
    return prices


def _signals_for(
    country: str, history: indicators.CountryHistory
) -> tuple[backtest.SignalHistory, ...]:
    """Die Signal-Historien eines Landes aus dem monatlichen Indikator-Raster."""

    signals: list[backtest.SignalHistory] = []
    for spec in config.INDICATOR_SPECS:
        if not spec.has_signal_threshold:
            # D-17/D-18: Beobachtung ohne dokumentierte Schwelle (Bankindex,
            # Kreditstress, Staatszinslast) ergibt KEINE (leere) Signalreihe;
            # bank_failures behält seine Zeile (D-10-Kennzahlschwelle).
            continue
        available_months: list[date] = []
        signal_months: list[date] = []
        for point, readings in history.monthly:
            reading = next(item for item in readings if item.key == spec.key)
            if reading.available:
                available_months.append(point)
                if reading.signal:
                    signal_months.append(point)
        if not available_months:
            continue
        signals.append(
            backtest.SignalHistory(
                key=f"{country}.{spec.key}",
                title_de=f"{country}: {spec.title_de}",
                family=spec.family,
                signal_months=tuple(signal_months),
                available_from=available_months[0],
                available_until=available_months[-1],
            )
        )

    composite_points: list[cache.Observation] = []
    for point, readings in history.monthly:
        score = composite.sdi_from_readings(readings).score
        if score is not None:
            composite_points.append(cache.Observation(point, score))
    if composite_points:
        signals.append(
            backtest.composite_history(
                tuple(composite_points),
                available_from=composite_points[0].date,
                available_until=composite_points[-1].date,
            )
        )
    return tuple(signals)


def _episode_view(episode: backtest.Episode) -> dict[str, Any]:
    return {
        "start": episode.start.isoformat(),
        "end": episode.end.isoformat(),
        "months": episode.months,
    }


def _window_view(window: backtest.CrashWindow) -> dict[str, Any]:
    return {
        "crisis_key": window.crisis_key,
        "title_de": window.crisis_title_de,
        "index_id": window.index_id,
        "anchor_start": window.anchor_start.isoformat(),
        "anchor_end": window.anchor_end.isoformat(),
        "crisis_note_de": window.crisis_note_de,
        "qualifies": window.qualifies,
        "start": window.start.isoformat() if window.start is not None else None,
        "end": window.end.isoformat() if window.end is not None else None,
        "peak_date": window.peak_date.isoformat() if window.peak_date is not None else None,
        "peak_value": window.peak_value,
        "trough_value": window.trough_value,
        "deviation_de": window.deviation_de,
        "note_de": window.note_de,
    }


def _metrics_view(row: backtest.SignalMetrics) -> dict[str, Any]:
    return {
        "key": row.key,
        "title_de": row.title_de,
        "family": row.family,
        "precision": row.precision,
        "recall": row.recall,
        "episodes": [_episode_view(episode) for episode in row.episodes],
        "hits": [
            {
                "crisis_key": hit.crisis_key,
                "episode": _episode_view(hit.episode),
                "lead_months": hit.lead_months,
            }
            for hit in row.hits
        ],
        "false_alarms": [_episode_view(episode) for episode in row.false_alarms],
        "omissions": list(row.omissions),
        "checkable_crises": list(row.checkable_crises),
    }


def _country_backtest_view(country: str, report: backtest.BacktestReport) -> dict[str, Any]:
    return {
        "country": country,
        "overall_precision": report.overall_precision,
        "overall_recall": report.overall_recall,
        "summary_de": report.summary_de,
        "signals": [_metrics_view(row) for row in report.signals],
        "composite": _metrics_view(report.composite) if report.composite is not None else None,
        "false_alarms": [
            {
                "indicator_key": alarm.indicator_key,
                "indicator_title_de": alarm.indicator_title_de,
                "episode": _episode_view(alarm.episode),
            }
            for alarm in report.false_alarms
        ],
        "omissions": [
            {
                "indicator_key": omission.indicator_key,
                "indicator_title_de": omission.indicator_title_de,
                "crisis_key": omission.crisis_key,
            }
            for omission in report.omissions
        ],
        "non_checkable": [
            {
                "crisis_key": item.crisis_key,
                "title_de": item.crisis_title_de,
                "window_start": item.window_start.isoformat(),
                "available_indicators": list(item.available_indicators),
                "note_de": item.note_de,
            }
            for item in report.non_checkable
        ],
    }


def _backtest_document(
    cache_dir: Path,
    as_of: date,
    histories: Mapping[str, indicators.CountryHistory],
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Ein Backtest je Land (das monatliche Raster ist landesspezifisch, design.md § 6)."""

    prices = _prices(cache_dir, as_of)
    country_views: list[dict[str, Any]] = []
    crises: list[dict[str, Any]] = []
    limitations: tuple[str, ...] = ()
    first = True
    for country, history in histories.items():
        report = backtest.run_backtest(prices, _signals_for(country, history), as_of=as_of)
        if first:
            crises = [_window_view(window) for window in report.windows]
            limitations = report.limitations
            first = False
        country_views.append(_country_backtest_view(country, report))
    document = {
        "as_of": as_of.isoformat(),
        "crises": crises,
        "limitations": list(limitations),
        "falsification": {
            "summary_de": (country_views[0]["summary_de"] if country_views else "Keine Bewertung."),
            "limitations": list(limitations),
            "false_alarms": [alarm for view in country_views for alarm in view["false_alarms"]],
            "omissions": [omission for view in country_views for omission in view["omissions"]],
            "non_checkable": [item for view in country_views for item in view["non_checkable"]],
        },
        "countries": country_views,
    }
    return document, limitations


# --- Kreditblasen-Board und These-Prüfung (D-18, FR-024) --------------------


def _ordered_observations(cache_dir: Path, series_id: str, as_of: date) -> list[cache.Observation]:
    return sorted(_observations(cache_dir, series_id, as_of), key=lambda item: item.date)


def _at_or_before(points: Sequence[cache.Observation], target: date) -> cache.Observation | None:
    chosen: cache.Observation | None = None
    for point in points:
        if point.date > target:
            break
        chosen = point
    return chosen


def _median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def _bank_context(
    cache_dir: Path,
    as_of: date,
    indicators_views: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    bank = _ordered_observations(cache_dir, "^BKX", as_of)
    market = _ordered_observations(cache_dir, "^GSPC", as_of)
    rows: list[dict[str, str]] = []

    drawdown_text = config.BUBBLE_BOARD_NO_DATA_DE
    if bank:
        latest = bank[-1]
        peak = max(bank, key=lambda item: (item.value, -item.date.toordinal()))
        if peak.value > 0.0:
            drawdown = (latest.value / peak.value - 1.0) * 100.0
            drawdown_text = (
                f"{_de_number(drawdown, 1)} % (Höchststand {_de_number(peak.value, 2)} "
                f"am {peak.date.isoformat()})"
            )
    rows.append({"title_de": config.BUBBLE_BOARD_BANK_DRAWDOWN_DE, "value_de": drawdown_text})

    relative_text = config.BUBBLE_BOARD_NO_DATA_DE
    if bank and market:
        latest_bank = bank[-1]
        try:
            target = latest_bank.date.replace(year=latest_bank.date.year - 1)
        except ValueError:
            target = date(latest_bank.date.year - 1, 3, 1)
        old_bank = _at_or_before(bank, target)
        old_market = _at_or_before(market, target)
        if (
            old_bank is not None
            and old_market is not None
            and old_bank.value > 0.0
            and old_market.value > 0.0
        ):
            ratio_now = latest_bank.value / market[-1].value
            ratio_then = old_bank.value / old_market.value
            relative = (ratio_now / ratio_then - 1.0) * 100.0
            relative_text = (
                f"{_de_number(relative, 1)} % seit {target.isoformat()} "
                f"(Bankindex relativ zu ^GSPC)"
            )
    rows.append({"title_de": config.BUBBLE_BOARD_BANK_RELATIVE_DE, "value_de": relative_text})

    failures_view = next(
        (view for view in indicators_views if view["key"] == config.KEY_BANK_FAILURES), None
    )
    failures_text = config.BUBBLE_BOARD_NO_DATA_DE
    if failures_view is not None and failures_view["available"]:
        history_values = [
            float(point[1])
            for point in failures_view["history"]["values"]
            if isinstance(point[1], (int, float))
        ]
        median = _median(history_values)
        if median is not None:
            failures_text = (
                f"{failures_view['value_display_de']} vs. Median "
                f"{_de_number(median, 1)} /Jahr der Monatshistorie"
            )
        else:
            failures_text = str(failures_view["value_display_de"])
    rows.append({"title_de": config.BUBBLE_BOARD_BANK_FAILURES_DE, "value_de": failures_text})
    return {"title_de": config.BUBBLE_BOARD_BANK_CONTEXT_TITLE_DE, "rows": rows}


def _board_tile(view: Mapping[str, Any]) -> dict[str, Any]:
    if not view["available"]:
        status = config.BUBBLE_BOARD_NO_DATA_DE
    elif view["signal"]:
        status = "Signal"
    elif view["family"] == config.FAMILY_OBSERVATION:
        status = config.BUBBLE_BOARD_OBSERVATION_LABEL_DE
    else:
        status = "kein Signal"
    details = [
        part
        for part in (view.get("detail_de"), view.get("growth_display_de"))
        if isinstance(part, str) and part
    ]
    return {
        "key": view["key"],
        "title_de": view["title_de"],
        "value_display_de": view["value_display_de"],
        "detail_de": " · ".join(details) if details else None,
        "percentile_display_de": view["percentile_display_de"],
        "history_start_year": view["history_start_year"],
        "threshold_distance_de": view["threshold_distance_de"],
        "status_de": status,
        "data_stand": view["data_stand"],
    }


def _claim_detail(views: Sequence[Mapping[str, Any]]) -> str:
    parts: list[str] = []
    for view in views:
        if not view["available"]:
            continue
        text = f"{view['title_de']}: {view['value_display_de']}"
        if view.get("detail_de"):
            text += f" ({view['detail_de']})"
        if view.get("growth_display_de"):
            text += f" ({view['growth_display_de']})"
        parts.append(text)
    return " · ".join(parts) if parts else config.BUBBLE_BOARD_NO_DATA_DE


def _bubble_board(
    country_view: Mapping[str, Any],
    ki: Mapping[str, Any],
    cache_dir: Path,
    as_of: date,
) -> dict[str, Any]:
    views = {view["key"]: view for view in country_view["indicators"]}
    tiles = {key: _board_tile(view) for key, view in views.items()}

    debt_obs = _ordered_observations(cache_dir, config.TREASURY_DEBT_SERIES_ID, as_of)
    if debt_obs:
        latest_debt = debt_obs[-1]
        debt_tile = {
            "key": config.TREASURY_DEBT_SERIES_ID,
            "title_de": "Bundesschuldenstand gesamt",
            "value_display_de": f"{_de_number(latest_debt.value / 1000.0, 2)} Bio. USD",
            "detail_de": None,
            "percentile_display_de": None,
            "history_start_year": None,
            "threshold_distance_de": "keine Schwelle",
            "status_de": config.BUBBLE_BOARD_OBSERVATION_LABEL_DE,
            "data_stand": latest_debt.date.isoformat(),
        }
    else:
        debt_tile = {
            "key": config.TREASURY_DEBT_SERIES_ID,
            "title_de": "Bundesschuldenstand gesamt",
            "value_display_de": config.BUBBLE_BOARD_NO_DATA_DE,
            "detail_de": None,
            "percentile_display_de": None,
            "history_start_year": None,
            "threshold_distance_de": "keine Schwelle",
            "status_de": config.BUBBLE_BOARD_NO_DATA_DE,
            "data_stand": config.BUBBLE_BOARD_NO_DATA_DE,
        }

    spread_tiles: list[dict[str, Any]] = []
    for series_id in config.AI_DEBT_SPREADS_IDS:
        spread = ki["spreads"]["series"][series_id]
        spread_tiles.append(
            {
                "key": series_id,
                "title_de": spread["title_de"],
                "value_display_de": (
                    f"{spread['value_display_de']} %"
                    if spread["available"]
                    else config.BUBBLE_BOARD_NO_DATA_DE
                ),
                "detail_de": None,
                "percentile_display_de": None,
                "history_start_year": None,
                "threshold_distance_de": "keine Schwelle",
                "status_de": (
                    "Beobachtung" if spread["available"] else config.BUBBLE_BOARD_NO_DATA_DE
                ),
                "data_stand": spread["data_stand"],
            }
        )

    layer_items: dict[str, list[dict[str, Any]]] = {
        "ausweitung": [
            tiles[config.KEY_CREDIT_GAP],
            tiles[config.KEY_HOUSEHOLD_DEBT],
            tiles[config.KEY_CORPORATE_DEBT],
        ],
        "bestand": [
            tiles[config.KEY_HOUSEHOLD_DEBT],
            tiles[config.KEY_CORPORATE_DEBT],
            debt_tile,
        ],
        "last": [
            tiles[config.KEY_DEBT_SERVICE],
            tiles[config.KEY_MARGIN_DEBT],
            tiles[config.KEY_GOV_INTEREST],
            tiles[config.KEY_CREDIT_CARD_DELINQUENCY],
            tiles[config.KEY_BUSINESS_DELINQUENCY],
            tiles[config.KEY_BAA_SPREAD],
        ],
        "stress": [
            tiles[config.KEY_YIELD_CURVE],
            tiles[config.KEY_BANK_FAILURES],
            tiles[config.KEY_BANK_INDEX],
            *spread_tiles,
        ],
    }
    layers = [
        {"key": key, "title_de": title, "note_de": note, "items": layer_items[key]}
        for key, title, note in config.BUBBLE_BOARD_LAYERS
    ]

    expansion_views = [
        views[key]
        for key in (
            config.KEY_CREDIT_GAP,
            config.KEY_HOUSEHOLD_DEBT,
            config.KEY_CORPORATE_DEBT,
        )
    ]
    service_views = [views[config.KEY_DEBT_SERVICE], views[config.KEY_MARGIN_DEBT]]
    bank_failures = views[config.KEY_BANK_FAILURES]
    bank_index = views[config.KEY_BANK_INDEX]

    def count_signals(group: Sequence[Mapping[str, Any]]) -> tuple[int, int]:
        available = [view for view in group if view["available"]]
        return sum(1 for view in available if view["signal"]), len(available)

    expansion_signals, expansion_available = count_signals(expansion_views)
    service_signals, service_available = count_signals(service_views)
    bank_event = bool(bank_failures["available"] and bank_failures["signal"])

    service_parts = [_claim_detail(service_views)]
    gov_interest = views[config.KEY_GOV_INTEREST]
    if gov_interest["available"]:
        extra = f"Staatszinslast: {gov_interest['value_display_de']}"
        if gov_interest.get("detail_de"):
            extra += f" ({gov_interest['detail_de']})"
        service_parts.append(extra)
    delinquency_parts = [
        f"{views[key]['title_de']}: {views[key]['value_display_de']}"
        for key in (config.KEY_CREDIT_CARD_DELINQUENCY, config.KEY_BUSINESS_DELINQUENCY)
        if views[key]["available"]
    ]
    if delinquency_parts:
        service_parts.append(" · ".join(delinquency_parts))
    if views[config.KEY_BAA_SPREAD]["available"]:
        service_parts.append(
            f"{views[config.KEY_BAA_SPREAD]['title_de']}: "
            f"{views[config.KEY_BAA_SPREAD]['value_display_de']}"
        )

    bank_detail_parts = [
        f"{bank_failures['title_de']}: {bank_failures['value_display_de']} "
        f"({bank_failures['threshold_distance_de']})"
    ]
    if bank_index["available"]:
        bank_detail_parts.append(
            f"{bank_index['title_de']}: {bank_index['value_display_de']} "
            f"({config.BUBBLE_BOARD_OBSERVATION_LABEL_DE})"
        )
    claims = [
        {
            "title_de": config.BUBBLE_BOARD_CLAIM_EXPANSION_DE,
            "status_de": (
                "Signal"
                if expansion_signals
                else ("nicht verfügbar" if not expansion_available else "kein Signal")
            ),
            "detail_de": _claim_detail(expansion_views),
        },
        {
            "title_de": config.BUBBLE_BOARD_CLAIM_SERVICE_DE,
            "status_de": (
                "Signal"
                if service_signals
                else ("nicht verfügbar" if not service_available else "kein Signal")
            ),
            "detail_de": " · ".join(service_parts),
        },
        {
            "title_de": config.BUBBLE_BOARD_CLAIM_BANKS_DE,
            "status_de": (
                "Ereignis"
                if bank_event
                else ("kein Ereignis" if bank_failures["available"] else "nicht verfügbar")
            ),
            "detail_de": " · ".join(bank_detail_parts),
        },
    ]

    sdi = country_view["sdi"]
    if sdi["score"] is None:
        sdi_text = "SDI nicht verfügbar"
    else:
        sdi_text = f"SDI {_de_number(float(sdi['score']), 2)} ({sdi['stage']})"
    if sdi["drivers"]:
        signal_text = "Treiber: " + ", ".join(sdi["drivers"])
    else:
        signal_text = "kein Schwellenwert verletzt"
    percentile_candidates = [
        view
        for view in views.values()
        if view["available"] and view["percentile"] is not None and view["value"] is not None
    ]
    highlight_text = "keine Perzentil-Einordnung verfügbar"
    if percentile_candidates:
        highlight = max(
            percentile_candidates,
            key=lambda view: (float(view["percentile"]), view["key"]),
        )
        highlight_text = (
            f"{highlight['title_de']} {highlight['value_display_de']} "
            f"({highlight['percentile_display_de']} der Historie)"
        )
    unavailable_sizes = [size["title_de"] for size in ki["sizes"].values() if not size["available"]]
    if unavailable_sizes:
        ai_text = (
            f"KI-Schulden: {len(unavailable_sizes)} von {len(ki['sizes'])} Größen nicht verfügbar"
        )
    else:
        ai_text = "KI-Schulden: alle Größen verfügbar"
    summary_de = f"{sdi_text}: {signal_text}; {highlight_text}; {ai_text}."

    return {
        "title_de": config.BUBBLE_BOARD_TITLE_DE,
        "summary_title_de": config.BUBBLE_BOARD_SUMMARY_TITLE_DE,
        "summary_de": summary_de,
        "note_de": config.BUBBLE_BOARD_NOTE_DE,
        "claims_title_de": config.BUBBLE_BOARD_CLAIMS_TITLE_DE,
        "claims": claims,
        "layers": layers,
        "bank_context": _bank_context(cache_dir, as_of, country_view["indicators"]),
    }


# --- Dokument und HTML ------------------------------------------------------


def build_document(
    cache_dir: Path,
    as_of: date,
    *,
    gaps: Sequence[source_ladder.Gap] = (),
    mode: str = "offline",
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Das deterministische ``dashboard_data.json``-Dokument und die Limitationen."""

    entries = cache.read_series_entries(cache_dir)
    meta = cache.read_meta(cache_dir)
    report = composite.build_report(cache_dir, as_of)
    histories = {
        country: indicators.country_history(cache_dir, country, as_of)
        for country in config.COUNTRIES
    }
    backtest_document, limitations = _backtest_document(cache_dir, as_of, histories)
    ki_schulden = ai_debt.build_ki_schulden(
        cache_dir,
        as_of,
        deals_path=config.CURATED_DEALS_PATH,
    )
    country_views = [
        _country_view(
            country,
            report.country(country),
            histories[country],
            entries,
            cache_dir,
            as_of,
            backtest_document["crises"],
        )
        for country in config.COUNTRIES
    ]
    document: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "generated_at": as_of.isoformat(),
        "mode": mode,
        "fetched_at": meta.get("fetched_at"),
        "gaps": [
            {
                "series": gap.series_id,
                "period_start": gap.period_start.isoformat(),
                "period_end": gap.period_end.isoformat(),
                "reason": gap.reason,
                "line": gap.line(),
            }
            for gap in gaps
        ],
        "countries": country_views,
        "backtest": backtest_document,
        "ki_schulden": ki_schulden,
    }
    if country_views:
        document["bubble_board"] = _bubble_board(country_views[0], ki_schulden, cache_dir, as_of)
    return document, limitations


def _ki_gap_view(
    ki: Mapping[str, Any],
    gaps: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Eine gemeinsame Lückenbox für nicht verfügbare KI-Größen (Lesbarkeit, FR-004)."""

    sizes = ki["sizes"]
    unavailable_sizes = sorted(size["title_de"] for size in sizes.values() if not size["available"])
    if not unavailable_sizes:
        return None

    firms: list[str] = []
    for size in sizes.values():
        if size["available"]:
            continue
        for firm in size.get("missing_firms", []):
            if firm not in firms:
                firms.append(firm)
    firms.sort()

    firm_names = set(firms)
    relevant_gaps = [gap for gap in gaps if gap.get("series") in firm_names]
    codes = sorted(
        {
            match.group(1)
            for gap in relevant_gaps
            for match in re.finditer(r"HTTP (\d{3})", str(gap.get("reason", "")))
        }
    )
    if codes:
        reason_text = f"SEC EDGAR nicht erreichbar (HTTP {', '.join(codes)})"
    elif relevant_gaps:
        reason_text = "SEC EDGAR nicht verfügbar (siehe Datenbasis und Lücken)"
    else:
        reason_text = "SEC EDGAR derzeit nicht verfügbar"

    spreads = ki.get("spreads", {}).get("series", {})
    deals = ki.get("deals", {})
    available_parts: list[str] = []
    if spreads and all(series["available"] for series in spreads.values()):
        available_parts.append("Kreditspreads")
    if deals.get("available") and deals.get("entries"):
        available_parts.append("kuratierte Dealliste")
    if len(available_parts) == 1:
        available_text = f"Verfügbar bleibt: {available_parts[0]}."
    elif available_parts:
        available_text = f"Verfügbar bleiben: {' und '.join(available_parts)}."
    else:
        available_text = ""

    count = len(unavailable_sizes)
    total = len(sizes)
    sizes_text = (
        f"Damit ist 1 von {total} Größen nicht verfügbar: {unavailable_sizes[0]}."
        if count == 1
        else f"Damit sind {count} von {total} Größen nicht verfügbar: "
        f"{', '.join(unavailable_sizes)}."
    )
    return {
        "title_de": "Nicht verfügbare KI-Daten",
        "reason_text": reason_text,
        "firms_text": ", ".join(firms) if firms else "keine Firmen benannt",
        "sizes_text": sizes_text,
        "available_text": available_text,
    }


def _percent_de(value: float | None) -> str:
    """Prozentanzeige wie im Seiten-JS (``percent``): ``–`` ohne Wert."""

    if value is None:
        return "–"
    return f"{_de_number(float(value) * 100, 1)} %"


def _collapsible_hints(
    document: Mapping[str, Any],
    methodik: Mapping[str, Any],
) -> dict[str, str]:
    """Informative Summary-Zeilen der eingeklappten Sektionen (FR-018, D-19)."""

    backtest = document["backtest"]
    countries = backtest.get("countries", [])
    if countries:
        first = countries[0]
        backtest_hint = (
            f"{first['country']} gesamt: "
            f"Precision {_percent_de(first.get('overall_precision'))} · "
            f"Recall {_percent_de(first.get('overall_recall'))}"
        )
    else:
        backtest_hint = "keine Backtest-Ergebnisse"

    gap_count = len(document.get("gaps", []))
    if gap_count == 0:
        gaps_hint = "keine Lücken ausgewiesen"
    elif gap_count == 1:
        gaps_hint = "1 Lücke ausgewiesen"
    else:
        gaps_hint = f"{gap_count} Lücken ausgewiesen"

    ki = document["ki_schulden"]
    sizes = ki["sizes"]
    unavailable = sum(1 for size in sizes.values() if not size["available"])
    if unavailable:
        availability = f"{unavailable} von {len(sizes)} Größen nicht verfügbar"
    else:
        availability = "alle Größen verfügbar"

    return {
        "backtest": backtest_hint,
        "falsifikation": backtest["falsification"]["summary_de"],
        "datenbasis": gaps_hint,
        "ki-schulden": f"Gewicht {ki['weight_display_de']} · {availability}",
        "methodik": (
            "Gewichte thesenfest dokumentiert, nie am Backtest kalibriert — "
            f"Schulden-/Kreditfamilie {methodik['debt_family_weight']} · "
            f"Yield Curve {methodik['confirmation_weight']} als Bestätigung"
        ),
    }


def _render_html(
    document: Mapping[str, Any],
    methodik: Mapping[str, Any],
    limitations: Sequence[str],
) -> str:
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=True,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    return environment.get_template("dashboard.html.j2").render(
        as_of=document["generated_at"],
        mode=document["mode"],
        methodik=methodik,
        ki_schulden=document["ki_schulden"],
        ki_gap=_ki_gap_view(document["ki_schulden"], document.get("gaps", [])),
        hints=_collapsible_hints(document, methodik),
        bubble_board=document.get("bubble_board"),
        board_text=config,
        limitations=tuple(limitations),
    )


def render_dashboard(
    cache_dir: Path,
    as_of: date,
    out_dir: Path,
    *,
    gaps: Sequence[source_ladder.Gap] = (),
    mode: str = "offline",
) -> RenderResult:
    """Dashboard + Daten-JSON aus dem Cache erzeugen (kein Netz, kein Wanduhr-Stempel)."""

    document, limitations = build_document(cache_dir, as_of, gaps=gaps, mode=mode)
    html = _render_html(document, _methodik_context(), limitations)

    data_dir = out_dir / DATA_DIR_NAME
    data_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / DASHBOARD_NAME
    index_path = out_dir / INDEX_NAME
    json_path = data_dir / DATA_NAME
    html_path.write_text(html, encoding="utf-8", newline="\n")
    shutil.copyfile(html_path, index_path)
    json_path.write_text(
        json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return RenderResult(
        html_path=html_path,
        index_path=index_path,
        json_path=json_path,
        document=document,
    )


__all__ = [
    "DASHBOARD_NAME",
    "DATA_NAME",
    "INDEX_NAME",
    "RenderResult",
    "build_document",
    "render_dashboard",
]
