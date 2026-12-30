"""Acceptance-Tests TC-13.1–TC-13.17 (FR-017, FR-025, FR-026, D-20–D-32).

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

    assert html.count("<details") == 3
    assert html.count("</details>") == 3
    assert config.CHAPTER_KEYS[-1] == "kapitel-3"
    assert "anhang" not in config.CHAPTER_KEYS
    assert "kapitel-4" not in config.CHAPTER_KEYS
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
        "anhang",
        "kapitel-4",
        "kapitel-5",
        "kapitel-6",
    ):
        assert f'id="{old_anchor}"' not in html
        assert f'href="#{old_anchor}"' not in html
    assert "Falsifikationsbericht weiter unten in diesem Kapitel" not in html

    assert 'id="backtest-inhalt"' not in html
    for thesis_nr, chapter_key in ((1, "kapitel-1"), (2, "kapitel-2"), (3, "kapitel-3")):
        container_id = f"these-{thesis_nr}-backtest"
        assert html.count(f'id="{container_id}"') == 1
        assert f'id="{container_id}"' in _section_html(html, chapter_key)
    assert 'id="laender-inhalt"' not in html
    assert 'id="datenbasis-inhalt"' not in html
    assert 'id="falsifikation-inhalt"' not in html
    assert "Datenbasis und Lücken" not in html

    assert "Kapitel" not in html
    assert "Lesehilfe" not in html
    assert "Veröffentlicht werden nur diese Seite" not in html
    assert "Rohdaten bleiben unveröffentlicht" not in html
    assert "<footer" not in html
    assert "Schuldenumverteilungs-These" not in html
    assert "Jede Wirtschafts- und Börsenblase" not in html
    assert "Die drei Thesen" not in html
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

    assert data["schema"] == 6

    common_fields = {
        "key",
        "nr",
        "statement_de",
        "verdict_de",
        "badge_class",
        "rule_de",
        "note_de",
        "danger_stage_de",
        "danger_badge_class",
        "danger_drivers_de",
        "danger_limited_data",
        "danger_last_change_de",
        "danger_history",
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
    for chapter_key, key in zip(config.CHAPTER_KEYS, config.THESIS_KEYS, strict=True):
        entry = theses_view[key]
        assert entry["key"] == key
        assert entry["nr"] == config.THESIS_KEYS.index(key) + 1
        assert entry["statement_de"] == config.THESIS_STATEMENTS_DE[key]
        assert html.count(entry["statement_de"]) == 2
        chapter = _section_html(html, chapter_key)
        assert chapter.count(entry["statement_de"]) == 1
        assert entry["verdict_de"]
        assert entry["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[entry["verdict_de"]]
        assert entry["rule_de"] == config.THESIS_RULES_DE[key]
        assert entry["note_de"] == config.THESIS_NOTES_DE[key]
        assert removed_fields.isdisjoint(entry)
        assert set(entry) == common_fields | {
            "basis_de",
            "missing_note_de",
            "evidence",
        }
        assert {
            "historical_suffix_de",
            "priced_count",
            "qualified_count",
            "non_qualifying",
            "without_price_data",
            "context",
        }.isdisjoint(entry)
        assert entry["evidence"]
        assert [row["key"] for row in entry["evidence"]] == list(config.thesis_indicator_keys(key))
        for row in entry["evidence"]:
            assert {"title_de", "value_display_de", "signal_de"} <= set(row)


# --- TC-13.4: Config-Invariante der Zuordnung -------------------------------


def test_tc_13_4_indicator_assignment_invariants() -> None:
    assert list(config.CHAPTER_KEYS) == [
        "kapitel-1",
        "kapitel-2",
        "kapitel-3",
    ]
    assert "anhang" not in config.CHAPTER_TITLES_DE
    assert "kapitel-4" not in config.CHAPTER_TITLES_DE
    assert "kapitel-5" not in config.CHAPTER_TITLES_DE
    assert "kapitel-6" not in config.CHAPTER_TITLES_DE
    assert list(config.CHAPTER_TITLES_DE) == list(config.CHAPTER_KEYS)
    spec_keys = {spec.key for spec in config.INDICATOR_SPECS}
    assigned: set[str] = set()
    for mapping in (
        config.THESIS_THRESHOLDED_INDICATORS,
        config.THESIS_OBSERVATION_INDICATORS,
    ):
        for keys in mapping.values():
            assigned.update(keys)
    assert assigned == {
        config.KEY_MARGIN_DEBT,
        config.KEY_HOUSE_PRICE_GAP,
        config.KEY_YIELD_CURVE,
        config.KEY_BANK_FAILURES,
        config.KEY_BANK_INDEX,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_SLOOS_CI,
        config.KEY_BIS_DSR,
    }
    assert assigned < spec_keys

    for keys in config.THESIS_THRESHOLDED_INDICATORS.values():
        for key in keys:
            spec = config.INDICATOR_BY_KEY[key]
            assert spec.has_signal_threshold

    assert set(config.THESIS_THRESHOLDED_INDICATORS["these_1"]) == {
        config.KEY_MARGIN_DEBT,
        config.KEY_HOUSE_PRICE_GAP,
    }
    assert set(config.THESIS_THRESHOLDED_INDICATORS["these_2"]) == {
        config.KEY_MARGIN_DEBT,
        config.KEY_BANK_FAILURES,
        config.KEY_BANK_INDEX,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_SLOOS_CI,
        config.KEY_BIS_DSR,
        config.KEY_HOUSE_PRICE_GAP,
    }
    assert set(config.THESIS_THRESHOLDED_INDICATORS["these_3"]) == {config.KEY_YIELD_CURVE}
    assert config.THESIS_ROBUSTNESS_INDICATORS == {
        "these_1": (),
        "these_2": (),
        "these_3": (config.KEY_YIELD_10Y2Y,),
    }
    assert config.KEY_YIELD_10Y2Y not in config.thesis_indicator_keys("these_3")
    assert config.KEY_YIELD_10Y2Y in config.backtest_indicator_keys("these_3")
    assert all(not keys for keys in config.THESIS_OBSERVATION_INDICATORS.values())
    assert [key for key, _ in config.THESIS_OBSERVATION_GROUPS["these_1"]] == [
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_NET_DEBT_KEY,
        config.AI_DEBT_EMISSIONS_KEY,
    ]
    assert all(not config.THESIS_OBSERVATION_GROUPS[key] for key in ("these_2", "these_3"))
    for key in (config.AI_DEBT_GAP_KEY, config.AI_DEBT_NET_DEBT_KEY, config.AI_DEBT_EMISSIONS_KEY):
        assert key in config.thesis_indicator_keys("these_1")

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
        available=available,
        signal=signal and available,
        value=1.0 if available else None,
    )


def _all_readings(
    thesis_key: str,
    signals: dict[str, bool],
    missing: set[str] | frozenset[str] = frozenset(),
) -> list[theses.ThesisIndicator]:
    outcomes = []
    for key in config.thesis_indicator_keys(thesis_key):
        outcomes.append(
            theses.ThesisIndicator(
                key=key,
                title_de=config.thesis_indicator_title_de(key),
                available=key not in missing,
                signal=signals.get(key, False),
            )
        )
    return outcomes


def test_tc_13_5_thesis_1_and_2_judgement_rule() -> None:
    for thesis_key in ("these_1", "these_2"):
        keys = config.thesis_indicator_keys(thesis_key)
        strengthened = theses.evaluate_thesis(
            thesis_key, _all_readings(thesis_key, {key: True for key in keys})
        )
        assert strengthened.verdict_de == config.VERDICT_GESTAERKT_DE

        refuted = theses.evaluate_thesis(
            thesis_key, _all_readings(thesis_key, {key: False for key in keys})
        )
        assert refuted.verdict_de == config.VERDICT_WIDERLEGT_DE

        if len(keys) > 1:
            mixed = {key: False for key in keys}
            mixed[keys[0]] = True
            assert (
                theses.evaluate_thesis(thesis_key, _all_readings(thesis_key, mixed)).verdict_de
                == config.VERDICT_ABGESCHWAECHT_DE
            )

            incomplete = theses.evaluate_thesis(
                thesis_key,
                _all_readings(thesis_key, {key: False for key in keys}, missing={keys[0]}),
            )
            assert incomplete.verdict_de == config.VERDICT_ABGESCHWAECHT_DE
            assert config.thesis_indicator_title_de(keys[0]) in incomplete.missing

        none_available = theses.evaluate_thesis(
            thesis_key, _all_readings(thesis_key, {}, missing=set(keys))
        )
        assert none_available.verdict_de == config.VERDICT_NICHT_BEURTEILBAR_DE
        assert none_available.missing_note_de is not None
        assert none_available.missing_note_de.startswith("Nicht verfügbar:")
        for key in keys:
            title = config.thesis_indicator_title_de(key)
            assert title in none_available.missing
            assert title in none_available.missing_note_de
            assert title in none_available.summary_de

    # Margin-Debt-Flip ändert These 1 und These 2.
    thesis1_keys = config.thesis_indicator_keys("these_1")
    flip_1_on = theses.evaluate_thesis(
        "these_1", _all_readings("these_1", {key: True for key in thesis1_keys})
    )
    flipped_1 = {key: True for key in thesis1_keys}
    flipped_1[config.KEY_MARGIN_DEBT] = False
    flip_1_off = theses.evaluate_thesis("these_1", _all_readings("these_1", flipped_1))
    assert flip_1_on.verdict_de != flip_1_off.verdict_de
    assert flip_1_on.verdict_de == config.VERDICT_GESTAERKT_DE
    assert flip_1_off.verdict_de == config.VERDICT_ABGESCHWAECHT_DE

    assert indicators.is_bank_failure_event(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR) is False
    assert (
        indicators.is_bank_failure_event(config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR + 1) is True
    )
    assert indicators.is_bank_index_signal(19.9) is False
    assert indicators.is_bank_index_signal(20.0) is True
    assert indicators.is_credit_card_delinquency_signal(3.0) is False
    assert indicators.is_credit_card_delinquency_signal(3.01) is True
    assert indicators.is_business_delinquency_signal(2.0) is False
    assert indicators.is_business_delinquency_signal(2.01) is True
    assert indicators.is_baa_spread_signal(2.0) is False
    assert indicators.is_baa_spread_signal(2.01) is True
    assert indicators.is_gov_interest_gdp_signal(3.0) is False
    assert indicators.is_gov_interest_gdp_signal(3.01) is True
    assert indicators.is_house_price_gap_signal(11.0) is False
    assert indicators.is_house_price_gap_signal(11.01) is True
    assert indicators.is_sloos_ci_signal(20.0) is False
    assert indicators.is_sloos_ci_signal(20.01) is True
    assert indicators.is_bis_dsr_signal(1.4) is False
    assert indicators.is_bis_dsr_signal(1.41) is True
    assert indicators.is_yield_2y_signal(0.0) is True
    assert indicators.is_yield_2y_signal(0.01) is False

    thesis2_keys = config.thesis_indicator_keys("these_2")
    flip_2_on = theses.evaluate_thesis(
        "these_2", _all_readings("these_2", {key: True for key in thesis2_keys})
    )
    flipped_2 = {key: True for key in thesis2_keys}
    flipped_2[config.KEY_MARGIN_DEBT] = False
    flip_2_off = theses.evaluate_thesis("these_2", _all_readings("these_2", flipped_2))
    assert flip_2_on.verdict_de != flip_2_off.verdict_de
    assert flip_2_off.verdict_de == config.VERDICT_ABGESCHWAECHT_DE

    unavailable_2 = theses.evaluate_thesis(
        "these_2", _all_readings("these_2", {}, missing=set(thesis2_keys))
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

    observation_spec = config.INDICATOR_BY_KEY[config.KEY_BANK_INDEX]
    observation_view = {
        "key": config.KEY_BANK_INDEX,
        "title_de": observation_spec.title_de,
        "available": True,
        "signal": False,
        "value_display_de": "100,00 Punkte",
        "threshold_distance_de": "Rückgang 5,0 % vom 12-Monats-Hoch",
        "note_de": None,
    }
    observation_row = render._thesis_row(observation_view, config.THESIS_ROLE_OBSERVATION_DE)
    assert observation_row["signal_de"] == "kein Signal"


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


# --- TC-13.6: These 3 aus ihren Indikatoren ---------------------------------


def test_tc_13_6_thesis_3_judgement_from_indicators_and_vocabulary() -> None:
    keys = config.thesis_indicator_keys(config.THESIS_KEY_3)
    assert keys == (config.KEY_YIELD_CURVE,)
    strengthened = theses.evaluate_thesis(
        config.THESIS_KEY_3, _all_readings(config.THESIS_KEY_3, {key: True for key in keys})
    )
    assert strengthened.verdict_de == config.VERDICT_GESTAERKT_DE
    refuted = theses.evaluate_thesis(
        config.THESIS_KEY_3, _all_readings(config.THESIS_KEY_3, {key: False for key in keys})
    )
    assert refuted.verdict_de == config.VERDICT_WIDERLEGT_DE
    unjudgeable = theses.evaluate_thesis(
        config.THESIS_KEY_3, _all_readings(config.THESIS_KEY_3, {}, missing=set(keys))
    )
    assert unjudgeable.verdict_de == config.VERDICT_NICHT_BEURTEILBAR_DE
    assert config.VERDICT_NICHT_BEURTEILBAR_DE == "nicht beurteilbar"
    assert "nicht bewertbar" not in unjudgeable.summary_de
    assert "Crash-Fenster" not in config.THESIS_RULES_DE[config.THESIS_KEY_3]


def test_tc_13_6_thesis_3_in_document_uses_all_indicators(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    thesis3 = document["theses"]["these_3"]
    keys = config.thesis_indicator_keys(config.THESIS_KEY_3)
    assert [row["key"] for row in thesis3["evidence"]] == list(keys)
    assert thesis3["verdict_de"] in (
        config.VERDICT_GESTAERKT_DE,
        config.VERDICT_ABGESCHWAECHT_DE,
        config.VERDICT_WIDERLEGT_DE,
        config.VERDICT_NICHT_BEURTEILBAR_DE,
    )
    assert "historical_suffix_de" not in thesis3
    assert "context" not in thesis3
    assert thesis3["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[thesis3["verdict_de"]]

    html = result.html_path.read_text(encoding="utf-8")
    chapter3 = _section_html(html, "kapitel-3")
    rating_part = chapter3.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert "Belegzeilen" not in rating_part
    assert "Kontext (Beobachtung, kein Urteil)" not in rating_part
    assert f"<h3>{config.THESIS_INDICATORS_HEADING_DE}</h3>" in rating_part
    assert config.THESIS_3_HISTORICAL_SUFFIX_DE not in rating_part
    for key in keys:
        assert config.thesis_indicator_title_de(key) in rating_part

    no_index_dir = tmp_path / "no_index"
    no_index_result = _render(no_index_dir, include_index=False)
    no_index_thesis3 = no_index_result.document["theses"][config.THESIS_KEY_3]
    assert [row["key"] for row in no_index_thesis3["evidence"]] == list(keys)
    assert "historical_suffix_de" not in no_index_thesis3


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
    expected_specs = [
        spec
        for spec in config.INDICATOR_SPECS
        if any(spec.key in config.backtest_indicator_keys(key) for key in config.THESIS_KEYS)
    ]
    expected_keys = [spec.key for spec in expected_specs]
    assert [row["key"] for row in ratings] == expected_keys
    assert len(ratings) == len(expected_specs)
    assert "sdi" not in {row["key"] for row in ratings}

    for index, spec in enumerate(expected_specs):
        row = ratings[index]
        assert row["key"] == spec.key
        assert row["title_de"] == spec.title_de
        assert isinstance(row["theses"], list)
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

    by_key = {row["key"]: row for row in ratings}
    assert by_key[config.KEY_MARGIN_DEBT]["theses"] == ["these_1", "these_2"]
    assert by_key[config.KEY_MARGIN_DEBT]["cross_reference_de"] == (
        "Margin Debt / Marktkapitalisierung: Signalreihe bei These 1"
    )
    assert by_key[config.KEY_YIELD_CURVE]["theses"] == ["these_3"]
    assert by_key[config.KEY_BANK_FAILURES]["theses"] == ["these_2"]
    assert by_key[config.KEY_BANK_FAILURES]["kind"] == "signalreihe"
    assert config.KEY_GOV_INTEREST not in by_key
    assert "sdi" not in by_key

    forbidden = {
        "financing_gap",
        "net_debt",
        "emissions",
        "oas_spreads",
        "BAMLC0A0CM",
        "BAMLC0A4CBBB",
        "BAMLH0A0HYM2",
    }
    assert forbidden.isdisjoint({row["key"] for row in ratings})
    assert "indicator_ratings_note_de" not in country_backtest
    assert config.BACKTEST_KI_REFERENCE_DE in html
    assert config.BACKTEST_NO_SIGNAL_ROW_DE in html
    assert "function thesisRatingGroup" in html
    assert "indicator_ratings" in html

    second = _render(tmp_path, "site_second")
    second_ratings = second.document["backtest"]["countries"][0]["indicator_ratings"]
    assert second_ratings == ratings


def test_tc_13_17_group_thresholds_and_sdi_signal() -> None:
    as_of = date(2026, 12, 1)
    ki = {
        "sizes": {
            config.AI_DEBT_GAP_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [{"quarter": "2026-Q3", "value": 5.0, "value_display_de": "5"}],
            },
            config.AI_DEBT_NET_DEBT_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [
                    {"quarter": "2025-Q3", "value": 100.0, "value_display_de": "100"},
                    {"quarter": "2026-Q3", "value": 111.0, "value_display_de": "111"},
                ],
            },
        },
    }
    gap = render._ki_context_row(config.AI_DEBT_GAP_KEY, "Finanzierungslücke", ki, as_of)
    assert gap["signal"] is True and gap["signal_de"] == "Signal"
    debt = render._ki_context_row(config.AI_DEBT_NET_DEBT_KEY, "Nettoverschuldung", ki, as_of)
    assert debt["signal"] is True and debt["signal_de"] == "Signal"


def test_tc_13_7_ki_context_row_never_appends_unit_to_unavailable_value() -> None:
    unavailable_ki = {
        "sizes": {
            config.AI_DEBT_GAP_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [{"value": "—", "value_display_de": "—"}],
            }
        },
    }
    row = render._ki_context_row(
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_GAP_TITLE_DE,
        unavailable_ki,
    )
    assert row["value_display_de"] == config.NO_DATA_DE
    assert "USD" not in row["value_display_de"]

    numeric_ki = {
        "sizes": {
            config.AI_DEBT_GAP_KEY: {
                "available": True,
                "unit_de": "USD",
                "aggregate": [{"value": 5.0, "value_display_de": "5"}],
            }
        },
    }
    numeric_row = render._ki_context_row(
        config.AI_DEBT_GAP_KEY,
        config.AI_DEBT_GAP_TITLE_DE,
        numeric_ki,
    )
    assert numeric_row["value_display_de"] == "5 USD"


# --- TC-13.8: Board D-23 -----------------------------------------------------


def test_tc_13_8_board_removed_from_document_and_html(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    assert "bubble_board" not in document
    assert 'id="kreditblase"' not in html
    assert 'id="anhang"' not in html
    assert "Kreditblase USA" not in html


def test_tc_13_8_thesis3_verdict_disclosed_without_board(tmp_path: Path) -> None:
    result = _render(tmp_path, "site_no_index", include_index=False)
    assert "bubble_board" not in result.document
    thesis3 = result.document["theses"]["these_3"]
    assert thesis3["verdict_de"] in (
        config.VERDICT_GESTAERKT_DE,
        config.VERDICT_ABGESCHWAECHT_DE,
        config.VERDICT_WIDERLEGT_DE,
        config.VERDICT_NICHT_BEURTEILBAR_DE,
    )
    assert thesis3["badge_class"] == config.THESIS_VERDICT_BADGE_CLASSES[thesis3["verdict_de"]]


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
    assert data["schema"] == 6
    assert [key for key in data["theses"] if key.startswith("these_")] == list(config.THESIS_KEYS)
    assigned_specs = [
        spec.key
        for spec in config.INDICATOR_SPECS
        if any(spec.key in config.backtest_indicator_keys(key) for key in config.THESIS_KEYS)
    ]
    assert [
        row["key"] for row in data["backtest"]["countries"][0]["indicator_ratings"]
    ] == assigned_specs


# --- D-32: Zuordnung und Regeltexte folgen dem Code -------------------------


def test_d26_methodik_follows_patched_thesis_constants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = dict(config.THESIS_RULES_DE)
    rules["these_1"] = "Gepatchte-Regel-Marker"
    monkeypatch.setattr(config, "THESIS_RULES_DE", rules)
    monkeypatch.setattr(config, "THESIS_ROLE_BASIS_DE", "Gepatchter-Zuordnungs-Marker")
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")
    tables = render._js_config()["backtest_tables"]
    assert "Gepatchter-Zuordnungs-Marker" in html
    assert tables["these_1"][0]["role_de"] == "Gepatchter-Zuordnungs-Marker"
    assert tables["these_2"][0]["role_de"] == "Gepatchter-Zuordnungs-Marker"
    assert html.count("Gepatchte-Regel-Marker") == 0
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


# --- TC-13.10: Kein Kapitel-1-Überblick; ein Kapitel je These --------------


def test_tc_13_10_no_overview_chapter_and_one_chapter_per_thesis(tmp_path: Path) -> None:
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")

    assert html.count("<details") == 3
    assert "Zuordnung der Indikatoren zu den Thesen" not in html
    for chapter_key, thesis_key in zip(config.CHAPTER_KEYS, config.THESIS_KEYS, strict=True):
        chapter = _section_html(html, chapter_key)
        statement = config.THESIS_STATEMENTS_DE[thesis_key]
        assert chapter.count(statement) == 1
        for other_key in config.THESIS_KEYS:
            if other_key != thesis_key:
                assert config.THESIS_STATEMENTS_DE[other_key] not in chapter
        assert config.CHAPTER_TITLES_DE[chapter_key] == f"These: {statement}"
    assert "Gefahrenstatus USA" not in html
    assert "laender-inhalt" not in html
    assert "these-1-backtest" in _section_html(html, "kapitel-1")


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
        ("kapitel-1", 1),
        ("kapitel-2", 2),
        ("kapitel-3", 3),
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
        assert "Datenbasis und Lücken" not in chapter
        assert "Fehlalarme" not in chapter
        assert "Limitationen" not in chapter
        assert "Gesamt: Precision " not in chapter
    assert '<div id="backtest-inhalt"></div>' not in html

    assert by_key[config.KEY_MARGIN_DEBT]["theses"] == ["these_1", "these_2"]
    assert config.KEY_GOV_INTEREST not in by_key
    assert by_key[config.KEY_YIELD_CURVE]["theses"] == ["these_3"]
    assert by_key[config.KEY_YIELD_CURVE].get("role_de") == config.THESIS_ROLE_CONFIRMING_DE
    assert "sdi" not in by_key
    assert "cross_reference_de" in by_key[config.KEY_MARGIN_DEBT]
    assert by_key[config.KEY_MARGIN_DEBT]["cross_reference_de"] == (
        config.BACKTEST_CROSS_REFERENCE_TEMPLATE_DE.format(
            title_de=config.INDICATOR_BY_KEY[config.KEY_MARGIN_DEBT].title_de,
            label_de=config.THESIS_LABELS_DE["these_1"],
        )
    )
    assert sum(1 for row in ratings if row["key"] == config.KEY_MARGIN_DEBT) == 1

    assert "function falsificationSection" not in html
    assert "Gesamt: Precision " not in html
    assert "Begriffe: Treffer" not in html
    assert 'id="falsifikation-inhalt"' not in html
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
    assert "OAS_REFERENCE" not in html
    assert 'if (thesisKey === "these_3")' in html
    assert "crisisTable(crises)" in html
    assert html.count("+ crisisTable(crises)") == 1
    assert "report.limitations" not in html
    assert "function metricsTable" not in html
    assert "function indicatorRatingsTable" not in html
    assert config.BACKTEST_KI_REFERENCE_DE in html
    assert html.count(config.BACKTEST_KI_REFERENCE_DE) == 1
    assert "SDI-Verlauf im Anhang" not in html
    assert "<h3>Fehlalarme</h3>" not in html


# --- TC-13.12: Anhang-Inhalte in den Kapiteln, JS-Config --------------------


def test_tc_13_12_appendix_content_lives_in_thesis_chapters_and_js_config(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    assert 'id="anhang"' not in html
    chapter1 = _section_html(html, "kapitel-1")
    chapter2 = _section_html(html, "kapitel-2")
    chapter3 = _section_html(html, "kapitel-3")

    headings1 = [
        " ".join(text.split()) for text in re.findall(r"<h3>(.*?)</h3>", chapter1, re.DOTALL)
    ]
    assert "Gefahrenstatus USA" not in headings1
    assert document["ki_schulden"]["title_de"] not in html
    assert 'id="laender-inhalt"' not in html
    assert "Kreditblase USA" not in chapter1
    assert "Kreditspreads" not in html

    headings2 = [
        " ".join(text.split()) for text in re.findall(r"<h3>(.*?)</h3>", chapter2, re.DOTALL)
    ]
    assert "Kreditspreads" not in headings2

    headings3 = [
        " ".join(text.split()) for text in re.findall(r"<h3>(.*?)</h3>", chapter3, re.DOTALL)
    ]
    assert "Falsifikationsbericht" not in headings3
    assert "Datenbasis und Lücken" not in headings3
    assert 'id="datenbasis-inhalt"' not in html
    assert 'id="falsifikation-inhalt"' not in html

    assert 'id="backtest-inhalt"' not in html
    assert "Gesamt: Precision " not in html
    for thesis_nr, chapter_key in ((1, "kapitel-1"), (2, "kapitel-2"), (3, "kapitel-3")):
        assert f'id="these-{thesis_nr}-backtest"' in _section_html(html, chapter_key)

    assert "Methodik" not in html
    assert "Gewichte und Signal-Schwellen" not in html
    assert "<h3>Limitationen</h3>" not in html
    assert "report.limitations" not in html

    js_config = render._js_config()
    assert set(js_config) == {"backtest_tables"}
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
    assert "function dataBasisSection" not in html
    assert "data.gaps" not in html
    assert "Keine Lücken ausgewiesen" not in html


# --- TC-13.13: These-Kapitel Bewertung genau einmal -------------------------


def test_tc_13_13_thesis_chapters_have_badge_indicators_rule_once(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    for chapter_key, thesis_key in (
        ("kapitel-1", "these_1"),
        ("kapitel-2", "these_2"),
        ("kapitel-3", "these_3"),
    ):
        chapter = _section_html(html, chapter_key)
        thesis = document["theses"][thesis_key]
        statement = config.THESIS_STATEMENTS_DE[thesis_key]
        assert chapter.count(statement) == 1
        assert config.THESIS_COUNTRY_LABEL_DE in chapter
        assert document["theses"]["country"] in chapter
        assert f"{config.DASHBOARD_DATA_STAND_LABEL_DE}: {document['backtest']['as_of']}" in chapter
        assert (
            f'<span class="badge {thesis["badge_class"]}">{thesis["verdict_de"]}</span>' in chapter
        )
        chapter_text = html_lib.unescape(chapter)
        assert config.THESIS_RULES_DE[thesis_key] not in chapter_text
        assert thesis["rule_de"] not in chapter_text
        assert config.THESIS_NOTES_DE[thesis_key] not in chapter_text
        assert "Regel:" not in chapter_text
        assert f"<h3>{config.THESIS_INDICATORS_HEADING_DE}</h3>" in chapter
        assert "Belegzeilen" not in chapter
        assert "Kontext (Beobachtung, kein Urteil)" not in chapter
        rating_part = chapter.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
        rating_part = rating_part.split("</table>", 1)[0] + "</table>"
        assert rating_part.count("<table") == 1
        assert rating_part.count("<tr") == len(thesis["evidence"]) + 1
        rating_text = html_lib.unescape(rating_part)
        for row in thesis["evidence"]:
            assert row["title_de"] in rating_text

    indicator_stands = {
        view["key"]: view.get("data_stand") for view in document["countries"][0]["indicators"]
    }
    chapter1 = _section_html(html, "kapitel-1")
    stands = [
        indicator_stands[row["key"]]
        for row in document["theses"]["these_1"]["evidence"]
        if indicator_stands.get(row["key"])
    ]
    assert stands
    for stand in stands:
        assert f"{config.DASHBOARD_DATA_STAND_LABEL_DE}: {stand}" in chapter1


# --- TC-13.14: Datenvertrag-Dedupe ------------------------------------------


def test_tc_13_14_json_contract_dedupes_and_keeps_canonical_fields(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    backtest = document["backtest"]

    assert document["schema"] == 6
    assert "limitations" not in backtest
    assert "falsification" not in backtest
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
    country_ratings = backtest["countries"][0]["indicator_ratings"]
    assert {row["key"] for row in country_ratings} == {
        config.KEY_MARGIN_DEBT,
        config.KEY_YIELD_CURVE,
        config.KEY_BANK_FAILURES,
        config.KEY_BANK_INDEX,
        config.KEY_BUSINESS_DELINQUENCY,
        config.KEY_BAA_SPREAD,
        config.KEY_HOUSE_PRICE_GAP,
        config.KEY_SLOOS_CI,
        config.KEY_BIS_DSR,
        config.KEY_YIELD_10Y2Y,
    }
    assert config.KEY_GOV_INTEREST not in {row["key"] for row in country_ratings}

    ki = document["ki_schulden"]
    assert "spreads" not in ki
    assert "deals" not in ki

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
        "theses",
    }


def test_tc_13_14_js_crash_window_bands_use_backtest_crises(tmp_path: Path) -> None:
    html = _render(tmp_path).html_path.read_text(encoding="utf-8")

    assert "data.backtest.crises" in html
    assert "crisis.qualifies && crisis.start && crisis.end" in html
    assert "country.crash_windows" not in html
    assert "function sdiChart" not in html
    assert "function indicatorRow" not in html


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
    canonical_keys = [spec.key for spec in config.INDICATOR_SPECS] + list(group_titles)
    assert len(canonical_keys) == 19
    assert list(tables) == list(config.THESIS_KEYS)

    assert set(config.BACKTEST_CONTEXT_SENTENCES_DE) == set(config.THESIS_KEYS)
    assert config.BACKTEST_ROLE_NOT_ASSIGNED_DE
    spec_titles = {spec.key: spec.title_de for spec in config.INDICATOR_SPECS}
    ratings = document["backtest"]["countries"][0]["indicator_ratings"]
    ratings_by_key = {row["key"]: row for row in ratings}
    expected_key_lists = []
    expected_lengths = {"these_1": 5, "these_2": 8, "these_3": 2}
    for thesis_key in config.THESIS_KEYS:
        rows = tables[thesis_key]
        expected_keys = list(config.backtest_indicator_keys(thesis_key))
        assert [row["key"] for row in rows] == expected_keys
        assert len(rows) == expected_lengths[thesis_key]
        expected_key_lists.append([row["key"] for row in rows])
        sentences = config.BACKTEST_CONTEXT_SENTENCES_DE[thesis_key]
        assert set(expected_keys) <= set(sentences)
        assert all(
            isinstance(sentences[key], str) and sentences[key].strip() for key in expected_keys
        )
        for row in rows:
            key = row["key"]
            assert row["sentence_de"] == sentences[key]
            assert row["sentence_de"].strip()
            if key in spec_titles:
                assert row["title_de"] == spec_titles[key]
            elif key in group_titles:
                assert row["title_de"] == group_titles[key]
                assert row["role_de"] == config.THESIS_ROLE_KI_OBSERVATION_DE
                assert row["reference"] == "ki"
            if key in spec_titles:
                assigned = (
                    key in config.THESIS_THRESHOLDED_INDICATORS.get(thesis_key, ())
                    or key in config.THESIS_OBSERVATION_INDICATORS.get(thesis_key, ())
                    or key in config.THESIS_ROBUSTNESS_INDICATORS.get(thesis_key, ())
                )
                assert assigned
                assert row["role_de"] == ratings_by_key[key]["role_de"]
                assert row["reference"] is None
    assert [len(keys) for keys in expected_key_lists] == [5, 8, 2]
    for key_list in expected_key_lists:
        assert config.KEY_GOV_INTEREST not in key_list

    for marker in (
        "TABLE_HEADER_ROLE",
        "TABLE_HEADER_PRECISION_RECALL",
        "TABLE_HEADER_EPISODES",
        "TABLE_HEADER_SPARKLINE",
        config.BACKTEST_TABLE_HEADER_ROLE_DE,
        config.BACKTEST_TABLE_HEADER_PRECISION_RECALL_DE,
        config.BACKTEST_TABLE_HEADER_EPISODES_DE,
        config.BACKTEST_TABLE_HEADER_SPARKLINE_DE,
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
    assert "data.backtest.as_of" not in html

    first_fill = html.index('document.getElementById("these-1-backtest").innerHTML')
    second_fill = html.index('document.getElementById("these-2-backtest").innerHTML')
    third_fill = html.index('document.getElementById("these-3-backtest").innerHTML')
    bind_call = html.index("bindSparkTips();")
    assert first_fill < second_fill < third_fill < bind_call

    assert "function indicatorRow" not in html
    assert "function countrySection" not in html

    thesis_fn = _js_function(html, "thesisRatingGroup")
    assert 'var SDI_KEY = "sdi";' not in html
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
    assert "KI_REFERENCE" in thesis_fn
    assert "OAS_REFERENCE" not in thesis_fn
    assert "SDI_REFERENCE" not in thesis_fn
    assert "country.sdi.history" not in html
    assert "indicatorsByKey[SDI_KEY]" not in html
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


# --- TC-13.16: kein Gefahrenstatus-Block, These-3-Kontext-Minitabelle ------


def test_tc_13_16_no_gefahrenstatus_block_and_thesis3_context_mini_table(
    tmp_path: Path,
) -> None:
    result = _render(tmp_path)
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    assert 'class="indicator-table"' not in html
    assert "function countrySection" not in html
    assert "function sdiChart" not in html
    assert "function crisisComparisonTable" not in html
    assert '<div id="laender-inhalt">' not in html
    assert "Gefahrenstatus USA" not in html

    assert "context" not in document["theses"]["these_3"]
    chapter3 = _section_html(html, "kapitel-3")
    rating_part = chapter3.split(f"<h3>{config.THESIS_RATING_TITLE_DE}</h3>", 1)[1]
    assert config.INDICATOR_BY_KEY[config.KEY_YIELD_CURVE].title_de in rating_part
    assert "SDI" not in rating_part
    assert config.INDICATOR_BY_KEY[config.KEY_GOV_INTEREST].title_de not in rating_part
    assert rating_part.count("<table") == 1
    assert rating_part.count("<tr") == 2


# --- TC-18.1–TC-18.3: Gefahrenstatus monatlich, 12-Monats-Verlauf (FR-017, D-57) ---


def test_tc_18_1_danger_history_contract_and_twelve_month_window(tmp_path: Path) -> None:
    result = _render(tmp_path)
    document = result.document
    generated_month = document["generated_at"][:7]

    assert config.DANGER_HISTORY_MONTHS == 12
    for thesis_key in config.THESIS_KEYS:
        entry = document["theses"][thesis_key]
        history = entry["danger_history"]
        assert len(history) == 12
        months = [point["month"] for point in history]
        assert months == sorted(set(months))
        assert months[-1] == generated_month
        assert months == [f"{AS_OF.year}-{month:02d}" for month in range(1, 13)]
        assert history[-1]["stage_de"] == entry["danger_stage_de"]
        assert history[-1]["badge_class"] == entry["danger_badge_class"]
        for point in history:
            assert set(point) == {"month", "stage_de", "badge_class"}
            assert point["stage_de"] is None or point["stage_de"] in config.STAGE_ORDER
            assert point["badge_class"] == config.STAGE_BADGE_CLASSES.get(
                point["stage_de"] or "", "unknown"
            )


def test_tc_18_2_danger_history_is_rendered_per_chapter(tmp_path: Path) -> None:
    result = _render(tmp_path)
    html = result.html_path.read_text(encoding="utf-8")

    for chapter_key, thesis_key in zip(config.CHAPTER_KEYS, config.THESIS_KEYS, strict=True):
        chapter = _section_html(html, chapter_key)
        entry = result.document["theses"][thesis_key]
        assert f"<h4>{config.THESIS_DANGER_HISTORY_TITLE_DE}</h4>" in chapter
        assert chapter.count('class="danger-history"') == 1
        block = re.search(r'<ol class="danger-history">(.*?)</ol>', chapter, re.DOTALL)
        assert block is not None
        rows = re.findall(
            r'<li><span class="danger-month muted">([^<]+)</span>'
            r'<span class="badge ([^"]+)">([^<]+)</span></li>',
            block.group(1),
        )
        assert rows == [
            (
                point["month"],
                point["badge_class"],
                point["stage_de"] or config.NO_DATA_DE,
            )
            for point in entry["danger_history"]
        ]


def test_tc_18_2_danger_history_heading_comes_from_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "THESIS_DANGER_HISTORY_TITLE_DE", "Gepatchter-Verlauf-Marker")
    html = _render(tmp_path).html_path.read_text(encoding="utf-8")
    assert html.count("Gepatchter-Verlauf-Marker") == len(config.THESIS_KEYS)


def test_tc_18_3_monthly_danger_stage_follows_the_indicator_history_and_shows_the_trend(
    tmp_path: Path,
) -> None:
    cache_dir = _seed_cache(tmp_path)
    cache.write_series_csv(
        cache.series_path(cache_dir, "T10Y3M"),
        [
            cache.Observation(date(2026, 4, 1), -0.5),
            cache.Observation(date(2026, 10, 1), 1.0),
        ],
    )

    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site_trend", mode="offline")
    thesis_3 = result.document["theses"]["these_3"]
    history = thesis_3["danger_history"]

    assert [point["month"] for point in history] == [f"2026-{month:02d}" for month in range(1, 13)]
    assert [point["stage_de"] for point in history] == (
        [None] * 3 + [config.STAGE_RED] * 6 + [config.STAGE_GREEN] * 3
    )
    assert thesis_3["danger_stage_de"] == config.STAGE_GREEN
    assert history[-1]["stage_de"] == thesis_3["danger_stage_de"]
    html = result.html_path.read_text(encoding="utf-8")
    chapter3 = _section_html(html, "kapitel-3")
    assert chapter3.count(f">{config.STAGE_RED}</span>") == 6
    assert chapter3.count(f">{config.STAGE_GREEN}</span>") == 4
    assert chapter3.count(f">{config.NO_DATA_DE}</span>") == 3


# --- TC-18.4: Eine Bewertung — Urteil und Gefahrenstufe aus derselben Regel --


def test_tc_18_4_verdict_and_danger_stage_come_from_the_same_rule() -> None:
    keys = config.thesis_indicator_keys("these_2")

    def outcomes(
        signals: set[str], available: set[str] | None = None
    ) -> list[theses.ThesisIndicator]:
        available_keys = set(keys) if available is None else available
        return [
            theses.ThesisIndicator(
                key=key,
                title_de=config.thesis_indicator_title_de(key),
                available=key in available_keys,
                signal=key in signals and key in available_keys,
            )
            for key in keys
        ]

    cases = [
        # (signals, available, stage, limited, verdict)
        (set(keys), None, config.STAGE_RED, False, config.VERDICT_GESTAERKT_DE),
        (set(), None, config.STAGE_GREEN, False, config.VERDICT_WIDERLEGT_DE),
        ({keys[0]}, None, config.STAGE_YELLOW, False, config.VERDICT_ABGESCHWAECHT_DE),
        (set(keys[:4]), None, config.STAGE_ORANGE, False, config.VERDICT_ABGESCHWAECHT_DE),
        (set(keys[:4]), set(keys[:4]), config.STAGE_ORANGE, False, config.VERDICT_ABGESCHWAECHT_DE),
        (set(), set(keys[:4]), config.STAGE_YELLOW, False, config.VERDICT_ABGESCHWAECHT_DE),
        (set(keys[:2]), set(keys[:2]), config.STAGE_YELLOW, True, config.VERDICT_ABGESCHWAECHT_DE),
        (set(), set(), None, False, config.VERDICT_NICHT_BEURTEILBAR_DE),
    ]
    for signals, available, expected_stage, expected_limited, expected_verdict in cases:
        case_outcomes = outcomes(signals, available)
        stage, _drivers, limited = theses.danger_stage(case_outcomes)
        assert (stage, limited) == (expected_stage, expected_limited)
        assert theses.evaluate_thesis("these_2", case_outcomes).verdict_de == expected_verdict
        assert (
            config.STAGE_VERDICT_DE.get(stage or "", config.VERDICT_NICHT_BEURTEILBAR_DE)
            == expected_verdict
        )


def test_tc_18_4_document_verdict_and_stage_are_consistent(tmp_path: Path) -> None:
    result = _render(tmp_path)
    for thesis_key in config.THESIS_KEYS:
        entry = result.document["theses"][thesis_key]
        assert entry["verdict_de"] == config.STAGE_VERDICT_DE.get(
            entry["danger_stage_de"] or "", config.VERDICT_NICHT_BEURTEILBAR_DE
        )
