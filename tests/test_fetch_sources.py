"""Acceptance-Tests für Ticket [#1.2] nach QA-Testdesign TC-5.1–TC-5.8 und TC-5.11.

Jeder Abruf läuft hinter einem injizierten Fake-Transport, jeder Cache unter
``tmp_path``; kein Test berührt das Netz. Fixtures sind synthetisch
(``tests/fixtures/fred``, ``tests/fixtures/market``), Assertions gelten dem
Code-Verhalten, nie dem Inhalt von ``data/`` (DoR). TC-5.9 liegt in
``tests/test_offline_pipeline.py``, TC-5.10 ist dort durch TC-2.5 abgedeckt
(derselbe ``git check-ignore``-Pfad).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from core import cache, config, fetch_fred, fetch_market, source_ladder
from scripts import update_dashboard

REPO_ROOT = Path(__file__).resolve().parents[1]
FRED_DIR = REPO_ROOT / "tests" / "fixtures" / "fred"
MARKET_DIR = REPO_ROOT / "tests" / "fixtures" / "market"

OBSERVATIONS_BODY = (FRED_DIR / "observations.json").read_text(encoding="utf-8")
STOOQ_CSV_BODY = (MARKET_DIR / "stooq_gspc.csv").read_text(encoding="utf-8")
STOOQ_CHALLENGE_BODY = (MARKET_DIR / "stooq_challenge.html").read_text(encoding="utf-8")

AS_OF = date(2025, 1, 1)
GDP = config.SERIES_BY_ID["GDP"]
TDSP = config.SERIES_BY_ID["TDSP"]
GSPC = replace(config.SERIES_BY_ID["^GSPC"], start=date(2024, 1, 1))

Handler = Callable[[str, float], fetch_fred.HttpResponse]


class FakeTransport:
    """Fake-Transport: protokolliert jede URL und liefert eine geskriptete Antwort."""

    def __init__(self, handler: Handler) -> None:
        self.calls: list[str] = []
        self._handler = handler

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.calls.append(url)
        return self._handler(url, timeout)


def _query(url: str, key: str) -> str:
    values = parse_qs(urlparse(url).query).get(key) or [""]
    return values[0]


def _series_id(url: str) -> str:
    return _query(url, "series_id") or _query(url, "id")


def _fredgraph_body(series_id: str) -> str:
    return (FRED_DIR / f"{series_id}.csv").read_text(encoding="utf-8")


def _chart_body(name: str) -> str:
    return (MARKET_DIR / name).read_text(encoding="utf-8")


def _ok(body: str) -> fetch_fred.HttpResponse:
    return fetch_fred.HttpResponse(200, body)


def _entries(cache_dir: Path) -> dict[str, dict[str, Any]]:
    return cache.read_series_entries(cache_dir)


def _meta(cache_dir: Path) -> dict[str, Any]:
    return cache.read_meta(cache_dir)


def _refresh(
    cache_dir: Path,
    *,
    series: tuple[config.Series, ...],
    environ: dict[str, str] | None,
    fred: FakeTransport,
    market: FakeTransport | None = None,
    sleep: Callable[[float], None] = lambda seconds: None,
) -> source_ladder.FetchReport:
    blocked_market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    routed = market or blocked_market
    return source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=series,
        environ=environ,
        fred_transport=fred,
        market_transport=routed,
        stooq_transport=routed,
        sleep=sleep,
    )


# --- TC-5.1 -----------------------------------------------------------------


def test_tc_5_1_keyed_rest_writes_cache_and_keyed_mode(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: _ok(OBSERVATIONS_BODY))

    report = _refresh(
        cache_dir,
        series=(GDP,),
        environ={config.FRED_API_KEY_ENV: "test-key"},
        fred=fred,
    )

    assert report.mode == config.MODE_KEYED
    assert report.get("GDP").status == source_ladder.FRESH
    observations = cache.read_series_csv(cache_dir / "GDP.csv")
    assert [observation.date for observation in observations] == [
        date(2025, 1, 1),
        date(2025, 4, 1),
        date(2025, 10, 1),
    ]
    assert observations[-1].value == pytest.approx(29800.25)

    entry = _entries(cache_dir)["GDP"]
    assert entry["series"] == "GDP"
    assert entry["mode"] == config.MODE_KEYED
    assert entry["source"] == config.SOURCE_FRED_REST
    assert entry["span"] == {"start": "2025-01-01", "end": "2025-10-01"}
    assert isinstance(entry["fetched_at"], str) and entry["fetched_at"]

    assert fred.calls
    assert all("/fred/series/observations" in call for call in fred.calls)
    assert not any("fredgraph" in call for call in fred.calls)


# --- TC-5.2 -----------------------------------------------------------------


def test_tc_5_2_keyless_retries_twice_then_succeeds(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    attempts: dict[str, int] = {}
    waits: list[float] = []

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        assert "api.stlouisfed.org" not in url
        series_id = _series_id(url)
        attempts[series_id] = attempts.get(series_id, 0) + 1
        if attempts[series_id] <= 2:
            return fetch_fred.HttpResponse(403, "")
        return _ok(_fredgraph_body(series_id))

    fred = FakeTransport(handler)
    report = _refresh(
        cache_dir,
        series=(GDP,),
        environ={},
        fred=fred,
        sleep=waits.append,
    )

    assert report.get("GDP").status == source_ladder.FRESH
    assert attempts == {"GDP": config.FRED_RETRY_ATTEMPTS}
    assert len(fred.calls) == config.FRED_RETRY_ATTEMPTS
    assert waits == [
        config.FRED_RETRY_BACKOFF_SECONDS,
        config.FRED_RETRY_BACKOFF_SECONDS * 2,
    ]
    assert _entries(cache_dir)["GDP"]["mode"] == config.MODE_KEYLESS
    assert _entries(cache_dir)["GDP"]["source"] == config.SOURCE_FRED_KEYLESS
    assert cache.read_series_csv(cache_dir / "GDP.csv")[-1].value == pytest.approx(29800.25)


# --- TC-5.3 -----------------------------------------------------------------


def test_tc_5_3_permanent_rejection_becomes_gap_and_run_continues(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if _series_id(url) == "GDP":
            return fetch_fred.HttpResponse(403, "")
        return _ok(_fredgraph_body(_series_id(url)))

    report = _refresh(cache_dir, series=(GDP, TDSP), environ={}, fred=FakeTransport(handler))

    assert report.get("GDP").status == source_ladder.MISSING
    assert report.get("TDSP").status == source_ladder.FRESH
    assert not (cache_dir / "GDP.csv").exists()

    gaps = report.gaps
    assert len(gaps) == 1
    gap = gaps[0]
    assert gap.series_id == "GDP"
    assert gap.period_start == GDP.start
    assert gap.period_end == AS_OF
    assert "403" in gap.reason
    assert "nicht verfügbar" in gap.line()

    loaded = cache.read_series_csv(cache_dir / "TDSP.csv")
    assert loaded and loaded[-1].value == pytest.approx(9.84)


# --- TC-5.4 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("environ", "response", "expected"),
    [
        ({config.FRED_API_KEY_ENV: "test-key"}, _ok("kein json"), "ungültiges JSON"),
        ({config.FRED_API_KEY_ENV: "test-key"}, TimeoutError("transport"), "TimeoutError"),
        ({}, _ok(""), "leere Antwort"),
    ],
    ids=["muell-json", "timeout", "leere-antwort"],
)
def test_tc_5_4_garbage_timeout_and_empty_response_degrade(
    tmp_path: Path,
    environ: dict[str, str],
    response: fetch_fred.HttpResponse | BaseException,
    expected: str,
) -> None:
    cache_dir = tmp_path / "cache"

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if isinstance(response, BaseException):
            raise response
        return response

    report = _refresh(cache_dir, series=(GDP,), environ=environ, fred=FakeTransport(handler))

    assert report.get("GDP").status == source_ladder.MISSING
    gaps = report.gaps
    assert len(gaps) == 1
    assert gaps[0].series_id == "GDP"
    assert gaps[0].period_start <= gaps[0].period_end
    assert expected in gaps[0].reason
    assert _entries(cache_dir)["GDP"]["error"]


# --- TC-5.5 -----------------------------------------------------------------


def test_tc_5_5_failed_fetch_with_cache_is_stale(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    seeded = [cache.Observation(date(2024, 12, 1), 28_500.0)]
    cache.write_series_csv(cache_dir / "GDP.csv", seeded)
    fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh(cache_dir, series=(GDP,), environ={}, fred=fred)

    series_report = report.get("GDP")
    assert series_report.status == source_ladder.STALE
    assert series_report.observation_date == date(2024, 12, 1)
    assert "2024-12-01" in (series_report.note_de or "")
    assert "403" in (series_report.note_de or "")
    assert report.gaps == ()
    assert cache.read_series_csv(cache_dir / "GDP.csv") == seeded
    assert _entries(cache_dir)["GDP"]["status"] == source_ladder.STALE


def test_tc_5_5_failed_fetch_without_cache_is_missing(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh(cache_dir, series=(GDP,), environ={}, fred=fred)

    assert report.get("GDP").status == source_ladder.MISSING
    assert [gap.series_id for gap in report.gaps] == ["GDP"]
    assert _entries(cache_dir)["GDP"]["status"] == source_ladder.MISSING
    assert not (cache_dir / "GDP.csv").exists()


# --- TC-5.6 -----------------------------------------------------------------


def test_tc_5_6_meta_carries_source_span_timestamp_and_mode(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: _ok(OBSERVATIONS_BODY))

    _refresh(
        cache_dir,
        series=(GDP,),
        environ={config.FRED_API_KEY_ENV: "test-key"},
        fred=fred,
    )

    meta = _meta(cache_dir)
    assert meta["schema"] == cache.META_SCHEMA
    assert meta["as_of"] == AS_OF.isoformat()
    assert meta["mode"] == config.MODE_KEYED
    assert isinstance(meta["fetched_at"], str)

    entry = meta["series"]["GDP"]
    assert set(entry) >= {
        "series",
        "title",
        "source",
        "mode",
        "status",
        "span",
        "fetched_at",
        "file",
    }
    assert entry["source"] == config.SOURCE_FRED_REST
    assert entry["mode"] == config.MODE_KEYED
    assert entry["span"]["start"] == "2025-01-01"
    assert entry["span"]["end"] == "2025-10-01"
    assert entry["file"] == "GDP.csv"


# --- TC-5.7 -----------------------------------------------------------------


def test_tc_5_7_end_to_end_without_secret_runs_keyless(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if _series_id(url) == "GDP":
            return _ok(_fredgraph_body("GDP"))
        return fetch_fred.HttpResponse(403, "")

    report = _refresh(cache_dir, series=(GDP, TDSP), environ={}, fred=FakeTransport(handler))

    assert report.mode == config.MODE_KEYLESS
    assert report.get("GDP").status == source_ladder.FRESH
    assert report.get("TDSP").status == source_ladder.MISSING
    entries = _entries(cache_dir)
    assert {entry["mode"] for entry in entries.values()} == {config.MODE_KEYLESS}
    assert _meta(cache_dir)["mode"] == config.MODE_KEYLESS


def test_tc_5_7_blank_secret_counts_as_unset() -> None:
    """Contract aus #1.1: ``FRED_API_KEY: ${{ secrets.X }}`` ohne Secret gilt wie unset."""

    assert fetch_fred.load_api_key({config.FRED_API_KEY_ENV: ""}) is None
    assert fetch_fred.load_api_key({config.FRED_API_KEY_ENV: "   "}) is None
    assert fetch_fred.load_api_key({}) is None
    assert fetch_fred.load_api_key({config.FRED_API_KEY_ENV: " key "}) == "key"


# --- TC-5.8 -----------------------------------------------------------------


def test_tc_5_8_yahoo_primary_is_recorded(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    chart = _chart_body("chart_gspc_daily.json")
    market = FakeTransport(lambda url, timeout: _ok(chart))

    report = _refresh(
        cache_dir,
        series=(GSPC,),
        environ={},
        fred=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        market=market,
    )

    assert report.get("^GSPC").status == source_ladder.FRESH
    entry = _entries(cache_dir)["^GSPC"]
    assert entry["source"] == config.SOURCE_YAHOO
    assert entry["mode"] == config.MODE_KEYLESS
    assert entry["span"]["start"] == "2024-01-01"
    assert entry["span"]["end"] == "2024-12-31"
    assert "query1.finance.yahoo.com" in market.calls[0]
    assert all("stooq.com" not in call for call in market.calls)


def test_tc_5_8_yahoo_rejection_falls_back_to_stooq(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    market = FakeTransport(
        lambda url, timeout: (
            fetch_fred.HttpResponse(403, "") if "yahoo" in url else _ok(STOOQ_CSV_BODY)
        )
    )

    report = _refresh(
        cache_dir,
        series=(GSPC,),
        environ={},
        fred=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        market=market,
    )

    assert report.get("^GSPC").status == source_ladder.FRESH
    entry = _entries(cache_dir)["^GSPC"]
    assert entry["source"] == config.SOURCE_STOOQ
    assert any("stooq.com" in call for call in market.calls)
    assert cache.read_series_csv(cache_dir / "^GSPC.csv")[-1].value == pytest.approx(4765.98)


def test_tc_5_8_yahoo_and_stooq_wall_is_a_gap_not_a_crash(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    market = FakeTransport(
        lambda url, timeout: (
            fetch_fred.HttpResponse(403, "") if "yahoo" in url else _ok(STOOQ_CHALLENGE_BODY)
        )
    )

    report = _refresh(
        cache_dir,
        series=(GSPC,),
        environ={},
        fred=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        market=market,
    )

    assert report.get("^GSPC").status == source_ladder.MISSING
    gap = report.gaps[0]
    assert gap.series_id == "^GSPC"
    assert gap.period_start == GSPC.start
    assert gap.period_end == AS_OF
    assert fetch_market.ANTI_BOT_NOTE in gap.reason
    assert not (cache_dir / "^GSPC.csv").exists()


# --- TC-5.11 ----------------------------------------------------------------


def test_tc_5_11_gap_line_names_series_and_period(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    report = _refresh(cache_dir, series=(GDP,), environ={}, fred=fred)

    gap = report.gaps[0]
    line = gap.line()
    assert line.startswith("GDP: nicht verfügbar")
    assert GDP.start.isoformat() in line
    assert AS_OF.isoformat() in line
    assert "403" in line


def test_tc_5_11_meta_entry_json_is_readable(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    _refresh(cache_dir, series=(GDP,), environ={}, fred=fred)

    document = json.loads((cache_dir / "meta.json").read_text(encoding="utf-8"))
    assert document["series"]["GDP"]["status"] == source_ladder.MISSING


# --- Review-Suggestion #1.2: Totalausfall und Exit-1-Zuordnung ---------------


def test_fetch_report_all_missing_when_every_series_is_rejected(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh(cache_dir, series=(GDP, TDSP), environ={}, fred=fred)

    assert report.all_missing is True
    assert len(report.gaps) == 2
    assert {gap.series_id for gap in report.gaps} == {"GDP", "TDSP"}


def test_fetch_report_not_all_missing_when_one_series_survives(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if _series_id(url) == "GDP":
            return _ok(_fredgraph_body("GDP"))
        return fetch_fred.HttpResponse(403, "")

    report = _refresh(cache_dir, series=(GDP, TDSP), environ={}, fred=FakeTransport(handler))

    assert report.all_missing is False
    assert [gap.series_id for gap in report.gaps] == ["TDSP"]


def _report_for_exit(status: str) -> source_ladder.FetchReport:
    """Ein einzelner Serienreport für die In-Process-Prüfung der Exit-Zuordnung."""

    file_name = "GDP.csv" if status == source_ladder.FRESH else None
    entry = cache.series_entry(
        series_id="GDP",
        title=GDP.title,
        source=config.SOURCE_FRED_KEYLESS,
        url=config.FRED_GRAPHG_CSV_URL,
        mode=config.MODE_KEYLESS,
        status=status,
        fetched_at="2025-01-01T00:00:00",
        period_start=GDP.start,
        period_end=AS_OF,
        file_name=file_name,
    )
    observation_date = date(2025, 1, 1) if status == source_ladder.FRESH else None
    return source_ladder.FetchReport(
        (
            source_ladder.SeriesReport(
                series_id="GDP",
                status=status,
                observation_date=observation_date,
                note_de=None,
                entry=entry,
            ),
        ),
        config.MODE_KEYLESS,
    )


def test_update_dashboard_exit_1_on_total_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _report_for_exit(source_ladder.MISSING)
    monkeypatch.setattr(source_ladder, "refresh_cache", lambda *args, **kwargs: report)

    code = update_dashboard.main(
        ["--refresh", "--from-cache", str(tmp_path / "cache"), "--as-of", AS_OF.isoformat()]
    )

    assert code == 1


def test_update_dashboard_exit_0_when_one_series_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _report_for_exit(source_ladder.FRESH)
    monkeypatch.setattr(source_ladder, "refresh_cache", lambda *args, **kwargs: report)

    code = update_dashboard.main(
        ["--refresh", "--from-cache", str(tmp_path / "cache"), "--as-of", AS_OF.isoformat()]
    )

    assert code == 0
