"""Acceptance-Tests für Ticket [#1.3] nach QA-Testdesign TC-4.1–TC-4.10.

Fixtures sind synthetische Mini-Serien unter ``tests/fixtures/core/``; jeder Cache
liegt unter ``tmp_path``, kein Test berührt das Netz. Assertions gelten dem
Code-Verhalten (SDI-Werte, Ausweis-Strings, Kanten), nie dem Inhalt von ``data/``
(DoR: keine Shipped-Data-Assertions). TC-4.3 und TC-4.6 folgen dem QA-Re-Pin vom
2026-12-13 (familieninterne Renormierung, Yield-only ohne SDI).
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from core import cache, composite, config, indicators

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "core"
AS_OF = date(2021, 1, 1)

FIXTURE_SERIES: dict[str, str] = {
    "credit_us": "QUSPAM770A",
    "credit_jp": "CRDQJPANUBIS",
    "household_us": "QUSHAM770A",
    "corp_us": "QUSNAM770A",
    "tdsp_us": "TDSP",
    "margin_us": "BOGZ1FL663067003Q",
    "mktcap_us": "NCBEILQ027S",
    "bankfail_us": "BNKTTLA641N",
    "t10y3m_us": "T10Y3M",
    "gdp_us": "GDP",
}

ALL_US_FIXTURES = (
    "credit_us",
    "household_us",
    "corp_us",
    "tdsp_us",
    "margin_us",
    "mktcap_us",
    "bankfail_us",
    "t10y3m_us",
    "gdp_us",
)

DEBT_KEYS = (
    config.KEY_CREDIT_GAP,
    config.KEY_HOUSEHOLD_DEBT,
    config.KEY_CORPORATE_DEBT,
    config.KEY_DEBT_SERVICE,
    config.KEY_MARGIN_DEBT,
)
CORE_KEYS = DEBT_KEYS + (config.KEY_YIELD_CURVE,)


def _seed(tmp_path: Path, names: tuple[str, ...] = ALL_US_FIXTURES) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(FIXTURE_DIR / f"{name}.csv", cache_dir / f"{FIXTURE_SERIES[name]}.csv")
    return cache_dir


def _quarter_dates() -> list[date]:
    dates = [date(year, month, 1) for year in range(2010, 2021) for month in (1, 4, 7, 10)]
    dates.append(date(2021, 1, 1))
    return dates


def _write_quarterly(cache_dir: Path, series_id: str, values: list[float]) -> None:
    dates = _quarter_dates()
    assert len(values) == len(dates)
    observations = [cache.Observation(day, value) for day, value in zip(dates, values, strict=True)]
    cache.write_series_csv(cache.series_path(cache_dir, series_id), observations)


def _reading(
    key: str,
    *,
    available: bool = True,
    signal: bool = False,
) -> indicators.IndicatorReading:
    spec = config.INDICATOR_BY_KEY[key]
    return indicators.IndicatorReading(
        key=key,
        title_de=spec.title_de,
        family=spec.family,
        weight=spec.weight,
        available=available,
        signal=signal,
    )


def _readings(signals: dict[str, bool]) -> tuple[indicators.IndicatorReading, ...]:
    return tuple(_reading(key, signal=signals.get(key, False)) for key in CORE_KEYS)


# --- TC-4.1: Schwellenkanten je Indikator (halboffen) -----------------------


@pytest.mark.parametrize(("gap_pp", "expected"), [(10.0, False), (10.01, True)])
def test_tc_4_1_gap_edge_is_half_open(gap_pp: float, expected: bool) -> None:
    assert indicators.is_gap_signal(gap_pp) is expected


@pytest.mark.parametrize(
    ("change_3y", "change_5y", "expected"),
    [
        (10.0, 15.0, False),
        (10.5, 15.0, True),
        (10.0, 15.5, True),
        (None, 15.5, True),
        (None, None, False),
    ],
)
def test_tc_4_1_growth_edges_are_half_open(
    change_3y: float | None,
    change_5y: float | None,
    expected: bool,
) -> None:
    assert indicators.is_growth_signal(change_3y, change_5y) is expected


@pytest.mark.parametrize(("value", "expected"), [(14.0, False), (14.01, True)])
def test_tc_4_1_dsr_edge_is_half_open(value: float, expected: bool) -> None:
    assert indicators.is_dsr_signal(value) is expected


@pytest.mark.parametrize(("value", "expected"), [(2.0, False), (2.01, True)])
def test_tc_4_1_margin_edge_is_half_open(value: float, expected: bool) -> None:
    assert indicators.is_margin_signal(value) is expected


@pytest.mark.parametrize(("value", "expected"), [(0.0, True), (0.01, False)])
def test_tc_4_1_yield_edge_is_inversion_inclusive(value: float, expected: bool) -> None:
    assert indicators.is_yield_signal(value) is expected


def test_tc_4_1_weights_and_stage_order_match_design() -> None:
    assert config.INDICATOR_BY_KEY[config.KEY_CREDIT_GAP].weight == 0.30
    assert config.INDICATOR_BY_KEY[config.KEY_HOUSEHOLD_DEBT].weight == 0.15
    assert config.INDICATOR_BY_KEY[config.KEY_CORPORATE_DEBT].weight == 0.15
    assert config.INDICATOR_BY_KEY[config.KEY_DEBT_SERVICE].weight == 0.10
    assert config.INDICATOR_BY_KEY[config.KEY_MARGIN_DEBT].weight == 0.10
    assert config.INDICATOR_BY_KEY[config.KEY_YIELD_CURVE].weight == 0.20
    assert sum(spec.weight for spec in config.INDICATOR_SPECS) == pytest.approx(1.0)
    assert config.STAGE_ORDER == (
        config.STAGE_GREEN,
        config.STAGE_YELLOW,
        config.STAGE_ORANGE,
        config.STAGE_RED,
    )


# --- TC-4.2: SDI folgt exakt den festen Gewichten ---------------------------


@pytest.mark.parametrize(
    ("signals", "expected_score", "expected_stage"),
    [
        ({key: True for key in CORE_KEYS}, 100.0, config.STAGE_RED),
        ({key: False for key in CORE_KEYS}, 0.0, config.STAGE_GREEN),
        ({config.KEY_CREDIT_GAP: True}, 30.0, config.STAGE_YELLOW),
        (
            {config.KEY_CREDIT_GAP: True, config.KEY_YIELD_CURVE: True},
            50.0,
            config.STAGE_ORANGE,
        ),
        ({config.KEY_YIELD_CURVE: True}, 20.0, config.STAGE_GREEN),
    ],
    ids=["alle", "keine", "nur-gap", "gap-und-yield", "nur-yield"],
)
def test_tc_4_2_sdi_uses_fixed_weights(
    signals: dict[str, bool],
    expected_score: float,
    expected_stage: str,
) -> None:
    result = composite.sdi_from_readings(_readings(signals))

    assert result.score == pytest.approx(expected_score, abs=0.1)
    assert result.stage == expected_stage
    assert result.coverage == pytest.approx(1.0)


# --- TC-4.3: Renormierung + Abdeckungs-Ausweis (QA-Re-Pin) ------------------


def test_tc_4_3_missing_dsr_renormalises_within_family(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    _write_quarterly(cache_dir, "QUSPAM770A", [100.0] * 44 + [130.0])
    (cache_dir / "TDSP.csv").unlink()

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.sdi.score == pytest.approx(34.29, abs=0.01)
    assert usa.sdi.stage == config.STAGE_YELLOW
    assert usa.sdi.coverage == pytest.approx(0.90)
    assert "Debt-Service-Ratio" in usa.sdi.missing


def test_tc_4_3_yield_only_has_no_sdi_and_no_stage(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("t10y3m_us",))
    _write_quarterly(cache_dir, "T10Y3M", [1.0] * 44 + [-0.25])

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.sdi.score is None
    assert usa.sdi.stage is None
    assert usa.sdi.basis_missing is True
    assert usa.sdi.note_de == "keine Schulden-/Kredit-Basis"
    yield_reading = usa.reading(config.KEY_YIELD_CURVE)
    assert yield_reading.available is True
    assert yield_reading.signal is True
    assert yield_reading.family == config.FAMILY_CONFIRMATION


# --- TC-4.4: „nie still grün" / eingeschränkte Datenbasis -------------------


def test_tc_4_4_missing_credit_gap_is_yellow_with_note(tmp_path: Path) -> None:
    names = tuple(name for name in ALL_US_FIXTURES if name != "credit_us")
    cache_dir = _seed(tmp_path, names)

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.sdi.score == pytest.approx(0.0, abs=0.001)
    assert usa.sdi.stage == config.STAGE_YELLOW
    assert usa.sdi.limited_data is True
    assert "eingeschränkte Datenbasis" in (usa.sdi.note_de or "")


def test_tc_4_4_two_missing_debt_indicators_are_yellow_with_note(tmp_path: Path) -> None:
    names = tuple(name for name in ALL_US_FIXTURES if name not in ("tdsp_us", "margin_us"))
    cache_dir = _seed(tmp_path, names)

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.sdi.stage == config.STAGE_YELLOW
    assert usa.sdi.limited_data is True
    assert "eingeschränkte Datenbasis" in (usa.sdi.note_de or "")


# --- TC-4.5: HP-Filter-Canary ----------------------------------------------


def test_tc_4_5_constant_series_is_hp_fixpoint() -> None:
    gaps = indicators.one_sided_hp_gap([100.0] * 45)

    assert all(gap is None for gap in gaps[:39])
    assert all(gap == pytest.approx(0.0, abs=1e-6) for gap in gaps[39:] if gap is not None)


def test_tc_4_5_step_gap_crosses_10_within_40_quarters() -> None:
    # QA-Re-Pin 2026-12-13 (Issue #4, Kommentar 7672081556): Sprungantwort statt
    # Monotonie — Peak im ersten Post-Sprung-Quartal, danach Abklingen; der spätere
    # negative Unterschuss ist implementationsempfindlich und bleibt bewusst ungepinnt.
    values = [100.0] * 40 + [120.0] * 20
    gaps = indicators.one_sided_hp_gap(values)

    assert gaps[38] is None
    assert gaps[39] == pytest.approx(0.0, abs=1e-6)
    post_jump = [gap for gap in gaps[40:] if gap is not None]
    assert post_jump
    assert post_jump[0] > 10.0
    assert max(post_jump) > 10.0
    assert gaps[40] == pytest.approx(15.99, abs=0.01)  # Q40: Peak
    assert gaps[41] == pytest.approx(12.42, abs=0.01)  # Q41
    assert gaps[42] == pytest.approx(9.29, abs=0.01)  # Q42: wieder unter 10 pp
    assert gaps[43] == pytest.approx(6.59, abs=0.01)  # Q43
    assert gaps[42] is not None
    assert gaps[42] < config.GAP_SIGNAL_THRESHOLD_PP


def test_tc_4_5_later_values_never_change_earlier_gaps() -> None:
    base = [100.0] * 40 + [120.0] * 10
    extended = base + [130.0] * 10

    assert indicators.one_sided_hp_gap(extended)[: len(base)] == indicators.one_sided_hp_gap(base)


# --- TC-4.6: Yield Curve nur bestätigend (FR-011) ---------------------------


def test_tc_4_6_yield_curve_is_confirmation_only(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    _write_quarterly(cache_dir, "T10Y3M", [1.0] * 44 + [-0.25])

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.sdi.score == pytest.approx(20.0, abs=0.01)
    assert usa.sdi.stage == config.STAGE_GREEN
    yield_reading = usa.reading(config.KEY_YIELD_CURVE)
    assert yield_reading.family == config.FAMILY_CONFIRMATION
    assert yield_reading.signal is True
    assert yield_reading.title_de in usa.sdi.drivers


# --- TC-4.7: Bankausfälle beobachten, nie warnen (D-10) ---------------------


def test_tc_4_7_bank_failures_flag_only_above_ten_per_year(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("bankfail_us",))

    report_1990 = composite.build_report(cache_dir, date(1990, 12, 31))
    reading_1990 = report_1990.country("USA").reading(config.KEY_BANK_FAILURES)
    assert reading_1990.available is True
    assert reading_1990.signal is True
    assert reading_1990.note_de == "Umverteilung im Gang"
    assert reading_1990.weight == 0.0

    report_1991 = composite.build_report(cache_dir, date(1991, 12, 31))
    reading_1991 = report_1991.country("USA").reading(config.KEY_BANK_FAILURES)
    assert reading_1991.available is True
    assert reading_1991.signal is False
    assert reading_1991.note_de is None


def test_tc_4_7_bank_failures_never_enter_sdi(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    _write_quarterly(cache_dir, "QUSPAM770A", [100.0] * 44 + [130.0])
    cache.write_series_csv(
        cache.series_path(cache_dir, "BNKTTLA641N"),
        [cache.Observation(date(2020, 1, 1), 15.0)],
    )

    report = composite.build_report(cache_dir, AS_OF)
    usa = report.country("USA")

    assert usa.reading(config.KEY_BANK_FAILURES).signal is True
    assert config.INDICATOR_BY_KEY[config.KEY_BANK_FAILURES].title_de not in usa.sdi.drivers
    assert config.INDICATOR_BY_KEY[config.KEY_BANK_FAILURES].weight == 0.0
    assert sum(spec.weight for spec in config.INDICATOR_SPECS) == pytest.approx(1.0)


# --- TC-4.8: Wachstumsraten 3 J / 5 J handgerechnet -------------------------


def test_tc_4_8_growth_rates_are_hand_calculated(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("household_us",))

    report = composite.build_report(cache_dir, AS_OF)
    reading = report.country("USA").reading(config.KEY_HOUSEHOLD_DEBT)
    assert reading.change_3y == pytest.approx(10.0)
    assert reading.change_5y == pytest.approx(15.0)
    assert reading.signal is False

    _write_quarterly(cache_dir, "QUSHAM770A", [95.0] * 32 + [100.0] * 12 + [110.5])
    report = composite.build_report(cache_dir, AS_OF)
    reading = report.country("USA").reading(config.KEY_HOUSEHOLD_DEBT)
    assert reading.change_3y == pytest.approx(10.5)
    assert reading.change_5y == pytest.approx(15.5)
    assert reading.signal is True


# --- TC-4.9: Gefahrenstatus + Stufenwechsel-Datum ---------------------------


@pytest.mark.parametrize(
    ("score", "expected"),
    [
        (0.0, config.STAGE_GREEN),
        (24.99, config.STAGE_GREEN),
        (25.0, config.STAGE_YELLOW),
        (49.99, config.STAGE_YELLOW),
        (50.0, config.STAGE_ORANGE),
        (74.99, config.STAGE_ORANGE),
        (75.0, config.STAGE_RED),
        (100.0, config.STAGE_RED),
    ],
)
def test_tc_4_9_stage_boundaries(score: float, expected: str) -> None:
    assert composite.stage_for_score(score) == expected


def test_tc_4_9_last_stage_change_is_backcalculated() -> None:
    points = [(date(2025, month, 28), composite.stage_for_score(0.0)) for month in range(1, 7)]
    points.append((date(2025, 7, 31), composite.stage_for_score(30.0)))
    assert composite.last_stage_change(points) == date(2025, 7, 31)

    points.append((date(2025, 10, 31), composite.stage_for_score(60.0)))
    assert composite.last_stage_change(points) == date(2025, 10, 31)


def test_tc_4_9_two_runs_are_byte_identical(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)

    first = composite.build_report(cache_dir, AS_OF).to_dict()
    second = composite.build_report(cache_dir, AS_OF).to_dict()

    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# --- TC-4.10: Schwellen final gepinnt --------------------------------------


def test_tc_4_10_dsr_and_margin_thresholds_are_pinned_with_origin() -> None:
    assert config.DSR_SIGNAL_THRESHOLD_PERCENT == 14.0
    assert config.MARGIN_SIGNAL_THRESHOLD_PERCENT == 2.0

    dsr = config.INDICATOR_BY_KEY[config.KEY_DEBT_SERVICE]
    margin = config.INDICATOR_BY_KEY[config.KEY_MARGIN_DEBT]
    assert "14" in dsr.threshold_de
    assert "Fed" in dsr.source_de
    assert "2008" in dsr.source_de
    assert "2,0" in margin.threshold_de
    assert "Z.1" in margin.source_de
    assert "2000/2007" in margin.source_de

    assert indicators.is_dsr_signal(14.0) is False
    assert indicators.is_dsr_signal(14.01) is True
    assert indicators.is_margin_signal(2.0) is False
    assert indicators.is_margin_signal(2.01) is True
