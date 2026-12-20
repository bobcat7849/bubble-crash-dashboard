"""Alpha-Vantage-Fallback-Tests (FR-020, D-16, C-001).

Alle Abrufe laufen hinter injizierten Fake-Transporten; Fixtures sind synthetisch,
kein Test berührt das Netz oder shipped data.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from core import ai_debt, cache, config, fetch_alpha, fetch_fred, source_ladder

AS_OF = date(2026, 12, 1)
FETCH_AT = "2026-12-01T05:00:00+00:00"


class FakeTransport:
    def __init__(self, handler: Any) -> None:
        self.calls: list[str] = []
        self._handler = handler

    def __call__(self, url: str, timeout: float) -> fetch_fred.HttpResponse:
        self.calls.append(url)
        return self._handler(url, timeout)


FIRM = config.BasketFirm(
    name="Firma A",
    ticker="FIA",
    cik=1111111,
    fye_month=12,
    fye_day=31,
    start=date(2024, 12, 31),
    capex_tags=("CapexTag",),
    ocf_tags=("OcfTag",),
    debt_tags=("DebtTag",),
    cash_tags=("CashTag",),
)


def _query(url: str, name: str) -> str:
    values = parse_qs(urlparse(url).query).get(name) or [""]
    return values[0]


def _cash_payload(rows: list[Any]) -> str:
    return json.dumps({"symbol": "FIA", "annualReports": [], "quarterlyReports": rows})


def _balance_payload(rows: list[Any]) -> str:
    return json.dumps({"symbol": "FIA", "annualReports": [], "quarterlyReports": rows})


def _alpha_handler(extra_cash: list[dict[str, Any]] | None = None) -> Any:
    cash_rows = [
        {
            "fiscalDateEnding": "2026-09-30",
            "operatingCashflow": "42.0",
            "capitalExpenditures": "51.5",
        },
        {
            "fiscalDateEnding": "2026-06-30",
            "operatingCashflow": "30.0",
            "capitalExpenditures": "20.0",
        },
        *([] if extra_cash is None else extra_cash),
    ]
    balance_rows = [
        {
            "fiscalDateEnding": "2026-09-30",
            "cashAndCashEquivalentsAtCarryingValue": "56.0",
            "longTermDebt": "None",
            "shortLongTermDebtTotal": "172.6",
            "shortTermDebt": "9.9",
        },
        {
            "fiscalDateEnding": "2026-06-30",
            "cashAndCashEquivalentsAtCarryingValue": "50.0",
            "longTermDebt": "120.0",
            "shortLongTermDebtTotal": "130.0",
            "shortTermDebt": "10.0",
        },
    ]

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        function = _query(url, "function")
        if function == config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION:
            return fetch_fred.HttpResponse(200, _cash_payload(cash_rows))
        return fetch_fred.HttpResponse(200, _balance_payload(balance_rows))

    return handler


def _sec_complete_document() -> str:
    def row(
        *,
        start: str | None = None,
        end: str,
        val: float,
        frame: str,
    ) -> dict[str, Any]:
        item: dict[str, Any] = {
            "end": end,
            "val": val,
            "form": "10-Q",
            "filed": "2025-05-01",
            "frame": frame,
        }
        if start is not None:
            item["start"] = start
        return item

    facts = {
        "CapexTag": [row(start="2025-01-01", end="2025-03-31", val=10.0, frame="CY2025Q1")],
        "OcfTag": [row(start="2025-01-01", end="2025-03-31", val=30.0, frame="CY2025Q1")],
        "DebtTag": [row(end="2025-03-31", val=80.0, frame="CY2025Q1I")],
        "CashTag": [row(end="2025-03-31", val=50.0, frame="CY2025Q1I")],
    }
    document = {
        "cik": FIRM.cik,
        "facts": {"us-gaap": {tag: {"units": {"USD": rows}} for tag, rows in facts.items()}},
    }
    return json.dumps(document)


def _refresh(
    cache_dir: Path,
    *,
    alpha_transport: FakeTransport,
    sec_transport: FakeTransport,
    environ: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> source_ladder.FetchReport:
    monkeypatch.setattr(config, "AI_BASKET", (FIRM,))
    return source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=(),
        basket=(FIRM,),
        environ=environ,
        fred_transport=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        market_transport=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        stooq_transport=FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, "")),
        sec_transport=sec_transport,
        alpha_transport=alpha_transport,
        sleep=lambda seconds: None,
        now=lambda: datetime.fromisoformat(FETCH_AT),
    )


def test_parse_accounts_maps_fields_debt_fallback_and_skips_missing() -> None:
    cash = fetch_alpha.parse_cash_flow(
        _cash_payload(
            [
                {
                    "fiscalDateEnding": "2026-09-30",
                    "operatingCashflow": "42.0",
                    "capitalExpenditures": "51.5",
                },
                {
                    "fiscalDateEnding": "2026-06-30",
                    "operatingCashflow": "None",
                    "capitalExpenditures": "-20.0",
                },
                {"fiscalDateEnding": "bad-date", "operatingCashflow": "1"},
                "not-a-dict",
            ]
        ),
        "FIA",
    )
    assert [(item.date, item.value) for item in cash[config.METRIC_OCF]] == [
        (date(2026, 9, 30), 42.0)
    ]
    assert [(item.date, item.value) for item in cash[config.METRIC_CAPEX]] == [
        (date(2026, 6, 30), 20.0),
        (date(2026, 9, 30), 51.5),
    ]

    balance = fetch_alpha.parse_balance_sheet(
        _balance_payload(
            [
                {
                    "fiscalDateEnding": "2026-09-30",
                    "cashAndCashEquivalentsAtCarryingValue": "56.0",
                    "longTermDebt": "None",
                    "shortLongTermDebtTotal": "172.6",
                    "shortTermDebt": "9.9",
                },
                {
                    "fiscalDateEnding": "2026-06-30",
                    "cashAndCashEquivalentsAtCarryingValue": "50.0",
                    "longTermDebt": "120.0",
                },
                {
                    "fiscalDateEnding": "2026-03-31",
                    "cashAndCashEquivalentsAtCarryingValue": "None",
                    "longTermDebt": "None",
                },
            ]
        ),
        "FIA",
    )
    assert [(item.date, item.value) for item in balance[config.METRIC_CASH]] == [
        (date(2026, 6, 30), 50.0),
        (date(2026, 9, 30), 56.0),
    ]
    assert [(item.date, item.value) for item in balance[config.METRIC_DEBT]] == [
        (date(2026, 6, 30), 120.0),
        (date(2026, 9, 30), pytest.approx(162.7)),
    ]


def test_fetch_firm_metrics_two_gets_filters_start_and_key_never_in_meta() -> None:
    older = {
        "fiscalDateEnding": "2024-09-30",
        "operatingCashflow": "5.0",
        "capitalExpenditures": "2.0",
    }
    transport = FakeTransport(_alpha_handler(extra_cash=[older]))
    sleeps: list[float] = []
    metrics = fetch_alpha.fetch_firm_metrics(
        FIRM,
        "secret-alpha-key",
        transport=transport,
        sleep=sleeps.append,
    )

    assert len(transport.calls) == 2
    assert sleeps == [
        config.ALPHA_VANTAGE_MIN_INTERVAL_SECONDS,
        config.ALPHA_VANTAGE_MIN_INTERVAL_SECONDS,
    ]
    assert [_query(url, "function") for url in transport.calls] == [
        config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION,
        config.ALPHA_VANTAGE_BALANCE_SHEET_FUNCTION,
    ]
    assert all(_query(url, "symbol") == "FIA" for url in transport.calls)
    assert all(_query(url, "apikey") == "secret-alpha-key" for url in transport.calls)
    assert len(metrics[config.METRIC_OCF]) == 2
    assert all(item.date >= FIRM.start for item in metrics[config.METRIC_OCF])
    assert "apikey" not in fetch_alpha.public_url("CASH_FLOW", "FIA")
    assert "secret-alpha-key" not in fetch_alpha.public_url("CASH_FLOW", "FIA")


@pytest.mark.parametrize(
    ("body", "status", "expected"),
    [
        (
            json.dumps({"Note": "Thank you! Our standard API rate limit is 25 requests per day."}),
            200,
            "Rate-Limit",
        ),
        (
            json.dumps(
                {
                    "Information": (
                        "Please consider spreading out your free API requests more "
                        "sparingly (1 request per second)."
                    )
                }
            ),
            200,
            "1 Abruf/Sekunde",
        ),
        (
            json.dumps({"Information": "The demo API key is for demo purposes only."}),
            200,
            "API-Key",
        ),
        ("{kaputt", 200, "ungültiges JSON"),
        ("", 429, "HTTP 429"),
    ],
)
def test_fetch_errors_are_unavailable_without_leaking_key(
    body: str, status: int, expected: str
) -> None:
    transport = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(status, body))
    with pytest.raises(fetch_fred.SourceUnavailable) as error:
        fetch_alpha.fetch_firm_metrics(
            FIRM,
            "secret-alpha-key",
            transport=transport,
            sleep=lambda seconds: None,
        )
    assert expected in str(error.value)
    assert "secret-alpha-key" not in str(error.value)


def test_refresh_falls_back_to_alpha_and_meta_names_source_without_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    sec = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    alpha = FakeTransport(_alpha_handler())
    report = _refresh(
        cache_dir,
        alpha_transport=alpha,
        sec_transport=sec,
        environ={config.ALPHA_VANTAGE_API_KEY_ENV: "secret-alpha-key"},
        monkeypatch=monkeypatch,
    )

    assert len(sec.calls) == 1
    assert len(alpha.calls) == 2
    assert report.mode == config.MODE_KEYED
    assert report.gaps == ()
    entries = cache.read_series_entries(cache_dir)
    for metric in config.AI_METRICS:
        series_id = config.ai_series_id(FIRM, metric)
        series_report = report.get(series_id)
        assert series_report.status == source_ladder.FRESH
        entry = entries[series_id]
        assert entry["source"] == config.SOURCE_ALPHA_VANTAGE
        assert entry["mode"] == config.MODE_KEYED
        assert "secret-alpha-key" not in str(entry["url"])
        assert "apikey" not in str(entry["url"])
    meta_text = (cache_dir / cache.META_FILE).read_text(encoding="utf-8")
    assert "secret-alpha-key" not in meta_text
    assert cache.read_series_csv(
        cache.series_path(cache_dir, config.ai_series_id(FIRM, config.METRIC_DEBT))
    )[-1].value == pytest.approx(162.7)

    deals_path = tmp_path / "deals.json"
    deals_path.write_text("[]", encoding="utf-8")
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)
    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    assert gap["firms"]["Firma A"]["source"] == config.SOURCE_ALPHA_VANTAGE
    assert gap["aggregate"][0]["source"] == config.SOURCE_ALPHA_VANTAGE
    assert (
        ki["sizes"][config.AI_DEBT_NET_DEBT_KEY]["firms"]["Firma A"]["source"]
        == config.SOURCE_ALPHA_VANTAGE
    )


def test_refresh_does_not_call_alpha_when_sec_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, _sec_complete_document()))
    alpha = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, "sollte nie kommen"))
    report = _refresh(
        tmp_path / "cache",
        alpha_transport=alpha,
        sec_transport=sec,
        environ={config.ALPHA_VANTAGE_API_KEY_ENV: "secret-alpha-key"},
        monkeypatch=monkeypatch,
    )

    assert len(sec.calls) == 1
    assert alpha.calls == []
    assert report.gaps == ()
    for metric in config.AI_METRICS:
        entry = cache.read_series_entries(tmp_path / "cache")[config.ai_series_id(FIRM, metric)]
        assert entry["source"] == config.SOURCE_SEC
        assert entry["mode"] == config.MODE_KEYLESS


def test_without_alpha_key_sec_gap_stays_and_alpha_is_not_called(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    alpha = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(200, "{}"))
    report = _refresh(
        tmp_path / "cache",
        alpha_transport=alpha,
        sec_transport=sec,
        environ={},
        monkeypatch=monkeypatch,
    )
    assert alpha.calls == []
    assert [gap.series_id for gap in report.gaps] == [FIRM.name]
    assert report.mode == config.MODE_KEYLESS


def test_alpha_failure_after_sec_failure_keeps_sec_gap_and_never_aborts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))
    alpha = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(429, ""))
    report = _refresh(
        tmp_path / "cache",
        alpha_transport=alpha,
        sec_transport=sec,
        environ={config.ALPHA_VANTAGE_API_KEY_ENV: "secret-alpha-key"},
        monkeypatch=monkeypatch,
    )
    assert len(alpha.calls) == 1
    assert [gap.series_id for gap in report.gaps] == [FIRM.name]
    assert "403" in report.gaps[0].reason
    assert "secret-alpha-key" not in report.gaps[0].reason


def test_alpha_missing_debt_field_marks_only_that_size_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec = FakeTransport(lambda url, timeout: fetch_fred.HttpResponse(403, ""))

    def handler(url: str, timeout: float) -> fetch_fred.HttpResponse:
        function = _query(url, "function")
        if function == config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION:
            return fetch_fred.HttpResponse(
                200,
                _cash_payload(
                    [
                        {
                            "fiscalDateEnding": "2026-09-30",
                            "operatingCashflow": "42.0",
                            "capitalExpenditures": "51.5",
                        }
                    ]
                ),
            )
        return fetch_fred.HttpResponse(
            200,
            _balance_payload(
                [
                    {
                        "fiscalDateEnding": "2026-09-30",
                        "cashAndCashEquivalentsAtCarryingValue": "56.0",
                        "longTermDebt": "None",
                        "shortLongTermDebtTotal": "None",
                        "shortTermDebt": "None",
                    }
                ]
            ),
        )

    alpha = FakeTransport(handler)
    report = _refresh(
        tmp_path / "cache",
        alpha_transport=alpha,
        sec_transport=sec,
        environ={config.ALPHA_VANTAGE_API_KEY_ENV: "secret-alpha-key"},
        monkeypatch=monkeypatch,
    )
    debt_id = config.ai_series_id(FIRM, config.METRIC_DEBT)
    assert report.get(debt_id).status == source_ladder.MISSING
    assert report.get(config.ai_series_id(FIRM, config.METRIC_CASH)).status == (source_ladder.FRESH)
    assert [gap.series_id for gap in report.gaps] == [debt_id]
    assert "Feld fehlt" in (report.get(debt_id).note_de or "")


def test_ki_size_history_window_is_capped_and_emissions_keep_first_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "AI_BASKET", (FIRM,))
    monkeypatch.setattr(config, "AI_DEBT_HISTORY_QUARTERS", 3)
    cache_dir = tmp_path / "cache"
    days = [
        date(2025, 3, 31),
        date(2025, 6, 30),
        date(2025, 9, 30),
        date(2025, 12, 31),
        date(2026, 3, 31),
    ]
    values = {
        config.METRIC_CAPEX: [20.0] * 5,
        config.METRIC_OCF: [30.0] * 5,
        config.METRIC_DEBT: [100.0, 110.0, 120.0, 130.0, 140.0],
        config.METRIC_CASH: [50.0] * 5,
    }
    for metric, metric_values in values.items():
        cache.write_series_csv(
            cache.series_path(cache_dir, config.ai_series_id(FIRM, metric)),
            [cache.Observation(day, value) for day, value in zip(days, metric_values, strict=True)],
        )
    cache.write_meta(cache_dir, {}, mode="keyed", as_of=AS_OF, fetched_at=FETCH_AT)
    deals_path = tmp_path / "deals.json"
    deals_path.write_text("[]", encoding="utf-8")
    ki = ai_debt.build_ki_schulden(cache_dir, AS_OF, deals_path=deals_path)

    gap = ki["sizes"][config.AI_DEBT_GAP_KEY]
    assert [row["quarter"] for row in gap["aggregate"]] == [
        "2025-Q3",
        "2025-Q4",
        "2026-Q1",
    ]
    assert len(gap["firms"]["Firma A"]["quarters"]) == 3
    assert gap["firms"]["Firma A"]["quarters"][0] == {"quarter": "2025-Q3", "value": -10.0}
    emissions = ki["sizes"][config.AI_DEBT_EMISSIONS_KEY]
    assert emissions["aggregate"][0]["quarter"] == "2025-Q3"
    assert emissions["aggregate"][0]["value"] == 10.0
    assert config.AI_DEBT_HISTORY_NOTE_DE in ki["notes"]
