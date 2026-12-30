"""Acceptance-Tests für Ticket [#8.1] nach QA-Testdesign TC-9.1–TC-9.6.

Kurse ausschließlich aus synthetischen Fixtures unter ``tmp_path``; kein Test
berührt das Netz. TC-9.7 ist die manuelle Live-Checkliste (Yahoo ^BKX).
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest

from core import cache, composite, config, fetch_fred, indicators, source_ladder
from generators import render
from scripts import update_dashboard

REPO_ROOT = Path(__file__).resolve().parents[1]
CORE_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "core"
BACKTEST_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "backtest"
AS_OF = date(2026, 12, 1)
FETCHED_AT = "2026-12-01T05:00:00+00:00"

CORE_SERIES: dict[str, str] = {
    "credit_us": "QUSPAM770A",
    "household_us": "QUSHAM770A",
    "corp_us": "QUSNAM770A",
    "tdsp_us": "TDSP",
    "margin_us": "BOGZ1FL663067003Q",
    "mktcap_us": "NCBEILQ027S",
    "bankfail_us": "BNKTTLA641N",
    "t10y3m_us": "T10Y3M",
    "gdp_us": "GDP",
}
INDEX_SERIES: dict[str, str] = {
    "^GSPC": "index_gspc.csv",
}
BKX = config.SERIES_BY_ID["^BKX"]


def _seed_full_cache(tmp_path: Path, *, include_bank_index: bool = True) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict[str, object]] = {}
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    for series_id, fixture_name in INDEX_SERIES.items():
        shutil.copyfile(BACKTEST_FIXTURES / fixture_name, cache_dir / f"{series_id}.csv")
    if include_bank_index:
        base = date(2026, 11, 1)
        observations = [
            cache.Observation(base + timedelta(days=offset), 90.0 + offset * 0.3)
            for offset in range(30)
        ]
        observations[-1] = cache.Observation(date(2026, 11, 30), 100.0)
        # Genau ein Bar NACH dem Stichtag: Anti-Lookahead-Pin (TC-9.1, FR-004).
        observations.append(cache.Observation(date(2026, 12, 5), 999.0))
        cache.write_series_csv(cache.series_path(cache_dir, "^BKX"), observations)
    series_ids = list(CORE_SERIES.values()) + list(INDEX_SERIES)
    if include_bank_index:
        series_ids.append("^BKX")
    for series_id in series_ids:
        series = config.SERIES_BY_ID[series_id]
        observations = cache.read_series_csv(cache_dir / f"{series_id}.csv")
        entries[series_id] = cache.series_entry(
            series_id=series_id,
            title=series.title,
            source=config.SOURCE_FRED_REST if series.source == config.FRED else config.SOURCE_YAHOO,
            url=config.FRED_API_BASE if series.source == config.FRED else config.YAHOO_CHART_BASE,
            mode="keyless",
            status="fresh",
            fetched_at=FETCHED_AT,
            period_start=observations[0].date,
            period_end=observations[-1].date,
            file_name=f"{series_id}.csv",
        )
    cache.write_meta(cache_dir, entries, mode="keyless", as_of=AS_OF, fetched_at=FETCHED_AT)
    return cache_dir


def _run_cli(cache_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, Path]:
    out_dir = tmp_path / "site"
    monkeypatch.chdir(tmp_path)
    code = update_dashboard.main(
        [
            "--from-cache",
            str(cache_dir),
            "--as-of",
            AS_OF.isoformat(),
            "--out",
            str(out_dir),
        ]
    )
    return code, out_dir


class FakeTransport:
    def __init__(self, handler: Any) -> None:
        self.calls: list[str] = []
        self._handler = handler

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.calls.append(url)
        return self._handler(url, timeout)


def _chart_body(days: list[date]) -> str:
    timestamps = [int(datetime.combine(day, time.min, tzinfo=UTC).timestamp()) for day in days]
    closes = [100.0 + index * 0.01 for index in range(len(days))]
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "timestamp": timestamps,
                        "indicators": {"quote": [{"close": closes}]},
                    }
                ]
            }
        }
    )


def _refresh_bkx(
    cache_dir: Path,
    *,
    series: config.Series,
    market: FakeTransport,
    as_of: date = AS_OF,
    stooq: FakeTransport | None = None,
) -> source_ladder.FetchReport:
    blocked_fred = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    routed_stooq = stooq or FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    return source_ladder.refresh_cache(
        cache_dir,
        as_of,
        series=(series,),
        environ={},
        fred_transport=blocked_fred,
        market_transport=market,
        stooq_transport=routed_stooq,
        sleep=lambda seconds: None,
    )


# --- TC-9.1 -----------------------------------------------------------------


def test_tc_9_1_bank_index_row_has_value_source_weight_and_dash_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    report = composite.build_report(cache_dir, AS_OF)
    reading = report.country("USA").reading(config.KEY_BANK_INDEX)
    assert reading.available is True
    assert reading.value == pytest.approx(100.0)
    assert reading.signal is False
    assert reading.note_de is None

    exit_code, site_dir = _run_cli(cache_dir, tmp_path, monkeypatch)
    assert exit_code == 0
    data = json.loads((site_dir / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
    _ = capsys
    usa = next(country for country in data["countries"] if country["country"] == "USA")
    indicator = next(item for item in usa["indicators"] if item["key"] == config.KEY_BANK_INDEX)
    assert indicator["source"] == config.SOURCE_YAHOO
    assert indicator["data_stand"] == "2026-11-30"
    assert indicator["weight"] == 0.0
    assert indicator["value"] == pytest.approx(100.0)
    assert indicator["signal"] is False

    ratings = data["backtest"]["countries"][0]["indicator_ratings"]
    bank_rating = next(row for row in ratings if row["key"] == config.KEY_BANK_INDEX)
    assert bank_rating["title_de"] == "Bankindex (^BKX)"
    assert bank_rating["role_de"] == config.THESIS_ROLE_BASIS_DE
    assert bank_rating["theses"] == ["these_2"]
    assert config.INDICATOR_BY_KEY[config.KEY_BANK_INDEX].threshold_de == (
        "Rückgang ≥ 20 % vom 12-Monats-Höchststand"
    )


# --- TC-9.2 -----------------------------------------------------------------


def _sdi_dump(cache_dir: Path) -> str:
    sdi = asdict(composite.build_report(cache_dir, AS_OF).country("USA").sdi)
    return json.dumps(sdi, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def test_tc_9_2_sdi_is_byte_identical_with_and_without_bank_index(tmp_path: Path) -> None:
    with_bkx = _seed_full_cache(tmp_path / "with", include_bank_index=True)
    without_bkx = _seed_full_cache(tmp_path / "without", include_bank_index=False)

    assert _sdi_dump(with_bkx) == _sdi_dump(without_bkx)

    readings_with = {
        reading.key: asdict(reading)
        for reading in composite.build_report(with_bkx, AS_OF).country("USA").indicators
    }
    readings_without = {
        reading.key: asdict(reading)
        for reading in composite.build_report(without_bkx, AS_OF).country("USA").indicators
    }
    assert set(readings_with) == set(readings_without)
    assert readings_with[config.KEY_BANK_INDEX] != readings_without[config.KEY_BANK_INDEX]
    for key, reading in readings_without.items():
        if key == config.KEY_BANK_INDEX:
            continue
        assert readings_with[key] == reading

    debt_weight = sum(
        spec.weight for spec in config.INDICATOR_SPECS if spec.family == config.FAMILY_DEBT
    )
    confirmation_weight = sum(
        spec.weight for spec in config.INDICATOR_SPECS if spec.family == config.FAMILY_CONFIRMATION
    )
    assert debt_weight == pytest.approx(0.80)
    assert confirmation_weight == pytest.approx(0.20)
    assert config.INDICATOR_BY_KEY[config.KEY_BANK_INDEX].weight == 0.0


# --- TC-9.3 -----------------------------------------------------------------


def test_tc_9_3_backtest_has_bank_index_signal_and_keeps_bank_failures(
    tmp_path: Path,
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    signals = render._signals_for("USA", history)
    signal_keys = [signal.key for signal in signals]
    assert "USA.bank_failures" in signal_keys
    assert "USA.bank_index" in signal_keys
    assert not any(".ki_" in key for key in signal_keys)

    document = render.build_document(cache_dir, AS_OF)
    country_backtest = next(
        item for item in document["backtest"]["countries"] if item["country"] == "USA"
    )
    keys = [
        row["key"] for row in country_backtest["indicator_ratings"] if row["kind"] == "signalreihe"
    ]
    assert config.KEY_BANK_FAILURES in keys
    assert config.KEY_BANK_INDEX in keys


# --- TC-9.4 -----------------------------------------------------------------


def test_tc_9_4_missing_bank_index_is_unavailable_and_run_continues(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_dir = _seed_full_cache(tmp_path, include_bank_index=False)
    reading = composite.build_report(cache_dir, AS_OF).country("USA").reading(config.KEY_BANK_INDEX)
    assert reading.available is False
    assert reading.signal is False
    assert reading.note_de == "nicht verfügbar"

    exit_code, _site_dir = _run_cli(cache_dir, tmp_path, monkeypatch)
    output = capsys.readouterr().out
    assert exit_code == 0
    assert "^BKX: nicht verfügbar" in output


# --- TC-9.5 -----------------------------------------------------------------


def test_tc_9_5_fresh_chart_200_passes_density_guard_without_stooq(tmp_path: Path) -> None:
    series = replace(BKX, start=date(2024, 1, 1))
    as_of = date(2025, 1, 1)
    days = [date(2024, 1, 2) + timedelta(days=offset) for offset in range(260)]
    market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, _chart_body(days)))
    stooq = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh_bkx(
        tmp_path / "cache", series=series, market=market, as_of=as_of, stooq=stooq
    )

    assert report.get("^BKX").status == source_ladder.FRESH
    entry = cache.read_series_entries(tmp_path / "cache")["^BKX"]
    assert entry["source"] == config.SOURCE_YAHOO
    assert entry["mode"] == config.MODE_KEYLESS
    assert len(market.calls) == 1
    assert not any("stooq.com" in call for call in market.calls)
    assert not stooq.calls


def test_tc_9_5_density_violation_is_honest_missing_without_stooq(tmp_path: Path) -> None:
    series = replace(BKX, start=date(2024, 1, 1))
    as_of = date(2025, 1, 1)
    days = [date(2024, 1, 2) + timedelta(days=offset) for offset in range(0, 250, 50)]
    market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, _chart_body(days)))
    stooq = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh_bkx(
        tmp_path / "cache", series=series, market=market, as_of=as_of, stooq=stooq
    )

    assert report.get("^BKX").status == source_ladder.MISSING
    gap = report.gaps[0]
    assert "Dichte" in gap.reason
    assert "Stooq" in gap.reason
    assert not stooq.calls


def test_tc_9_5_http_403_is_missing_with_full_configured_period(tmp_path: Path) -> None:
    market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    report = _refresh_bkx(tmp_path / "cache", series=BKX, market=market)
    expected_report = report.get("^BKX")
    assert expected_report.status == source_ladder.MISSING
    gap = report.gaps[0]
    assert gap.series_id == "^BKX"
    assert gap.period_start == date(1993, 2, 22)
    assert gap.period_end == AS_OF
    assert "403" in gap.reason


def test_tc_9_5_garbage_json_is_missing(tmp_path: Path) -> None:
    market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, "kein json"))
    report = _refresh_bkx(tmp_path / "cache", series=BKX, market=market)
    assert report.get("^BKX").status == source_ladder.MISSING
    assert "ungültiges JSON" in report.gaps[0].reason


def test_tc_9_5_timeout_is_missing(tmp_path: Path) -> None:
    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        raise TimeoutError("transport")

    report = _refresh_bkx(tmp_path / "cache", series=BKX, market=FakeTransport(handler))
    assert report.get("^BKX").status == source_ladder.MISSING
    assert "TimeoutError" in report.gaps[0].reason


def test_tc_9_5_stale_cache_survives_403(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    seeded = [
        cache.Observation(date(2024, 11, 29), 119.0),
        cache.Observation(date(2024, 11, 30), 120.0),
    ]
    cache.write_series_csv(cache_dir / "^BKX.csv", seeded)
    market = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh_bkx(cache_dir, series=BKX, market=market)

    series_report = report.get("^BKX")
    assert series_report.status == source_ladder.STALE
    assert series_report.observation_date == date(2024, 11, 30)
    note = series_report.note_de or ""
    assert "2024-11-30" in note
    assert "403" in note
    assert report.gaps == ()
    assert cache.read_series_csv(cache_dir / "^BKX.csv") == seeded
    assert cache.read_series_entries(cache_dir)["^BKX"]["error"]


# --- TC-9.6 -----------------------------------------------------------------


def test_tc_9_6_bank_index_config_and_spec_pins() -> None:
    bkx = config.SERIES_BY_ID["^BKX"]
    assert bkx.start == date(1993, 2, 22)
    assert bkx.source == config.YAHOO
    assert bkx.stooq_symbol is None
    assert config.COUNTRY_SERIES["USA"][config.KEY_BANK_INDEX] == ("^BKX",)

    spec = config.INDICATOR_BY_KEY[config.KEY_BANK_INDEX]
    assert spec.family == config.FAMILY_OBSERVATION
    assert spec.weight == 0.0
    assert spec.threshold_de == "Rückgang ≥ 20 % vom 12-Monats-Höchststand"
    assert spec.has_signal_threshold is True
    assert "Bankindex" in spec.title_de

    new_observation_keys = {
        config.KEY_CREDIT_CARD_DELINQUENCY,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_GOV_INTEREST,
    }
    existing = tuple(
        (item.key, item.family, item.weight, item.threshold_de)
        for item in config.INDICATOR_SPECS
        if item.key != config.KEY_BANK_INDEX and item.key not in new_observation_keys
    )
    assert existing == (
        (
            config.KEY_CREDIT_GAP,
            config.FAMILY_DEBT,
            0.30,
            "> 10 pp",
        ),
        (
            config.KEY_HOUSEHOLD_DEBT,
            config.FAMILY_DEBT,
            0.15,
            "3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp",
        ),
        (
            config.KEY_CORPORATE_DEBT,
            config.FAMILY_DEBT,
            0.15,
            "3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp",
        ),
        (
            config.KEY_DEBT_SERVICE,
            config.FAMILY_DEBT,
            0.10,
            "> 14 %",
        ),
        (
            config.KEY_MARGIN_DEBT,
            config.FAMILY_DEBT,
            0.10,
            "> 2,0 %",
        ),
        (
            config.KEY_YIELD_CURVE,
            config.FAMILY_CONFIRMATION,
            0.20,
            "≤ 0 pp (Inversion)",
        ),
        (
            config.KEY_BANK_FAILURES,
            config.FAMILY_OBSERVATION,
            0.00,
            '> 10/Jahr = „Umverteilung im Gang"',
        ),
        (
            config.KEY_HOUSE_PRICE_GAP,
            config.FAMILY_OBSERVATION,
            0.00,
            "> 11 %",
        ),
        (
            config.KEY_SLOOS_CI,
            config.FAMILY_OBSERVATION,
            0.00,
            "> 20 pp Netto-Straffung",
        ),
        (
            config.KEY_BIS_DSR,
            config.FAMILY_OBSERVATION,
            0.00,
            "> 1,4 pp über langfristigem Mittel",
        ),
        (
            config.KEY_YIELD_10Y2Y,
            config.FAMILY_OBSERVATION,
            0.00,
            "≤ 0 pp (Inversion)",
        ),
    )

    source = (REPO_ROOT / "core" / "config.py").read_text(encoding="utf-8")
    assert "KBE" in source
    assert "2005-11-15" in source
