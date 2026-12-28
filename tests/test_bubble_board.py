"""Fast-Path-Tests TC-12.1–TC-12.6 (FR-025, FR-028–FR-030, design.md D-18).

Alle Läufe nutzen synthetische Cache-Fixtures unter ``tmp_path`` oder injizierte
Fake-Transporte — kein Netz, keine Shipped-Data-Assertions.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from core import cache, composite, config, fetch_fred, fetch_treasury, source_ladder
from generators import render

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


def _month_ends(start_year: int, start_month: int, count: int) -> list[date]:
    import calendar

    points: list[date] = []
    year, month = start_year, start_month
    for _ in range(count):
        day = calendar.monthrange(year, month)[1]
        points.append(date(year, month, day))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return points


def _seed_cache(tmp_path: Path, *, include_new_observations: bool = True) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    shutil.copyfile(BACKTEST_FIXTURES / "index_gspc.csv", cache_dir / "^GSPC.csv")
    cache.write_series_csv(
        cache.series_path(cache_dir, "^BKX"),
        [
            cache.Observation(date(2024, 11, 29), 100.0),
            cache.Observation(date(2025, 11, 28), 90.0),
            cache.Observation(date(2026, 6, 30), 130.0),
            cache.Observation(date(2026, 11, 30), 100.0),
        ],
    )
    if include_new_observations:
        cache.write_series_csv(
            cache.series_path(cache_dir, "DRCCLACBS"),
            [
                cache.Observation(date(2025, 6, 30), 3.0),
                cache.Observation(date(2026, 9, 30), 2.83),
            ],
        )
        cache.write_series_csv(
            cache.series_path(cache_dir, "DRBLACBS"),
            [cache.Observation(date(2026, 6, 30), 1.27)],
        )
        cache.write_series_csv(
            cache.series_path(cache_dir, "BAA10Y"),
            [cache.Observation(date(2026, 11, 28), 1.60)],
        )
        interest_dates = _month_ends(2025, 11, 13)
        cache.write_series_csv(
            cache.series_path(cache_dir, config.TREASURY_INTEREST_SERIES_ID),
            [cache.Observation(day, 100.0) for day in interest_dates],
        )
        cache.write_series_csv(
            cache.series_path(cache_dir, config.TREASURY_DEBT_SERIES_ID),
            [
                cache.Observation(date(2026, 11, 28), 39000.0),
                cache.Observation(date(2026, 11, 30), 40000.0),
            ],
        )
        cache.write_series_csv(
            cache.series_path(cache_dir, config.TREASURY_DEBT_PUBLIC_SERIES_ID),
            [
                cache.Observation(date(2026, 11, 28), 32000.0),
                cache.Observation(date(2026, 11, 30), 33000.0),
            ],
        )
    cache.write_meta(cache_dir, {}, mode="keyless", as_of=AS_OF, fetched_at=FETCHED_AT)
    return cache_dir


class FakeTransport:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.calls.append(url)
        status, body = self._handler(url)
        return fetch_fred.HttpResponse(status, body)


# --- TC-12.1: Treasury-Fiscal-Data-Abruf und Staatszinslast -----------------


def test_tc_12_1_treasury_fetch_parses_and_ladder_records_source(tmp_path: Path) -> None:
    interest_rows = {
        "data": [
            {
                "record_date": "2026-11-30",
                "expense_type_desc": "Treasury Notes",
                "month_expense_amt": "45006031484.36",
            },
            {
                "record_date": "2026-11-30",
                "expense_type_desc": "Treasury Bonds",
                "month_expense_amt": "15596831223.85",
            },
            {
                "record_date": "2026-11-30",
                "expense_type_desc": "Total",
                "month_expense_amt": "999999999999.00",
            },
        ]
    }
    debt_rows = {
        "data": [
            {
                "record_date": "2026-11-30",
                "tot_pub_debt_out_amt": "40859375553777.73",
                "debt_held_public_amt": "33079510784784.59",
            }
        ]
    }

    def handler(url: str) -> tuple[int, str]:
        if "interest_expense" in url:
            return 200, json.dumps(interest_rows)
        return 200, json.dumps(debt_rows)

    transport = FakeTransport(handler)
    interest = fetch_treasury.fetch_treasury_series(
        config.TREASURY_INTEREST_SERIES_ID, as_of=AS_OF, transport=transport
    )
    debt = fetch_treasury.fetch_treasury_series(
        config.TREASURY_DEBT_SERIES_ID, as_of=AS_OF, transport=transport
    )
    public_debt = fetch_treasury.fetch_treasury_series(
        config.TREASURY_DEBT_PUBLIC_SERIES_ID, as_of=AS_OF, transport=transport
    )
    assert interest.source == config.SOURCE_TREASURY
    assert interest.mode == config.MODE_KEYLESS
    assert len(interest.observations) == 1
    assert interest.observations[0].date == date(2026, 11, 30)
    assert interest.observations[0].value == pytest.approx(
        (45006031484.36 + 15596831223.85) / 1_000_000_000
    )
    assert debt.observations[0].value == pytest.approx(40859.37555377773)
    assert public_debt.observations[0].value == pytest.approx(33079.51078478459)
    interest_url = fetch_treasury.interest_expense_url(AS_OF)
    assert "expense_catg_desc%3Aeq%3AINTEREST+EXPENSE+ON+PUBLIC+ISSUES" in interest_url
    assert "expense_group_desc" not in interest_url

    cache_dir = tmp_path / "cache"
    report = source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=(
            config.SERIES_BY_ID[config.TREASURY_INTEREST_SERIES_ID],
            config.SERIES_BY_ID[config.TREASURY_DEBT_SERIES_ID],
            config.SERIES_BY_ID[config.TREASURY_DEBT_PUBLIC_SERIES_ID],
        ),
        environ={},
        fred_transport=FakeTransport(lambda url: (403, "")),
        treasury_transport=transport,
        sleep=lambda seconds: None,
    )
    assert report.gaps == ()
    entries = cache.read_series_entries(cache_dir)
    assert entries[config.TREASURY_INTEREST_SERIES_ID]["source"] == config.SOURCE_TREASURY
    assert entries[config.TREASURY_DEBT_SERIES_ID]["mode"] == config.MODE_KEYLESS
    assert entries[config.TREASURY_DEBT_PUBLIC_SERIES_ID]["source"] == config.SOURCE_TREASURY

    bad = FakeTransport(lambda url: (503, ""))
    with pytest.raises(fetch_fred.SourceUnavailable):
        fetch_treasury.fetch_treasury_series(
            config.TREASURY_DEBT_SERIES_ID, as_of=AS_OF, transport=bad
        )


def test_tc_12_1_government_interest_reading_sums_12_months_and_details(
    tmp_path: Path,
) -> None:
    cache_dir = _seed_cache(tmp_path)
    report = composite.build_report(cache_dir, AS_OF)
    reading = report.country("USA").reading(config.KEY_GOV_INTEREST)
    assert reading.available is True
    assert reading.value == pytest.approx(1200.0)
    assert reading.signal is True
    assert reading.detail_de == "effektiver Zins 3,64 % · 6,0 % des BIP"
    spec = config.INDICATOR_BY_KEY[config.KEY_GOV_INTEREST]
    assert spec.family == config.FAMILY_OBSERVATION
    assert spec.weight == 0.0
    assert spec.threshold_de == "> 3,0 % des BIP"
    assert spec.has_signal_threshold is True

    incomplete = tmp_path / "incomplete"
    shutil.copytree(cache_dir, incomplete / "cache")
    broken_dir = incomplete / "cache"
    cache.write_series_csv(
        cache.series_path(broken_dir, config.TREASURY_INTEREST_SERIES_ID),
        [cache.Observation(day, 100.0) for day in _month_ends(2025, 11, 12)[:-1]],
    )
    broken = (
        composite.build_report(broken_dir, AS_OF).country("USA").reading(config.KEY_GOV_INTEREST)
    )
    assert broken.available is False
    assert "unvollständige Monatsreihe" in (broken.note_de or "")


# --- TC-12.2: Beobachtungsreihen lassen den SDI unberührt -------------------


def _sdi_dump(reading: composite.SdiResult) -> str:
    return json.dumps(asdict(reading), sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def test_tc_12_2_new_observations_do_not_change_sdi_or_weighted_readings(
    tmp_path: Path,
) -> None:
    with_new = _seed_cache(tmp_path / "with", include_new_observations=True)
    without_new = _seed_cache(tmp_path / "without", include_new_observations=False)
    report_with = composite.build_report(with_new, AS_OF).country("USA")
    report_without = composite.build_report(without_new, AS_OF).country("USA")
    assert _sdi_dump(report_with.sdi) == _sdi_dump(report_without.sdi)
    weighted_with = {
        reading.key: asdict(reading)
        for reading in report_with.indicators
        if config.INDICATOR_BY_KEY[reading.key].weight > 0.0
    }
    weighted_without = {
        reading.key: asdict(reading)
        for reading in report_without.indicators
        if config.INDICATOR_BY_KEY[reading.key].weight > 0.0
    }
    assert weighted_with == weighted_without
    for key in (
        config.KEY_CREDIT_CARD_DELINQUENCY,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_GOV_INTEREST,
    ):
        spec = config.INDICATOR_BY_KEY[key]
        assert spec.family == config.FAMILY_OBSERVATION
        assert spec.weight == 0.0
        assert spec.has_signal_threshold is True
        assert config.COUNTRY_SERIES["USA"][key]


# --- TC-12.3: Kreditstress-Reihen und Backtest-Ausschluss -------------------


def test_tc_12_3_credit_stress_observations_are_read_and_signal_rows(
    tmp_path: Path,
) -> None:
    credit_card = config.SERIES_BY_ID["DRCCLACBS"]
    business = config.SERIES_BY_ID["DRBLACBS"]
    spread = config.SERIES_BY_ID["BAA10Y"]
    assert credit_card.source == config.FRED and credit_card.start == date(1991, 1, 1)
    assert business.source == config.FRED and business.start == date(1987, 1, 1)
    assert spread.source == config.FRED and spread.start == date(1986, 1, 2)
    assert config.COUNTRY_SERIES["USA"][config.KEY_CREDIT_CARD_DELINQUENCY] == ("DRCCLACBS",)
    assert config.COUNTRY_SERIES["USA"][config.KEY_BUSINESS_DELINQUENCY] == ("DRBLACBS",)
    assert config.COUNTRY_SERIES["USA"][config.KEY_BAA_SPREAD] == ("BAA10Y",)

    cache_dir = _seed_cache(tmp_path)
    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")
    assert usa.reading(config.KEY_CREDIT_CARD_DELINQUENCY).value == pytest.approx(2.83)
    assert usa.reading(config.KEY_BUSINESS_DELINQUENCY).value == pytest.approx(1.27)
    assert usa.reading(config.KEY_BAA_SPREAD).value == pytest.approx(1.60)

    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    document = result.document
    country_backtest = document["backtest"]["countries"][0]
    signal_keys = [
        row["key"] for row in country_backtest["indicator_ratings"] if row["kind"] == "signalreihe"
    ]
    for key in (
        config.KEY_CREDIT_CARD_DELINQUENCY,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_GOV_INTEREST,
    ):
        assert key in signal_keys
    views = {view["key"]: view for view in document["countries"][0]["indicators"]}
    for key in (
        config.KEY_CREDIT_CARD_DELINQUENCY,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
    ):
        assert views[key]["signal"] is False
        assert views[key]["threshold_value"] is not None
        assert views[key]["threshold_distance_de"].startswith("noch ")
    assert views[config.KEY_GOV_INTEREST]["signal"] is True
    assert views[config.KEY_GOV_INTEREST]["threshold_distance_de"] == "über Schwelle (Signal)"
    assert views[config.KEY_BAA_SPREAD]["value_display_de"] == "1,60 pp"
    assert views[config.KEY_GOV_INTEREST]["value_display_de"] == "1200,0 Mrd. USD"

    without = _seed_cache(tmp_path / "missing", include_new_observations=False)
    missing_views = {
        view["key"]: view
        for view in render.build_document(without, AS_OF)["countries"][0]["indicators"]
    }
    assert missing_views[config.KEY_CREDIT_CARD_DELINQUENCY]["available"] is False
    assert missing_views[config.KEY_GOV_INTEREST]["available"] is False


# --- TC-12.4: Kreditblasen-Board, Perzentile und Schwellenabstand -----------


def test_tc_12_4_bubble_board_has_layers_claims_percentile_summary_and_html(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deals_path = tmp_path / "deals.json"
    deals_path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", deals_path)
    cache_dir = _seed_cache(tmp_path)
    site_dir = tmp_path / "site"
    result = render.render_dashboard(cache_dir, AS_OF, site_dir, mode="offline")
    board = result.document["bubble_board"]
    assert board["title_de"] == config.BUBBLE_BOARD_TITLE_DE
    assert [layer["key"] for layer in board["layers"]] == [
        "ausweitung",
        "bestand",
        "last",
        "stress",
    ]
    assert [claim["title_de"] for claim in board["claims"]] == [
        config.BUBBLE_BOARD_CLAIM_EXPANSION_DE,
        config.BUBBLE_BOARD_CLAIM_SERVICE_DE,
        config.BUBBLE_BOARD_CLAIM_BANKS_DE,
        config.BUBBLE_BOARD_CLAIM_BURST_DE,
    ]
    assert [claim["thesis_de"] for claim in board["claims"]] == [
        config.BUBBLE_BOARD_CLAIM_THESIS_1_DE,
        config.BUBBLE_BOARD_CLAIM_THESIS_2_PRE_DE,
        config.BUBBLE_BOARD_CLAIM_THESIS_2_EVENT_DE,
        config.BUBBLE_BOARD_CLAIM_THESIS_3_DE,
    ]
    assert len(board["claims"]) == 4
    thesis3 = result.document["theses"]["these_3"]
    assert board["claims"][3]["status_de"] == thesis3["verdict_de"]
    assert board["claims"][3]["badge_class"] == thesis3["badge_class"]
    assert config.BUBBLE_BOARD_CLAIM_CONFIRMING_DE in board["claims"][3]["detail_de"]
    assert config.BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE in board["claims"][3]["detail_de"]
    tiles = {item["key"]: item for layer in board["layers"] for item in layer["items"]}
    views = {view["key"]: view for view in result.document["countries"][0]["indicators"]}
    gap_tile = tiles[config.KEY_CREDIT_GAP]
    assert gap_tile["percentile_display_de"].endswith("Perzentil")
    assert gap_tile["threshold_distance_de"].startswith("noch ")
    assert gap_tile["threshold_distance_de"].endswith("pp bis Schwelle")
    assert tiles[config.KEY_GOV_INTEREST]["detail_de"] == "effektiver Zins 3,64 % · 6,0 % des BIP"
    assert tiles["TREASURY_DEBT"]["value_display_de"] == "40,00 Bio. USD"
    assert tiles[config.KEY_CREDIT_CARD_DELINQUENCY]["status_de"] == "kein Signal"
    assert "SDI" in board["summary_de"]
    assert "Perzentil der Historie" in board["summary_de"]
    assert "KI-Schulden" in board["summary_de"]
    assert views[config.KEY_BAA_SPREAD]["percentile"] is None
    assert views[config.KEY_BAA_SPREAD]["percentile_display_de"] == "zu kurze Historie"
    assert tiles[config.KEY_GOV_INTEREST]["percentile_display_de"] == "zu kurze Historie"
    html = result.html_path.read_text(encoding="utf-8")
    assert 'id="kreditblase"' not in html
    assert 'id="anhang"' in html
    assert config.BUBBLE_BOARD_TITLE_DE in html
    assert config.BUBBLE_BOARD_NOTE_DE in html
    assert config.BUBBLE_BOARD_CLAIMS_TITLE_DE in html
    assert config.BUBBLE_BOARD_CLAIMS_THESIS_COLUMN_DE in html
    assert "Perzentil der Historie" in html
    assert "zu kurze Historie" in html

    monkeypatch.setattr(config, "GAP_SIGNAL_THRESHOLD_PP", 12.0)
    patched = render.render_dashboard(cache_dir, AS_OF, tmp_path / "patched", mode="offline")
    patched_tiles = {
        item["key"]: item
        for layer in patched.document["bubble_board"]["layers"]
        for item in layer["items"]
    }
    gap_view = patched.document["countries"][0]["indicators"][0]
    expected = f"noch {12.0 - gap_view['value']:.1f}".replace(".", ",")
    assert patched_tiles[config.KEY_CREDIT_GAP]["threshold_distance_de"].startswith(expected)
    assert (
        patched_tiles[config.KEY_CREDIT_GAP]["threshold_distance_de"]
        != gap_tile["threshold_distance_de"]
    )


# --- TC-12.5: Sparkline-Metadaten, SDI-Verlauf, Krisenvergleich ------------


def test_tc_12_5_sdi_history_crisis_comparison_and_chart_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deals_path = tmp_path / "deals.json"
    deals_path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", deals_path)
    cache_dir = _seed_cache(tmp_path)
    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    country = result.document["countries"][0]
    assert len(country["sdi"]["history"]) > 10
    assert all(0.0 <= point[1] <= 100.0 for point in country["sdi"]["history"])
    comparison = country["crisis_comparison"]
    assert comparison["title_de"] == config.BUBBLE_BOARD_CRISIS_COMPARISON_TITLE_DE
    assert [column["key"] for column in comparison["columns"]] == [
        "1987",
        "dotcom_2000",
        "2008",
        "covid_2020",
        "2022",
    ]
    gap_row = next(row for row in comparison["rows"] if row["key"] == config.KEY_CREDIT_GAP)
    assert gap_row["values"]["2022"] != "—"
    assert gap_row["values"]["2008"] == "—"
    assert gap_row["today_display_de"] == next(
        view["value_display_de"]
        for view in country["indicators"]
        if view["key"] == config.KEY_CREDIT_GAP
    )
    second = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site2", mode="offline")
    assert second.document == result.document
    views = {view["key"]: view for view in country["indicators"]}
    assert views[config.KEY_CREDIT_GAP]["threshold_value"] == config.GAP_SIGNAL_THRESHOLD_PP
    assert views[config.KEY_DEBT_SERVICE]["threshold_value"] == config.DSR_SIGNAL_THRESHOLD_PERCENT
    assert views[config.KEY_BANK_FAILURES]["threshold_value"] == float(
        config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR
    )
    assert views[config.KEY_BANK_INDEX]["threshold_value"] is None
    assert views[config.KEY_HOUSEHOLD_DEBT]["growth_display_de"] is not None
    html = result.html_path.read_text(encoding="utf-8")
    for marker in (
        "function sdiChart",
        "function crisisComparisonTable",
        "function bindSparkTips",
        'class="threshold"',
        'class="current"',
        "data-spark",
        'class="spark-tip',
        "Signal-Schwelle",
        "Stufenbändern",
    ):
        assert marker in html


# --- TC-12.6: KI-Dealliste als Balken/Zeitachse plus Finanzierungslücke-Brücke


def _write_firm_metrics(cache_dir: Path, firm: config.BasketFirm) -> None:
    quarter_dates = [
        date(2025, 9, 30),
        date(2025, 12, 31),
        date(2026, 3, 31),
        date(2026, 6, 30),
    ]
    values = {
        config.METRIC_CAPEX: [20.0, 25.0, 30.0, 35.0],
        config.METRIC_OCF: [30.0, 30.0, 30.0, 30.0],
        config.METRIC_DEBT: [80.0, 95.0, 90.0, 110.0],
        config.METRIC_CASH: [50.0, 50.0, 60.0, 60.0],
    }
    for metric, metric_values in values.items():
        cache.write_series_csv(
            cache.series_path(cache_dir, config.ai_series_id(firm, metric)),
            [
                cache.Observation(day, value)
                for day, value in zip(quarter_dates, metric_values, strict=True)
            ],
        )


def test_tc_12_6_ai_deals_timeline_bars_and_gap_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    firm = config.BasketFirm(
        name="Firma A",
        ticker="FIA",
        cik=1111111,
        fye_month=12,
        fye_day=31,
        start=date(2025, 9, 30),
        capex_tags=("CapexTag",),
        ocf_tags=("OcfTag",),
        debt_tags=("DebtTag",),
        cash_tags=("CashTag",),
    )
    monkeypatch.setattr(config, "AI_BASKET", (firm,))
    deals = [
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
        {
            "emittent": "Beispiel AG",
            "betrag_usd": 10000000000,
            "datum": "2026-06-18",
            "quelle": "https://example.invalid/q3",
        },
    ]
    deals_path = tmp_path / "deals.json"
    deals_path.write_text(json.dumps(deals), encoding="utf-8")
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", deals_path)
    cache_dir = _seed_cache(tmp_path)
    _write_firm_metrics(cache_dir, firm)
    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    ki = result.document["ki_schulden"]
    deals_view = ki["deals"]
    assert deals_view["total_usd"] == 55000000000.0
    assert deals_view["total_display_de"] == "55,0 Mrd. USD"
    assert deals_view["incomplete_note_de"] == config.AI_DEBT_DEALS_INCOMPLETE_NOTE_DE
    assert [row["emittent"] for row in deals_view["by_issuer"]] == [
        "Beispiel AG",
        "Test Corp",
    ]
    assert deals_view["by_issuer"][0]["total_usd"] == 40000000000
    assert deals_view["by_issuer"][0]["bar_width_percent"] == 100.0
    assert deals_view["by_issuer"][1]["bar_width_percent"] == round(15 / 40 * 100.0, 1)
    assert [row["datum"] for row in deals_view["timeline"]] == [
        "2025-11-03",
        "2026-06-18",
        "2026-11-05",
    ]
    assert deals_view["timeline"][-1]["cumulative_usd"] == 55000000000.0
    assert deals_view["timeline"][-1]["bar_width_percent"] == 100.0
    assert deals_view["timeline"][0]["bar_width_percent"] == round(30 / 55 * 100.0, 1)

    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    assert gap["bridge"][0]["available"] is True
    assert gap["bridge"][0]["quarter"] == "2026-Q2"
    assert gap["bridge"][0]["capex_display_de"] == "35"
    assert gap["bridge"][0]["ocf_display_de"] == "30"
    assert gap["bridge"][0]["gap_display_de"] == "5"
    aggregate = gap["aggregate"]
    assert aggregate[0]["bar_width_percent"] == 100.0
    assert aggregate[0]["bar_negative"] is True
    assert aggregate[-1]["bar_width_percent"] == 50.0
    assert aggregate[-1]["bar_negative"] is False
    html = result.html_path.read_text(encoding="utf-8")
    assert config.AI_DEBT_DEALS_INCOMPLETE_NOTE_DE in html
    assert config.AI_DEBT_DEALS_TOTAL_TITLE_DE in html
    assert config.AI_DEBT_DEALS_TIMELINE_TITLE_DE in html
    assert config.AI_DEBT_GAP_BRIDGE_TITLE_DE in html
    assert "bar-track" in html


def test_tc_12_6_ki_gap_box_consolidates_unavailable_sizes_and_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    firm = config.BasketFirm(
        name="Firma A",
        ticker="FIA",
        cik=1111111,
        fye_month=12,
        fye_day=31,
        start=date(2025, 9, 30),
        capex_tags=("CapexTag",),
        ocf_tags=("OcfTag",),
        debt_tags=("DebtTag",),
        cash_tags=("CashTag",),
    )
    monkeypatch.setattr(config, "AI_BASKET", (firm,))
    deals_path = tmp_path / "deals.json"
    deal = {
        "emittent": "Beispiel AG",
        "betrag_usd": 30000000000,
        "datum": "2025-11-03",
        "quelle": "https://example.invalid/q1",
    }
    deals_path.write_text(json.dumps([deal]), encoding="utf-8")
    monkeypatch.setattr(config, "CURATED_DEALS_PATH", deals_path)
    cache_dir = _seed_cache(tmp_path)
    gaps = (
        source_ladder.Gap("Firma A", firm.start, AS_OF, "SourceUnavailable: SEC Firma A: HTTP 403"),
    )
    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline", gaps=gaps)
    html = result.html_path.read_text(encoding="utf-8")

    assert "Nicht verfügbare KI-Daten" in html
    assert "SEC EDGAR nicht erreichbar (HTTP 403)" in html
    assert "Betroffen: Firma A." in html
    assert "Damit sind 3 von 3 Größen nicht verfügbar" in html
    assert "Verfügbar bleibt: kuratierte Dealliste." in html
    assert "Verfügbarkeit" not in html
    assert "Nicht verfügbare Firmen:" not in html
    assert "30,0 Mrd. USD" in html
