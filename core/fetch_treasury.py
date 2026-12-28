"""Treasury-Fiscal-Data-Abruf (design.md D-18, FR-028–FR-030): keyless, JSON-API,
injizierbarer Transport.

Der Abruf holt nur das rollierende Fenster bis ``as_of`` (die API ist bei
Fensterabfragen über mehr als ein Jahr langsam/timeout-gefährdet): monatliche
Zinsausgaben der letzten ~14 Monate für die 12-Monats-Summe und den täglichen
Gesamtschuldenstand der letzten 45 Tage für den effektiven Zins. Jede Abweisung
wird ``SourceUnavailable`` und überlässt die Entscheidung der Source-Ladder.
"""

from __future__ import annotations

import json
import math
import urllib.parse
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from core import cache, config
from core.fetch_fred import SourceUnavailable, Transport, http_get


def _treasury_url(endpoint: str, parameters: Mapping[str, str]) -> str:
    query = urllib.parse.urlencode(parameters)
    return f"{config.TREASURY_API_BASE}{endpoint}?{query}"


def interest_expense_url(as_of: date) -> str:
    """Die eine GET-URL der monatlichen Zinsausgaben (rollierendes Fenster bis as_of)."""

    start = as_of - timedelta(days=config.TREASURY_FETCH_WINDOW_DAYS)
    filters = ",".join(
        (
            f"record_date:gte:{start.isoformat()}",
            f"record_date:lte:{as_of.isoformat()}",
            f"expense_catg_desc:eq:{config.TREASURY_INTEREST_CATEGORY}",
        )
    )
    return _treasury_url(
        config.TREASURY_INTEREST_ENDPOINT,
        {
            "filter": filters,
            "fields": "record_date,expense_type_desc,month_expense_amt",
            "sort": "record_date",
            "page[size]": str(config.TREASURY_PAGE_SIZE),
        },
    )


def _debt_url(as_of: date, field: str) -> str:
    start = as_of - timedelta(days=config.TREASURY_DEBT_FETCH_WINDOW_DAYS)
    filters = ",".join(
        (
            f"record_date:gte:{start.isoformat()}",
            f"record_date:lte:{as_of.isoformat()}",
        )
    )
    return _treasury_url(
        config.TREASURY_DEBT_ENDPOINT,
        {
            "filter": filters,
            "fields": f"record_date,{field}",
            "sort": "record_date",
            "page[size]": "500",
        },
    )


def debt_to_penny_url(as_of: date) -> str:
    """Die eine GET-URL des täglichen Gesamtschuldenstands (kurzes Fenster bis as_of)."""

    return _debt_url(as_of, "tot_pub_debt_out_amt")


def debt_to_penny_public_url(as_of: date) -> str:
    """Die eine GET-URL des öffentlich gehaltenen Schuldenstands."""

    return _debt_url(as_of, "debt_held_public_amt")


def _request(transport: Transport, url: str, label: str, timeout: float) -> str:
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"Treasury {label}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"Treasury {label}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"Treasury {label}: HTTP {response.status}")
    return response.body


def _rows(payload: str, label: str) -> list[Mapping[str, Any]]:
    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as error:
        raise SourceUnavailable(f"Treasury {label}: ungültiges JSON") from error
    rows: Any = document.get("data") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise SourceUnavailable(f"Treasury {label}: Antwort ohne data-Liste")
    return [row for row in rows if isinstance(row, Mapping)]


def parse_interest_expense(payload: str) -> list[cache.Observation]:
    """Monatliche Zinsausgaben (Mrd. USD) je record_date; Summe über die Anlagetypen."""

    rows = _rows(payload, config.TREASURY_INTEREST_SERIES_ID)
    by_date: dict[date, float] = {}
    for row in rows:
        expense_type = row.get("expense_type_desc")
        if isinstance(expense_type, str) and expense_type.strip() in (
            config.TREASURY_EXCLUDED_INTEREST_TYPES
        ):
            continue
        raw_date = row.get("record_date")
        raw_amount = row.get("month_expense_amt")
        if not isinstance(raw_date, str) or not isinstance(raw_amount, str):
            continue
        try:
            observation_date = date.fromisoformat(raw_date.strip())
            amount_billion = float(raw_amount) / 1_000_000_000
        except ValueError:
            continue
        if math.isfinite(amount_billion):
            by_date[observation_date] = by_date.get(observation_date, 0.0) + amount_billion
    if not by_date:
        raise SourceUnavailable(
            f"Treasury {config.TREASURY_INTEREST_SERIES_ID}: keine brauchbaren Beobachtungen"
        )
    return [
        cache.Observation(observation_date, round(by_date[observation_date], 6))
        for observation_date in sorted(by_date)
    ]


def parse_debt_to_penny(
    payload: str,
    *,
    series_id: str = config.TREASURY_DEBT_SERIES_ID,
    field: str = "tot_pub_debt_out_amt",
) -> list[cache.Observation]:
    """Täglicher Schuldenstand in Mrd. USD (Gesamt oder öffentlich gehalten)."""

    rows = _rows(payload, series_id)
    by_date: dict[date, float] = {}
    for row in rows:
        raw_date = row.get("record_date")
        raw_amount = row.get(field)
        if not isinstance(raw_date, str) or not isinstance(raw_amount, str):
            continue
        try:
            observation_date = date.fromisoformat(raw_date.strip())
            amount_billion = float(raw_amount) / 1_000_000_000
        except ValueError:
            continue
        if math.isfinite(amount_billion):
            by_date[observation_date] = round(amount_billion, 6)
    if not by_date:
        raise SourceUnavailable(f"Treasury {series_id}: keine brauchbaren Beobachtungen")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def fetch_treasury_series(
    series_id: str,
    *,
    as_of: date,
    transport: Transport = http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> cache.FetchedSeries:
    """Eine Treasury-Serie keyless laden und Quelle wie Modus mitliefern."""

    if series_id == config.TREASURY_INTEREST_SERIES_ID:
        url = interest_expense_url(as_of)
        observations = parse_interest_expense(
            _request(transport, url, config.TREASURY_INTEREST_SERIES_ID, timeout)
        )
    elif series_id == config.TREASURY_DEBT_SERIES_ID:
        url = debt_to_penny_url(as_of)
        observations = parse_debt_to_penny(
            _request(transport, url, config.TREASURY_DEBT_SERIES_ID, timeout)
        )
    elif series_id == config.TREASURY_DEBT_PUBLIC_SERIES_ID:
        url = debt_to_penny_public_url(as_of)
        observations = parse_debt_to_penny(
            _request(transport, url, config.TREASURY_DEBT_PUBLIC_SERIES_ID, timeout),
            series_id=config.TREASURY_DEBT_PUBLIC_SERIES_ID,
            field="debt_held_public_amt",
        )
    else:
        raise SourceUnavailable(f"Treasury: unbekannte Serie {series_id}")
    return cache.FetchedSeries(
        observations,
        source=config.SOURCE_TREASURY,
        url=url,
        mode=config.MODE_KEYLESS,
    )


__all__ = [
    "debt_to_penny_public_url",
    "debt_to_penny_url",
    "fetch_treasury_series",
    "interest_expense_url",
    "parse_debt_to_penny",
    "parse_interest_expense",
]
