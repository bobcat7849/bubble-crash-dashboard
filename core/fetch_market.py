"""Marktdaten-Abruf (design.md D-05): Yahoo-Chart-API primär, Stooq best-effort.

Yahoo ist primär: gepinnter Epoch-Span, Browser-User-Agent und ein Density-Guard, der
eine still downsampled oder abgeschnittene Antwort ehrlich scheitern lässt (§ 3, D-21-Muster
des Schwester-Repos). Stooq ist keylesser Best-effort-Fallback; sein CSV-Download liegt
mindestens seit 2026-12 hinter einer SHA-256-Anti-Bot-Wand (C-005, OQ-009) — diese Wand
wird erkannt und als ``SourceUnavailable`` gemeldet, ausdrücklich NICHT umgangen (die
Challenge wird nicht gelöst). Die je Abruf antwortende Quelle steht danach in ``meta.json``
(FR-001: „dokumentierte Quellenwahl je Abruf").
"""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, time
from typing import Any

from core import cache, config
from core.fetch_fred import HttpResponse, SourceUnavailable, Transport

ANTI_BOT_NOTE = "Anti-Bot-Wand (SHA-256-Challenge) statt CSV — nicht umgangen (C-005)"


def _epoch(day: date) -> int:
    return int(datetime.combine(day, time.min, tzinfo=UTC).timestamp())


def chart_history_url(ticker: str, period1: date, period2: date) -> str:
    """Die eine Chart-URL eines Symbols mit gepinntem Epoch-Span (nie ``range=max``)."""

    query = urllib.parse.urlencode(
        {
            "period1": str(_epoch(period1)),
            "period2": str(_epoch(period2)),
            "interval": "1d",
        }
    )
    symbol = urllib.parse.quote(ticker, safe="")
    return f"{config.YAHOO_CHART_BASE}/{symbol}?{query}"


def chart_http_get(url: str, timeout: float) -> HttpResponse:
    """Default-Chart-Transport: Browser-UA, ein GET, keine Retries, kein Loggen der URL."""

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": config.YAHOO_CHART_USER_AGENT,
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


def parse_chart_history(payload: str, ticker: str) -> list[cache.Observation]:
    """Eine v8-``chart``-Antwort zu sortierten unbereinigten Schlusskursen normalisieren."""

    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as error:
        raise SourceUnavailable(f"Yahoo chart {ticker}: ungültiges JSON") from error
    chart = document.get("chart") if isinstance(document, dict) else None
    results: Any = chart.get("result") if isinstance(chart, dict) else None
    if not isinstance(results, list) or not results or not isinstance(results[0], dict):
        raise SourceUnavailable(f"Yahoo chart {ticker}: Antwort ohne chart result")
    result: dict[str, Any] = results[0]
    timestamps: Any = result.get("timestamp")
    indicators: Any = result.get("indicators")
    quote: Any = indicators.get("quote") if isinstance(indicators, dict) else None
    closes: Any = quote[0].get("close") if isinstance(quote, list) and quote else None
    if not isinstance(timestamps, list) or not isinstance(closes, list):
        raise SourceUnavailable(f"Yahoo chart {ticker}: Antwort ohne timestamps/closes")

    by_date: dict[date, float] = {}
    for timestamp, raw_close in zip(timestamps, closes, strict=False):
        try:
            close = float(raw_close)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(close):
            continue
        try:
            moment = datetime.fromtimestamp(int(timestamp), tz=UTC)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        by_date[moment.date()] = close
    if not by_date:
        raise SourceUnavailable(f"Yahoo chart {ticker}: keine brauchbaren Schlusskurse")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def _guard_chart_density(
    observations: list[cache.Observation],
    ticker: str,
    period1: date,
    period2: date,
) -> None:
    """Den Abruf scheitern lassen, wenn Yahoo den Span still verdünnt oder abgeschnitten hat."""

    years = (period2 - period1).days / 365.25
    minimum = config.YAHOO_CHART_MIN_BARS_PER_YEAR * years
    if len(observations) < minimum:
        raise SourceUnavailable(
            f"Yahoo chart {ticker}: {len(observations)} Bars für {years:.1f} angeforderte Jahre "
            "liegen unter dem Tages-Dichte-Guard"
        )
    lag = (observations[0].date - period1).days
    if lag > config.YAHOO_CHART_FIRST_BAR_TOLERANCE_DAYS:
        raise SourceUnavailable(
            f"Yahoo chart {ticker}: erster Bar {observations[0].date.isoformat()} liegt "
            f"{lag} Tage nach dem angeforderten Start {period1.isoformat()}"
        )


def fetch_chart_history(
    ticker: str,
    *,
    period1: date,
    period2: date,
    transport: Transport = chart_http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> list[cache.Observation]:
    """Einen vollen Tageskurs-Span mit genau einem Versuch abrufen."""

    if period2 <= period1:
        raise SourceUnavailable(f"Yahoo chart {ticker}: leerer angeforderter Span")
    url = chart_history_url(ticker, period1, period2)
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"Yahoo chart {ticker}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"Yahoo chart {ticker}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"Yahoo chart {ticker}: HTTP {response.status}")
    observations = parse_chart_history(response.body, ticker)
    _guard_chart_density(observations, ticker, period1, period2)
    return observations


def stooq_csv_url(symbol: str) -> str:
    """Die keylose Stooq-Tages-CSV-URL eines Symbols (Best-effort-Rung)."""

    return f"{config.STOOQ_CSV_URL}?{urllib.parse.urlencode({'s': symbol, 'i': 'd'})}"


def stooq_http_get(url: str, timeout: float) -> HttpResponse:
    """Default-Stooq-Transport: Browser-UA, ein GET, kein Lösen der Challenge."""

    request = urllib.request.Request(url, headers={"User-Agent": config.YAHOO_CHART_USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return HttpResponse(int(response.status), body)
    except urllib.error.HTTPError as error:
        raise SourceUnavailable(f"HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SourceUnavailable(f"HTTP request failed ({error.__class__.__name__})") from error


def _looks_like_challenge(body: str) -> bool:
    """Die SHA-256-Anti-Bot-Seite erkennen, ohne sie zu lösen (C-005)."""

    lowered = body.lower()
    return any(marker in lowered for marker in ("sha-256", "challenge", "__verify"))


def parse_stooq_csv(payload: str, symbol: str) -> list[cache.Observation]:
    """Eine Stooq-``Date,Open,High,Low,Close,Volume``-CSV zu Schlusskursen normalisieren."""

    lines = [line for line in payload.splitlines() if line.strip()]
    if not lines:
        raise SourceUnavailable(f"Stooq {symbol}: leere Antwort")
    header = [column.strip().lower() for column in lines[0].split(",")]
    if "date" not in header or "close" not in header:
        if _looks_like_challenge(payload):
            raise SourceUnavailable(f"Stooq {symbol}: {ANTI_BOT_NOTE}")
        raise SourceUnavailable(f"Stooq {symbol}: keine CSV-Antwort")
    date_column = header.index("date")
    close_column = header.index("close")

    by_date: dict[date, float] = {}
    for line in lines[1:]:
        fields = [field.strip() for field in line.split(",")]
        if len(fields) <= max(date_column, close_column):
            continue
        try:
            observation_date = date.fromisoformat(fields[date_column])
            value = float(fields[close_column])
        except ValueError:
            continue
        if math.isfinite(value):
            by_date[observation_date] = value
    if not by_date:
        raise SourceUnavailable(f"Stooq {symbol}: keine brauchbaren Schlusskurse")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def fetch_stooq_history(
    symbol: str,
    *,
    transport: Transport = stooq_http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> list[cache.Observation]:
    """Eine keylose Stooq-CSV abrufen; eine Anti-Bot-Wand degradiert, sie wird nicht gelöst."""

    url = stooq_csv_url(symbol)
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"Stooq {symbol}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"Stooq {symbol}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"Stooq {symbol}: HTTP {response.status}")
    return parse_stooq_csv(response.body, symbol)


def fetch_market_series(
    series: config.Series,
    *,
    period2: date,
    transport: Transport = chart_http_get,
    stooq_transport: Transport = stooq_http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> cache.FetchedSeries:
    """Yahoo primär, Stooq best-effort; die antwortende Quelle wird mitgeliefert (TC-5.8)."""

    failures: list[str] = []
    try:
        observations = fetch_chart_history(
            series.id,
            period1=series.start,
            period2=period2,
            transport=transport,
            timeout=timeout,
        )
    except SourceUnavailable as error:
        failures.append(str(error))
    else:
        return cache.FetchedSeries(
            observations,
            source=config.SOURCE_YAHOO,
            url=chart_history_url(series.id, series.start, period2),
            mode=config.MODE_KEYLESS,
        )

    if series.stooq_symbol is not None:
        try:
            stooq_observations = fetch_stooq_history(
                series.stooq_symbol,
                transport=stooq_transport,
                timeout=timeout,
            )
        except SourceUnavailable as error:
            failures.append(str(error))
        else:
            return cache.FetchedSeries(
                stooq_observations,
                source=config.SOURCE_STOOQ,
                url=stooq_csv_url(series.stooq_symbol),
                mode=config.MODE_KEYLESS,
            )
    else:
        failures.append("Stooq übersprungen: kein Symbol konfiguriert")

    raise SourceUnavailable("; ".join(failures))


__all__ = [
    "ANTI_BOT_NOTE",
    "chart_history_url",
    "chart_http_get",
    "fetch_chart_history",
    "fetch_market_series",
    "fetch_stooq_history",
    "parse_chart_history",
    "parse_stooq_csv",
    "stooq_csv_url",
    "stooq_http_get",
]
