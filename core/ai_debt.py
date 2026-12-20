"""KI-Schulden: kuratierte Dealliste und Korb-Ableitungen (design.md D-16, FR-020).

Reine Funktionen über der Cache-Grenze und der operator-gepflegten Dealliste — nie
Netz, nie Shipped-Data-Assertions. Die Dealliste wird validiert, nicht gerettet:
ungültige Einträge werden übersprungen und zeilenbezogen gemeldet, eine fehlende
oder kaputte Datei erscheint als „nicht verfügbar" statt als Ausnahme (FR-004).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from core import cache, config

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class DealEntry:
    """Ein validierter Eintrag der kuratierten KI-Dealliste."""

    emittent: str
    betrag_usd: int | float
    datum: str
    quelle: str


@dataclass(frozen=True)
class DealsResult:
    """Ergebnis des Deallisten-Loaders (für Dashboard und Tests konsumierbar)."""

    available: bool
    entries: tuple[DealEntry, ...]
    messages: tuple[str, ...]


def load_deals(path: Path | None = None) -> DealsResult:
    """Die operator-gepflegte Dealliste laden und jeden Eintrag streng validieren.

    Fehlende Datei oder strukturell kaputtes JSON -> ``available=False`` mit
    Lücken-Meldung; ungültige Einzeleinträge werden übersprungen und gemeldet.
    """

    source_path = config.CURATED_DEALS_PATH if path is None else path
    prefix = f"Kuratierte KI-Dealliste ({source_path})"
    if not source_path.is_file():
        return DealsResult(False, (), (f"{prefix}: nicht verfügbar (Datei fehlt)",))
    try:
        raw_text = source_path.read_text(encoding="utf-8")
    except OSError as error:
        return DealsResult(
            False,
            (),
            (f"{prefix}: nicht verfügbar (Datei nicht lesbar: {error.__class__.__name__})",),
        )
    try:
        document: Any = json.loads(raw_text)
    except json.JSONDecodeError as error:
        return DealsResult(
            False,
            (),
            (f"{prefix}: nicht verfügbar (ungültiges JSON: {error.msg})",),
        )
    if not isinstance(document, list):
        return DealsResult(
            False,
            (),
            (f"{prefix}: nicht verfügbar (Top-Level muss eine Liste sein)",),
        )

    entries: list[DealEntry] = []
    messages: list[str] = []
    for index, item in enumerate(document, start=1):
        if not isinstance(item, dict):
            messages.append(f"Eintrag {index}: ungültig (kein Objekt) — übersprungen")
            continue
        emittent = item.get("emittent")
        betrag = item.get("betrag_usd")
        datum = item.get("datum")
        quelle = item.get("quelle")

        reason: str | None = None
        if not isinstance(emittent, str) or not emittent.strip():
            reason = "emittent fehlt"
        elif (
            isinstance(betrag, bool)
            or not isinstance(betrag, (int, float))
            or not math.isfinite(float(betrag))
            or float(betrag) <= 0
        ):
            reason = "betrag_usd ist keine positive Zahl"
        elif not isinstance(datum, str) or not _ISO_DATE.match(datum):
            reason = "datum ist kein ISO-8601-Datum (JJJJ-MM-TT)"
        else:
            try:
                date.fromisoformat(datum)
            except ValueError:
                reason = "datum ist kein gültiges ISO-8601-Datum"
        if reason is None and (not isinstance(quelle, str) or not quelle.strip()):
            reason = "quelle fehlt"
        if reason is not None:
            messages.append(f"Eintrag {index}: ungültig ({reason}) — übersprungen")
            continue
        assert isinstance(emittent, str)
        assert isinstance(betrag, (int, float)) and not isinstance(betrag, bool)
        assert isinstance(datum, str)
        assert isinstance(quelle, str)
        entries.append(DealEntry(emittent=emittent, betrag_usd=betrag, datum=datum, quelle=quelle))
    return DealsResult(True, tuple(entries), tuple(messages))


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


def _format_usd(value: int | float) -> str:
    """Beträge in Mrd./Mio. USD statt langen Ziffernreihen (Lesbarkeit)."""

    amount = float(value)
    if abs(amount) >= 1_000_000_000:
        return f"{amount / 1_000_000_000:.1f}".replace(".", ",") + " Mrd. USD"
    if abs(amount) >= 1_000_000:
        return f"{amount / 1_000_000:.1f}".replace(".", ",") + " Mio. USD"
    if amount.is_integer():
        text = f"{int(amount):,}".replace(",", ".")
    else:
        text = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{text} USD"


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
            quarters.append(
                {
                    "quarter": quarter,
                    "value": raw_value,
                    "value_display_de": _display_number(raw_value),
                    "data_stand": day.isoformat(),
                    "source": firm_source,
                }
            )
            quarter_entries.setdefault(quarter, []).append(
                (firm.name, raw_value, day.isoformat(), firm_source)
            )
        firm_views[firm.name] = {"available": True, "quarters": quarters}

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


def _deals_section(path: Path | None) -> dict[str, Any]:
    result = load_deals(path)
    entries = [
        {
            "emittent": entry.emittent,
            "betrag_usd": entry.betrag_usd,
            "betrag_display_de": _format_usd(entry.betrag_usd),
            "datum": entry.datum,
            "quelle": entry.quelle,
        }
        for entry in result.entries
    ]
    if not result.available:
        status = config.AI_DEBT_UNAVAILABLE_DE
    elif not entries:
        status = "leer"
    else:
        status = "verfügbar"

    by_issuer_totals: dict[str, int | float] = {}
    for entry in result.entries:
        by_issuer_totals[entry.emittent] = (
            by_issuer_totals.get(entry.emittent, 0) + entry.betrag_usd
        )
    issuer_max = max(by_issuer_totals.values()) if by_issuer_totals else 0
    by_issuer = [
        {
            "emittent": emittent,
            "total_usd": total,
            "total_display_de": _format_usd(total),
            "count": sum(1 for entry in result.entries if entry.emittent == emittent),
            "bar_width_percent": round(float(total) / float(issuer_max) * 100.0, 1)
            if issuer_max
            else 0.0,
        }
        for emittent, total in sorted(
            by_issuer_totals.items(), key=lambda item: (-float(item[1]), item[0])
        )
    ]

    ordered_entries = sorted(result.entries, key=lambda entry: (entry.datum, entry.emittent))
    cumulative = 0.0
    timeline_raw: list[dict[str, Any]] = []
    for entry in ordered_entries:
        cumulative += float(entry.betrag_usd)
        timeline_raw.append(
            {
                "datum": entry.datum,
                "emittent": entry.emittent,
                "betrag_usd": entry.betrag_usd,
                "betrag_display_de": _format_usd(entry.betrag_usd),
                "cumulative_usd": _normalise(cumulative),
                "cumulative_display_de": _format_usd(cumulative),
            }
        )
    timeline_max = max((row["cumulative_usd"] for row in timeline_raw), default=0.0)
    timeline = [
        {
            **row,
            "bar_width_percent": round(
                float(row["cumulative_usd"]) / float(timeline_max) * 100.0, 1
            )
            if timeline_max
            else 0.0,
        }
        for row in timeline_raw
    ]

    total_usd = sum(float(entry.betrag_usd) for entry in result.entries)
    if not result.available:
        total_display_de = config.AI_DEBT_UNAVAILABLE_DE
    elif not entries:
        total_display_de = _format_usd(0)
    else:
        total_display_de = _format_usd(total_usd)
    return {
        "title_de": config.AI_DEBT_DEALS_TITLE_DE,
        "label_de": config.AI_DEBT_CURATED_LABEL_DE,
        "source_de": config.AI_DEBT_DEALS_SOURCE_DE,
        "incomplete_note_de": config.AI_DEBT_DEALS_INCOMPLETE_NOTE_DE,
        "total_title_de": config.AI_DEBT_DEALS_TOTAL_TITLE_DE,
        "timeline_title_de": config.AI_DEBT_DEALS_TIMELINE_TITLE_DE,
        "available": result.available,
        "status_de": status,
        "entries": entries,
        "total_usd": _normalise(total_usd),
        "total_display_de": total_display_de,
        "by_issuer": by_issuer,
        "timeline": timeline,
        "messages": list(result.messages),
    }


def build_ki_schulden(
    cache_dir: Path,
    as_of: date,
    *,
    deals_path: Path | None = None,
) -> dict[str, Any]:
    """Den deterministischen ``ki_schulden``-Dokumentteil aus Cache + Dealliste bilden."""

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
    ]
    weight = 0.0
    resolved_deals_path = config.CURATED_DEALS_PATH if deals_path is None else deals_path
    return {
        "title_de": config.AI_DEBT_SECTION_TITLE_DE,
        "unavailable_de": config.AI_DEBT_UNAVAILABLE_DE,
        "weight": weight,
        "weight_display_de": f"{weight:.2f}".replace(".", ","),
        "demarcation_note_de": config.AI_DEBT_DEMARCATION_NOTE_DE,
        "curated_label_de": config.AI_DEBT_CURATED_LABEL_DE,
        "notes": notes,
        "sizes": sizes,
        "spreads": _spreads_section(cache_dir, as_of),
        "deals": _deals_section(resolved_deals_path),
        "gap_bridge_title_de": config.AI_DEBT_GAP_BRIDGE_TITLE_DE,
    }


__all__ = [
    "DealEntry",
    "DealsResult",
    "build_ki_schulden",
    "load_deals",
]
