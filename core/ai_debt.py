"""KI-Schulden: Korb-Ableitungen (design.md D-16, FR-028).

Reine Funktionen über der Cache-Grenze — nie Netz, nie Shipped-Data-Assertions.
Fehlende Reihen erscheinen als „nicht verfügbar" statt als Ausnahme (FR-004).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

from core import cache, config

# --- Korb-Ableitungen und Dashboard-Dokumentteil (D-16, § 7a, § 9) -----------


def _normalise(value: float) -> float:
    rounded = round(value, 6)
    return 0.0 if rounded == 0.0 else rounded


def _display_number(value: int | float | str) -> str:
    if isinstance(value, str):
        return value
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        text = "0"
    return text.replace(".", ",")


def _quarter_key(day: date) -> str:
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"


def _calendar_quarter_ordinal(day: date) -> int:
    return day.year * 4 + (day.month - 1) // 3


def _read_metric(
    cache_dir: Path, firm: config.BasketFirm, metric: str, as_of: date
) -> dict[date, float]:
    observations = cache.read_series_csv(
        cache.series_path(cache_dir, config.ai_series_id(firm, metric))
    )
    return {
        observation.date: observation.value
        for observation in observations
        if observation.date <= as_of
    }


def _metric_source(
    entries: Mapping[str, Mapping[str, Any]],
    firm: config.BasketFirm,
    metric: str,
) -> str:
    entry = entries.get(config.ai_series_id(firm, metric))
    source = entry.get("source") if entry is not None else None
    return source if isinstance(source, str) and source else config.SOURCE_SEC


def _join_sources(sources: Iterable[str]) -> str:
    unique = sorted(set(sources))
    return " / ".join(unique) if unique else config.SOURCE_SEC


def _source_metrics(key: str) -> tuple[str, ...]:
    if key == config.AI_DEBT_GAP_KEY:
        return (config.METRIC_CAPEX, config.METRIC_OCF)
    if key == config.AI_DEBT_NET_DEBT_KEY:
        return (config.METRIC_DEBT, config.METRIC_CASH)
    return (config.METRIC_DEBT,)


def _derived_items(
    key: str,
    cache_dir: Path,
    firm: config.BasketFirm,
    as_of: date,
) -> list[tuple[date, float | str]] | None:
    if key == config.AI_DEBT_GAP_KEY:
        capex = _read_metric(cache_dir, firm, config.METRIC_CAPEX, as_of)
        ocf = _read_metric(cache_dir, firm, config.METRIC_OCF, as_of)
        if not capex or not ocf:
            return None
        dates = sorted(set(capex) & set(ocf))
        return [(day, _normalise(capex[day] - ocf[day])) for day in dates] or None
    if key == config.AI_DEBT_NET_DEBT_KEY:
        debt = _read_metric(cache_dir, firm, config.METRIC_DEBT, as_of)
        cash = _read_metric(cache_dir, firm, config.METRIC_CASH, as_of)
        if not debt or not cash:
            return None
        dates = sorted(set(debt) & set(cash))
        return [(day, _normalise(debt[day] - cash[day])) for day in dates] or None
    if key == config.AI_DEBT_EMISSIONS_KEY:
        debt = _read_metric(cache_dir, firm, config.METRIC_DEBT, as_of)
        if not debt:
            return None
        dates = sorted(debt)
        items: list[tuple[date, float | str]] = [(dates[0], config.AI_DEBT_UNAVAILABLE_QUARTER_DE)]
        for previous_day, day in zip(dates, dates[1:], strict=False):
            if _calendar_quarter_ordinal(day) != _calendar_quarter_ordinal(previous_day) + 1:
                # FR-004: Lücke im Quartalsraster nie als Zwei-Quartals-Veränderung verbuchen.
                items.append((day, config.AI_DEBT_UNAVAILABLE_QUARTER_DE))
                continue
            items.append((day, _normalise(debt[day] - debt[previous_day])))
        return items
    raise KeyError(key)


def _gap_bridge(
    cache_dir: Path,
    firms: tuple[config.BasketFirm, ...],
    as_of: date,
) -> list[dict[str, Any]]:
    """Brücke Capex − operativer Cashflow = Finanzierungslücke je Firma (letztes Quartal)."""

    rows: list[dict[str, Any]] = []
    for firm in firms:
        capex = _read_metric(cache_dir, firm, config.METRIC_CAPEX, as_of)
        ocf = _read_metric(cache_dir, firm, config.METRIC_OCF, as_of)
        common = sorted(set(capex) & set(ocf))
        if not common:
            rows.append(
                {
                    "firm": firm.name,
                    "available": False,
                    "quarter": config.AI_DEBT_UNAVAILABLE_DE,
                    "capex_display_de": config.AI_DEBT_UNAVAILABLE_DE,
                    "ocf_display_de": config.AI_DEBT_UNAVAILABLE_DE,
                    "gap_display_de": config.AI_DEBT_UNAVAILABLE_DE,
                }
            )
            continue
        day = common[-1]
        gap = capex[day] - ocf[day]
        rows.append(
            {
                "firm": firm.name,
                "available": True,
                "quarter": _quarter_key(day),
                "capex_display_de": _display_number(capex[day]),
                "ocf_display_de": _display_number(ocf[day]),
                "gap_display_de": _display_number(_normalise(gap)),
            }
        )
    return rows


def _size_section(
    key: str,
    cache_dir: Path,
    firms: tuple[config.BasketFirm, ...],
    as_of: date,
    *,
    title_de: str,
    definition_de: str,
    source_de: str,
) -> dict[str, Any]:
    firm_views: dict[str, dict[str, Any]] = {}
    quarter_entries: dict[str, list[tuple[str, float | str, str, str]]] = {}
    entries_meta = cache.read_series_entries(cache_dir)
    source_metrics = _source_metrics(key)
    for firm in firms:
        items = _derived_items(key, cache_dir, firm, as_of)
        if items and len(items) > config.AI_DEBT_HISTORY_QUARTERS:
            items = items[-config.AI_DEBT_HISTORY_QUARTERS :]
        if not items:
            firm_views[firm.name] = {
                "available": False,
                "quarters": config.AI_DEBT_UNAVAILABLE_DE,
            }
            continue
        firm_source = _join_sources(
            _metric_source(entries_meta, firm, metric) for metric in source_metrics
        )
        quarters: list[dict[str, Any]] = []
        for day, raw_value in items:
            quarter = _quarter_key(day)
            quarters.append({"quarter": quarter, "value": raw_value})
            quarter_entries.setdefault(quarter, []).append(
                (firm.name, raw_value, day.isoformat(), firm_source)
            )
        firm_views[firm.name] = {
            "available": True,
            "source": firm_source,
            "quarters": quarters,
        }

    ordered_names = sorted(firm.name for firm in firms)
    unavailable_firms = sorted(name for name in ordered_names if not firm_views[name]["available"])
    available_any = len(unavailable_firms) < len(ordered_names)
    aggregate: list[dict[str, Any]] | str
    if not available_any:
        aggregate = config.AI_DEBT_UNAVAILABLE_DE
    else:
        aggregate_rows: list[dict[str, Any]] = []
        for quarter in sorted(quarter_entries):
            entries = quarter_entries[quarter]
            numeric = [
                (name, value, stand)
                for name, value, stand, _source in entries
                if isinstance(value, (int, float)) and not isinstance(value, bool)
            ]
            present_names = {name for name, _value, _stand, _source in entries}
            missing_quarter = [name for name in ordered_names if name not in present_names]
            if numeric:
                total = _normalise(sum(float(value) for _n, value, _s in numeric))
                aggregate_value: float | str = total
                data_stand = max(stand for _n, _v, stand, _source in entries)
            else:
                aggregate_value = config.AI_DEBT_UNAVAILABLE_QUARTER_DE
                data_stand = max(stand for _n, _v, stand, _source in entries)
            aggregate_rows.append(
                {
                    "quarter": quarter,
                    "value": aggregate_value,
                    "value_display_de": _display_number(aggregate_value),
                    "data_stand": data_stand,
                    "source": _join_sources(source for _n, _v, _s, source in entries),
                    "missing_firms": missing_quarter,
                    "bar_width_percent": 0.0,
                    "bar_negative": False,
                }
            )
        numeric_values = [
            abs(float(row["value"]))
            for row in aggregate_rows
            if isinstance(row["value"], (int, float)) and not isinstance(row["value"], bool)
        ]
        max_abs = max(numeric_values) if numeric_values else 0.0
        if max_abs > 0.0:
            for row in aggregate_rows:
                raw_value = row["value"]
                if isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
                    row["bar_width_percent"] = round(abs(float(raw_value)) / max_abs * 100.0, 1)
                    row["bar_negative"] = float(raw_value) < 0.0
        aggregate = aggregate_rows

    bridge = _gap_bridge(cache_dir, firms, as_of) if key == config.AI_DEBT_GAP_KEY else []
    return {
        "key": key,
        "title_de": title_de,
        "definition_de": definition_de,
        "source_de": source_de,
        "unit_de": "USD",
        "available": available_any,
        "missing_firms": unavailable_firms,
        "aggregate": aggregate,
        "firms": firm_views,
        "bridge": bridge,
    }


def _sparkline_points(values: list[float], width: float = 300.0, height: float = 40.0) -> str:
    if not values:
        return ""
    if len(values) == 1:
        return f"2,{height / 2:.1f} {width - 2},{height / 2:.1f}"
    minimum = min(values)
    maximum = max(values)
    if maximum == minimum:
        maximum = minimum + 1.0
    points: list[str] = []
    for index, value in enumerate(values):
        x = 2.0 + index / (len(values) - 1) * (width - 4.0)
        y = height - 2.0 - (value - minimum) / (maximum - minimum) * (height - 4.0)
        points.append(f"{x:.1f},{y:.1f}")
    return " ".join(points)


def _spreads_section(cache_dir: Path, as_of: date) -> dict[str, Any]:
    entries = cache.read_series_entries(cache_dir)
    series_views: dict[str, dict[str, Any]] = {}
    for series_id in config.AI_DEBT_SPREADS_IDS:
        series = config.SERIES_BY_ID.get(series_id)
        title_de = series.title if series is not None else series_id
        meta_entry = entries.get(series_id)
        source = config.SOURCE_FRED_REST
        if meta_entry is not None and isinstance(meta_entry.get("source"), str):
            source = str(meta_entry["source"])
        observations = [
            observation
            for observation in cache.read_series_csv(cache.series_path(cache_dir, series_id))
            if observation.date <= as_of
        ]
        if not observations:
            series_views[series_id] = {
                "series_id": series_id,
                "title_de": title_de,
                "available": False,
                "value": config.AI_DEBT_UNAVAILABLE_DE,
                "value_display_de": config.AI_DEBT_UNAVAILABLE_DE,
                "data_stand": config.AI_DEBT_UNAVAILABLE_DE,
                "source": source,
                "unit_de": "%",
                "history": [],
                "sparkline_points": "",
            }
            continue
        latest = observations[-1]
        value = _normalise(latest.value)
        history = [
            [observation.date.isoformat(), _normalise(observation.value)]
            for observation in observations
        ]
        series_views[series_id] = {
            "series_id": series_id,
            "title_de": title_de,
            "available": True,
            "value": value,
            "value_display_de": _display_number(value),
            "data_stand": latest.date.isoformat(),
            "source": source,
            "unit_de": "%",
            "history": history,
            "sparkline_points": _sparkline_points([float(point[1]) for point in history]),
        }
    return {
        "title_de": config.AI_DEBT_SPREADS_TITLE_DE,
        "definition_de": config.AI_DEBT_SPREADS_DEFINITION_DE,
        "source_de": config.AI_DEBT_SPREADS_SOURCE_DE,
        "note_de": config.AI_DEBT_SPREAD_NOTE_DE,
        "series": series_views,
    }


def build_ki_schulden(
    cache_dir: Path,
    as_of: date,
) -> dict[str, Any]:
    """Den deterministischen ``ki_schulden``-Dokumentteil aus dem Cache bilden."""

    firms = config.AI_BASKET
    size_specs = (
        (
            config.AI_DEBT_GAP_KEY,
            config.AI_DEBT_GAP_TITLE_DE,
            config.AI_DEBT_GAP_DEFINITION_DE,
            config.AI_DEBT_GAP_SOURCE_DE,
        ),
        (
            config.AI_DEBT_NET_DEBT_KEY,
            config.AI_DEBT_NET_DEBT_TITLE_DE,
            config.AI_DEBT_NET_DEBT_DEFINITION_DE,
            config.AI_DEBT_NET_DEBT_SOURCE_DE,
        ),
        (
            config.AI_DEBT_EMISSIONS_KEY,
            config.AI_DEBT_EMISSIONS_TITLE_DE,
            config.AI_DEBT_EMISSIONS_DEFINITION_DE,
            config.AI_DEBT_EMISSIONS_SOURCE_DE,
        ),
    )
    sizes = {
        key: _size_section(
            key,
            cache_dir,
            firms,
            as_of,
            title_de=title,
            definition_de=definition,
            source_de=source,
        )
        for key, title, definition, source in size_specs
    }
    notes = [
        config.AI_DEBT_SPREAD_NOTE_DE,
        config.AI_DEBT_COREWEAVE_NOTE_DE,
        config.AI_DEBT_FISCAL_NOTE_DE,
        config.AI_DEBT_LIMITATION_NOTE_DE,
        config.AI_DEBT_HISTORY_NOTE_DE,
    ]
    weight = 0.0
    return {
        "title_de": config.AI_DEBT_SECTION_TITLE_DE,
        "unavailable_de": config.AI_DEBT_UNAVAILABLE_DE,
        "weight": weight,
        "weight_display_de": f"{weight:.2f}".replace(".", ","),
        "demarcation_note_de": config.AI_DEBT_DEMARCATION_NOTE_DE,
        "notes": notes,
        "sizes": sizes,
        "spreads": _spreads_section(cache_dir, as_of),
        "gap_bridge_title_de": config.AI_DEBT_GAP_BRIDGE_TITLE_DE,
    }


__all__ = [
    "build_ki_schulden",
]
