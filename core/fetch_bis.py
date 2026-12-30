"""BIS-Statistik-Abruf (design.md D-51, FR-029, C-001): keyless CSV-API.

Der BIS Data Portal liefert die Debt-Service-Ratio des privaten nichtfinanziellen
Sektors (Serie ``Q.US.P``) als CSV; der Abruf ist keyless und injizierbar wie die
übrigen Fetcher. Jede Abweisung wird ``SourceUnavailable`` und überlässt die
Entscheidung der Source-Ladder (D-04).
"""

from __future__ import annotations

import csv
import io
import math
import urllib.parse
from collections.abc import Mapping
from datetime import date

from core import cache, config
from core.fetch_fred import SourceUnavailable, Transport, http_get


def bis_series_url(series_id: str) -> str:
    """Die eine GET-URL einer BIS-Serie als CSV."""

    encoded = urllib.parse.quote(series_id, safe=".")
    return f"{config.BIS_API_BASE}{encoded}?format=csv"


def _request(transport: Transport, url: str, series_id: str, timeout: float) -> str:
    try:
        response = transport(url, timeout)
    except SourceUnavailable as error:
        raise SourceUnavailable(f"BIS {series_id}: {error}") from error
    except (OSError, TimeoutError) as error:
        raise SourceUnavailable(
            f"BIS {series_id}: request failed ({error.__class__.__name__})"
        ) from error
    if response.status != 200:
        raise SourceUnavailable(f"BIS {series_id}: HTTP {response.status}")
    return response.body


def _quarter_date(period: str) -> date:
    year_text, _, quarter_text = period.partition("-Q")
    quarter = int(quarter_text)
    if not 1 <= quarter <= 4:
        raise ValueError(period)
    return date(int(year_text), 3 * (quarter - 1) + 1, 1)


def parse_bis_csv(payload: str, series_id: str) -> list[cache.Observation]:
    """BIS-CSV (``TIME_PERIOD,OBS_VALUE``) zu einer sortierten Reihe normalisieren."""

    reader = csv.DictReader(io.StringIO(payload))
    fields = reader.fieldnames or []
    if "TIME_PERIOD" not in fields or "OBS_VALUE" not in fields:
        raise SourceUnavailable(f"BIS {series_id}: keine CSV-Antwort")
    by_date: dict[date, float] = {}
    for row in reader:
        if not isinstance(row, Mapping):
            continue
        raw_period = (row.get("TIME_PERIOD") or "").strip()
        raw_value = (row.get("OBS_VALUE") or "").strip()
        if not raw_period or raw_value in cache.MISSING_MARKERS:
            continue
        try:
            observation_date = _quarter_date(raw_period)
            value = float(raw_value)
        except ValueError:
            continue
        if math.isfinite(value):
            by_date[observation_date] = value
    if not by_date:
        raise SourceUnavailable(f"BIS {series_id}: keine brauchbaren Beobachtungen")
    return [
        cache.Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def fetch_bis_series(
    series_id: str,
    *,
    transport: Transport = http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
) -> cache.FetchedSeries:
    """Eine BIS-Serie keyless laden und Quelle wie Modus mitliefern."""

    url = bis_series_url(series_id)
    observations = parse_bis_csv(_request(transport, url, series_id, timeout), series_id)
    return cache.FetchedSeries(
        observations,
        source=config.SOURCE_BIS,
        url=url,
        mode=config.MODE_KEYLESS,
    )


__all__ = [
    "bis_series_url",
    "fetch_bis_series",
    "parse_bis_csv",
]
