"""FRED-Abruf (design.md D-02): REST mit ``FRED_API_KEY``, keyless-Degrad, injizierbarer Transport.

Primär die offizielle ``observations``-REST-API; ohne Key degradiert der Lauf auf das
keylose ``fredgraph.csv`` mit Retry (design: z. B. 3 Versuche). Beide Wege liefern nur
echte Beobachtungen — FREDs ``.``-Marker wird verworfen, nie fortgeschrieben (FR-004).
Jede Abweisung wird ``SourceUnavailable`` und überlässt die Entscheidung der
Source-Ladder; ein fehlender Key ist absichtlich KEIN harter Fehler (D-02, C-001).
"""

from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from core import cache, config

MISSING_MARKERS = cache.MISSING_MARKERS


class SourceUnavailable(RuntimeError):
    """Ein Abruf ist gescheitert; die Source-Ladder degradiert auf die nächste Rung."""


@dataclass(frozen=True)
class HttpResponse:
    """Die minimale HTTP-Antwort, die die Fetcher konsumieren."""

    status: int
    body: str


Transport = Callable[[str, float], HttpResponse]
Sleep = Callable[[float], None]


def http_get(url: str, timeout: float) -> HttpResponse:
    """Default-Transport: ein GET, keine Retries, kein Loggen der URL (Key bleibt draußen)."""

    request = urllib.request.Request(url, headers={"User-Agent": "bubble-crash-dashboard/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return HttpResponse(int(response.status), body)
    except urllib.error.HTTPError as error:
        raise SourceUnavailable(f"HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SourceUnavailable(f"HTTP request failed ({error.__class__.__name__})") from error


def load_api_key(environ: Mapping[str, str] | None = None) -> str | None:
    """``FRED_API_KEY`` lesen; unset oder leer bedeutet keyless-Degrad (D-02).

    Ein leerer String — etwa ``FRED_API_KEY: ${{ secrets.X }}`` ohne Secret — zählt
    wie unset (Contract aus Ticket #1.1), nicht wie ein gesetzter Key.
    """

    source = os.environ if environ is None else environ
    api_key = source.get(config.FRED_API_KEY_ENV, "").strip()
    return api_key or None


def fred_observations_url(series_id: str, api_key: str, start: date) -> str:
    """Die eine REST-URL einer Serie; der Key steht im Query und nie in einer Notiz."""

    query = urllib.parse.urlencode(
        {
            "series_id": series_id,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start.isoformat(),
        }
    )
    return f"{config.FRED_API_BASE}?{query}"


def fredgraph_url(series_id: str, start: date) -> str:
    """Die keylose ``fredgraph.csv``-URL einer Serie (FR-002-Degrad)."""

    query = urllib.parse.urlencode({"id": series_id, "cosd": start.isoformat()})
    return f"{config.FRED_GRAPHG_CSV_URL}?{query}"


def _request(transport: Transport, url: str, series_id: str, timeout: float) -> str:
    """Einen GET ausführen und jede Abweisung als ``SourceUnavailable`` benennen."""

    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"FRED {series_id}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"FRED {series_id}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"FRED {series_id}: HTTP {response.status}")
    return response.body


def parse_fred_observations(payload: str, series_id: str) -> list[cache.Observation]:
    """Eine REST-``observations``-Antwort zu einer sortierten, lückenfreien Reihe machen."""

    try:
        document: Any = json.loads(payload)
    except json.JSONDecodeError as error:
        raise SourceUnavailable(f"FRED {series_id}: ungültiges JSON") from error
    rows: Any = document.get("observations") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise SourceUnavailable(f"FRED {series_id}: Antwort ohne observations-Liste")

    by_date: dict[date, float] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_date = row.get("date")
        raw_value = row.get("value")
        if not isinstance(raw_date, str) or not isinstance(raw_value, str):
            continue
        if raw_value.strip() in MISSING_MARKERS:
            continue
        try:
            observation_date = date.fromisoformat(raw_date.strip())
            value = float(raw_value)
        except ValueError:
            continue
        if math.isfinite(value):
            by_date[observation_date] = value
    if not by_date:
        raise SourceUnavailable(f"FRED {series_id}: keine brauchbaren Beobachtungen")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def parse_fredgraph_csv(payload: str, series_id: str) -> list[cache.Observation]:
    """Eine ``fredgraph.csv``-Antwort (``observation_date,<serie>``) normalisieren."""

    lines = [line for line in payload.splitlines() if line.strip()]
    if not lines:
        raise SourceUnavailable(f"FRED {series_id}: leere Antwort")
    header = [column.strip().lower() for column in lines[0].split(",")]
    date_columns = [column for column in header if column in {"date", "observation_date"}]
    if not date_columns or len(header) < 2:
        raise SourceUnavailable(f"FRED {series_id}: keine CSV-Antwort")
    date_column = header.index(date_columns[0])
    value_column = 1 if date_column == 0 else 0

    by_date: dict[date, float] = {}
    for line in lines[1:]:
        fields = [field.strip() for field in line.split(",")]
        if len(fields) <= max(date_column, value_column):
            continue
        if fields[value_column] in MISSING_MARKERS:
            continue
        try:
            observation_date = date.fromisoformat(fields[date_column])
            value = float(fields[value_column])
        except ValueError:
            continue
        if math.isfinite(value):
            by_date[observation_date] = value
    if not by_date:
        raise SourceUnavailable(f"FRED {series_id}: keine brauchbaren Beobachtungen")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def fetch_keyed(
    series_id: str,
    api_key: str,
    *,
    start: date,
    transport: Transport = http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> list[cache.Observation]:
    """Eine Serie über die REST-API mit genau einem Versuch abrufen (TC-5.1)."""

    url = fred_observations_url(series_id, api_key, start)
    return parse_fred_observations(_request(transport, url, series_id, timeout), series_id)


def fetch_keyless(
    series_id: str,
    *,
    start: date,
    transport: Transport = http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
    attempts: int = config.FRED_RETRY_ATTEMPTS,
    backoff_seconds: float = config.FRED_RETRY_BACKOFF_SECONDS,
    sleep: Sleep = time.sleep,
) -> list[cache.Observation]:
    """Keyless mit Retry: ``attempts`` Versuche, linearer Backoff, dann ``SourceUnavailable``.

    TC-5.2: zwei 403, dann 200 → Erfolg nach dem dritten Versuch. TC-5.3: immer 403 →
    die Ladder weist die Serie als Datenlücke aus, der Lauf läuft weiter.
    """

    url = fredgraph_url(series_id, start)
    failure: SourceUnavailable | None = None
    for attempt in range(1, max(attempts, 1) + 1):
        try:
            return parse_fredgraph_csv(_request(transport, url, series_id, timeout), series_id)
        except SourceUnavailable as error:
            failure = error
            if attempt < attempts:
                sleep(backoff_seconds * attempt)
    if failure is None:
        raise SourceUnavailable(f"FRED {series_id}: kein Versuch konfiguriert")
    raise failure


def fetch_fred_series(
    series_id: str,
    api_key: str | None,
    *,
    start: date,
    transport: Transport = http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
    sleep: Sleep = time.sleep,
) -> cache.FetchedSeries:
    """Eine FRED-Serie keyed, sonst keyless laden und Quelle wie Modus mitliefern."""

    if api_key is not None:
        return cache.FetchedSeries(
            fetch_keyed(series_id, api_key, start=start, transport=transport, timeout=timeout),
            source=config.SOURCE_FRED_REST,
            # Der Key bleibt aus dem Cache-Ausweis: die URL trägt nur den maskierten Param.
            url=fred_observations_url(series_id, "***", start),
            mode=config.MODE_KEYED,
        )
    return cache.FetchedSeries(
        fetch_keyless(series_id, start=start, transport=transport, timeout=timeout, sleep=sleep),
        source=config.SOURCE_FRED_KEYLESS,
        url=fredgraph_url(series_id, start),
        mode=config.MODE_KEYLESS,
    )


__all__ = [
    "HttpResponse",
    "SourceUnavailable",
    "Transport",
    "fetch_fred_series",
    "fetch_keyed",
    "fetch_keyless",
    "fred_observations_url",
    "fredgraph_url",
    "http_get",
    "load_api_key",
    "parse_fred_observations",
    "parse_fredgraph_csv",
]
