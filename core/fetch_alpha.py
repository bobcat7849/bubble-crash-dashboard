"""Alpha-Vantage-Fundamentals-Fallback für den KI-Korb (FR-020, D-16, C-001).

Keyed mit kostenlosem ``ALPHA_VANTAGE_API_KEY``; genau zwei GETs je Firma
(``CASH_FLOW`` und ``BALANCE_SHEET``). Der Key steht ausschließlich im
Request-Query, nie in gespeicherten URLs, Meta-Einträgen oder Fehlermeldungen.
Jede Abweisung (HTTP, Rate-Limit, API-Meldung, kaputtes JSON) wird
``SourceUnavailable`` und überlässt die Degradation der Source-Ladder (D-04,
NFR-004). ``longTermDebt`` fehlt bei Alpha Vantage gelegentlich (z. B. Oracle
im neuesten Quartal); dann wird der gemeldete Wert aus
``shortLongTermDebtTotal − shortTermDebt`` abgeleitet, nie geschätzt.
"""

from __future__ import annotations

import json
import math
import os
import time
import urllib.parse
from collections.abc import Mapping
from datetime import date
from typing import Any

from core import cache, config
from core.fetch_fred import Sleep, SourceUnavailable, Transport, http_get

_MISSING_TEXT = frozenset({"", "none", "null", "nan", "-"})


def load_api_key(environ: Mapping[str, str] | None = None) -> str | None:
    """``ALPHA_VANTAGE_API_KEY`` lesen; unset oder leer bedeutet kein Fallback."""

    source = os.environ if environ is None else environ
    api_key = source.get(config.ALPHA_VANTAGE_API_KEY_ENV, "").strip()
    return api_key or None


def public_url(function: str, symbol: str) -> str:
    """Sichere Meta-URL ohne API-Key (nie den Key in Cache/Meta schreiben)."""

    query = urllib.parse.urlencode({"function": function, "symbol": symbol})
    return f"{config.ALPHA_VANTAGE_API_BASE}?{query}"


def request_url(function: str, symbol: str, api_key: str) -> str:
    """Request-URL mit Key im Query — nur für den Transport, nie für Meta/Fehler."""

    query = urllib.parse.urlencode({"function": function, "symbol": symbol, "apikey": api_key})
    return f"{config.ALPHA_VANTAGE_API_BASE}?{query}"


def _parse_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _parse_number(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        number = float(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if text.lower() in _MISSING_TEXT:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def _api_message_reason(message: str) -> str:
    lowered = message.lower()
    if "1 request per second" in lowered or "spreading out" in lowered:
        return "Rate-Limit (max. 1 Abruf/Sekunde)"
    if "rate limit" in lowered or "25 requests" in lowered or "call frequency" in lowered:
        return "Rate-Limit (Free-Tarif 25 Abrufe/Tag)"
    if "apikey" in lowered or "api key" in lowered or "demo" in lowered:
        return "API-Key ungültig oder Demo-Key"
    return "API-Meldung ohne quarterlyReports"


def _quarterly_reports(payload: str, symbol: str, function: str) -> list[Any]:
    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as error:
        raise SourceUnavailable(f"Alpha Vantage {symbol} {function}: ungültiges JSON") from error
    if not isinstance(document, dict):
        raise SourceUnavailable(f"Alpha Vantage {symbol} {function}: Antwort ist kein JSON-Objekt")
    for key in ("Error Message", "Note", "Information"):
        raw_message = document.get(key)
        if isinstance(raw_message, str) and raw_message.strip():
            reason = _api_message_reason(raw_message)
            raise SourceUnavailable(f"Alpha Vantage {symbol} {function}: {reason}")
    rows = document.get("quarterlyReports")
    if not isinstance(rows, list):
        raise SourceUnavailable(f"Alpha Vantage {symbol} {function}: Antwort ohne quarterlyReports")
    return rows


def _observations(by_date: Mapping[date, float]) -> list[cache.Observation]:
    return [cache.Observation(day, by_date[day]) for day in sorted(by_date)]


def parse_cash_flow(payload: str, symbol: str) -> dict[str, list[cache.Observation]]:
    """``operatingCashflow`` und ``capitalExpenditures`` aus ``CASH_FLOW`` lesen."""

    capex_by_date: dict[date, float] = {}
    ocf_by_date: dict[date, float] = {}
    function = config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION
    for row in _quarterly_reports(payload, symbol, function):
        if not isinstance(row, dict):
            continue
        day = _parse_date(row.get("fiscalDateEnding"))
        if day is None:
            continue
        capex = _parse_number(row.get("capitalExpenditures"))
        if capex is not None:
            # Interne Konvention: Capex ist eine positive Auszahlung.
            capex_by_date[day] = abs(capex)
        ocf = _parse_number(row.get("operatingCashflow"))
        if ocf is not None:
            ocf_by_date[day] = ocf
    return {
        config.METRIC_CAPEX: _observations(capex_by_date),
        config.METRIC_OCF: _observations(ocf_by_date),
    }


def parse_balance_sheet(payload: str, symbol: str) -> dict[str, list[cache.Observation]]:
    """Cash und Langfristschulden aus ``BALANCE_SHEET`` lesen.

    ``longTermDebt`` ist die Primärquelle; fehlt das Feld, wird der gemeldete
    Langfristanteil ``shortLongTermDebtTotal − shortTermDebt`` abgeleitet.
    """

    cash_by_date: dict[date, float] = {}
    debt_by_date: dict[date, float] = {}
    function = config.ALPHA_VANTAGE_BALANCE_SHEET_FUNCTION
    for row in _quarterly_reports(payload, symbol, function):
        if not isinstance(row, dict):
            continue
        day = _parse_date(row.get("fiscalDateEnding"))
        if day is None:
            continue
        cash = _parse_number(row.get("cashAndCashEquivalentsAtCarryingValue"))
        if cash is not None:
            cash_by_date[day] = cash
        debt = _parse_number(row.get("longTermDebt"))
        if debt is None:
            total = _parse_number(row.get("shortLongTermDebtTotal"))
            short = _parse_number(row.get("shortTermDebt"))
            if total is not None and short is not None:
                derived = total - short
                if derived >= 0.0:
                    debt = derived
        if debt is not None:
            debt_by_date[day] = debt
    return {
        config.METRIC_DEBT: _observations(debt_by_date),
        config.METRIC_CASH: _observations(cash_by_date),
    }


def parse_firm_metrics(
    cash_payload: str,
    balance_payload: str,
    symbol: str,
) -> dict[str, list[cache.Observation]]:
    """Alle vier Korb-Größen aus den zwei Alpha-Vantage-Antworten bilden."""

    metrics: dict[str, list[cache.Observation]] = {}
    metrics.update(parse_cash_flow(cash_payload, symbol))
    metrics.update(parse_balance_sheet(balance_payload, symbol))
    return {metric: metrics.get(metric, []) for metric in config.AI_METRICS}


def _request(transport: Transport, url: str, label: str, timeout: float) -> str:
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"{label}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(f"{label}: request failed ({error.__class__.__name__})") from error
    if response.status != 200:
        raise SourceUnavailable(f"{label}: HTTP {response.status}")
    return response.body


def fetch_firm_metrics(
    firm: config.BasketFirm,
    api_key: str,
    *,
    transport: Transport = http_get,
    timeout: float = config.ALPHA_VANTAGE_TIMEOUT_SECONDS,
    sleep: Sleep = time.sleep,
) -> dict[str, list[cache.Observation]]:
    """Zwei GETs je Firma; Key nur im Query, Fehler ohne URL/Key.

    Alpha Vantage drosselt den Free-Key auf einen Abruf pro Sekunde; deshalb
    wartet jeder Abruf ``ALPHA_VANTAGE_MIN_INTERVAL_SECONDS`` (auch zwischen
    Firmen, weil der Aufruf je Firma sequenziell läuft).
    """

    cleaned_key = api_key.strip()
    if not cleaned_key:
        raise SourceUnavailable("Alpha Vantage: API-Key fehlt")
    cash_url = request_url(config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION, firm.ticker, cleaned_key)
    sleep(config.ALPHA_VANTAGE_MIN_INTERVAL_SECONDS)
    cash_body = _request(transport, cash_url, f"Alpha Vantage {firm.name} CASH_FLOW", timeout)
    balance_url = request_url(config.ALPHA_VANTAGE_BALANCE_SHEET_FUNCTION, firm.ticker, cleaned_key)
    sleep(config.ALPHA_VANTAGE_MIN_INTERVAL_SECONDS)
    balance_body = _request(
        transport, balance_url, f"Alpha Vantage {firm.name} BALANCE_SHEET", timeout
    )
    metrics = parse_firm_metrics(cash_body, balance_body, firm.ticker)
    return {
        metric: [observation for observation in metrics[metric] if observation.date >= firm.start]
        for metric in config.AI_METRICS
    }


__all__ = [
    "fetch_firm_metrics",
    "load_api_key",
    "parse_balance_sheet",
    "parse_cash_flow",
    "parse_firm_metrics",
    "public_url",
    "request_url",
]
