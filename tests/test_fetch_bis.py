"""BIS-Statistik-Abruf (FR-029, C-001, D-51): keyless CSV, degradiert als Lücke."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from core import cache, config, fetch_bis, fetch_fred, source_ladder

AS_OF = date(2026, 12, 1)
SERIES = config.SERIES_BY_ID[config.BIS_DSR_SERIES_ID]


class FakeTransport:
    def __init__(self, response: fetch_fred.HttpResponse | Exception) -> None:
        self.response = response
        self.urls: list[str] = []

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.urls.append(url)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_tc_d51_parse_bis_csv_maps_quarters_and_skips_missing_values() -> None:
    payload = (
        "FREQ,BORROWERS_CTY,TIME_PERIOD,OBS_VALUE\n"
        "Q,US,1999-Q1,16.3\n"
        "Q,US,1999-Q2,16.5\n"
        "Q,US,1999-Q3,.\n"
        "Q,US,1999-Q4,\n"
        "Q,US,2000-Q1,kein-wert\n"
    )
    observations = fetch_bis.parse_bis_csv(payload, config.BIS_DSR_SERIES_ID)
    assert [(item.date, item.value) for item in observations] == [
        (date(1999, 1, 1), 16.3),
        (date(1999, 4, 1), 16.5),
    ]


def test_tc_d51_parse_bis_csv_rejects_non_csv_and_empty_payloads() -> None:
    with pytest.raises(fetch_fred.SourceUnavailable):
        fetch_bis.parse_bis_csv("kein,csv\n1,2\n", config.BIS_DSR_SERIES_ID)
    with pytest.raises(fetch_fred.SourceUnavailable):
        fetch_bis.parse_bis_csv("TIME_PERIOD,OBS_VALUE\n", config.BIS_DSR_SERIES_ID)


def test_tc_d51_fetch_bis_series_uses_keyless_source_and_url() -> None:
    transport = FakeTransport(fetch_fred.HttpResponse(200, "TIME_PERIOD,OBS_VALUE\n2026-Q2,14.2\n"))
    fetched = fetch_bis.fetch_bis_series(config.BIS_DSR_SERIES_ID, transport=transport, timeout=5.0)
    assert transport.urls == [f"{config.BIS_API_BASE}{config.BIS_DSR_SERIES_ID}?format=csv"]
    assert fetched.source == config.SOURCE_BIS
    assert fetched.mode == config.MODE_KEYLESS
    assert list(fetched.observations) == [cache.Observation(date(2026, 4, 1), 14.2)]


def test_tc_d51_fetch_bis_series_maps_http_errors_to_source_unavailable() -> None:
    transport = FakeTransport(fetch_fred.HttpResponse(503, ""))
    with pytest.raises(fetch_fred.SourceUnavailable):
        fetch_bis.fetch_bis_series(config.BIS_DSR_SERIES_ID, transport=transport)
    blocking = FakeTransport(OSError("Netzwerkzugriff im Test blockiert"))
    with pytest.raises(fetch_fred.SourceUnavailable):
        fetch_bis.fetch_bis_series(config.BIS_DSR_SERIES_ID, transport=blocking)


def test_tc_d51_bis_series_runs_through_source_ladder(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    transport = FakeTransport(fetch_fred.HttpResponse(200, "TIME_PERIOD,OBS_VALUE\n2025-Q4,14.2\n"))
    report = source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=(SERIES,),
        environ={},
        bis_transport=transport,
        sleep=lambda seconds: None,
    )
    entry = cache.read_series_entries(cache_dir)[config.BIS_DSR_SERIES_ID]
    assert report.gaps == ()
    assert entry["source"] == config.SOURCE_BIS
    assert entry["mode"] == config.MODE_KEYLESS
    assert entry["status"] == source_ladder.FRESH
    assert cache.read_series_csv(cache.series_path(cache_dir, config.BIS_DSR_SERIES_ID)) == [
        cache.Observation(date(2025, 10, 1), 14.2)
    ]

    failing = tmp_path / "failing"
    failed_report = source_ladder.refresh_cache(
        failing,
        AS_OF,
        series=(SERIES,),
        environ={},
        bis_transport=FakeTransport(fetch_fred.HttpResponse(503, "")),
        sleep=lambda seconds: None,
    )
    assert [gap.series_id for gap in failed_report.gaps] == [config.BIS_DSR_SERIES_ID]
    assert not cache.has_series(failing, config.BIS_DSR_SERIES_ID)
