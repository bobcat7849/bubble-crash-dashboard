"""Acceptance-Tests für Ticket [#8.3] nach QA-Testdesign TC-11.1–TC-11.10.

Alles läuft über die Cache-Seam mit synthetischen CSV-Fixtures unter ``tmp_path``;
Deallisten-Views nutzen Fixture-Dateien, nie den committeten Inhalt (DoR).
"""

from __future__ import annotations

import json
import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from core import ai_debt, cache, composite, config, fetch_sec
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

QUARTER_DATES = [
    date(2025, 9, 30),
    date(2025, 12, 31),
    date(2026, 3, 31),
    date(2026, 6, 30),
]
QUARTER_LABELS = ["2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2"]


def _firm(
    name: str,
    ticker: str,
    cik: int,
    month: int,
    day: int,
    start: date = date(2025, 9, 30),
) -> config.BasketFirm:
    return config.BasketFirm(
        name=name,
        ticker=ticker,
        cik=cik,
        fye_month=month,
        fye_day=day,
        start=start,
        capex_tags=("CapexTag",),
        ocf_tags=("OcfTag",),
        debt_tags=("DebtTag",),
        cash_tags=("CashTag",),
    )


FIRMA_A = _firm("Firma A", "FIA", 1111111, 12, 31)
FIRMA_B = _firm("Firma B", "FIB", 2222222, 6, 30)


def _observations(values: list[float], dates: list[date] | None = None) -> list[cache.Observation]:
    actual_dates = QUARTER_DATES if dates is None else dates
    return [
        cache.Observation(day, float(value))
        for day, value in zip(actual_dates, values, strict=True)
    ]


def _write_metric(
    cache_dir: Path,
    firm: config.BasketFirm,
    metric: str,
    values: list[float],
    dates: list[date] | None = None,
) -> None:
    path = cache.series_path(cache_dir, config.ai_series_id(firm, metric))
    cache.write_series_csv(path, _observations(values, dates))


def _write_meta(cache_dir: Path, as_of: date = AS_OF) -> None:
    entries: dict[str, dict[str, object]] = {}
    firm_by_metric: dict[str, tuple[config.BasketFirm, str]] = {}
    for firm in config.AI_BASKET:
        for metric in config.AI_METRICS:
            firm_by_metric[config.ai_series_id(firm, metric)] = (firm, metric)
    for path in sorted(cache_dir.glob("*.csv")):
        series_id = path.stem
        observations = cache.read_series_csv(path)
        if not observations:
            continue
        if series_id in config.SERIES_BY_ID:
            series = config.SERIES_BY_ID[series_id]
            source = (
                config.SOURCE_FRED_REST if series.source == config.FRED else config.SOURCE_YAHOO
            )
            title = series.title
            url = config.FRED_API_BASE if series.source == config.FRED else config.YAHOO_CHART_BASE
        elif series_id in firm_by_metric:
            firm, metric = firm_by_metric[series_id]
            source = config.SOURCE_SEC
            title = f"{firm.name}: {config.AI_METRIC_TITLES_DE[metric]}"
            url = fetch_sec.companyfacts_url(firm.cik)
        else:
            continue
        entries[series_id] = cache.series_entry(
            series_id=series_id,
            title=title,
            source=source,
            url=url,
            mode="keyless",
            status="fresh",
            fetched_at=FETCHED_AT,
            period_start=observations[0].date,
            period_end=observations[-1].date,
            file_name=path.name,
        )
    cache.write_meta(cache_dir, entries, mode="keyless", as_of=as_of, fetched_at=FETCHED_AT)


def _seed_base_cache(tmp_path: Path) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    shutil.copyfile(BACKTEST_FIXTURES / "index_gspc.csv", cache_dir / "^GSPC.csv")
    return cache_dir


def _seed_two_firms(
    cache_dir: Path,
    *,
    include_firm_b_cash: bool = True,
    include_oas: bool = True,
) -> None:
    _write_metric(cache_dir, FIRMA_A, config.METRIC_CAPEX, [20, 25, 30, 35])
    _write_metric(cache_dir, FIRMA_A, config.METRIC_OCF, [30, 30, 30, 30])
    _write_metric(cache_dir, FIRMA_A, config.METRIC_DEBT, [80, 95, 90, 110])
    _write_metric(cache_dir, FIRMA_A, config.METRIC_CASH, [50, 50, 60, 60])

    _write_metric(cache_dir, FIRMA_B, config.METRIC_CAPEX, [10, 10, 10, 10])
    _write_metric(cache_dir, FIRMA_B, config.METRIC_OCF, [12, 12, 12, 12])
    _write_metric(cache_dir, FIRMA_B, config.METRIC_DEBT, [40, 40, 40, 55])
    if include_firm_b_cash:
        _write_metric(cache_dir, FIRMA_B, config.METRIC_CASH, [20, 20, 20, 20])
    if include_oas:
        for series_id, values in (
            ("BAMLC0A0CM", [1.0, 1.1, 1.05, 1.03]),
            ("BAMLC0A4CBBB", [1.2, 1.3, 1.29, 1.28]),
            ("BAMLH0A0HYM2", [3.5, 3.8, 3.95, 3.91]),
        ):
            path = cache.series_path(cache_dir, series_id)
            cache.write_series_csv(path, _observations(values))
    _write_meta(cache_dir)


def _write_deals_fixture(tmp_path: Path, content: object, name: str = "deals.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


VALID_DEALS = [
    {
        "emittent": "Beispiel AG",
        "betrag_usd": 30000000000,
        "datum": "2025-11-03",
        "quelle": "https://example.invalid/q1",
    },
    {
        "emittent": "Test Corp",
        "betrag_usd": 15000000000,
        "datum": "2026-11-05",
        "quelle": "https://example.invalid/q2",
    },
]


def _two_firm_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, FIRMA_B))
    deals_path = _write_deals_fixture(tmp_path, VALID_DEALS)
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", deals_path)
    cache_dir = _seed_base_cache(tmp_path)
    _seed_two_firms(cache_dir)
    return cache_dir, deals_path


def _quarter_values(section: dict[str, Any], firm_name: str) -> list[Any]:
    firm_view = section["firms"][firm_name]
    assert firm_view["available"] is True
    return [item["value"] for item in firm_view["quarters"]]


def _aggregate_values(section: dict[str, Any]) -> list[Any]:
    return [item["value"] for item in section["aggregate"]]


def _assert_no_none(value: Any) -> None:
    assert value is not None
    if isinstance(value, dict):
        for item in value.values():
            _assert_no_none(item)
    elif isinstance(value, list):
        for item in value:
            _assert_no_none(item)


# --- TC-11.1 -----------------------------------------------------------------


def test_tc_11_1_offline_run_renders_ai_debt_section_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, _deals = _two_firm_setup(tmp_path, monkeypatch)
    out_dir = tmp_path / "site"
    monkeypatch.chdir(tmp_path)
    exit_code = update_dashboard.main(
        ["--from-cache", str(cache_dir), "--as-of", AS_OF.isoformat(), "--out", str(out_dir)]
    )
    html = (out_dir / "dashboard.html").read_text(encoding="utf-8")
    data = json.loads((out_dir / "data" / "dashboard_data.json").read_text(encoding="utf-8"))

    assert exit_code == 0
    assert config.AI_DEBT_SECTION_TITLE_DE not in html
    assert config.AI_DEBT_DEMARCATION_NOTE_DE not in html
    for title in (
        config.AI_DEBT_GAP_TITLE_DE,
        config.AI_DEBT_NET_DEBT_TITLE_DE,
        config.AI_DEBT_EMISSIONS_TITLE_DE,
        *config.AI_DEBT_SPREADS_IDS,
    ):
        assert title in html
    assert config.AI_DEBT_SPREAD_NOTE_DE in html
    for column in ("Emittent", "Betrag", "Datum", "Quelle"):
        assert column in html
    assert "Datenstand" in html
    assert config.SOURCE_SEC in html
    assert "ki_schulden" in data


# --- TC-11.2 -----------------------------------------------------------------


def test_tc_11_2_hand_calculated_derivations_and_basket_sums(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, _deals = _two_firm_setup(tmp_path, monkeypatch)
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF)

    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    assert _quarter_values(gap, "Firma A") == [-10.0, -5.0, 0.0, 5.0]
    assert _quarter_values(gap, "Firma B") == [-2.0, -2.0, -2.0, -2.0]
    assert _aggregate_values(gap) == [-12.0, -7.0, -2.0, 3.0]
    assert [row["quarter"] for row in gap["aggregate"]] == QUARTER_LABELS

    net = ki["sizes"][config.AI_DEBT_NET_DEBT_KEY]
    assert _quarter_values(net, "Firma A") == [30.0, 45.0, 30.0, 50.0]
    assert _quarter_values(net, "Firma B") == [20.0, 20.0, 20.0, 35.0]
    assert _aggregate_values(net) == [50.0, 65.0, 50.0, 85.0]

    emissions = ki["sizes"][config.AI_DEBT_EMISSIONS_KEY]
    assert _quarter_values(emissions, "Firma A") == ["—", 15.0, -5.0, 20.0]
    assert _quarter_values(emissions, "Firma B") == ["—", 0.0, 0.0, 15.0]
    assert _aggregate_values(emissions) == ["—", 15.0, -5.0, 35.0]


# --- Review-Suggestion: Emissions-Adjazenz (FR-004) ------------------------


def test_review_suggestion_emissions_only_adjacent_calendar_quarters_differenced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, FIRMA_B))
    cache_dir = _seed_base_cache(tmp_path)
    a_dates = [date(2025, 9, 30), date(2025, 12, 31), date(2026, 3, 31), date(2026, 9, 30)]
    _write_metric(cache_dir, FIRMA_A, config.METRIC_DEBT, [80, 95, 90, 110], a_dates)
    _write_metric(cache_dir, FIRMA_B, config.METRIC_DEBT, [40, 40, 40, 55])
    deals_path = _write_deals_fixture(tmp_path, [])

    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)
    emissions = ki["sizes"][config.AI_DEBT_EMISSIONS_KEY]

    assert _quarter_values(emissions, "Firma A") == ["—", 15.0, -5.0, "—"]
    assert [row["quarter"] for row in emissions["firms"]["Firma A"]["quarters"]] == [
        "2025-Q3",
        "2025-Q4",
        "2026-Q1",
        "2026-Q3",
    ]
    by_quarter = {row["quarter"]: row for row in emissions["aggregate"]}
    assert by_quarter["2026-Q2"]["value"] == 15.0
    assert "Firma A" in by_quarter["2026-Q2"]["missing_firms"]
    assert by_quarter["2026-Q3"]["value"] == "—"


# --- TC-11.3 -----------------------------------------------------------------


def test_tc_11_3_q4_from_fy_minus_nine_month_ytd_flows_into_derivation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    firma_c = _firm("Firma C", "FIC", 3333333, 6, 30, start=date(2025, 9, 30))

    def row(start: str, end: str, val: float, form: str, filed: str) -> dict[str, Any]:
        return {"start": start, "end": end, "val": val, "form": form, "filed": filed}

    def doc(tag: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
        return {"facts": {"us-gaap": {tag: {"units": {"USD": rows}}}}}

    capex_doc = doc(
        "CapexTag",
        [
            # Vorjahr: Q4-FY ohne Q1-Q3 darf keinen Jahresgrenzen-Abzug erzeugen.
            row("2024-07-01", "2025-06-30", 50.0, "10-K", "2025-08-01"),
            row("2025-07-01", "2025-09-30", 12.0, "10-Q", "2025-11-01"),
            row("2025-07-01", "2025-12-31", 30.0, "10-Q", "2026-02-01"),
            row("2025-07-01", "2026-03-31", 45.0, "10-Q", "2026-05-01"),
            row("2025-07-01", "2026-06-30", 60.0, "10-K", "2026-08-15"),
        ],
    )
    ocf_doc = doc(
        "OcfTag",
        [
            row("2025-07-01", "2025-09-30", 3.0, "10-Q", "2025-11-01"),
            row("2025-07-01", "2025-12-31", 6.0, "10-Q", "2026-02-01"),
            row("2025-07-01", "2026-03-31", 9.0, "10-Q", "2026-05-01"),
            row("2025-07-01", "2026-06-30", 12.0, "10-K", "2026-08-15"),
        ],
    )
    capex = fetch_sec.parse_companyfacts(capex_doc, firma_c)[config.METRIC_CAPEX]
    ocf = fetch_sec.parse_companyfacts(ocf_doc, firma_c)[config.METRIC_OCF]
    assert [item.value for item in capex] == [12.0, 18.0, 15.0, 15.0]
    assert capex[3].value != 60.0

    cache_dir = _seed_base_cache(tmp_path)
    cache.write_series_csv(
        cache.series_path(cache_dir, config.ai_series_id(firma_c, config.METRIC_CAPEX)), capex
    )
    cache.write_series_csv(
        cache.series_path(cache_dir, config.ai_series_id(firma_c, config.METRIC_OCF)), ocf
    )
    monkeypatch.setattr(config, "AI_BASKET", (firma_c,))
    _write_meta(cache_dir)
    deals_path = _write_deals_fixture(tmp_path, [])
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)
    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    assert _quarter_values(gap, "Firma C") == [9.0, 15.0, 12.0, 12.0]
    assert [row["quarter"] for row in gap["aggregate"]] == QUARTER_LABELS


# --- TC-11.4 -----------------------------------------------------------------


def test_tc_11_4_fiscal_quartals_map_to_calendar_by_end_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oracle = _firm("Oracle-Muster", "ORCX", 4444444, 5, 31, start=date(2025, 8, 31))
    cache_dir = _seed_base_cache(tmp_path)
    _seed_two_firms(cache_dir, include_oas=False)
    _write_metric(
        cache_dir,
        oracle,
        config.METRIC_DEBT,
        [100.0],
        dates=[date(2025, 8, 31)],
    )
    _write_metric(
        cache_dir,
        oracle,
        config.METRIC_CASH,
        [40.0],
        dates=[date(2025, 8, 31)],
    )
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_B, oracle))
    _write_meta(cache_dir)
    deals_path = _write_deals_fixture(tmp_path, [])
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)

    net = ki["sizes"][config.AI_DEBT_NET_DEBT_KEY]
    assert [row["quarter"] for row in net["firms"]["Firma B"]["quarters"]] == QUARTER_LABELS
    oracle_quarters = net["firms"]["Oracle-Muster"]["quarters"]
    assert len(oracle_quarters) == 1
    assert oracle_quarters[0]["quarter"] == "2025-Q3"
    assert oracle_quarters[0]["value"] == 60.0


# --- TC-11.5 -----------------------------------------------------------------


def test_tc_11_5_missing_cash_tag_is_unavailable_and_basket_names_firm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, FIRMA_B))
    cache_dir = _seed_base_cache(tmp_path)
    _seed_two_firms(cache_dir, include_firm_b_cash=False, include_oas=False)
    deals_path = _write_deals_fixture(tmp_path, [])
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)

    net = ki["sizes"][config.AI_DEBT_NET_DEBT_KEY]
    assert net["firms"]["Firma B"] == {
        "available": False,
        "quarters": "nicht verfügbar",
    }
    assert _aggregate_values(net) == [30.0, 45.0, 30.0, 50.0]
    assert all("Firma B" in row["missing_firms"] for row in net["aggregate"])
    assert "Firma B" in net["missing_firms"]

    html = render.render_dashboard(
        cache_dir, AS_OF, tmp_path / "site", mode="offline"
    ).html_path.read_text(encoding="utf-8")
    assert "Firma B" in html
    assert "nicht verfügbar" in html


def test_tc_11_5_short_history_firm_is_named_missing_before_2025(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    short = _firm("CoreWeave", "CRWV", 1769628, 12, 31, start=date(2024, 12, 31))
    cache_dir = _seed_base_cache(tmp_path)
    extended_dates = [date(2024, 9, 30), date(2024, 12, 31), *QUARTER_DATES]
    _write_metric(cache_dir, FIRMA_A, config.METRIC_CAPEX, [10, 20, 20, 25, 30, 35], extended_dates)
    _write_metric(cache_dir, FIRMA_A, config.METRIC_OCF, [5, 30, 30, 30, 30, 30], extended_dates)
    _write_metric(
        cache_dir,
        short,
        config.METRIC_CAPEX,
        [15.0],
        dates=[date(2024, 12, 31)],
    )
    _write_metric(
        cache_dir,
        short,
        config.METRIC_OCF,
        [7.0],
        dates=[date(2024, 12, 31)],
    )
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, short))
    _write_meta(cache_dir)
    deals_path = _write_deals_fixture(tmp_path, [])
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)
    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    by_quarter = {row["quarter"]: row for row in gap["aggregate"]}
    assert by_quarter["2024-Q3"]["value"] == 5.0
    assert "CoreWeave" in by_quarter["2024-Q3"]["missing_firms"]
    assert by_quarter["2024-Q4"]["missing_firms"] == []


def test_tc_11_5_size_missing_for_all_firms_is_unavailable_not_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, FIRMA_B))
    cache_dir = _seed_base_cache(tmp_path)
    _seed_two_firms(cache_dir, include_oas=False)
    for firm in (FIRMA_A, FIRMA_B):
        cache.series_path(cache_dir, config.ai_series_id(firm, config.METRIC_CASH)).unlink()
    _write_meta(cache_dir)
    deals_path = _write_deals_fixture(tmp_path, [])
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)

    net = ki["sizes"][config.AI_DEBT_NET_DEBT_KEY]
    assert net["available"] is False
    assert net["aggregate"] == "nicht verfügbar"
    assert set(net["missing_firms"]) == {"Firma A", "Firma B"}
    assert net["firms"]["Firma A"]["quarters"] == "nicht verfügbar"
    _assert_no_none(net)


# --- TC-11.6 -----------------------------------------------------------------


def test_tc_11_6_spreads_have_value_history_stand_note_no_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, _deals = _two_firm_setup(tmp_path, monkeypatch)
    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    ki = result.document["ki_schulden"]
    html = result.html_path.read_text(encoding="utf-8")

    assert config.AI_DEBT_SPREAD_NOTE_DE in html
    for series_id, expected_value in (
        ("BAMLC0A0CM", 1.03),
        ("BAMLC0A4CBBB", 1.28),
        ("BAMLH0A0HYM2", 3.91),
    ):
        spread = ki["spreads"]["series"][series_id]
        assert spread["available"] is True
        assert spread["value"] == pytest.approx(expected_value)
        assert spread["data_stand"] == "2026-06-30"
        assert len(spread["history"]) == 4
        assert spread["sparkline_points"]
        assert "threshold" not in spread
        assert "signal" not in spread
        assert series_id in html

    backtest_signals = [
        row["key"]
        for country in result.document["backtest"]["countries"]
        for row in country["indicator_ratings"]
        if row["kind"] == "signalreihe"
    ]
    assert not any(".ki_" in key for key in backtest_signals)
    assert not any(
        series_id in key for series_id in config.AI_DEBT_SPREADS_IDS for key in backtest_signals
    )


# --- TC-11.7 -----------------------------------------------------------------


def test_tc_11_7_sdi_and_backtest_unchanged_with_and_without_ai_debt_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "AI_BASKET", (FIRMA_A, FIRMA_B))
    with_dir = _seed_base_cache(tmp_path / "with")
    _seed_two_firms(with_dir, include_oas=True)
    without_dir = _seed_base_cache(tmp_path / "without")
    _write_meta(without_dir)
    valid_deals = _write_deals_fixture(tmp_path, VALID_DEALS)
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", valid_deals)
    with_doc = render.build_document(with_dir, AS_OF)
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", tmp_path / "missing-deals.json")
    without_doc = render.build_document(without_dir, AS_OF)

    assert json.dumps(with_doc["countries"], sort_keys=True) == json.dumps(
        without_doc["countries"], sort_keys=True
    )
    assert json.dumps(with_doc["backtest"], sort_keys=True) == json.dumps(
        without_doc["backtest"], sort_keys=True
    )
    signal_keys = [
        row["key"]
        for country in with_doc["backtest"]["countries"]
        for row in country["indicator_ratings"]
        if row["kind"] == "signalreihe"
    ]
    assert not any(".ki_" in key for key in signal_keys)
    assert (
        composite.build_report(with_dir, AS_OF).to_dict()
        == composite.build_report(without_dir, AS_OF).to_dict()
    )


# --- TC-11.8 -----------------------------------------------------------------


def test_tc_11_8_ki_schulden_json_deterministic_pinned_and_page_light(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, _deals = _two_firm_setup(tmp_path, monkeypatch)
    first_dir = tmp_path / "site_first"
    second_dir = tmp_path / "site_second"
    render.render_dashboard(cache_dir, AS_OF, first_dir, mode="keyless")
    render.render_dashboard(cache_dir, AS_OF, second_dir, mode="keyless")

    for name in ("dashboard.html", "index.html", "data/dashboard_data.json"):
        assert (first_dir / name).read_bytes() == (second_dir / name).read_bytes()

    raw = (first_dir / "data" / "dashboard_data.json").read_text(encoding="utf-8")
    document = json.loads(raw)
    assert (
        json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
        == raw
    )
    ki = document["ki_schulden"]
    assert set(ki["sizes"]) == {
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_NET_DEBT_KEY,
        config.AI_DEBT_EMISSIONS_KEY,
    }
    for size in ki["sizes"].values():
        assert set(size) == {
            "key",
            "title_de",
            "definition_de",
            "source_de",
            "unit_de",
            "available",
            "missing_firms",
            "aggregate",
            "firms",
            "bridge",
        }
    assert set(ki["spreads"]["series"]) == set(config.AI_DEBT_SPREADS_IDS)
    assert set(ki["spreads"]) == {
        "title_de",
        "definition_de",
        "source_de",
        "note_de",
        "series",
    }
    assert set(ki["deals"]) == {
        "title_de",
        "label_de",
        "source_de",
        "incomplete_note_de",
        "total_title_de",
        "timeline_title_de",
        "available",
        "status_de",
        "entries",
        "total_usd",
        "total_display_de",
        "by_issuer",
        "timeline",
        "messages",
    }
    assert isinstance(ki["notes"], list) and ki["notes"]
    _assert_no_none(ki)
    assert (first_dir / "dashboard.html").stat().st_size <= 500 * 1024


# --- TC-11.9 -----------------------------------------------------------------


def test_tc_11_9_methodik_strings_follow_patched_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, _deals = _two_firm_setup(tmp_path, monkeypatch)
    monkeypatch.setattr(config, "AI_DEBT_GAP_DEFINITION_DE", "GEPATCHTE-DEFINITION-XYZ")
    monkeypatch.setattr(config, "AI_DEBT_SPREADS_SOURCE_DE", "GEPATCHTE-HERKUNFT-XYZ")

    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    html = result.html_path.read_text(encoding="utf-8")

    assert "GEPATCHTE-DEFINITION-XYZ" in html
    assert "GEPATCHTE-HERKUNFT-XYZ" in html
    assert (
        result.document["ki_schulden"]["sizes"][config.AI_DEBT_GAP_KEY]["definition_de"]
        == "GEPATCHTE-DEFINITION-XYZ"
    )


# --- TC-11.10 ----------------------------------------------------------------


def test_tc_11_10_deals_render_valid_invalid_and_missing_with_curated_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir, deals_path = _two_firm_setup(tmp_path, monkeypatch)

    valid_result = render.render_dashboard(
        cache_dir, AS_OF, tmp_path / "valid_site", mode="offline"
    )
    valid_html = valid_result.html_path.read_text(encoding="utf-8")
    assert "Beispiel AG" in valid_html
    assert "30,0 Mrd. USD" in valid_html
    assert "2025-11-03" in valid_html
    assert "https://example.invalid/q1" in valid_html
    assert config.AI_DEBT_CURATED_LABEL_DE in valid_html
    deals_card = re.compile(
        rf'<div class="card">\s*<h4>{re.escape(config.AI_DEBT_DEALS_TITLE_DE)}</h4>'
    )
    assert deals_card.search(valid_html)

    mixed = [
        VALID_DEALS[0],
        {"emittent": "Ohne Quelle", "betrag_usd": 10, "datum": "2025-01-01"},
    ]
    mixed_path = _write_deals_fixture(tmp_path, mixed, "mixed.json")
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", mixed_path)
    mixed_result = render.render_dashboard(
        cache_dir, AS_OF, tmp_path / "mixed_site", mode="offline"
    )
    mixed_html = mixed_result.html_path.read_text(encoding="utf-8")
    assert "Beispiel AG" in mixed_html
    assert "Ohne Quelle" not in mixed_html
    assert "Eintrag 2" in mixed_html
    assert "übersprungen" in mixed_html
    assert mixed_result.document["ki_schulden"]["deals"]["messages"]
    assert config.AI_DEBT_CURATED_LABEL_DE in mixed_html

    monkeypatch.setattr(config, "CURATED_DEALS_PATH", tmp_path / "fehlt.json")
    missing_result = render.render_dashboard(
        cache_dir, AS_OF, tmp_path / "missing_site", mode="offline"
    )
    missing_html = missing_result.html_path.read_text(encoding="utf-8")
    deals = missing_result.document["ki_schulden"]["deals"]
    assert deals["available"] is False
    assert deals["status_de"] == "nicht verfügbar"
    assert "nicht verfügbar" in missing_html
    assert config.AI_DEBT_CURATED_LABEL_DE in missing_html
    assert deals_card.search(missing_html)
    assert deals["messages"]
    assert deals_path.is_file()
