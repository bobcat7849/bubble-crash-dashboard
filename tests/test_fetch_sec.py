"""Acceptance-Tests für Ticket [#8.2] nach QA-Testdesign TC-10.1–TC-10.13.

Kein Netz: Fake-Transport-Familie nach ``tests/test_fetch_sources.py``, Cache unter
``tmp_path``; SEC-Fixtures sind synthetisch. TC-10.14 ist die manuelle Live-Checkliste.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from core import cache, config, fetch_fred, fetch_sec, source_ladder
from scripts import update_dashboard

AS_OF = date(2026, 12, 1)
FETCH_AT = "2026-12-01T05:00:00+00:00"


class FakeTransport:
    def __init__(self, handler: Any) -> None:
        self.calls: list[str] = []
        self._handler = handler

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.calls.append(url)
        return self._handler(url, timeout)


def _row(
    *,
    start: str | None = None,
    end: str,
    val: float,
    form: str = "10-Q",
    filed: str = "2025-05-01",
    frame: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {"end": end, "val": val, "form": form, "filed": filed}
    if start is not None:
        row["start"] = start
    if frame is not None:
        row["frame"] = frame
    return row


def _document(facts: dict[str, list[dict[str, Any]]], *, extra_units: Any = None) -> str:
    tags: dict[str, Any] = {}
    for tag, rows in facts.items():
        units: dict[str, Any] = {"USD": rows}
        if extra_units is not None:
            units["EUR"] = extra_units
        tags[tag] = {"units": units}
    return json.dumps({"cik": 1, "facts": {"us-gaap": tags}})


def _complete_doc(
    firm: config.BasketFirm,
    *,
    capex: float = 10.0,
    ocf: float = 30.0,
    debt: float = 80.0,
    cash: float = 50.0,
) -> str:
    facts: dict[str, list[dict[str, Any]]] = {
        firm.tags_for(config.METRIC_CAPEX)[0]: [
            _row(
                start="2025-01-01",
                end="2025-03-31",
                val=capex,
                form="10-Q",
                filed="2025-05-01",
                frame="CY2025Q1",
            )
        ],
        firm.tags_for(config.METRIC_OCF)[0]: [
            _row(
                start="2025-01-01",
                end="2025-03-31",
                val=ocf,
                form="10-Q",
                filed="2025-05-01",
                frame="CY2025Q1",
            )
        ],
        firm.tags_for(config.METRIC_DEBT)[0]: [
            _row(
                end="2025-03-31",
                val=debt,
                form="10-Q",
                filed="2025-05-01",
                frame="CY2025Q1I",
            )
        ],
        firm.tags_for(config.METRIC_CASH)[0]: [
            _row(
                end="2025-03-31",
                val=cash,
                form="10-Q",
                filed="2025-05-01",
                frame="CY2025Q1I",
            )
        ],
    }
    return _document(facts)


def _firm_by_cik(url: str) -> config.BasketFirm:
    match = re.search(r"CIK(\d{10})\.json$", url)
    assert match is not None, url
    cik = int(match.group(1))
    return next(firm for firm in config.AI_BASKET if firm.cik == cik)


def _refresh_sec(
    cache_dir: Path,
    *,
    basket: tuple[config.BasketFirm, ...],
    transport: FakeTransport,
    series: tuple[config.Series, ...] = (),
    with_fred: Any = None,
) -> source_ladder.FetchReport:
    fred_handler = with_fred or (lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    return source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=series,
        basket=basket,
        environ={},
        fred_transport=FakeTransport(fred_handler),
        market_transport=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        stooq_transport=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        sec_transport=transport,
        sleep=lambda seconds: None,
        now=lambda: datetime.fromisoformat(FETCH_AT),
    )


# --- TC-10.1 -----------------------------------------------------------------


def test_tc_10_1_offline_stub_over_empty_cache_names_all_firms_and_spreads(
    empty_cache_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    code = update_dashboard.main(
        [
            "--from-cache",
            str(empty_cache_dir),
            "--as-of",
            AS_OF.isoformat(),
            "--out",
            str(tmp_path / "site"),
        ]
    )
    output = capsys.readouterr().out

    assert code == 0
    for firm in config.AI_BASKET:
        assert f"{firm.name}: nicht verfügbar" in output
    for series_id in ("BAMLC0A0CM", "BAMLC0A4CBBB", "BAMLH0A0HYM2"):
        assert f"{series_id}: nicht verfügbar" in output


# --- TC-10.2 -----------------------------------------------------------------


def test_tc_10_2_budget_is_exactly_six_gets_with_ten_digit_cik_and_contact_ua(
    tmp_path: Path,
) -> None:
    transport = FakeTransport(
        lambda url, timeout: fetch_fred.HttpResponse(200, _complete_doc(_firm_by_cik(url)))
    )
    report = _refresh_sec(tmp_path / "cache", basket=config.AI_BASKET, transport=transport)

    assert len(transport.calls) == len(config.AI_BASKET) == 6
    expected = {
        f"https://data.sec.gov/api/xbrl/companyfacts/CIK{firm.cik:010d}.json"
        for firm in config.AI_BASKET
    }
    assert set(transport.calls) == expected
    for url in transport.calls:
        assert re.fullmatch(r"https://data\.sec\.gov/api/xbrl/companyfacts/CIK\d{10}\.json", url)
    assert "contact" in config.SEC_USER_AGENT
    assert "@" in config.SEC_USER_AGENT
    assert report.gaps == ()


# --- TC-10.3 -----------------------------------------------------------------


def test_tc_10_3_parser_filters_forms_and_ttm_prefers_frames_and_latest_filed(
    tmp_path: Path,
) -> None:
    firm = config.AI_BASKET_BY_NAME["Meta"]
    doc = _document(
        {
            "PaymentsToAcquirePropertyPlantAndEquipment": [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=20.0,
                    form="10-Q",
                    filed="2025-04-25",
                    frame="CY2025Q1",
                ),
                _row(
                    start="2025-07-01",
                    end="2025-09-30",
                    val=105.0,
                    form="10-Q",
                    filed="2025-10-20",
                    frame="CY2025Q3",
                ),
                _row(
                    start="2025-07-01",
                    end="2025-09-30",
                    val=104.0,
                    form="10-Q/A",
                    filed="2025-11-05",
                    frame="CY2025Q3",
                ),
                _row(
                    start="2025-07-01",
                    end="2025-09-30",
                    val=999.0,
                    form="8-K",
                    filed="2025-11-06",
                    frame="CY2025Q3",
                ),
                _row(
                    start="2024-10-01",
                    end="2025-09-30",
                    val=999.0,
                    form="10-Q",
                    filed="2025-11-07",
                ),
            ]
        },
        extra_units=[
            {
                "start": "2025-01-01",
                "end": "2025-03-31",
                "val": 1,
                "form": "10-Q",
                "filed": "2025-05-01",
            }
        ],
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, doc))
    metrics = fetch_sec.fetch_firm_metrics(firm, transport=transport)
    observations = metrics[config.METRIC_CAPEX]

    assert [(item.date, item.value) for item in observations] == [
        (date(2025, 3, 31), 20.0),
        (date(2025, 9, 30), 104.0),
    ]
    assert 999.0 not in [item.value for item in observations]
    assert not any(item.date == date(2025, 9, 30) and item.value == 105.0 for item in observations)
    assert len(transport.calls) == 1


# --- TC-10.4 -----------------------------------------------------------------


def test_tc_10_4_ytd_de_cumulation_and_q4_from_fy_minus_nine_months(
    tmp_path: Path,
) -> None:
    firm = config.AI_BASKET_BY_NAME["Alphabet"]
    doc = _document(
        {
            "NetCashProvidedByUsedInOperatingActivities": [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=30.0,
                    form="10-Q",
                    filed="2025-05-01",
                ),
                _row(
                    start="2025-01-01",
                    end="2025-06-30",
                    val=70.0,
                    form="10-Q",
                    filed="2025-08-01",
                ),
                _row(
                    start="2025-01-01",
                    end="2025-09-30",
                    val=105.0,
                    form="10-Q",
                    filed="2025-10-20",
                ),
                _row(
                    start="2025-01-01",
                    end="2025-12-31",
                    val=150.0,
                    form="10-K",
                    filed="2026-02-01",
                ),
                _row(
                    start="2026-01-01",
                    end="2026-03-31",
                    val=40.0,
                    form="10-Q",
                    filed="2026-05-01",
                ),
                # TTM-Müll und 8-K-Müll müssen gefiltert werden.
                _row(
                    start="2024-10-01",
                    end="2025-09-30",
                    val=999.0,
                    form="10-Q",
                    filed="2025-10-30",
                ),
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=888.0,
                    form="8-K",
                    filed="2025-04-01",
                ),
            ]
        }
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, doc))
    observations = fetch_sec.fetch_firm_metrics(firm, transport=transport)[config.METRIC_OCF]

    assert [item.value for item in observations] == [30.0, 40.0, 35.0, 45.0, 40.0]
    assert [item.date for item in observations] == [
        date(2025, 3, 31),
        date(2025, 6, 30),
        date(2025, 9, 30),
        date(2025, 12, 31),
        date(2026, 3, 31),
    ]
    assert observations[-1].value == 40.0  # Jahresgrenze: kein Abzug gegen 150


def test_tc_10_4_q4_without_fy_is_omitted_not_estimated(tmp_path: Path) -> None:
    firm = config.AI_BASKET_BY_NAME["Alphabet"]
    doc = _document(
        {
            "NetCashProvidedByUsedInOperatingActivities": [
                _row(
                    start="2024-01-01",
                    end="2024-03-31",
                    val=10.0,
                    form="10-Q",
                    filed="2024-05-01",
                ),
                _row(
                    start="2024-01-01",
                    end="2024-06-30",
                    val=20.0,
                    form="10-Q",
                    filed="2024-08-01",
                ),
                _row(
                    start="2024-01-01",
                    end="2024-09-30",
                    val=30.0,
                    form="10-Q",
                    filed="2024-11-01",
                ),
            ]
        }
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, doc))
    observations = fetch_sec.fetch_firm_metrics(firm, transport=transport)[config.METRIC_OCF]

    assert [item.date for item in observations] == [
        date(2024, 3, 31),
        date(2024, 6, 30),
        date(2024, 9, 30),
    ]
    assert [item.value for item in observations] == [10.0, 10.0, 10.0]
    assert not any(item.date == date(2024, 12, 31) for item in observations)


# --- TC-10.5 -----------------------------------------------------------------


def test_tc_10_5_instant_facts_are_not_cumulated_or_differenced(tmp_path: Path) -> None:
    firm = config.AI_BASKET_BY_NAME["Meta"]
    doc = _document(
        {
            "LongTermDebtNoncurrent": [
                _row(
                    end="2025-12-31",
                    val=70.0,
                    form="10-K",
                    filed="2026-01-01",
                    frame="CY2025Q4I",
                ),
                _row(
                    end="2025-12-31",
                    val=80.0,
                    form="10-K",
                    filed="2026-02-15",
                    frame="CY2025Q4I",
                ),
                _row(
                    end="2026-03-31",
                    val=95.0,
                    form="10-Q",
                    filed="2026-05-01",
                    frame="CY2026Q1I",
                ),
            ]
        }
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, doc))
    observations = fetch_sec.fetch_firm_metrics(firm, transport=transport)[config.METRIC_DEBT]

    assert [(item.date, item.value) for item in observations] == [
        (date(2025, 12, 31), 80.0),
        (date(2026, 3, 31), 95.0),
    ]


# --- TC-10.6 -----------------------------------------------------------------


def test_tc_10_6_cache_csvs_and_meta_entry_form(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    firm = config.AI_BASKET_BY_NAME["Meta"]
    transport = FakeTransport(
        lambda url, timeout: fetch_fred.HttpResponse(200, _complete_doc(firm))
    )
    gdp = config.SERIES_BY_ID["GDP"]

    def fred_handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        assert gdp.id in url
        return fetch_fred.HttpResponse(200, "observation_date,GDP\n2025-01-01,29800.25\n")

    report = _refresh_sec(
        cache_dir,
        basket=(firm,),
        transport=transport,
        series=(gdp,),
        with_fred=fred_handler,
    )

    for metric in config.AI_METRICS:
        series_id = config.ai_series_id(firm, metric)
        assert report.get(series_id).status == source_ladder.FRESH
        assert cache.series_path(cache_dir, series_id).is_file()
    entries = cache.read_series_entries(cache_dir)
    capex_id = config.ai_series_id(firm, config.METRIC_CAPEX)
    entry = entries[capex_id]
    assert entry["source"] == config.SOURCE_SEC
    assert entry["mode"] == config.MODE_KEYLESS
    assert entry["series"] == capex_id
    assert entry["span"] == {"start": "2025-03-31", "end": "2025-03-31"}
    assert isinstance(entry["fetched_at"], str) and entry["fetched_at"]
    assert entries["GDP"]["source"] == config.SOURCE_FRED_KEYLESS
    assert entries["GDP"]["span"] == {"start": "2025-01-01", "end": "2025-01-01"}
    assert cache.read_series_csv(cache_path := cache.series_path(cache_dir, capex_id))[
        0
    ].value == pytest.approx(10.0)
    assert cache_path.name == f"{capex_id}.csv"


# --- TC-10.7 -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("403", "403"),
        ("timeout", "TimeoutError"),
        ("garbage", "ungültiges JSON"),
    ],
)
def test_tc_10_7_failures_become_firm_gap_and_never_abort(
    tmp_path: Path, mode: str, expected: str
) -> None:
    firm = config.AI_BASKET_BY_NAME["Meta"]

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if mode == "403":
            return fetch_fred.HttpResponse(403, "")
        if mode == "timeout":
            raise TimeoutError("transport")
        return fetch_fred.HttpResponse(200, "kein json")

    report = _refresh_sec(tmp_path / "cache", basket=(firm,), transport=FakeTransport(handler))

    series_report = report.get(firm.name)
    assert series_report.status == source_ladder.MISSING
    gap = report.gaps[0]
    assert gap.series_id == firm.name
    assert gap.period_start == firm.start
    assert gap.period_end == AS_OF
    assert expected in gap.reason
    assert cache.read_series_entries(tmp_path / "cache")[firm.name]["error"]


def test_tc_10_7_one_firm_ok_rest_403_reports_only_failed_firm(tmp_path: Path) -> None:
    ok_firm = config.AI_BASKET_BY_NAME["Meta"]
    fail_firm = config.AI_BASKET_BY_NAME["Amazon"]

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if str(ok_firm.cik) in url:
            return fetch_fred.HttpResponse(200, _complete_doc(ok_firm))
        return fetch_fred.HttpResponse(403, "")

    report = _refresh_sec(
        tmp_path / "cache", basket=(ok_firm, fail_firm), transport=FakeTransport(handler)
    )
    assert (
        report.get(config.ai_series_id(ok_firm, config.METRIC_CAPEX)).status == source_ladder.FRESH
    )
    assert report.get(fail_firm.name).status == source_ladder.MISSING
    assert [gap.series_id for gap in report.gaps] == [fail_firm.name]


def test_tc_10_7_stale_company_cache_stays_untouched_on_403(tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    firm = config.AI_BASKET_BY_NAME["Meta"]
    series_id = config.ai_series_id(firm, config.METRIC_CAPEX)
    seeded = [cache.Observation(date(2025, 3, 31), 12.0)]
    cache.write_series_csv(cache.series_path(cache_dir, series_id), seeded)
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    report = _refresh_sec(cache_dir, basket=(firm,), transport=transport)

    stale = report.get(series_id)
    assert stale.status == source_ladder.STALE
    assert stale.observation_date == date(2025, 3, 31)
    assert "2025-03-31" in (stale.note_de or "")
    assert "403" in (stale.note_de or "")
    assert report.gaps == ()
    assert cache.read_series_csv(cache.series_path(cache_dir, series_id)) == seeded
    assert cache.read_series_entries(cache_dir)[series_id]["error"]


# --- TC-10.8 -----------------------------------------------------------------


def test_tc_10_8_first_candidate_wins_and_second_candidate_falls_back(tmp_path: Path) -> None:
    firm = config.AI_BASKET_BY_NAME["Amazon"]
    first_tag = firm.tags_for(config.METRIC_CAPEX)[0]
    second_tag = firm.tags_for(config.METRIC_CAPEX)[1]

    both = _document(
        {
            first_tag: [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=20.0,
                    frame="CY2025Q1",
                    filed="2025-05-01",
                )
            ],
            second_tag: [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=99.0,
                    frame="CY2025Q1",
                    filed="2025-05-01",
                )
            ],
        }
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, both))
    metrics = fetch_sec.fetch_firm_metrics(firm, transport=transport)
    assert [item.value for item in metrics[config.METRIC_CAPEX]] == [20.0]
    assert len(transport.calls) == 1

    only_second = _document(
        {
            second_tag: [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=33.0,
                    frame="CY2025Q1",
                    filed="2025-05-01",
                )
            ]
        }
    )
    transport2 = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, only_second))
    metrics2 = fetch_sec.fetch_firm_metrics(firm, transport=transport2)
    assert [item.value for item in metrics2[config.METRIC_CAPEX]] == [33.0]
    assert len(transport2.calls) == 1


def test_tc_10_8_missing_tag_is_unavailable_per_firm_size_not_firm_gap(
    tmp_path: Path,
) -> None:
    firm = config.AI_BASKET_BY_NAME["Amazon"]
    doc = _document(
        {
            firm.tags_for(config.METRIC_OCF)[0]: [
                _row(
                    start="2025-01-01",
                    end="2025-03-31",
                    val=30.0,
                    frame="CY2025Q1",
                    filed="2025-05-01",
                )
            ],
            firm.tags_for(config.METRIC_DEBT)[0]: [
                _row(
                    end="2025-03-31",
                    val=80.0,
                    frame="CY2025Q1I",
                    filed="2025-05-01",
                )
            ],
            firm.tags_for(config.METRIC_CASH)[0]: [
                _row(
                    end="2025-03-31",
                    val=50.0,
                    frame="CY2025Q1I",
                    filed="2025-05-01",
                )
            ],
        }
    )
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, doc))
    cache_dir = tmp_path / "cache"
    report = _refresh_sec(cache_dir, basket=(firm,), transport=transport)
    capex_id = config.ai_series_id(firm, config.METRIC_CAPEX)
    assert report.get(capex_id).status == source_ladder.MISSING
    assert "nicht verfügbar" in (report.get(capex_id).note_de or "")
    assert report.get(config.ai_series_id(firm, config.METRIC_OCF)).status == source_ladder.FRESH
    assert [gap.series_id for gap in report.gaps] == [capex_id]
    assert firm.name not in [gap.series_id for gap in report.gaps]


# --- TC-10.9 -----------------------------------------------------------------


def test_tc_10_9_oas_series_use_fred_ladder_with_pinned_start(tmp_path: Path) -> None:
    oas_ids = ("BAMLC0A0CM", "BAMLC0A4CBBB", "BAMLH0A0HYM2")
    oas_series = tuple(config.SERIES_BY_ID[series_id] for series_id in oas_ids)
    for series in oas_series:
        assert series.start == date(2023, 12, 1)
        assert series.source == config.FRED

    new_ids = {
        "DRCCLACBS",
        "DRBLACBS",
        "BAA10Y",
        "TREASURY_INTEREST",
        "TREASURY_DEBT",
        "TREASURY_DEBT_PUBLIC",
    }
    existing = tuple(
        (item.id, item.source, item.start, item.stooq_symbol)
        for item in config.SERIES
        if item.id not in oas_ids and item.id != "^BKX" and item.id not in new_ids
    )
    assert existing == (
        ("QUSPAM770A", config.FRED, date(1945, 10, 1), None),
        ("GDP", config.FRED, date(1947, 1, 1), None),
        ("QUSHAM770A", config.FRED, date(1945, 10, 1), None),
        ("QUSNAM770A", config.FRED, date(1945, 10, 1), None),
        ("TDSP", config.FRED, date(2005, 1, 1), None),
        ("BOGZ1FL663067003Q", config.FRED, date(1945, 10, 1), None),
        ("NCBEILQ027S", config.FRED, date(1945, 10, 1), None),
        ("BNKTTLA641N", config.FRED, date(1934, 1, 1), None),
        ("T10Y3M", config.FRED, date(1982, 4, 1), None),
        ("T10Y2Y", config.FRED, date(1976, 6, 1), None),
        ("QUSR628BIS", config.FRED, date(1970, 1, 1), None),
        ("DRTSCILM", config.FRED, date(1990, 4, 1), None),
        ("Q.US.P", config.BIS, date(1999, 1, 1), None),
        ("^GSPC", config.YAHOO, date(1969, 1, 1), "^spx"),
        ("^IXIC", config.YAHOO, date(1971, 2, 5), "^ndq"),
    )

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        series_id = next(item for item in oas_ids if item in url)
        return fetch_fred.HttpResponse(200, f"observation_date,{series_id}\n2025-01-01,1.23\n")

    cache_dir = tmp_path / "cache"
    report = source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=oas_series,
        environ={},
        fred_transport=FakeTransport(handler),
        sleep=lambda seconds: None,
    )
    assert report.mode == config.MODE_KEYLESS
    for series_id in oas_ids:
        entry = cache.read_series_entries(cache_dir)[series_id]
        assert entry["mode"] == config.MODE_KEYLESS
        assert entry["source"] == config.SOURCE_FRED_KEYLESS
        assert entry["status"] == source_ladder.FRESH
        assert entry["span"] == {"start": "2025-01-01", "end": "2025-01-01"}
    assert report.gaps == ()


# --- TC-10.10 ----------------------------------------------------------------


def test_tc_10_10_oracle_debt_tag_and_verification_date_documented() -> None:
    source = (Path(__file__).resolve().parents[1] / "core" / "config.py").read_text(
        encoding="utf-8"
    )
    comment_text = "\n".join(line for line in source.splitlines() if line.lstrip().startswith("#"))
    assert "Oracle" in comment_text
    assert "LongTermNotesPayable" in comment_text
    assert "2026-12-16" in comment_text
    oracle = config.AI_BASKET_BY_NAME["Oracle"]
    assert "LongTermNotesPayable" in oracle.debt_tags
