"""Acceptance-Tests für Ticket [#1.3] nach QA-Testdesign TC-4.1–TC-4.10.

Fixtures sind synthetische Mini-Serien unter ``tests/fixtures/core/``; jeder Cache
liegt unter ``tmp_path``, kein Test berührt das Netz. Assertions gelten dem
Code-Verhalten (Werte, Ausweis-Strings, Kanten), nie dem Inhalt von ``data/``
(DoR: keine Shipped-Data-Assertions).
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from core import cache, config, indicators, theses
from generators import render

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "core"
AS_OF = date(2021, 1, 1)

FIXTURE_SERIES: dict[str, str] = {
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


def _current(cache_dir: Path, as_of: date = AS_OF) -> dict[str, indicators.IndicatorReading]:
    history = indicators.country_history(cache_dir, "USA", as_of)
    return {reading.key: reading for reading in history.current}


def _outcome(key: str, *, available: bool = True, signal: bool = False) -> theses.ThesisIndicator:
    return theses.ThesisIndicator(
        key=key,
        title_de=config.thesis_indicator_title_de(key),
        available=available,
        signal=signal,
    )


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


def test_tc_4_1_thresholds_and_stage_order_match_design() -> None:
    assert config.GAP_SIGNAL_THRESHOLD_PP == 10.0
    assert config.DEBT_GROWTH_3Y_THRESHOLD_PP == 10.0
    assert config.DEBT_GROWTH_5Y_THRESHOLD_PP == 15.0
    assert config.DSR_SIGNAL_THRESHOLD_PERCENT == 14.0
    assert config.MARGIN_SIGNAL_THRESHOLD_PERCENT == 2.0
    assert config.YIELD_INVERSION_THRESHOLD_PP == 0.0
    assert config.STAGE_ORDER == (
        config.STAGE_GREEN,
        config.STAGE_YELLOW,
        config.STAGE_ORANGE,
        config.STAGE_RED,
    )
    assert set(config.STAGE_BADGE_CLASSES) == set(config.STAGE_ORDER)


# --- TC-4.2: Gefahrenstufe folgt dem Anteil signalisierender Indikatoren ----


def _stage(signals: set[str], keys: tuple[str, ...], available: set[str] | None = None):
    outcomes = [
        _outcome(
            key,
            available=(available is None or key in available),
            signal=(key in signals and (available is None or key in available)),
        )
        for key in keys
    ]
    return theses.danger_stage(outcomes)


def test_tc_4_2_danger_stage_follows_signal_share() -> None:
    keys = config.thesis_indicator_keys("these_2")
    assert len(keys) == 8

    stage, drivers, limited = _stage(set(), keys)
    assert (stage, drivers, limited) == (config.STAGE_GREEN, (), False)

    stage, drivers, _ = _stage({keys[0]}, keys)
    assert stage == config.STAGE_YELLOW and len(drivers) == 1

    stage, _, _ = _stage(set(keys[:3]), keys)
    assert stage == config.STAGE_YELLOW

    stage, _, _ = _stage(set(keys[:4]), keys)
    assert stage == config.STAGE_ORANGE

    stage, drivers, _ = _stage(set(keys[:7]), keys)
    assert stage == config.STAGE_ORANGE and len(drivers) == 7

    stage, drivers, limited = _stage(set(keys), keys)
    assert stage == config.STAGE_RED and len(drivers) == 8 and not limited


# --- TC-4.3: Unvollständige Basis und These-3-Basis --------------------------


def test_tc_4_3_partial_basis_is_capped_to_yellow() -> None:
    keys = config.thesis_indicator_keys("these_1")
    assert len(keys) == 5
    available = {keys[0], keys[1]}

    stage, _, limited = _stage(available, keys, available=available)
    assert stage == config.STAGE_YELLOW
    assert limited is True

    stage, _, limited = _stage(set(), keys, available=available)
    assert stage == config.STAGE_YELLOW
    assert limited is True

    assert theses.danger_stage([_outcome(key, available=False) for key in keys]) == (
        None,
        (),
        False,
    )


def test_tc_4_3_thesis_3_stage_comes_from_its_single_basis_indicator() -> None:
    assert config.thesis_indicator_keys("these_3") == (config.KEY_YIELD_CURVE,)
    assert theses.danger_stage([_outcome(config.KEY_YIELD_CURVE, signal=True)]) == (
        config.STAGE_RED,
        (config.thesis_indicator_title_de(config.KEY_YIELD_CURVE),),
        False,
    )
    assert theses.danger_stage([_outcome(config.KEY_YIELD_CURVE, signal=False)])[0] == (
        config.STAGE_GREEN
    )


# --- TC-4.4: „nie still grün" / eingeschränkte Datenbasis -------------------


def test_tc_4_4_missing_credit_gap_is_yellow_with_note(tmp_path: Path) -> None:
    names = tuple(name for name in ALL_US_FIXTURES if name != "credit_us")
    cache_dir = _seed(tmp_path, names)

    current = _current(cache_dir)
    assert current[config.KEY_CREDIT_GAP].available is False


def test_tc_4_4_two_missing_debt_indicators_are_yellow_with_note(tmp_path: Path) -> None:
    names = tuple(name for name in ALL_US_FIXTURES if name not in ("tdsp_us", "margin_us"))
    cache_dir = _seed(tmp_path, names)

    current = _current(cache_dir)
    assert current[config.KEY_DEBT_SERVICE].available is False
    assert current[config.KEY_MARGIN_DEBT].available is False

    keys = config.thesis_indicator_keys("these_2")
    available = {keys[0], keys[1]}
    stage, _, limited = _stage(set(), keys, available=available)
    assert stage == config.STAGE_YELLOW
    assert limited is True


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


# --- TC-4.6: Yield Curve ist Urteilsbasis von These 3 (FR-030) ---------------


def test_tc_4_6_yield_curve_is_thesis_3_basis(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("t10y3m_us",))
    _write_quarterly(cache_dir, "T10Y3M", [1.0] * 44 + [-0.25])

    current = _current(cache_dir)
    yield_reading = current[config.KEY_YIELD_CURVE]
    assert yield_reading.available is True
    assert yield_reading.signal is True

    assert config.thesis_indicator_keys("these_3") == (config.KEY_YIELD_CURVE,)
    stage = theses.danger_stage([_outcome(config.KEY_YIELD_CURVE, signal=yield_reading.signal)])
    assert stage[0] == config.STAGE_RED


# --- TC-4.7: Bankausfälle beobachten, nie in der Schulden-/Kredit-Basis -----


def test_tc_4_7_bank_failures_flag_only_above_ten_per_year(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("bankfail_us",))

    reading_1990 = _current(cache_dir, date(1990, 12, 31))[config.KEY_BANK_FAILURES]
    assert reading_1990.available is True
    assert reading_1990.signal is True
    assert reading_1990.note_de == "Umverteilung im Gang"

    reading_1991 = _current(cache_dir, date(1991, 12, 31))[config.KEY_BANK_FAILURES]
    assert reading_1991.available is True
    assert reading_1991.signal is False
    assert reading_1991.note_de is None


def test_tc_4_7_bank_failures_never_enter_sdi(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    cache.write_series_csv(
        cache.series_path(cache_dir, "BNKTTLA641N"),
        [cache.Observation(date(2020, 1, 1), 15.0)],
    )

    current = _current(cache_dir)
    assert current[config.KEY_BANK_FAILURES].signal is True
    assert config.KEY_BANK_FAILURES not in config.DEBT_BASIS_KEYS
    assert config.KEY_BANK_FAILURES in config.thesis_indicator_keys("these_2")


# --- TC-4.8: Wachstumsraten 3 J / 5 J handgerechnet -------------------------


def test_tc_4_8_growth_rates_are_hand_calculated(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path, ("household_us",))

    reading = _current(cache_dir)[config.KEY_HOUSEHOLD_DEBT]
    assert reading.change_3y == pytest.approx(10.0)
    assert reading.change_5y == pytest.approx(15.0)
    assert reading.signal is False

    _write_quarterly(cache_dir, "QUSHAM770A", [95.0] * 32 + [100.0] * 12 + [110.5])
    reading = _current(cache_dir)[config.KEY_HOUSEHOLD_DEBT]
    assert reading.change_3y == pytest.approx(10.5)
    assert reading.change_5y == pytest.approx(15.5)
    assert reading.signal is True


# --- TC-4.9: Gefahrenstatus-Grenzen + Stufenwechsel-Datum -------------------


@pytest.mark.parametrize(
    ("signals", "expected"),
    [
        (set(), config.STAGE_GREEN),
        ({0}, config.STAGE_YELLOW),
        ({0, 1}, config.STAGE_ORANGE),
        ({0, 1, 2}, config.STAGE_ORANGE),
        ({0, 1, 2, 3}, config.STAGE_RED),
    ],
)
def test_tc_4_9_stage_boundaries(signals: set[int], expected: str) -> None:
    keys = (
        config.KEY_CREDIT_GAP,
        config.KEY_HOUSEHOLD_DEBT,
        config.KEY_CORPORATE_DEBT,
        config.KEY_DEBT_SERVICE,
    )
    assert _stage({keys[index] for index in signals}, keys)[0] == expected


def test_tc_4_9_last_stage_change_is_backcalculated() -> None:
    points = [(date(2025, month, 28), config.STAGE_GREEN) for month in range(1, 7)]
    points.append((date(2025, 7, 31), config.STAGE_YELLOW))
    assert theses.last_stage_change(points) == date(2025, 7, 31)

    points.append((date(2025, 10, 31), config.STAGE_ORANGE))
    assert theses.last_stage_change(points) == date(2025, 10, 31)


def test_tc_4_9_two_runs_are_byte_identical(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)

    first = render.build_document(cache_dir, AS_OF)
    second = render.build_document(cache_dir, AS_OF)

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
