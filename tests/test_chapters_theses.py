"""Acceptance-Tests TC-13.1–TC-13.14 (FR-025–FR-027, D-20–D-32).

Alle Läufe nutzen synthetische Cache-Fixtures unter ``tmp_path`` oder direkt
konstruierte ``IndicatorReading``/``ThesisWindow``-Datensätze — kein Netz, keine
Shipped-Data-Assertions (DoR).
"""

from __future__ import annotations

import html as html_lib
import json
import re
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from core import cache, config, indicators, source_ladder, theses
from engines import backtest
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


def _seed_cache(tmp_path: Path, *, include_index: bool = True) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict[str, object]] = {}
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    if include_index:
        shutil.copyfile(BACKTEST_FIXTURES / "index_gspc.csv", cache_dir / "^GSPC.csv")
    for series_id in CORE_SERIES.values():
        series = config.SERIES_BY_ID[series_id]
        observations = cache.read_series_csv(cache_dir / f"{series_id}.csv")
        entries[series_id] = cache.series_entry(
            series_id=series_id,
            title=series.title,
            source=config.SOURCE_FRED_REST,
            url=config.FRED_API_BASE,
            mode="keyless",
            status="fresh",
            fetched_at=FETCHED_AT,
            period_start=observations[0].date,
            period_end=observations[-1].date,
            file_name=f"{series_id}.csv",
        )
    if include_index:
        series = config.SERIES_BY_ID["^GSPC"]
        observations = cache.read_series_csv(cache_dir / "^GSPC.csv")
        entries["^GSPC"] = cache.series_entry(
            series_id="^GSPC",
            title=series.title,
            source=config.SOURCE_YAHOO,
            url=config.YAHOO_CHART_BASE,
            mode="keyless",
            status="fresh",
            fetched_at=FETCHED_AT,
            period_start=observations[0].date,
            period_end=observations[-1].date,
            file_name="^GSPC.csv",
        )
    cache.write_meta(cache_dir, entries, mode="keyless", as_of=AS_OF, fetched_at=FETCHED_AT)
    return cache_dir


def _render(
    tmp_path: Path,
    name: str = "site",
    *,
    include_index: bool = True,
) -> render.RenderResult:
    cache_dir = _seed_cache(tmp_path, include_index=include_index)
    return render.render_dashboard(cache_dir, AS_OF, tmp_path / name, mode="offline")


# --- TC-13.1: Kapitelstruktur, Navigation, alte Anker weg -------------------


def test_tc_13_1_chapter_structure_and_navigation(
    tmp_path: Path,
    summary_title: Callable[[str, str], str],
) -> None:
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    data = result.document

    assert html.count("<details") == 5
    assert html.count("</details>") == 5
    assert config.CHAPTER_KEYS[-1] == "anhang"
    assert "kapitel-5" not in config.CHAPTER_KEYS
    assert "kapitel-6" not in config.CHAPTER_KEYS
    for chapter_key in config.CHAPTER_KEYS:
        tag = re.search(rf'<details[^>]*\bid="{re.escape(chapter_key)}"[^>]*>', html)
        assert tag is not None
        assert bool(re.search(r"(?:^|\s)open(?:\s|>)", tag.group(0))) == (
            chapter_key == "kapitel-1"
        )
        block = re.search(
            rf'<details[^>]*\bid="{re.escape(chapter_key)}"[^>]*>.*?</details>',
            html,
            re.DOTALL,
        )
        assert block is not None
        assert block.group(0).count("<details") == 1
        assert summary_title(html, chapter_key) == config.CHAPTER_TITLES_DE[chapter_key]
        assert len(re.findall(rf'href="#{re.escape(chapter_key)}"', html)) >= 1

    nav = re.search(r"<nav>(.*?)</nav>", html, re.DOTALL)
    assert nav is not None
    links = re.findall(r'<a href="#([^"]+)">(.*?)</a>', nav.group(1), re.DOTALL)
    assert [(target, html_lib.unescape(text)) for target, text in links] == [
        (chapter_key, config.CHAPTER_TITLES_DE[chapter_key]) for chapter_key in config.CHAPTER_KEYS
    ]

    for old_anchor in (
        "kreditblase",
        "laender",
        "backtest",
        "falsifikation",
        "ki-schulden",
        "datenbasis",
        "methodik",
        "kapitel-5",
        "kapitel-6",
    ):
        assert f'id="{old_anchor}"' not in html
        assert f'href="#{old_anchor}"' not in html
    assert "Falsifikationsbericht weiter unten in diesem Kapitel" not in html

    assert 'id="backtest-inhalt"' not in html
    for thesis_nr, chapter_key in ((1, "kapitel-2"), (2, "kapitel-3"), (3, "kapitel-4")):
        container_id = f"these-{thesis_nr}-backtest"
        assert html.count(f'id="{container_id}"') == 1
        assert f'id="{container_id}"' in _section_html(html, chapter_key)
    appendix_block = re.search(r'<details[^>]*\bid="anhang"[^>]*>.*?</details>', html, re.DOTALL)
    assert appendix_block is not None
    for container_id in ("laender-inhalt", "falsifikation-inhalt", "datenbasis-inhalt"):
        assert f'id="{container_id}"' in appendix_block.group(0)

    assert "Kapitel" not in html
    assert "Lesehilfe" not in html
    assert "Veröffentlicht werden nur diese Seite" not in html
    assert "Rohdaten bleiben unveröffentlicht" not in html
    assert "<footer" not in html
    assert "Schuldenumverteilungs-These" not in html
    assert "Jede Wirtschafts- und Börsenblase" not in html
    assert f"<h3>{config.THESES_HEADING_DE}</h3>" in _section_html(html, "kapitel-1")
    assert "Lauf vom" not in html
    assert 'class="stamp"' not in html
    assert 'id="modus"' not in html
    assert 'getElementById("modus")' not in html
    assert "Datenstände je Indikator" not in html
    assert data["theses"]["country"] == config.COUNTRIES[0]
    assert data["generated_at"]
    assert data["mode"]


# --- TC-13.2: Bestehende Verhaltens-Pins bleiben grün ----------------------


def test_tc_13_2_existing_behavior_pins_hold(tmp_path: Path) -> None:
    cache_dir = _seed_cache(tmp_path)
    first_dir = tmp_path / "site_a"
    second_dir = tmp_path / "site_b"
    render.render_dashboard(cache_dir, AS_OF, first_dir, mode="keyless")
    render.render_dashboard(cache_dir, AS_OF, second_dir, mode="keyless")

    artifact = sorted(
        str(path.relative_to(first_dir)) for path in first_dir.rglob("*") if path.is_file()
    )
    assert artifact == ["dashboard.html", "data/dashboard_data.json", "index.html"]
    assert (first_dir / "index.html").read_bytes() == (first_dir / "dashboard.html").read_bytes()
    total_bytes = sum(path.stat().st_size for path in first_dir.rglob("*") if path.is_file())
    assert total_bytes <= 500 * 1024
    for relative in artifact:
        assert (first_dir / relative).read_bytes() == (second_dir / relative).read_bytes()

    html = (first_dir / "dashboard.html").read_text(encoding="utf-8")
    assert "<style>" in html
    assert re.search(r"(?:src|href)=[\"']https?://", html, re.IGNORECASE) is None
    assert html.count('src="/feedback.js"') == 1


# --- TC-13.3: Thesen wörtlich in Kapitel 1 und JSON, Schema 4 ---------------


def test_tc_13_3_theses_contract_in_html_and_json(tmp_path: Path) -> None:
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    data = json.loads(result.json_path.read_text(encoding="utf-8"))

    assert data["schema"] == 4
    chapter1 = re.search(r'<details[^>]*\bid="kapitel-1"[^>]*>.*?</details>', html, re.DOTALL)
    assert chapter1 is not None
    chapter1_html = chapter1.group(0)

    common_fields = {
        "key",
        "nr",
        "statement_de",
        "verdict_de",
        "badge_class",
        "rule_de",
        "note_de",
    }
    removed_fields = {
        "summary_de",
        "basis_total",
        "basis_available",
        "basis_signaling",
        "missing",
    }
    theses_view = data["theses"]
    assert theses_view["country"] == config.COUNTRIES[0]
    assert [key for key in theses_view if key.startswith("these_")] == list(config.THESIS_KEYS)
    for key in config.THESIS_KEYS:
        entry = theses_view[key]
        assert entry["key"] == key
        assert entry["nr"] == config.THESIS_KEYS.index(key) + 1
        assert entry["statement_de"] == config.THESIS_STATEMENTS_DE[key]
        assert html.count(entry["statement_de"]) == 1
        assert entry["statement_de"] in chapter1_html
        assert entry["statement_de"] not in html.replace(chapter1_html, "")
        assert entry["verdict_de"]
        assert entry["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[entry["verdict_de"]]
        assert entry["rule_de"] == config.THESIS_RULES_DE[key]
        assert entry["note_de"] == config.THESIS_NOTES_DE[key]
        assert removed_fields.isdisjoint(entry)
        if key == config.THESIS_KEY_3:
            assert set(entry) == common_fields | {
                "historical_suffix_de",
                "priced_count",
                "qualified_count",
                "non_qualifying",
                "without_price_data",
            }
            assert {"basis_de", "missing_note_de", "evidence", "context"}.isdisjoint(entry)
        else:
            assert set(entry) == common_fields | {
                "basis_de",
                "missing_note_de",
                "evidence",
                "context",
            }
            assert {
                "historical_suffix_de",
                "priced_count",
                "qualified_count",
                "non_qualifying",
                "without_price_data",
            }.isdisjoint(entry)
            assert entry["evidence"]
            for row in entry["evidence"]:
                assert {"title_de", "value_display_de", "signal_de"} <= set(row)


# --- TC-13.4: Config-Invariante der Zuordnung -------------------------------


def test_tc_13_4_indicator_assignment_invariants() -> None:
    assert list(config.CHAPTER_KEYS) == [
        "kapitel-1",
        "kapitel-2",
        "kapitel-3",
        "kapitel-4",
        "anhang",
    ]
    assert "kapitel-5" not in config.CHAPTER_TITLES_DE
    assert "kapitel-6" not in config.CHAPTER_TITLES_DE
    assert list(config.CHAPTER_TITLES_DE) == list(config.CHAPTER_KEYS)
    assert config.CHAPTER_TITLES_DE["anhang"] == "Anhang"
    spec_keys = {spec.key for spec in config.INDICATOR_SPECS}
    assigned: set[str] = set()
    for mapping in (
        config.THESIS_THRESHOLDED_INDICATORS,
        config.THESIS_OBSERVATION_INDICATORS,
    ):
        for keys in mapping.values():
            assigned.update(keys)
    assigned.update(config.THESIS_CROSS_CUTTING_INDICATORS)
    assert assigned == spec_keys

    for thesis_key, keys in config.THESIS_THRESHOLDED_INDICATORS.items():
        for key in keys:
            spec = config.INDICATOR_BY_KEY[key]
            assert spec.has_signal_threshold or key == config.KEY_BANK_FAILURES
            assert key != config.KEY_YIELD_CURVE
        assert config.KEY_MARGIN_DEBT in config.THESIS_THRESHOLDED_INDICATORS["these_1"]
        assert config.KEY_MARGIN_DEBT in config.THESIS_THRESHOLDED_INDICATORS["these_2"]
        assert config.KEY_YIELD_CURVE not in config.THESIS_THRESHOLDED_INDICATORS[thesis_key]

    assert set(config.THESIS_THRESHOLDED_INDICATORS["these_1"]) == {
        config.KEY_CREDIT_GAP,
        config.KEY_HOUSEHOLD_DEBT,
        config.KEY_CORPORATE_DEBT,
        config.KEY_MARGIN_DEBT,
    }
    assert set(config.THESIS_THRESHOLDED_INDICATORS["these_2"]) == {
        config.KEY_DEBT_SERVICE,
        config.KEY_MARGIN_DEBT,
        config.KEY_BANK_FAILURES,
    }
    assert config.KEY_YIELD_CURVE in config.THESIS_OBSERVATION_INDICATORS["these_3"]

    for spec in config.INDICATOR_SPECS:
        if not spec.has_signal_threshold:
            assert render._threshold_display(spec) == "—"


# --- TC-13.5: Urteilsregel These 1/2 aus handgebauten Readings --------------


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
        signal=signal and available,
        value=1.0 if available else None,
    )


def _basis_readings(
    thesis_key: str,
    signals: dict[str, bool],
    missing: set[str] | frozenset[str] = frozenset(),
) -> list[indicators.IndicatorReading]:
    readings = []
    for key in config.THESIS_THRESHOLDED_INDICATORS[thesis_key]:
        if key in missing:
            readings.append(_reading(key, available=False, signal=False))
        else:
            readings.append(_reading(key, available=True, signal=signals.get(key, False)))
    return readings


def test_tc_13_5_thesis_1_and_2_judgement_rule() -> None:
    thesis1_keys = config.THESIS_THRESHOLDED_INDICATORS["these_1"]
    thesis2_keys = config.THESIS_THRESHOLDED_INDICATORS["these_2"]

    strengthened_1 = theses.evaluate_thesis_1(
        _basis_readings("these_1", {key: True for key in thesis1_keys})
    )
    assert strengthened_1.verdict_de == config.VERDICT_GESTAERKT_DE

    refuted_1 = theses.evaluate_thesis_1(
        _basis_readings("these_1", {key: False for key in thesis1_keys})
    )
    assert refuted_1.verdict_de == config.VERDICT_WIDERLEGT_DE

    mixed = {key: False for key in thesis1_keys}
    mixed[config.KEY_CREDIT_GAP] = True
    assert (
        theses.evaluate_thesis_1(_basis_readings("these_1", mixed)).verdict_de
        == config.VERDICT_ABGESCHWAECHT_DE
    )

    incomplete_no_signal = theses.evaluate_thesis_1(
        _basis_readings(
            "these_1",
            {key: False for key in thesis1_keys},
            missing={config.KEY_CREDIT_GAP},
        )
    )
    assert incomplete_no_signal.verdict_de == config.VERDICT_ABGESCHWAECHT_DE
    assert config.INDICATOR_BY_KEY[config.KEY_CREDIT_GAP].title_de in incomplete_no_signal.missing

    incomplete_with_signal = theses.evaluate_thesis_1(
        _basis_readings(
            "these_1",
            {key: True for key in thesis1_keys},
            missing={config.KEY_CREDIT_GAP},
        )
    )
    assert incomplete_with_signal.verdict_de == config.VERDICT_ABGESCHWAECHT_DE

    none_available = theses.evaluate_thesis_1(
        _basis_readings("these_1", {}, missing=set(thesis1_keys))
    )
    assert none_available.verdict_de == config.VERDICT_NICHT_BEURTEILBAR_DE
    assert none_available.missing_note_de is not None
    assert "Datenbasis und Lücken" in none_available.missing_note_de
    for key in thesis1_keys:
        title = config.INDICATOR_BY_KEY[key].title_de
        assert title in none_available.missing
        assert title in none_available.missing_note_de
        assert title in none_available.summary_de

    # MARGIN-DEBT-Flip ändert beide Thesen (These 1 und These 2).
    flip_1_on = theses.evaluate_thesis_1(
        _basis_readings("these_1", {key: True for key in thesis1_keys})
    )
    flipped_1 = {key: True for key in thesis1_keys}
    flipped_1[config.KEY_MARGIN_DEBT] = False
    flip_1_off = theses.evaluate_thesis_1(_basis_readings("these_1", flipped_1))
    assert flip_1_on.verdict_de != flip_1_off.verdict_de
    assert flip_1_off.verdict_de == config.VERDICT_ABGESCHWAECHT_DE

    # bank_failures über die D-10-Kennzahl (> 10/Jahr), Gewicht 0 im SDI.
    assert indicators.is_bank_failure_event(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR) is False
    assert (
        indicators.is_bank_failure_event(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR + 1) is True
    )
    bank_signal = indicators.is_bank_failure_event(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR + 1)
    thesis2_all_signal = {
        config.KEY_DEBT_SERVICE: True,
        config.KEY_MARGIN_DEBT: True,
        config.KEY_BANK_FAILURES: bank_signal,
    }
    flip_2_on = theses.evaluate_thesis_2(_basis_readings("these_2", thesis2_all_signal))
    assert flip_2_on.verdict_de == config.VERDICT_GESTAERKT_DE
    flipped_2 = dict(thesis2_all_signal)
    flipped_2[config.KEY_MARGIN_DEBT] = False
    flip_2_off = theses.evaluate_thesis_2(_basis_readings("these_2", flipped_2))
    assert flip_2_on.verdict_de != flip_2_off.verdict_de
    assert flip_2_off.verdict_de == config.VERDICT_ABGESCHWAECHT_DE

    assert (
        theses.evaluate_thesis_2(
            _basis_readings("these_2", {key: False for key in thesis2_keys})
        ).verdict_de
        == config.VERDICT_WIDERLEGT_DE
    )
    mixed_2 = {key: False for key in thesis2_keys}
    mixed_2[config.KEY_BANK_FAILURES] = True
    assert (
        theses.evaluate_thesis_2(_basis_readings("these_2", mixed_2)).verdict_de
        == config.VERDICT_ABGESCHWAECHT_DE
    )
    unavailable_2 = theses.evaluate_thesis_2(
        _basis_readings("these_2", {}, missing=set(thesis2_keys))
    )
    assert unavailable_2.verdict_de == config.VERDICT_NICHT_BEURTEILBAR_DE
    assert "nicht bewertbar" not in unavailable_2.verdict_de
    assert "nicht bewertbar" not in unavailable_2.summary_de


def test_tc_13_5_thesis_row_status_uses_threshold_and_board_stays_unchanged() -> None:
    bank_spec = config.INDICATOR_BY_KEY[config.KEY_BANK_FAILURES]
    bank_view = {
        "key": config.KEY_BANK_FAILURES,
        "title_de": bank_spec.title_de,
        "available": True,
        "signal": False,
        "family": bank_spec.family,
        "value_display_de": "1 /Jahr",
        "threshold_distance_de": "noch 9 bis > 10/Jahr",
        "percentile_display_de": "zu kurze Historie",
        "history_start_year": 1990,
        "data_stand": "1994-01-01",
        "detail_de": None,
        "note_de": None,
    }
    row = render._thesis_row(bank_view, config.THESIS_ROLE_BASIS_DE)
    assert row["signal_de"] == "kein Signal"
    assert render._board_tile(bank_view)["status_de"] == (config.BUBBLE_BOARD_OBSERVATION_LABEL_DE)

    observation_spec = config.INDICATOR_BY_KEY[config.KEY_BANK_INDEX]
    observation_view = {
        "key": config.KEY_BANK_INDEX,
        "title_de": observation_spec.title_de,
        "available": True,
        "signal": False,
        "family": observation_spec.family,
        "value_display_de": "100,00 Punkte",
        "threshold_distance_de": "keine Schwelle",
        "note_de": None,
    }
    observation_row = render._thesis_row(observation_view, config.THESIS_ROLE_OBSERVATION_DE)
    assert observation_row["signal_de"] == config.BUBBLE_BOARD_OBSERVATION_LABEL_DE


def test_tc_13_5_thesis_verdict_badge_classes_are_not_inverted(tmp_path: Path) -> None:
    assert config.THESIS_VERDICT_BADGE_CLASSES == {
        config.VERDICT_GESTAERKT_DE: "red",
        config.VERDICT_ABGESCHWAECHT_DE: "orange",
        config.VERDICT_WIDERLEGT_DE: "green",
        config.VERDICT_NICHT_BEURTEILBAR_DE: "unknown",
    }
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    for key in config.THESIS_KEYS:
        entry = result.document["theses"][key]
        assert entry["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[entry["verdict_de"]]
        assert f'<span class="badge {entry["badge_class"]}">{entry["verdict_de"]}</span>' in html


# --- TC-13.6: These 3 aus der Crash-Fenster-Bilanz ---------------------------


def _window(
    crisis_key: str,
    title_de: str,
    *,
    qualifies: bool,
    kursdaten: bool,
    note_de: str | None = None,
) -> theses.ThesisWindow:
    return theses.ThesisWindow(
        crisis_key=crisis_key,
        title_de=title_de,
        qualifies=qualifies,
        kursdaten=kursdaten,
        note_de=note_de,
    )


def test_tc_13_6_thesis_3_window_balance_and_vocabulary() -> None:
    all_qualify = [
        _window("1987", "Oktoberkrach 1987", qualifies=True, kursdaten=True),
        _window("2008", "Finanzkrise 2008", qualifies=True, kursdaten=True),
        _window(
            "dotcom_2000",
            "Dotcom-Blase 2000",
            qualifies=False,
            kursdaten=False,
            note_de="keine Kursdaten für ^IXIC im Anker-Zeitraum",
        ),
    ]
    stressed = theses.evaluate_thesis_3(all_qualify)
    assert stressed.verdict_de == config.VERDICT_GESTAERKT_DE
    assert stressed.historical_suffix_de == config.THESIS_3_HISTORICAL_SUFFIX_DE
    assert config.THESIS_3_HISTORICAL_SUFFIX_DE in stressed.summary_de
    assert stressed.priced_count == 2
    assert stressed.qualified_count == 2
    assert stressed.without_price_data == ("Dotcom-Blase 2000",)
    assert stressed.missing_note_de is not None
    assert "Dotcom-Blase 2000" in stressed.missing_note_de
    assert "2/2" in stressed.summary_de
    assert "Dotcom-Blase 2000" in stressed.summary_de

    one_fails = [
        _window("1987", "Oktoberkrach 1987", qualifies=True, kursdaten=True),
        _window("2008", "Finanzkrise 2008", qualifies=False, kursdaten=True),
    ]
    weakened = theses.evaluate_thesis_3(one_fails)
    assert weakened.verdict_de == config.VERDICT_ABGESCHWAECHT_DE
    assert weakened.historical_suffix_de is None
    assert "Finanzkrise 2008" in weakened.summary_de
    assert "Finanzkrise 2008" in weakened.non_qualifying

    for no_prices in (
        [],
        [_window("1987", "Oktoberkrach 1987", qualifies=False, kursdaten=False)],
    ):
        unjudgeable = theses.evaluate_thesis_3(no_prices)
        assert unjudgeable.verdict_de == config.VERDICT_NICHT_BEURTEILBAR_DE
        assert unjudgeable.verdict_de != config.VERDICT_GESTAERKT_DE
        assert "N = 0" in unjudgeable.summary_de
        assert unjudgeable.historical_suffix_de is None

    # „widerlegt" ist strukturell nicht erreichbar und wird ausgewiesen.
    assert "widerlegt" in stressed.rule_de
    assert "nicht erreichbar" in stressed.rule_de
    assert "widerlegt" in stressed.note_de
    assert "nicht erreichbar" in stressed.note_de
    assert stressed.verdict_de != config.VERDICT_WIDERLEGT_DE
    assert weakened.verdict_de != config.VERDICT_WIDERLEGT_DE

    # Vokabular getrennt vom Backtest-„nicht bewertbar".
    assert config.VERDICT_NICHT_BEURTEILBAR_DE == "nicht beurteilbar"
    assert "nicht bewertbar" not in unjudgeable.summary_de


def test_tc_13_6_thesis_3_in_document_uses_windows_and_yield_sdi_as_context(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    thesis3 = document["theses"]["these_3"]

    crisis_windows = document["backtest"]["crises"]
    priced = [window for window in crisis_windows if window["peak_date"] is not None]
    qualified = [window for window in priced if window["qualifies"]]
    assert thesis3["priced_count"] == len(priced)
    assert thesis3["qualified_count"] == len(qualified)
    if priced and len(qualified) == len(priced):
        assert thesis3["verdict_de"] == config.VERDICT_GESTAERKT_DE
        assert thesis3["historical_suffix_de"] == config.THESIS_3_HISTORICAL_SUFFIX_DE
    else:
        assert thesis3["verdict_de"] in (
            config.VERDICT_ABGESCHWAECHT_DE,
            config.VERDICT_NICHT_BEURTEILBAR_DE,
        )
        assert thesis3["historical_suffix_de"] is None

    assert "evidence" not in thesis3
    assert "context" not in thesis3
    assert config.KEY_YIELD_CURVE not in config.THESIS_THRESHOLDED_INDICATORS["these_3"]
    assert thesis3["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[thesis3["verdict_de"]]

    html = result.html_path.read_text(encoding="utf-8")
    chapter4 = _section_html(html, "kapitel-4")
    rating_part = chapter4.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert config.THESIS_3_CONTEXT_REFERENCE_DE in rating_part
    suffix_markup = f"<p><strong>{config.THESIS_3_HISTORICAL_SUFFIX_DE}</strong></p>"
    if thesis3["historical_suffix_de"] is not None:
        assert suffix_markup in rating_part
    else:
        assert suffix_markup not in rating_part

    no_index_dir = tmp_path / "no_index"
    no_index_result = _render(no_index_dir, include_index=False)
    no_index_thesis3 = no_index_result.document["theses"][config.THESIS_KEY_3]
    assert no_index_thesis3["historical_suffix_de"] is None
    no_index_html = no_index_result.html_path.read_text(encoding="utf-8")
    no_index_chapter4 = _section_html(no_index_html, "kapitel-4")
    no_index_rating = no_index_chapter4.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert suffix_markup not in no_index_rating


# --- TC-13.7: Kapitel 3 Bewertungstabelle -----------------------------------


def test_tc_13_7_indicator_ratings_rows_order_and_observations(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")
    country_backtest = document["backtest"]["countries"][0]
    ratings = country_backtest["indicator_ratings"]

    assert set(country_backtest) == {
        "country",
        "overall_precision",
        "overall_recall",
        "indicator_ratings",
    }
    expected_keys = [spec.key for spec in config.INDICATOR_SPECS] + ["sdi"]
    assert [row["key"] for row in ratings] == expected_keys
    assert len(ratings) == len(config.INDICATOR_SPECS) + 1
    assert ratings[-1]["title_de"] == backtest.COMPOSITE_TITLE_DE
    assert ratings[-1]["kind"] == "signalreihe"
    assert ratings[-1]["theses"] == ["these_3"]

    for index, spec in enumerate(config.INDICATOR_SPECS):
        row = ratings[index]
        assert row["key"] == spec.key
        assert row["title_de"] == spec.title_de
        assert isinstance(row["theses"], list)
        if spec.has_signal_threshold:
            assert row["kind"] == "signalreihe"
            assert {
                "precision",
                "recall",
                "episodes",
                "hits",
                "false_alarms",
                "omissions",
                "checkable_crises",
            } <= set(row)
            assert "marker_de" not in row
        else:
            assert row["kind"] == "beobachtung"
            assert row["marker_de"] == config.BACKTEST_NO_SIGNAL_ROW_DE
            assert "omissions" not in row
            assert "false_alarms" not in row

    by_key = {row["key"]: row for row in ratings}
    assert by_key[config.KEY_MARGIN_DEBT]["theses"] == ["these_1", "these_2"]
    assert by_key[config.KEY_MARGIN_DEBT]["cross_reference_de"] == (
        "Margin Debt / Marktkapitalisierung: Signalreihe bei These 1"
    )
    assert by_key[config.KEY_YIELD_CURVE]["theses"] == ["these_3"]
    assert by_key[config.KEY_BANK_FAILURES]["theses"] == ["these_2"]
    assert by_key[config.KEY_GOV_INTEREST]["theses"] == []
    assert by_key["sdi"]["theses"] == ["these_3"]
    assert ratings[6]["key"] == config.KEY_BANK_FAILURES
    assert ratings[6]["kind"] == "signalreihe"

    forbidden = {
        "financing_gap",
        "net_debt",
        "emissions",
        "deals",
        "oas_spreads",
        "BAMLC0A0CM",
        "BAMLC0A4CBBB",
        "BAMLH0A0HYM2",
    }
    assert forbidden.isdisjoint({row["key"] for row in ratings})
    assert "indicator_ratings_note_de" not in country_backtest
    assert config.BACKTEST_KI_REFERENCE_DE in html
    assert config.BACKTEST_OAS_REFERENCE_DE in html
    assert config.BACKTEST_NO_SIGNAL_ROW_DE in html
    assert "function thesisRatingGroup" in html
    assert "indicator_ratings" in html

    second = _render(tmp_path, "site_second")
    second_ratings = second.document["backtest"]["countries"][0]["indicator_ratings"]
    assert second_ratings == ratings


def test_tc_13_7_ki_context_row_never_appends_unit_to_unavailable_value() -> None:
    unavailable_ki = {
        "sizes": {
            config.AI_DEBT_GAP_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [{"value": "—", "value_display_de": "—"}],
            }
        },
        "spreads": {"series": {}},
        "deals": {},
    }
    row = render._ki_context_row(
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_GAP_TITLE_DE,
        unavailable_ki,
    )
    assert row["value_display_de"] == config.BUBBLE_BOARD_NO_DATA_DE
    assert "USD" not in row["value_display_de"]

    numeric_ki = {
        "sizes": {
            config.AI_DEBT_GAP_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [{"value": 5.0, "value_display_de": "5"}],
            }
        },
        "spreads": {"series": {}},
        "deals": {},
    }
    numeric_row = render._ki_context_row(
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_GAP_TITLE_DE,
        numeric_ki,
    )
    assert numeric_row["value_display_de"] == "5 USD"


# --- TC-13.8: Board D-23 -----------------------------------------------------


def test_tc_13_8_board_claims_title_rows_and_burst_row(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")
    board = document["bubble_board"]

    assert config.BUBBLE_BOARD_CLAIMS_TITLE_DE == "Übersicht der Lage zu den drei Thesen"
    assert config.BUBBLE_BOARD_CLAIMS_THESIS_COLUMN_DE == "These / Lage"
    assert board["claims_title_de"] == config.BUBBLE_BOARD_CLAIMS_TITLE_DE
    assert board["claims_column_de"] == config.BUBBLE_BOARD_CLAIMS_THESIS_COLUMN_DE
    assert config.BUBBLE_BOARD_CLAIMS_TITLE_DE in html
    assert config.BUBBLE_BOARD_CLAIMS_THESIS_COLUMN_DE in html
    assert len(board["claims"]) == 4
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

    windows = document["backtest"]["crises"]
    priced = [window for window in windows if window["peak_date"] is not None]
    qualified = [window for window in priced if window["qualifies"]]
    burst = board["claims"][3]
    expected_status = (
        f"{config.THESIS_3_HISTORICAL_SUFFIX_DE} ({len(qualified)}/{len(priced)} Crash-Fenster)"
    )
    assert burst["status_de"] == expected_status
    assert burst["badge_class"] == "red"
    assert config.BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE == (
        "siehe Backtest und Bewertung von These 3"
    )
    assert config.BUBBLE_BOARD_CLAIM_CONFIRMING_DE in burst["detail_de"]
    assert config.BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE in burst["detail_de"]

    for claim in board["claims"]:
        status = claim["status_de"]
        if status in ("Signal", "Ereignis") or status.startswith(
            config.THESIS_3_HISTORICAL_SUFFIX_DE
        ):
            expected_badge = "red"
        elif status in ("kein Signal", "kein Ereignis"):
            expected_badge = "green"
        elif status in (
            config.BUBBLE_BOARD_NO_DATA_DE,
            config.THESIS_3_NO_COURSE_DATA_DE,
        ):
            expected_badge = "unknown"
        else:
            expected_badge = "orange"
        assert claim["badge_class"] == expected_badge
        assert f'<span class="badge {claim["badge_class"]}">{claim["status_de"]}</span>' in html

    partial_windows = [dict(window) for window in windows]
    for window in partial_windows:
        if window["peak_date"] is not None:
            window["qualifies"] = False
            break
    partial_board = render._bubble_board(
        document["countries"][0],
        document["ki_schulden"],
        tmp_path / "cache",
        AS_OF,
        partial_windows,
    )
    partial_claim = partial_board["claims"][3]
    assert partial_claim["badge_class"] == "orange"
    assert partial_claim["status_de"].endswith("Crash-Fenster")

    assert "SDI" in board["summary_de"]
    assert "Perzentil der Historie" in board["summary_de"]
    assert "KI-Schulden" in board["summary_de"]
    assert [layer["key"] for layer in board["layers"]] == [
        "ausweitung",
        "bestand",
        "last",
        "stress",
    ]
    assert board["bank_context"]["title_de"] == config.BUBBLE_BOARD_BANK_CONTEXT_TITLE_DE
    assert len(board["bank_context"]["rows"]) == 3
    assert 'id="kreditblase"' not in html
    assert 'id="anhang"' in html


def test_tc_13_8_board_burst_row_without_price_data(tmp_path: Path) -> None:
    result = _render(tmp_path, "site_no_index", include_index=False)
    board = result.document["bubble_board"]
    burst = board["claims"][3]
    assert burst["status_de"] == config.THESIS_3_NO_COURSE_DATA_DE
    assert burst["status_de"] == "keine Kursdaten"
    assert burst["badge_class"] == "unknown"
    thesis3 = result.document["theses"]["these_3"]
    assert thesis3["verdict_de"] == config.VERDICT_NICHT_BEURTEILBAR_DE
    assert thesis3["badge_class"] == "unknown"


# --- TC-13.9: JSON-Vertrag und Determinismus --------------------------------


def test_tc_13_9_json_contract_sorted_keys_and_byte_identical_runs(tmp_path: Path) -> None:
    cache_dir = _seed_cache(tmp_path)
    first = render.render_dashboard(cache_dir, AS_OF, tmp_path / "first", mode="keyless")
    render.render_dashboard(cache_dir, AS_OF, tmp_path / "second", mode="keyless")

    for relative in ("dashboard.html", "index.html", "data/dashboard_data.json"):
        assert (tmp_path / "first" / relative).read_bytes() == (
            tmp_path / "second" / relative
        ).read_bytes()

    raw_json = first.json_path.read_text(encoding="utf-8")
    data = json.loads(raw_json)
    expected = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    assert raw_json == expected
    assert data["schema"] == 4
    assert [key for key in data["theses"] if key.startswith("these_")] == list(config.THESIS_KEYS)
    assert [row["key"] for row in data["backtest"]["countries"][0]["indicator_ratings"]] == (
        [spec.key for spec in config.INDICATOR_SPECS] + ["sdi"]
    )


# --- D-32: Zuordnung und Regeltexte folgen dem Code -------------------------


def test_d26_methodik_follows_patched_thesis_constants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = dict(config.THESIS_RULES_DE)
    rules["these_1"] = "Gepatchte-Regel-Marker"
    monkeypatch.setattr(config, "THESIS_RULES_DE", rules)
    monkeypatch.setattr(config, "THESIS_CROSS_CUTTING_SDI_TITLE_DE", "Gepatchter-Zuordnungs-Marker")
    monkeypatch.setattr(config, "THESES_HEADING_DE", "Gepatchter-Thesen-Marker")
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    chapter1 = re.search(r'<details[^>]*\bid="kapitel-1"[^>]*>.*?</details>', html, re.DOTALL)
    assert chapter1 is not None
    assert "<h3>Gepatchter-Thesen-Marker</h3>" in chapter1.group(0)
    assert chapter1.group(0).count("Gepatchter-Zuordnungs-Marker") == 3
    assert html.count("Gepatchte-Regel-Marker") == 1
    assert "Methodik" not in html


def _section_html(html: str, section_id: str) -> str:
    block = re.search(
        rf'<details[^>]*\bid="{re.escape(section_id)}"[^>]*>.*?</details>',
        html,
        re.DOTALL,
    )
    assert block is not None
    return block.group(0)


def _js_function(html: str, name: str) -> str:
    start = html.index(f"function {name}(")
    next_function = html.find("\n      function ", start + 1)
    end = len(html) if next_function == -1 else next_function
    return html[start:end]


# --- TC-13.10: Kapitel 1 verschmilzt Thesen und Zuordnung -------------------


def test_tc_13_10_chapter_one_contains_theses_and_assignment_blocks(tmp_path: Path) -> None:
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    chapter1 = _section_html(html, "kapitel-1")

    assert f"<h3>{config.THESES_HEADING_DE}</h3>" in chapter1
    assert "Zuordnung der Indikatoren zu den Thesen" not in html
    for thesis_key in config.THESIS_KEYS:
        assert f"<h4>{config.THESIS_LABELS_DE[thesis_key]}</h4>" in chapter1
        assert chapter1.count(config.THESIS_STATEMENTS_DE[thesis_key]) == 1
        assert config.THESIS_STATEMENTS_DE[thesis_key] in chapter1
    cards = re.findall(r'<div class="card">(.*?)</div>', chapter1, re.DOTALL)
    assert len(cards) == 3
    gov_title = config.INDICATOR_BY_KEY[config.KEY_GOV_INTEREST].title_de
    for card in cards:
        assert gov_title in card
        assert config.THESIS_CROSS_CUTTING_SDI_TITLE_DE in card
        assert card.count(config.THESIS_ROLE_CROSS_CUTTING_DE) == 2

    for key in (
        config.KEY_CREDIT_GAP,
        config.KEY_HOUSEHOLD_DEBT,
        config.KEY_CORPORATE_DEBT,
        config.KEY_DEBT_SERVICE,
        config.KEY_BANK_FAILURES,
        config.KEY_BANK_INDEX,
        config.KEY_CREDIT_CARD_DELINQUENCY,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_YIELD_CURVE,
        config.KEY_GOV_INTEREST,
    ):
        assert config.INDICATOR_BY_KEY[key].title_de in chapter1
    margin_title = config.INDICATOR_BY_KEY[config.KEY_MARGIN_DEBT].title_de
    assert chapter1.count(margin_title) == 2
    for _group_key, group_title in config.THESIS_OBSERVATION_GROUPS["these_1"]:
        assert chapter1.count(group_title) == 1
    for _group_key, group_title in config.THESIS_OBSERVATION_GROUPS["these_2"]:
        assert chapter1.count(group_title) == 1
    assert chapter1.count(config.THESIS_CROSS_CUTTING_SDI_TITLE_DE) == 3
    assert chapter1.count(gov_title) == 3
    chapter1_text = html_lib.unescape(chapter1)
    assert "> 10 pp" in chapter1_text
    assert "> 14 %" in chapter1_text
    assert "≤ 0 pp (Inversion)" in chapter1_text
    assert config.THESIS_ROLE_BASIS_DE in chapter1
    assert config.THESIS_ROLE_OBSERVATION_DE in chapter1
    assert config.THESIS_ROLE_CONFIRMING_DE in chapter1
    assert config.THESIS_ROLE_CROSS_CUTTING_DE in chapter1
    assert config.THESIS_CROSS_CUTTING_SDI_NOTE_DE in chapter1_text
    assert "Composite-Signal ≥ 50" in chapter1_text

    assert "<svg" not in chapter1
    assert "Perzentil" not in chapter1
    assert config.BUBBLE_BOARD_TITLE_DE not in chapter1
    assert config.ANHANG_STATUS_TITLE_DE not in chapter1
    assert config.AI_DEBT_SECTION_TITLE_DE not in chapter1
    assert config.AI_DEBT_GAP_DEFINITION_DE not in chapter1
    assert "laender-inhalt" not in chapter1
    assert "these-1-backtest" not in chapter1

    assigned_count = sum(
        len(config.THESIS_THRESHOLDED_INDICATORS[key])
        + len(config.THESIS_OBSERVATION_INDICATORS[key])
        + len(config.THESIS_OBSERVATION_GROUPS[key])
        + len(config.THESIS_CROSS_CUTTING_INDICATORS)
        + 1
        for key in config.THESIS_KEYS
    )
    assert chapter1.count("<li>") == assigned_count


# --- TC-13.11: Kapitel 3 Backtesting pro These ------------------------------


def test_tc_13_11_thesis_chapters_combine_backtest_then_rating(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")
    backtest = document["backtest"]
    ratings = backtest["countries"][0]["indicator_ratings"]
    by_key = {row["key"]: row for row in ratings}

    backtest_heading = f"<h3>{config.THESIS_BACKTEST_TITLE_DE}</h3>"
    rating_heading = f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>"
    for chapter_key, thesis_nr in (
        ("kapitel-2", 1),
        ("kapitel-3", 2),
        ("kapitel-4", 3),
    ):
        chapter = _section_html(html, chapter_key)
        container = f'<div id="these-{thesis_nr}-backtest"></div>'
        assert chapter.count(backtest_heading) == 1
        assert chapter.count(rating_heading) == 1
        assert container in chapter
        assert (
            chapter.index(backtest_heading)
            < chapter.index(container)
            < chapter.index(rating_heading)
        )
        assert 'id="backtest-inhalt"' not in chapter
        assert "Falsifikationsbericht" not in chapter
        assert "Fehlalarme" not in chapter
        assert "Limitationen" not in chapter
        assert "Gesamt: Precision " not in chapter
    assert '<div id="backtest-inhalt"></div>' not in html

    assert by_key[config.KEY_MARGIN_DEBT]["theses"] == ["these_1", "these_2"]
    assert by_key[config.KEY_GOV_INTEREST]["theses"] == []
    assert by_key[config.KEY_YIELD_CURVE]["theses"] == ["these_3"]
    assert "Bestätig" in (by_key[config.KEY_YIELD_CURVE].get("role_de") or "")
    assert by_key["sdi"]["theses"] == ["these_3"]
    assert "cross_reference_de" in by_key[config.KEY_MARGIN_DEBT]
    assert by_key[config.KEY_MARGIN_DEBT]["cross_reference_de"] == (
        config.BACKTEST_CROSS_REFERENCE_TEMPLATE_DE.format(
            title_de=config.INDICATOR_BY_KEY[config.KEY_MARGIN_DEBT].title_de,
            label_de=config.THESIS_LABELS_DE["these_1"],
        )
    )
    assert sum(1 for row in ratings if row["key"] == config.KEY_MARGIN_DEBT) == 1

    assert html.count("Gesamt: Precision ") == 1
    falsification_start = html.index("function falsificationSection")
    overall_start = html.index("Gesamt: Precision ")
    terms_start = html.index("Begriffe: Treffer")
    assert falsification_start < overall_start < terms_start
    assert "function backtestSection" in html
    assert 'backtestSection(data, "these_1", crisisWindows)' in html
    assert 'backtestSection(data, "these_2", crisisWindows)' in html
    assert 'backtestSection(data, "these_3", crisisWindows)' in html
    assert 'document.getElementById("these-1-backtest")' in html
    assert 'document.getElementById("these-2-backtest")' in html
    assert 'document.getElementById("these-3-backtest")' in html
    assert "function thesisRatingGroup" in html
    assert "keys[0] === thesisKey" not in html
    assert "cross_reference_de" not in html
    assert "CROSS_REFERENCE_TEMPLATE" not in html
    assert "primaryRows" not in html
    assert "referenceRows" not in html
    assert "KI_REFERENCE" in html
    assert "OAS_REFERENCE" in html
    assert 'if (thesisKey === "these_3")' in html
    assert "crisisTable(crises)" in html
    assert html.count("+ crisisTable(crises)") == 1
    assert "report.limitations" in html
    assert "function metricsTable" not in html
    assert "function indicatorRatingsTable" not in html
    assert config.BACKTEST_KI_REFERENCE_DE in html
    assert config.BACKTEST_OAS_REFERENCE_DE in html
    assert html.count(config.BACKTEST_KI_REFERENCE_DE) == 1
    assert html.count(config.BACKTEST_OAS_REFERENCE_DE) == 1
    assert config.BACKTEST_SDI_REFERENCE_DE in html
    assert html.count(config.BACKTEST_SDI_REFERENCE_DE) == 1
    assert html.count("<h3>Fehlalarme</h3>") == 1


# --- TC-13.12: Anhang und JS-Config -----------------------------------------


def test_tc_13_12_appendix_order_containers_and_js_config(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")
    appendix = _section_html(html, "anhang")

    headings = [
        " ".join(text.split()) for text in re.findall(r"<h3>(.*?)</h3>", appendix, re.DOTALL)
    ]
    assert headings == [
        config.BUBBLE_BOARD_TITLE_DE,
        config.ANHANG_STATUS_TITLE_DE,
        document["ki_schulden"]["title_de"],
        config.ANHANG_FALSIFICATION_TITLE_DE,
        config.ANHANG_DATA_TITLE_DE,
    ]
    for container_id in ("laender-inhalt", "falsifikation-inhalt", "datenbasis-inhalt"):
        assert f'id="{container_id}"' in appendix
    assert 'id="backtest-inhalt"' not in appendix
    assert 'id="backtest-inhalt"' not in html
    assert "Gesamt: Precision " in html
    assert html.count("Gesamt: Precision ") == 1
    for thesis_nr, chapter_key in ((1, "kapitel-2"), (2, "kapitel-3"), (3, "kapitel-4")):
        assert f'id="these-{thesis_nr}-backtest"' in _section_html(html, chapter_key)

    assert "Methodik" not in html
    assert "Gewichte und Signal-Schwellen" not in html
    assert html.count("<h3>Limitationen</h3>") == 1
    assert "report.limitations" in html

    js_config = render._js_config()
    assert set(js_config) == {"stage_bounds", "composite_threshold", "backtest_tables"}
    assert js_config["stage_bounds"] == list(config.STAGE_BOUNDS)
    assert js_config["composite_threshold"] == render._de_plain(
        config.SDI_COMPOSITE_SIGNAL_THRESHOLD
    )
    assert list(js_config["backtest_tables"]) == list(config.THESIS_KEYS)


@pytest.mark.parametrize("gap_count", [0, 1, 2])
def test_tc_13_12_data_basis_gaps_are_carried_parametrically(
    tmp_path: Path, gap_count: int
) -> None:
    cache_dir = _seed_cache(tmp_path)
    gaps = tuple(
        source_ladder.Gap(
            f"TESTREIHE{i}",
            date(2026, 1, 1),
            date(2026, 2, 1),
            f"SourceUnavailable: Testgrund {i}",
        )
        for i in range(gap_count)
    )
    site_dir = tmp_path / "site"
    render.render_dashboard(cache_dir, AS_OF, site_dir, mode="keyless", gaps=gaps)
    document = json.loads((site_dir / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
    html = (site_dir / "dashboard.html").read_text(encoding="utf-8")
    assert len(document["gaps"]) == gap_count
    assert "data.gaps" in html
    assert "data.gaps.forEach" in html


# --- TC-13.13: These-Kapitel Bewertung genau einmal -------------------------


def test_tc_13_13_thesis_chapters_have_badge_evidence_rule_once(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    for chapter_key, thesis_key in (
        ("kapitel-2", "these_1"),
        ("kapitel-3", "these_2"),
        ("kapitel-4", "these_3"),
    ):
        chapter = _section_html(html, chapter_key)
        thesis = document["theses"][thesis_key]
        statement = config.THESIS_STATEMENTS_DE[thesis_key]
        assert statement not in chapter
        assert config.THESIS_COUNTRY_LABEL_DE in chapter
        assert document["theses"]["country"] in chapter
        assert f"{config.DASHBOARD_DATA_STAND_LABEL_DE}: {document['backtest']['as_of']}" in chapter
        assert (
            f'<span class="badge {thesis["badge_class"]}">{thesis["verdict_de"]}</span>' in chapter
        )
        chapter_text = html_lib.unescape(chapter)
        assert config.THESIS_RULES_DE[thesis_key] in chapter_text
        assert html_lib.unescape(html).count(config.THESIS_RULES_DE[thesis_key]) == 1
        assert thesis["rule_de"] in chapter_text

    for chapter_key in ("kapitel-2", "kapitel-3"):
        chapter = _section_html(html, chapter_key)
        assert chapter.count("<h3>Belegzeilen</h3>") == 1

    indicator_stands = {
        view["key"]: view.get("data_stand") for view in document["countries"][0]["indicators"]
    }
    chapter2 = _section_html(html, "kapitel-2")
    stands = [
        indicator_stands[row["key"]]
        for row in document["theses"]["these_1"]["evidence"]
        if indicator_stands.get(row["key"])
    ]
    assert stands
    for stand in stands:
        assert f"{config.DASHBOARD_DATA_STAND_LABEL_DE}: {stand}" in chapter2

    chapter4 = _section_html(html, "kapitel-4")
    thesis3 = document["theses"]["these_3"]
    rating_part = chapter4.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert "<h3>Belegzeilen</h3>" not in rating_part
    assert "Belegzeilen" not in rating_part
    assert "crisisTable" not in rating_part
    assert f"{thesis3['qualified_count']}/{thesis3['priced_count']}" in rating_part
    assert config.THESIS_3_BASIS_DE in html_lib.unescape(rating_part)
    assert config.THESIS_3_COUNT_LABEL_DE in rating_part
    assert config.THESIS_3_TABLE_REFERENCE_DE in rating_part
    assert config.THESIS_3_CONTEXT_REFERENCE_DE in rating_part
    suffix_markup = f"<p><strong>{config.THESIS_3_HISTORICAL_SUFFIX_DE}</strong></p>"
    if thesis3["historical_suffix_de"] is not None:
        assert suffix_markup in rating_part
    else:
        assert suffix_markup not in rating_part
    assert config.THESIS_3_NOT_QUALIFYING_LABEL_DE in rating_part or not thesis3["non_qualifying"]
    assert (
        config.THESIS_3_WITHOUT_PRICE_LABEL_DE in rating_part or not thesis3["without_price_data"]
    )
    for name in thesis3["non_qualifying"]:
        assert name in rating_part
    for name in thesis3["without_price_data"]:
        assert name in rating_part
    assert config.INDICATOR_BY_KEY[config.KEY_YIELD_CURVE].title_de in rating_part
    assert config.THESIS_CROSS_CUTTING_SDI_TITLE_DE in rating_part
    assert rating_part.count("<table") == 1
    assert "Krise</th>" not in rating_part


# --- TC-13.14: Datenvertrag-Dedupe ------------------------------------------


def test_tc_13_14_json_contract_dedupes_and_keeps_canonical_fields(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    raw_json = result.json_path.read_text(encoding="utf-8")
    backtest = document["backtest"]

    assert document["schema"] == 4
    assert "limitations" not in backtest
    assert set(backtest["falsification"]) == {
        "summary_de",
        "limitations",
        "false_alarms",
        "omissions",
        "non_checkable",
    }
    assert backtest["crises"]
    for country in backtest["countries"]:
        assert set(country) == {
            "country",
            "overall_precision",
            "overall_recall",
            "indicator_ratings",
        }
        assert "signals" not in country
        assert "composite" not in country
        assert "false_alarms" not in country
        assert "omissions" not in country
        assert "non_checkable" not in country
        assert "summary_de" not in country
        for rating in country["indicator_ratings"]:
            assert isinstance(rating["theses"], list)

    assert all("crash_windows" not in country for country in document["countries"])
    assert config.KEY_GOV_INTEREST in {
        row["key"] for row in backtest["countries"][0]["indicator_ratings"]
    }
    country_ratings = backtest["countries"][0]["indicator_ratings"]
    gov_interest = next(row for row in country_ratings if row["key"] == config.KEY_GOV_INTEREST)
    assert gov_interest["theses"] == []

    ki = document["ki_schulden"]
    assert config.AI_DEBT_SPREAD_NOTE_DE in ki["spreads"]["note_de"]
    assert config.AI_DEBT_SPREAD_NOTE_DE not in ki["notes"]
    assert raw_json.count(config.AI_DEBT_SPREAD_NOTE_DE) == 1

    assert document["theses"]["country"] == config.COUNTRIES[0]
    assert set(document) == {
        "schema",
        "generated_at",
        "mode",
        "fetched_at",
        "gaps",
        "countries",
        "backtest",
        "ki_schulden",
        "bubble_board",
        "theses",
    }


def test_tc_13_14_js_crash_window_bands_use_backtest_crises(tmp_path: Path) -> None:
    html = _render(tmp_path).html_path.read_text(encoding="utf-8")

    assert "data.backtest.crises" in html
    assert "crisis.qualifies && crisis.start && crisis.end" in html
    assert "country.crash_windows" not in html
    assert "sdiChart(country, domain, windows)" in html
    assert "function indicatorRow(indicator)" in html


# --- TC-13.15: Backtest-Tabellen Variante A mit Sparklines ------------------


def test_tc_13_15_backtest_tables_list_all_entries_with_roles_sentences_and_sparklines(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")
    tables = render._js_config()["backtest_tables"]

    group_titles: dict[str, str] = {}
    for thesis_key in config.THESIS_KEYS:
        for group_key, group_title in config.THESIS_OBSERVATION_GROUPS.get(thesis_key, ()):
            group_titles.setdefault(group_key, group_title)
    canonical_keys = (
        [spec.key for spec in config.INDICATOR_SPECS]
        + list(group_titles)
        + [config.THESIS_CROSS_CUTTING_SDI_KEY]
    )
    assert len(canonical_keys) == 18
    assert config.KEY_GOV_INTEREST in canonical_keys
    assert config.THESIS_CROSS_CUTTING_SDI_KEY in canonical_keys
    assert list(tables) == list(config.THESIS_KEYS)

    assert set(config.BACKTEST_CONTEXT_SENTENCES_DE) == set(config.THESIS_KEYS)
    assert config.BACKTEST_ROLE_NOT_ASSIGNED_DE
    spec_titles = {spec.key: spec.title_de for spec in config.INDICATOR_SPECS}
    ratings = document["backtest"]["countries"][0]["indicator_ratings"]
    ratings_by_key = {row["key"]: row for row in ratings}
    expected_key_lists = []
    for thesis_key in config.THESIS_KEYS:
        rows = tables[thesis_key]
        assert [row["key"] for row in rows] == canonical_keys
        expected_key_lists.append([row["key"] for row in rows])
        sentences = config.BACKTEST_CONTEXT_SENTENCES_DE[thesis_key]
        assert set(sentences) == set(canonical_keys)
        assert all(isinstance(sentences[key], str) and sentences[key].strip() for key in sentences)
        for row in rows:
            key = row["key"]
            assert row["sentence_de"] == sentences[key]
            assert row["sentence_de"].strip()
            if key in spec_titles:
                assert row["title_de"] == spec_titles[key]
            elif key in group_titles:
                assert row["title_de"] == group_titles[key]
                assert row["role_de"] == config.THESIS_ROLE_KI_OBSERVATION_DE
                assert row["reference"] == ("oas" if key == "oas_spreads" else "ki")
            else:
                assert key == config.THESIS_CROSS_CUTTING_SDI_KEY
                assert row["title_de"] == backtest.COMPOSITE_TITLE_DE
                assert row["role_de"] == config.THESIS_ROLE_CROSS_CUTTING_DE
                assert row["reference"] is None
            if key in spec_titles:
                assigned = key in config.THESIS_THRESHOLDED_INDICATORS.get(
                    thesis_key, ()
                ) or key in config.THESIS_OBSERVATION_INDICATORS.get(thesis_key, ())
                if key in config.THESIS_CROSS_CUTTING_INDICATORS:
                    assert row["role_de"] == config.THESIS_ROLE_CROSS_CUTTING_DE
                elif assigned:
                    assert row["role_de"] == ratings_by_key[key]["role_de"]
                else:
                    assert row["role_de"] == config.BACKTEST_ROLE_NOT_ASSIGNED_DE
                assert row["reference"] is None
    assert expected_key_lists[0] == expected_key_lists[1] == expected_key_lists[2]

    for marker in (
        "TABLE_HEADER_ROLE",
        "TABLE_HEADER_PRECISION_RECALL",
        "TABLE_HEADER_EPISODES",
        "TABLE_HEADER_SPARKLINE",
        config.BACKTEST_TABLE_HEADER_ROLE_DE,
        config.BACKTEST_TABLE_HEADER_PRECISION_RECALL_DE,
        config.BACKTEST_TABLE_HEADER_EPISODES_DE,
        config.BACKTEST_TABLE_HEADER_SPARKLINE_DE,
        config.BACKTEST_SDI_REFERENCE_DE,
    ):
        assert marker in html
    assert 'class="backtest-table"' in html
    assert '"P " + percent(metrics.precision) + " · R " + percent(metrics.recall)' in html
    assert '" · Fehlalarme "' in html
    assert '" · Auslassungen "' in html
    assert '" · prüfbare Krisen "' in html
    assert "sparkline(indicator, windows, domain)" in html
    assert "indicatorsByKey[row.key]" in html
    assert "+ axisSvg(domain)" in html
    assert html.count("+ axisSvg(domain)") == 1
    assert "var BACKTEST_TABLES = " in html
    assert "function hitDetails(hits, crises)" in html
    assert "hit.lead_months" in html
    assert "hit.crisis_key" in html
    assert "HIT_LEAD_TEMPLATE.replace" in html
    assert config.BACKTEST_HITS_PREFIX_DE in html
    assert config.BACKTEST_HIT_LEAD_TEMPLATE_DE in html
    assert "metricCells(rating, crises)" in html
    assert "DATA_STAND_LABEL" in html
    assert "backtest.as_of" in html
    assert "data.backtest.as_of" in html

    first_fill = html.index('document.getElementById("these-1-backtest").innerHTML')
    second_fill = html.index('document.getElementById("these-2-backtest").innerHTML')
    third_fill = html.index('document.getElementById("these-3-backtest").innerHTML')
    bind_call = html.index("bindSparkTips();")
    assert first_fill < second_fill < third_fill < bind_call

    row_fn = _js_function(html, "indicatorRow")
    assert "sparkline(" not in row_fn
    assert "spark-cell" not in row_fn
    country_fn = _js_function(html, "countrySection")
    assert "sparkline(" not in country_fn
    assert "axisSvg(" not in country_fn
    assert "Signalverlauf" not in country_fn

    thesis_fn = _js_function(html, "thesisRatingGroup")
    assert 'var SDI_KEY = "sdi";' in html
    assert "tableRows.forEach" in thesis_fn
    assert "BACKTEST_TABLES[thesisKey]" in thesis_fn
    assert "ratingsByKey[row.key]" in thesis_fn
    assert "indicatorsByKey[row.key]" in thesis_fn
    assert "row.role_de" in thesis_fn
    assert "rating.role_de" not in thesis_fn
    assert "row.sentence_de" in thesis_fn
    assert 'rating.kind === "beobachtung"' in thesis_fn
    assert "rating.marker_de" in thesis_fn
    assert "NO_SIGNAL_ROW" in thesis_fn
    assert 'row.reference === "ki"' in thesis_fn
    assert 'row.reference === "oas"' in thesis_fn
    assert "KI_REFERENCE" in thesis_fn
    assert "OAS_REFERENCE" in thesis_fn
    assert "SDI_REFERENCE" in thesis_fn
    assert "row.key === SDI_KEY" in thesis_fn
    assert "row.key !== SDI_KEY" not in thesis_fn
    assert "sparkline(indicator, windows, domain)" in thesis_fn
    assert "sharedDomain(chapterIndicators, windows)" in thesis_fn
    assert "axisSvg(domain)" in thesis_fn
    assert thesis_fn.count("crisisTable(crises)") == 1
    assert 'if (thesisKey === "these_3")' in thesis_fn
    assert 'if (thesisKey === "these_1")' not in thesis_fn
    assert 'if (thesisKey === "these_2")' not in thesis_fn
    assert "primaryRows" not in thesis_fn
    assert "referenceRows" not in thesis_fn
    assert "CROSS_REFERENCE_TEMPLATE" not in thesis_fn
    assert "cross_reference_de" not in thesis_fn
    assert "keys[0] === thesisKey" not in thesis_fn


# --- TC-13.16: Anhang ohne Sparklines, These-3-Kontext-Minitabelle ----------


def test_tc_13_16_appendix_has_no_sparklines_and_thesis3_context_mini_table(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    assert (
        '<table class="indicator-table"><thead><tr><th>Indikator</th><th>Wert</th>'
        "<th>Datenstand</th><th>Quelle</th><th>Signal</th></tr></thead>"
    ) in html
    country_fn = _js_function(html, "countrySection")
    assert "spark-cell" not in country_fn
    assert "axisSvg(" not in country_fn
    assert "Signalverlauf" not in country_fn

    assert "context" not in document["theses"]["these_3"]
    chapter4 = _section_html(html, "kapitel-4")
    rating_part = chapter4.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert config.INDICATOR_BY_KEY[config.KEY_YIELD_CURVE].title_de in rating_part
    assert config.THESIS_CROSS_CUTTING_SDI_TITLE_DE in rating_part
    assert rating_part.count("<table") == 1
    assert rating_part.count("<tr") == 3
