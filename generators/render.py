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
            return config.SOURCE_FRED_REST if series.source == config.FRED else config.SOURCE_YAHOO
    return "unbekannt"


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
    return {
        "key": reading.key,
        "title_de": reading.title_de,
        "family": reading.family,
        "weight": reading.weight,
        "available": reading.available,
        "signal": reading.signal,
        "value": reading.value if reading.value is None else _rounded(reading.value),
        "change_3y": reading.change_3y
        if reading.change_3y is None
        else _rounded(reading.change_3y),
        "change_5y": reading.change_5y
        if reading.change_5y is None
        else _rounded(reading.change_5y),
        "note_de": reading.note_de,
        "source": _source_label(entries, series_ids),
        "data_stand": data_stand.isoformat() if data_stand is not None else None,
        "history": _history_view(history, reading.key),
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
        },
        "indicators": [
            _indicator_view(reading, history, country, entries, cache_dir, as_of)
            for reading in report.indicators
        ],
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
        if spec.key == config.KEY_BANK_INDEX:
            # D-17: Beobachtung ohne dokumentierte Schwelle ergibt KEINE (leere)
            # Signalreihe; bank_failures behält seine Zeile (D-10-Kennzahlschwelle).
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
        "countries": [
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
        ],
        "backtest": backtest_document,
        "ki_schulden": ai_debt.build_ki_schulden(
            cache_dir,
            as_of,
            deals_path=config.CURATED_DEALS_PATH,
        ),
    }
    return document, limitations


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
