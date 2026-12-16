"""SEC-EDGAR-companyfacts-Abruf für den KI-Korb (design.md D-16, FR-020).

Keyless mit deklariertem User-Agent (SEC Fair-Access), genau ein GET je Firma und
Kaltlauf; die Tag-Auflösung passiert lokal in diesem einen Dokument (keine
Zusatzrequests). Der Parser filtert Formen 10-Q/10-K(/A), verwirft 8-K- und
TTM-Spans, bevorzugt diskrete frame-Quartale (``CYxxxxQn``), de-kumuliert
fiscal-YTD-Spans inklusive Q4 = FY − 9-M-YTD und nimmt bei Duplikaten derselben
Spanne den spätesten ``filed``-Stand. Bestandswerte (Schulden, Cash) sind
Instant-Fakten (``…QnI``). Jede Ausnahme wird ``SourceUnavailable`` und überlässt
die Degradation der Source-Ladder (D-04, NFR-004).
"""

from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from typing import Any

from core import cache, config
from core.fetch_fred import HttpResponse, SourceUnavailable, Transport

ALLOWED_FORMS = frozenset({"10-Q", "10-K", "10-Q/A", "10-K/A"})
_QUARTER_FRAME = re.compile(r"^CY\d{4}Q[1-4]$")
_INSTANT_FRAME = re.compile(r"^CY\d{4}Q[1-4]I$")


@dataclass(frozen=True)
class _Fact:
    start: date | None
    end: date
    value: float
    filed: date
    frame: str


def companyfacts_url(cik: int) -> str:
    """Die eine companyfacts-URL mit 10-stelliger CIK (D-16)."""

    return f"{config.SEC_COMPANYFACTS_BASE}/CIK{cik:010d}.json"


def sec_http_get(url: str, timeout: float) -> HttpResponse:
    """Default-SEC-Transport: deklarierter User-Agent mit Kontakt, ein GET."""

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": config.SEC_USER_AGENT,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return HttpResponse(int(response.status), body)
    except urllib.error.HTTPError as error:
        raise SourceUnavailable(f"HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SourceUnavailable(f"HTTP request failed ({error.__class__.__name__})") from error


def fetch_companyfacts(
    firm: config.BasketFirm,
    *,
    transport: Transport = sec_http_get,
    timeout: float = config.SEC_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Das eine companyfacts-Dokument einer Firma abrufen und JSON parse-n."""

    url = companyfacts_url(firm.cik)
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"SEC {firm.name}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"SEC {firm.name}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"SEC {firm.name}: HTTP {response.status}")
    try:
        document: Any = json.loads(response.body)
    except json.JSONDecodeError as error:
        raise SourceUnavailable(f"SEC {firm.name}: ungültiges JSON") from error
    if not isinstance(document, dict) or not isinstance(document.get("facts"), dict):
        raise SourceUnavailable(f"SEC {firm.name}: Antwort ohne facts")
    return document


def _parse_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _usd_facts(document: Any, tag: str) -> list[Any]:
    if not isinstance(document, dict):
        return []
    facts = document.get("facts")
    if not isinstance(facts, dict):
        return []
    taxonomy = facts.get("us-gaap")
    if not isinstance(taxonomy, dict):
        return []
    tag_doc = taxonomy.get(tag)
    if not isinstance(tag_doc, dict):
        return []
    units = tag_doc.get("units")
    if not isinstance(units, dict):
        return []
    rows = units.get("USD")
    return rows if isinstance(rows, list) else []


def _filtered_facts(document: Any, tag: str) -> list[_Fact]:
    """USD-Fakten mit erlaubter Form und gültigem Wert; Duplikate werden später gelöst."""

    facts: list[_Fact] = []
    for row in _usd_facts(document, tag):
        if not isinstance(row, dict):
            continue
        form = row.get("form")
        if form not in ALLOWED_FORMS:
            continue
        raw_value = row.get("val")
        if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
            continue
        value = float(raw_value)
        if not math.isfinite(value):
            continue
        end = _parse_date(row.get("end"))
        if end is None:
            continue
        raw_start = row.get("start")
        start = _parse_date(raw_start) if raw_start is not None else None
        if raw_start is not None and start is None:
            continue
        if start is not None and end < start:
            continue
        filed = _parse_date(row.get("filed")) or date.min
        frame = row.get("frame")
        facts.append(
            _Fact(
                start=start,
                end=end,
                value=value,
                filed=filed,
                frame=frame if isinstance(frame, str) else "",
            )
        )
    return facts


def _latest_by_span(facts: list[_Fact]) -> list[_Fact]:
    """Duplikate gleicher Spanne (start, end): späteste ``filed``-Datei gewinnt."""

    by_span: dict[tuple[date | None, date], _Fact] = {}
    for fact in facts:
        key = (fact.start, fact.end)
        current = by_span.get(key)
        if current is None or fact.filed >= current.filed:
            by_span[key] = fact
    return [by_span[key] for key in sorted(by_span, key=lambda item: (item[1], item[0] or item[1]))]


def _fiscal_year_end(end: date, firm: config.BasketFirm) -> date:
    candidate = date(end.year, firm.fye_month, firm.fye_day)
    if candidate < end:
        candidate = date(end.year + 1, firm.fye_month, firm.fye_day)
    return candidate


def _fiscal_year_start(fy_end: date, firm: config.BasketFirm) -> date:
    previous_end = date(fy_end.year - 1, firm.fye_month, firm.fye_day)
    return date.fromordinal(previous_end.toordinal() + 1)


def _fiscal_quarter_index(start: date, end: date, fy_start: date) -> int | None:
    """Quarter 1..4 einer YTD-Spanne; unplausible TTM-/Monatsspannen -> ``None``."""

    if abs((start - fy_start).days) > config.SEC_YTD_START_TOLERANCE_DAYS:
        return None
    months = (end - fy_start).days / config.SEC_YTD_DAYS_PER_MONTH
    quarter = round(months / config.SEC_QUARTER_MONTHS)
    if quarter < 1 or quarter > 4:
        return None
    if abs(months - quarter * config.SEC_QUARTER_MONTHS) > config.SEC_YTD_MONTHS_TOLERANCE:
        return None
    return quarter


def _parse_flow_tag(document: Any, tag: str, firm: config.BasketFirm) -> list[cache.Observation]:
    facts = [fact for fact in _filtered_facts(document, tag) if fact.start is not None]
    facts = _latest_by_span(facts)
    if not facts:
        return []

    discrete = [
        fact
        for fact in facts
        if _QUARTER_FRAME.match(fact.frame)
        and fact.start is not None
        and config.SEC_DISCRETE_QUARTER_MIN_DAYS
        <= (fact.end - fact.start).days
        <= config.SEC_DISCRETE_QUARTER_MAX_DAYS
    ]
    if discrete:
        by_end: dict[date, _Fact] = {}
        for fact in discrete:
            current = by_end.get(fact.end)
            if current is None or fact.filed >= current.filed:
                by_end[fact.end] = fact
        return [cache.Observation(day, by_end[day].value) for day in sorted(by_end)]

    # YTD-De-Kumulation: nur Spans, die am Geschäftsjahresanfang beginnen.
    by_fiscal_year: dict[date, dict[int, tuple[date, float, date]]] = {}
    for fact in facts:
        assert fact.start is not None
        fy_end = _fiscal_year_end(fact.end, firm)
        fy_start = _fiscal_year_start(fy_end, firm)
        quarter = _fiscal_quarter_index(fact.start, fact.end, fy_start)
        if quarter is None:
            continue
        slots = by_fiscal_year.setdefault(fy_end, {})
        current = slots.get(quarter)
        if current is None or fact.filed >= current[2]:
            slots[quarter] = (fact.end, fact.value, fact.filed)

    observations: list[cache.Observation] = []
    for fy_end in sorted(by_fiscal_year):
        slots = by_fiscal_year[fy_end]
        if 1 not in slots:
            continue
        observations.append(cache.Observation(slots[1][0], slots[1][1]))
        previous = slots[1][1]
        for quarter in (2, 3, 4):
            if quarter not in slots:
                break
            end, value, _filed = slots[quarter]
            observations.append(cache.Observation(end, value - previous))
            previous = value
    return sorted(observations, key=lambda observation: observation.date)


def _parse_instant_tag(document: Any, tag: str) -> list[cache.Observation]:
    facts = [fact for fact in _filtered_facts(document, tag) if fact.start is None]
    by_date: dict[date, _Fact] = {}
    for fact in facts:
        current = by_date.get(fact.end)
        if current is None:
            by_date[fact.end] = fact
        else:
            # Späteste filed-Datei gewinnt; bei Gleichstand der Instant-Frame.
            if (fact.filed, bool(_INSTANT_FRAME.match(fact.frame))) >= (
                current.filed,
                bool(_INSTANT_FRAME.match(current.frame)),
            ):
                by_date[fact.end] = fact
    return [cache.Observation(day, by_date[day].value) for day in sorted(by_date)]


def _resolve_tag(
    document: Any,
    candidates: tuple[str, ...],
    parser: Any,
) -> list[cache.Observation]:
    for tag in candidates:
        observations = parser(document, tag)
        if observations:
            return observations
    return []


def parse_companyfacts(
    document: dict[str, Any], firm: config.BasketFirm
) -> dict[str, list[cache.Observation]]:
    """Alle vier Korb-Größen aus einem companyfacts-Dokument lösen (lokal, rein)."""

    result: dict[str, list[cache.Observation]] = {}
    for metric in config.AI_METRICS:
        candidates = firm.tags_for(metric)
        if metric in (config.METRIC_CAPEX, config.METRIC_OCF):
            observations = _resolve_tag(
                document,
                candidates,
                lambda doc, tag: _parse_flow_tag(doc, tag, firm),
            )
        else:
            observations = _resolve_tag(document, candidates, _parse_instant_tag)
        result[metric] = observations
    return result


def fetch_firm_metrics(
    firm: config.BasketFirm,
    *,
    transport: Transport = sec_http_get,
    timeout: float = config.SEC_TIMEOUT_SECONDS,
) -> dict[str, list[cache.Observation]]:
    """Genau ein GET je Firma; Tag-Auflösung rein im geparsten Dokument (Budget-Pin)."""

    document = fetch_companyfacts(firm, transport=transport, timeout=timeout)
    return parse_companyfacts(document, firm)


__all__ = [
    "ALLOWED_FORMS",
    "companyfacts_url",
    "fetch_companyfacts",
    "fetch_firm_metrics",
    "parse_companyfacts",
    "sec_http_get",
]
