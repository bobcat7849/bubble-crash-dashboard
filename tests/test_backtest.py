"""Acceptance-Tests für Ticket [#1.4] nach QA-Testdesign TC-6.1–TC-6.10.

Fixtures sind synthetische Mini-Historien unter ``tests/fixtures/backtest/``;
kein Test berührt das Netz oder ``data/``. Assertions gelten dem Engine-Verhalten
(Windows, Episoden, Lead Times, Precision/Recall), nie dem Inhalt von ``data/``
(DoR: keine Shipped-Data-Assertions).

TC-6.2 pinnt die QA-Konvention: eine gelistete, aber nicht qualifizierende Krise
bekommt einen eigenen Ausweis und ist kein Recall-Nenner. TC-6.5 enthält im
QA-Text einen Monatsfehler (2007-01 → 2008-10 sind 21 Monate, nicht 11); der
Kantenfall ist deshalb als Episode 2008-01 → Window 2008-10 (Lead 9) plus
13-Monats-Fehlalarm gepinnt, die Regel selbst bleibt unverändert.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from core import cache, config
from engines import backtest

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "backtest"
AS_OF = date(2026, 1, 1)
SPAN_START = date(1980, 1, 1)
SPAN_END = date(2010, 12, 31)


def _observations(name: str) -> tuple[cache.Observation, ...]:
    return tuple(cache.read_series_csv(FIXTURE_DIR / name))


def _crisis(key: str) -> config.Crisis:
    return next(crisis for crisis in config.CRISES if crisis.key == key)


def _prices() -> dict[str, tuple[cache.Observation, ...]]:
    return {
        "^GSPC": _observations("index_gspc.csv"),
    }


def _signal(name: str, key: str, title_de: str) -> backtest.SignalHistory:
    months = tuple(
        observation.date for observation in _observations(name) if observation.value > 0.0
    )
    return backtest.SignalHistory(
        key=key,
        title_de=title_de,
        family=config.FAMILY_DEBT,
        signal_months=months,
        available_from=SPAN_START,
        available_until=SPAN_END,
    )


def _signal_a() -> backtest.SignalHistory:
    return _signal("signal_a.csv", "a", "Indikator A")


def _signal_b() -> backtest.SignalHistory:
    return _signal("signal_b.csv", "b", "Indikator B")


def _sdi() -> backtest.SignalHistory:
    return backtest.composite_history(
        _observations("sdi_us.csv"),
        available_from=SPAN_START,
        available_until=SPAN_END,
    )


def _empty_signal() -> backtest.SignalHistory:
    return backtest.SignalHistory(
        key="a",
        title_de="Indikator A",
        family=config.FAMILY_DEBT,
        signal_months=(),
        available_from=SPAN_START,
        available_until=SPAN_END,
    )


def _three_crises() -> tuple[config.Crisis, ...]:
    return (_crisis("1987"), _crisis("2008"), _crisis("covid_2020"))


def _report_2008(signals: tuple[backtest.SignalHistory, ...]) -> backtest.BacktestReport:
    return backtest.run_backtest(
        _prices(),
        signals,
        as_of=AS_OF,
        crises=(_crisis("2008"),),
    )


# --- TC-6.1: Crash-Window exakt abgeleitet (OQ-002) -------------------------


def test_tc_6_1_crash_window_is_derived_exactly() -> None:
    window = backtest.derive_crash_window(
        _crisis("2008"),
        _observations("index_gspc.csv"),
        AS_OF,
    )

    assert window.qualifies is True
    assert window.start == date(2008, 12, 1)
    assert window.end == date(2009, 3, 1)
    assert window.peak_date == date(2008, 9, 15)
    assert window.peak_value == 100.0
    assert window.trough_value == 70.0
    assert window.crisis_key == "2008"
    # Der Anker bleibt unverändert; das Window endet am Episodentief.
    assert window.anchor_start == date(2008, 9, 15)
    assert window.anchor_end == date(2009, 3, 9)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ((100.0, 80.0, 70.0), True),
        ((100.0, 80.01, 80.005), False),
    ],
    ids=["genau-20-prozent", "19-99-prozent"],
)
def test_tc_6_1_exact_twenty_percent_qualifies(
    values: tuple[float, float, float],
    expected: bool,
) -> None:
    dates = (date(2008, 9, 15), date(2008, 12, 1), date(2009, 3, 1))
    observations = tuple(
        cache.Observation(day, value) for day, value in zip(dates, values, strict=True)
    )

    window = backtest.derive_crash_window(_crisis("2008"), observations, AS_OF)

    assert window.qualifies is expected
    if expected:
        assert window.start == date(2008, 12, 1)
    else:
        assert window.start is None


# --- TC-6.2: Nicht-Qualifikation wird gemeldet, nie still korrigiert --------


def test_tc_6_2_non_qualifying_crisis_has_own_disclosure_and_no_recall_denominator() -> None:
    crisis = config.Crisis(
        key="synthetic_1990",
        title_de="Testkrise ohne 20-%-Drawdown",
        index_id="^GSPC",
        anchor_start=date(1989, 12, 29),
        anchor_end=date(1990, 10, 1),
    )
    observations = (
        cache.Observation(date(1989, 12, 29), 100.0),
        cache.Observation(date(1990, 1, 15), 95.0),
        cache.Observation(date(1990, 4, 2), 85.0),
        cache.Observation(date(1990, 10, 1), 88.0),
    )
    report = backtest.run_backtest(
        {"^GSPC": observations},
        (_empty_signal(),),
        as_of=AS_OF,
        crises=(crisis,),
    )

    window = report.window("synthetic_1990")
    assert window.qualifies is False
    assert window.start is None
    assert window.end is None
    assert window.note_de is not None
    assert "kein Drawdown" in window.note_de
    assert "15,0" in window.note_de
    assert "synthetic_1990" in {item.crisis_key for item in report.non_qualifying}
    assert "synthetic_1990" not in report.checkable_crises
    # Keine stille Verlängerung: der Anker bleibt unverändert.
    assert window.anchor_start == date(1989, 12, 29)
    assert window.anchor_end == date(1990, 10, 1)
    # QA-Pin: eigener Ausweis, kein Recall-Nenner.
    assert report.overall_recall is None
    assert report.signal("a").checkable_crises == ()
    assert report.signal("a").precision is None
    assert report.non_checkable == ()


# --- TC-6.3: Treffer + Lead Time exakt --------------------------------------


def test_tc_6_3_hit_and_lead_time_are_exact() -> None:
    report = _report_2008((_signal_a(),))
    row = report.signal("a")

    assert len(row.episodes) == 1
    assert row.episodes[0].start == date(2008, 8, 1)
    assert row.episodes[0].end == date(2008, 11, 1)
    assert row.episodes[0].months == 4
    assert len(row.hits) == 1
    assert row.hits[0].crisis_key == "2008"
    assert row.hits[0].lead_months == 4
    assert row.precision == 1.0


def test_tc_6_3_episode_at_window_start_is_not_a_hit() -> None:
    history = backtest.SignalHistory(
        key="a",
        title_de="Indikator A",
        family=config.FAMILY_DEBT,
        signal_months=(date(2008, 12, 1),),
        available_from=SPAN_START,
        available_until=SPAN_END,
    )

    report = _report_2008((history,))
    row = report.signal("a")

    assert row.hits == ()
    assert len(row.false_alarms) == 1
    assert row.false_alarms[0].start == date(2008, 12, 1)


# --- TC-6.4: Episoden-Kollaps ----------------------------------------------


def test_tc_6_4_consecutive_signal_months_collapse_to_one_episode() -> None:
    consecutive = backtest.collapse_episodes((date(2008, 8, 1), date(2008, 9, 1)))
    with_gap = backtest.collapse_episodes((date(2008, 8, 1), date(2008, 10, 1)))

    assert len(consecutive) == 1
    assert consecutive[0].months == 2
    assert len(with_gap) == 2


def test_tc_6_4_precision_counts_episodes_not_signal_months() -> None:
    history = backtest.SignalHistory(
        key="a",
        title_de="Indikator A",
        family=config.FAMILY_DEBT,
        signal_months=(date(2005, 1, 1), date(2005, 2, 1), date(2008, 8, 1)),
        available_from=SPAN_START,
        available_until=SPAN_END,
    )

    row = _report_2008((history,)).signal("a")

    assert len(row.episodes) == 2
    assert len(row.hits) == 1
    assert row.precision == pytest.approx(0.5)


# --- TC-6.5: Fehlalarm einzeln gelistet ------------------------------------


def test_tc_6_5_false_alarm_is_listed_individually() -> None:
    report = _report_2008((_signal_b(),))
    row = report.signal("b")

    assert row.hits == ()
    assert len(row.false_alarms) == 1
    assert row.false_alarms[0].start == date(2005, 1, 1)
    assert row.false_alarms[0].end == date(2005, 3, 1)
    assert row.precision == 0.0
    assert any(
        alarm.indicator_key == "b" and alarm.episode.start == date(2005, 1, 1)
        for alarm in report.false_alarms
    )
    assert any(
        omission.indicator_key == "b" and omission.crisis_key == "2008"
        for omission in report.omissions
    )


def test_tc_6_5_edge_hits_use_three_to_twentyfour_months_lead() -> None:
    window = replace(
        backtest.derive_crash_window(
            _crisis("2008"),
            _observations("index_gspc.csv"),
            AS_OF,
        ),
        start=date(2008, 10, 1),
    )

    def _row(start: date) -> backtest.SignalMetrics:
        history = backtest.SignalHistory(
            key="a",
            title_de="Indikator A",
            family=config.FAMILY_DEBT,
            signal_months=(start,),
            available_from=SPAN_START,
            available_until=SPAN_END,
        )
        return backtest.evaluate_signals(history, (window,), checkable_crises=("2008",))

    hit = _row(date(2008, 1, 1))
    minimum = _row(date(2008, 7, 1))
    too_late = _row(date(2008, 8, 1))
    maximum = _row(date(2006, 10, 1))
    too_early = _row(date(2006, 9, 1))

    assert len(hit.hits) == 1
    assert hit.hits[0].lead_months == 9
    assert hit.false_alarms == ()
    assert minimum.hits and minimum.hits[0].lead_months == 3
    assert too_late.hits == () and len(too_late.false_alarms) == 1
    assert maximum.hits and maximum.hits[0].lead_months == 24
    assert too_early.hits == () and len(too_early.false_alarms) == 1


# --- TC-6.6: Precision/Recall gesamt + je Indikator, „nicht prüfbar" -------


def test_tc_6_6_precision_and_recall_per_indicator_and_overall() -> None:
    report = backtest.run_backtest(
        _prices(),
        (_signal_a(), _signal_b(), _sdi()),
        as_of=AS_OF,
        crises=_three_crises(),
    )

    indicator_a = report.signal("a")
    indicator_b = report.signal("b")
    composite = report.signal(backtest.COMPOSITE_KEY)

    assert indicator_a.precision == 1.0
    assert indicator_b.precision == 0.0
    assert report.overall_precision == pytest.approx(0.5)
    assert report.overall_recall == pytest.approx(0.5)
    assert indicator_a.recall == pytest.approx(0.5)
    assert indicator_b.recall == 0.0
    assert report.checkable_crises == ("1987", "2008")
    assert "1987" in indicator_a.omissions
    assert "1987" in indicator_b.omissions

    # Composite: SDI ≥ 50, eigene Zeile, nicht im Gesamt-Zähler.
    assert composite.key == backtest.COMPOSITE_KEY
    assert len(composite.episodes) == 1
    assert composite.precision == 1.0
    assert composite.recall == pytest.approx(0.5)


def test_tc_6_6_exogenous_crisis_is_flagged_and_never_a_hit() -> None:
    report = backtest.run_backtest(
        _prices(),
        (_signal_a(), _signal_b(), _sdi()),
        as_of=AS_OF,
        crises=_three_crises(),
    )

    window = report.window("covid_2020")
    assert window.exogenous_shock is True
    assert "covid_2020" not in report.checkable_crises
    assert "covid_2020" not in {item.crisis_key for item in report.non_checkable}

    all_hits = {
        hit.crisis_key
        for signal_row in (*report.signals, report.composite)
        if signal_row is not None
        for hit in signal_row.hits
    }
    assert "covid_2020" not in all_hits


# --- TC-6.7: Shift-Canary ---------------------------------------------------


def test_tc_6_7_signal_window_shift_changes_hits_predictably() -> None:
    original = _signal_a()
    shifted = replace(
        original,
        signal_months=tuple(
            backtest.add_months(backtest.month_of(month), 12) for month in original.signal_months
        ),
    )

    before = backtest.run_backtest(
        _prices(),
        (original, _signal_b()),
        as_of=AS_OF,
        crises=_three_crises(),
    )
    after = backtest.run_backtest(
        _prices(),
        (shifted, _signal_b()),
        as_of=AS_OF,
        crises=_three_crises(),
    )

    assert len(before.signal("a").hits) == 1
    assert before.signal("a").precision == 1.0
    assert len(after.signal("a").hits) == 0
    assert after.signal("a").precision == 0.0
    assert len(after.signal("a").false_alarms) == 1
    assert after.signal("a").false_alarms[0].start == date(2009, 8, 1)
    assert before.overall_precision == pytest.approx(0.5)
    assert after.overall_precision == 0.0


# --- TC-6.8: 2022-Flag (OQ-007) --------------------------------------------


def test_tc_6_8_2022_flag_toggles_the_crisis_row() -> None:
    without = backtest.run_backtest(
        _prices(),
        (_signal_a(),),
        as_of=AS_OF,
        include_2022=False,
    )
    with_2022 = backtest.run_backtest(
        _prices(),
        (_signal_a(),),
        as_of=AS_OF,
        include_2022=True,
    )

    assert all(window.crisis_key != "2022" for window in without.windows)
    assert "2022" not in {item.crisis_key for item in without.non_qualifying}

    window = with_2022.window("2022")
    assert window.qualifies is True
    assert window.start == date(2022, 6, 13)
    assert window.end == date(2022, 10, 12)
    assert window.crisis_note_de is not None
    assert "Inflations-/Zinsschock" in window.crisis_note_de
    assert window.exogenous_shock is True
    assert "2022" not in with_2022.checkable_crises
    assert "2022" not in {item.crisis_key for item in with_2022.non_checkable}


# --- TC-6.9: Falsifikationsbericht -----------------------------------------


def test_tc_6_9_report_lists_false_alarm_omission_and_limitations() -> None:
    report = backtest.run_backtest(
        _prices(),
        (_signal_a(), _signal_b(), _sdi()),
        as_of=AS_OF,
        crises=_three_crises(),
    )

    assert report.false_alarms
    assert any(alarm.episode.start == date(2005, 1, 1) for alarm in report.false_alarms)
    assert report.omissions
    assert any(omission.crisis_key == "1987" for omission in report.omissions)
    assert "abgeschwächt" in report.summary_de
    assert "Fehlalarme" in report.summary_de

    limitations = " ".join(report.limitations)
    assert "C-003" in limitations
    assert "reduziert" in limitations
    assert "C-006" in limitations
    assert "revidiert" in limitations
    assert "C-002" in limitations


# --- TC-6.10: Ankerabgleich: Abweichung gemeldet ---------------------------


def test_tc_6_10_anchor_deviation_is_reported_with_both_dates() -> None:
    changed = replace(_crisis("2008"), anchor_start=date(2008, 10, 1))

    window = backtest.derive_crash_window(
        changed,
        _observations("index_gspc.csv"),
        AS_OF,
    )

    assert window.start == date(2008, 12, 1)
    assert window.anchor_start == date(2008, 10, 1)
    assert window.deviation_de is not None
    assert "2008-12-01" in window.deviation_de
    assert "2008-10-01" in window.deviation_de
    # Keine stille Korrektur: weder Anker noch abgeleitetes Window werden verändert.
    assert window.end == date(2009, 3, 1)
    assert window.anchor_end == date(2009, 3, 9)
