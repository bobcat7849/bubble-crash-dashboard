"""Acceptance-Tests für Ticket [#1.5] nach QA-Testdesign TC-3.1–TC-3.10.

Eingabe ist ein synthetischer Fixture-Cache aus den Mini-Serien von #1.3/#1.4; der
Render läuft in ``tmp_path`` (``site/``) und die Snapshot-Tests in einem tmp-git-Repo
mit lokaler Identität. Kein Test berührt das Netz oder ``data/`` des Repos (DoR:
keine Shipped-Data-Assertions). TC-3.11 (Pages-Deploy live) ist laut QA-Design nur
eine manuelle Checkliste nach dem Push und deshalb hier nicht automatisierbar.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from core import cache, config, source_ladder
from generators import render
from scripts import update_dashboard

REPO_ROOT = Path(__file__).resolve().parents[1]
CORE_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "core"
BACKTEST_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "backtest"
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "update.yml"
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


def _seed_full_cache(tmp_path: Path) -> Path:
    """Einen vollständigen Fixture-Cache samt ``meta.json`` unter ``tmp_path`` anlegen."""

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    entries: dict[str, dict[str, object]] = {}
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    for series_id, fixture_name in INDEX_SERIES.items():
        shutil.copyfile(BACKTEST_FIXTURES / fixture_name, cache_dir / f"{series_id}.csv")
    for series_id in (*CORE_SERIES.values(), *INDEX_SERIES):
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


def _render(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, int]:
    """CLI im tmp-Verzeichnis rendern lassen; ``site/`` liegt relativ zum CWD."""

    cache_dir = _seed_full_cache(tmp_path)
    monkeypatch.chdir(tmp_path)
    exit_code = update_dashboard.main(
        ["--from-cache", str(cache_dir), "--as-of", AS_OF.isoformat()]
    )
    return tmp_path / "site", exit_code


def _read_outputs(site_dir: Path) -> tuple[str, dict[str, Any]]:
    html = (site_dir / "dashboard.html").read_text(encoding="utf-8")
    data = json.loads((site_dir / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return html, data


def _git(repo: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(result.stderr)
    return result


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "QA Test")
    _git(path, "config", "user.email", "qa@example.invalid")
    (path / "README.md").write_text("tmp\n", encoding="utf-8")
    (path / ".gitignore").write_text("site/\n", encoding="utf-8")
    _git(path, "add", "README.md", ".gitignore")
    _git(path, "commit", "-q", "-m", "init")
    return path


def _commit_count(repo: Path) -> int:
    return int(_git(repo, "rev-list", "--count", "HEAD").stdout.strip())


# --- TC-3.1: Render aus Fixture-Cache, ohne Netz ---------------------------


def test_tc_3_1_render_from_fixture_cache_is_complete_and_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, exit_code = _render(tmp_path, monkeypatch)

    assert exit_code == 0
    assert (site_dir / "dashboard.html").is_file()
    assert (site_dir / "index.html").is_file()
    assert (site_dir / "data" / "dashboard_data.json").is_file()
    assert (site_dir / "index.html").read_bytes() == (site_dir / "dashboard.html").read_bytes()
    html, data = _read_outputs(site_dir)

    assert data["generated_at"] == AS_OF.isoformat()
    assert data["mode"] == "keyless"
    countries = {country["country"]: country for country in data["countries"]}
    assert set(countries) == {"USA"}
    for country in countries.values():
        sdi = country["sdi"]
        assert {"score", "stage", "drivers", "last_change_date"} <= set(sdi)
        assert "indicators" in country
        assert country["crash_windows"]
        for indicator in country["indicators"]:
            assert indicator["source"]
            assert "data_stand" in indicator
            assert "values" in indicator["history"]
            assert "signal_months" in indicator["history"]
            assert "episodes" in indicator["history"]
            if indicator["available"]:
                assert indicator["data_stand"] is not None

    backtest = data["backtest"]
    assert backtest["crises"]
    assert backtest["limitations"]
    assert backtest["falsification"]["summary_de"]
    assert backtest["falsification"]["limitations"]
    assert {entry["country"] for entry in backtest["countries"]} == {"USA"}
    for country_backtest in backtest["countries"]:
        assert "overall_precision" in country_backtest
        assert "overall_recall" in country_backtest
        assert "false_alarms" in country_backtest
        assert "omissions" in country_backtest
        assert "signals" in country_backtest
    assert "Schuldendruck-Index" in html
    assert "Gefahrenstatus" in html


# --- TC-3.2: Methodik-Sektion folgt dem Code (config-getrieben) ------------


def test_tc_3_2_methodik_table_follows_patched_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    patched_specs = tuple(
        replace(spec, weight=0.25) if spec.key == config.KEY_YIELD_CURVE else spec
        for spec in config.INDICATOR_SPECS
    )
    monkeypatch.setattr(config, "INDICATOR_SPECS", patched_specs)
    monkeypatch.setattr(config, "STAGE_BOUNDS", (30.0, 50.0, 75.0))
    monkeypatch.setattr(config, "GAP_SIGNAL_THRESHOLD_PP", 12.0)
    monkeypatch.setattr(config, "DSR_SIGNAL_THRESHOLD_PERCENT", 15.0)

    site_dir = tmp_path / "site"
    render.render_dashboard(cache_dir, AS_OF, site_dir, mode="keyless")
    html = (site_dir / "dashboard.html").read_text(encoding="utf-8")

    assert "0,25" in html
    assert "0,20" not in html
    assert "12 pp" in html
    assert "15 %" in html
    assert "[0, 30)" in html


# --- TC-3.3: Single-File: CSS inline, keine externen Referenzen ------------


def test_tc_3_3_single_file_html_has_inline_css_and_relative_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)
    html, _ = _read_outputs(site_dir)

    assert "<style>" in html
    assert re.search(r"<link[^>]+rel=[\"']stylesheet", html, re.IGNORECASE) is None
    assert re.search(r"(?:src|href)=[\"']https?://", html, re.IGNORECASE) is None
    # Fleet-Feedback-Standard (Präzedenz market-signals TC-2.12/TC-2.34): genau
    # eine Injektionszeile lädt /feedback.js vom User-Domain-Root. Diese Zeile ist
    # die ausdrückliche Ausnahme von der Single-File-Regel; alle übrigen src/href
    # bleiben relativ.
    feedback_line = '<script src="/feedback.js" data-bob-page="Schuldendruck-Index" defer></script>'
    assert html.count('src="/feedback.js"') == 1
    assert html.count(feedback_line) == 1
    assert html.count("feedback.js") == 1
    assert re.search(re.escape(feedback_line) + r"\s*</body>", html)
    without_feedback = html.replace(feedback_line, "")
    assert re.search(r"(?:src|href)=[\"']/", without_feedback) is None
    assert "data/dashboard_data.json" in html
    assert "<script>" in html
    # x-Achse: eine gemeinsame Zeitdomäne je Land, Jahre an derselben Position
    # über allen Signalverläufen (User-Feedback 2026-12-13).
    assert html.count("function sharedDomain") == 1
    assert html.count("function axisSvg") == 1
    assert "Zeitachse in Jahren" in html
    assert '<div class="muted axis-label">Jahre</div>' in html


# --- TC-3.4: Deutsche Strings + „nie still grün"-Ausweis -------------------


def test_tc_3_4_german_strings_and_limitations_are_visible(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)
    html, _ = _read_outputs(site_dir)

    for text in (
        "Schuldendruck-Index",
        "Gefahrenstatus",
        "Fehlalarme",
        "Auslassungen",
        "eingeschränkte Datenbasis",
        "C-006",
        "revidiert",
        "C-007",
        "grob",
    ):
        assert text in html
    assert "Gefahrenstatus USA" in html
    assert "Gefahrenstatus je Land" not in html
    # Die Fehlalarm-Liste steht nur im Falsifikationsbericht, nicht zusätzlich im Backtest.
    assert html.count("<h3>Fehlalarme</h3>") == 1
    assert '<a href="#falsifikation">Falsifikationsbericht</a>' in html
    assert "Lauf vom" in html
    assert "function stageLegend" in html
    assert "Fehlalarm = Signal-Episode" in html
    assert "kein Signal" in html


# --- TC-3.5: Seitengewicht ≤ 500 KB ---------------------------------------


def test_tc_3_5_page_weight_stays_under_500_kb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)
    html_bytes = (site_dir / "dashboard.html").stat().st_size
    index_bytes = (site_dir / "index.html").stat().st_size
    json_bytes = (site_dir / "data" / "dashboard_data.json").stat().st_size
    limit = 500 * 1024

    assert html_bytes <= limit, f"dashboard.html: {html_bytes} Bytes"
    assert index_bytes <= limit, f"index.html: {index_bytes} Bytes"
    assert json_bytes <= limit, f"dashboard_data.json: {json_bytes} Bytes"
    total = html_bytes + index_bytes + json_bytes
    assert total <= limit, f"Summe: {total} Bytes"


# --- TC-3.6: Snapshot-Commit-Drossel im tmp-git ---------------------------


def test_tc_3_6_snapshot_replaces_within_the_same_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.chdir(repo)

    first = update_dashboard.main(
        ["--from-cache", str(cache_dir), "--as-of", AS_OF.isoformat(), "--publish"]
    )
    assert first == 0
    first_commits = _commit_count(repo)
    assert (repo / "dashboard.html").is_file()
    assert (repo / "data" / "dashboard_data.json").is_file()
    history = repo / "data" / "history" / "2026-12.json"
    assert history.is_file()
    tracked = _git(repo, "ls-files").stdout.splitlines()
    assert "data/dashboard_data.json" in tracked
    assert "data/history/2026-12.json" in tracked

    second = update_dashboard.main(
        ["--from-cache", str(cache_dir), "--as-of", "2026-12-15", "--publish"]
    )
    assert second == 0
    assert _commit_count(repo) > first_commits
    history_files = sorted((repo / "data" / "history").glob("*.json"))
    assert [path.name for path in history_files] == ["2026-12.json"]
    current = json.loads((repo / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
    replaced = json.loads(history.read_text(encoding="utf-8"))
    assert replaced["generated_at"] == "2026-12-15"
    assert current["generated_at"] == "2026-12-15"
    # Design-D-12: nur der geplante Lauf committet; Dispatch bleibt artifact-only.
    assert "github.event_name == 'schedule'" in WORKFLOW.read_text(encoding="utf-8")


# --- TC-3.7: Artifact-Inhalt: dashboard.html + byteidentisches index.html -
#            + Daten-JSON (Re-Pin 2026-12-13, Kommentar 7673038638) ----------

ARTIFACT_FILES = ["dashboard.html", "data/dashboard_data.json", "index.html"]


def _artifact_files(site_dir: Path) -> list[str]:
    return sorted(str(path.relative_to(site_dir)) for path in site_dir.rglob("*") if path.is_file())


def _assert_artifact_content(site_dir: Path) -> None:
    """Genau drei Dateien; die Kopie ist byteidentisch (kein Textvergleich)."""

    assert _artifact_files(site_dir) == ARTIFACT_FILES
    assert (site_dir / "index.html").read_bytes() == (site_dir / "dashboard.html").read_bytes()


def test_tc_3_7_artifact_contains_page_index_copy_and_data_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)

    _assert_artifact_content(site_dir)


@pytest.mark.parametrize("mutation", ["raw-data", "history", "fourth-file", "tampered-copy"])
def test_tc_3_7_artifact_guard_turns_red_on_extra_or_tampered_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)
    copy_dir = tmp_path / "artifact_copy"
    shutil.copytree(site_dir, copy_dir)
    if mutation == "raw-data":
        (copy_dir / "data" / "raw").mkdir()
        (copy_dir / "data" / "raw" / "T10Y3M.csv").write_text("date,value\n", encoding="utf-8")
    elif mutation == "history":
        (copy_dir / "data" / "history").mkdir()
        (copy_dir / "data" / "history" / "2026-12.json").write_text("{}\n", encoding="utf-8")
    elif mutation == "fourth-file":
        (copy_dir / "extra.html").write_text("x", encoding="utf-8")
    else:
        (copy_dir / "index.html").write_text("nicht mehr identisch", encoding="utf-8")

    with pytest.raises(AssertionError):
        _assert_artifact_content(copy_dir)


def test_tc_3_7_render_outputs_are_byte_identical_across_runs(tmp_path: Path) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    first_dir = tmp_path / "site_first"
    second_dir = tmp_path / "site_second"

    render.render_dashboard(cache_dir, AS_OF, first_dir, mode="keyless")
    render.render_dashboard(cache_dir, AS_OF, second_dir, mode="keyless")

    for name in ("dashboard.html", "index.html", "data/dashboard_data.json"):
        assert (first_dir / name).read_bytes() == (second_dir / name).read_bytes()


# --- TC-3.8: Workflow-Statik ----------------------------------------------


def test_tc_3_8_update_workflow_pins_cron_dispatch_pages_and_commit() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert 'cron: "23 5 1 * *"' in workflow
    assert "workflow_dispatch:" in workflow
    assert "run_date" in workflow
    assert "pages: write" in workflow
    assert "id-token: write" in workflow
    assert "actions/configure-pages" in workflow
    assert "actions/upload-pages-artifact" in workflow
    assert "path: site" in workflow
    assert "actions/deploy-pages" in workflow
    assert "concurrency:" in workflow
    assert "group: pipeline" in workflow
    assert "github.event_name == 'schedule'" in workflow
    assert "Deploy-Verifikation" in workflow
    assert "gh workflow run update.yml" in workflow
    assert "secrets.FRED_API_KEY" in workflow
    assert "secrets.ALPHA_VANTAGE_API_KEY" in workflow


# --- TC-3.9: --publish bereitet Commit vor und meldet den Push ------------


def test_tc_3_9_publish_commits_locally_and_reports_pending_push(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.chdir(repo)
    before = _commit_count(repo)

    exit_code = update_dashboard.main(
        ["--from-cache", str(cache_dir), "--as-of", AS_OF.isoformat(), "--publish"]
    )
    output = capsys.readouterr().out

    assert exit_code == 0
    assert _commit_count(repo) == before + 1
    assert "push" in output.lower()
    assert "Ausstehender Push" in output
    assert _git(repo, "remote").stdout.strip() == ""
    assert _git(repo, "status", "--porcelain").stdout.strip() == ""


# --- TC-3.10: Einklappbare Sektionen mit Summary-Zeilen (FR-018, D-19) -----

SECTION_TITLES: dict[str, str] = {
    "kreditblase": "Kreditblase USA",
    "laender": "Gefahrenstatus USA",
    "backtest": "Backtest",
    "falsifikation": "Falsifikationsbericht",
    "datenbasis": "Datenbasis und Lücken",
    "ki-schulden": "KI-Schulden (Beobachtung)",
    "methodik": "Methodik",
}
OPEN_SECTIONS = {"kreditblase", "laender"}
TOP_LEVEL_KEYS = {
    "schema",
    "generated_at",
    "mode",
    "fetched_at",
    "gaps",
    "countries",
    "backtest",
    "ki_schulden",
    "bubble_board",
}


def _summary_parts(html: str, section_id: str) -> tuple[str, str]:
    """Titel und Hinweis einer Sektion markup-agnostisch aus dem Summary lesen."""

    block = re.search(
        rf'<details[^>]*\bid="{re.escape(section_id)}"[^>]*>(.*?)</details>',
        html,
        re.DOTALL,
    )
    assert block is not None
    summary = re.search(r"<summary[^>]*>(.*?)</summary>", block.group(1), re.DOTALL)
    assert summary is not None
    inner = summary.group(1)
    assert len(re.findall(r"<h2\b", inner)) == 1
    heading = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.DOTALL)
    assert heading is not None
    title = " ".join(re.sub(r"<[^>]+>", " ", heading.group(1)).split())
    rest = inner[: heading.start()] + inner[heading.end() :]
    hint = " ".join(re.sub(r"<[^>]+>", " ", rest).split())
    return title, hint


def _assert_percent_token(token: str, value: float | None) -> None:
    token = token.strip()
    if value is None:
        assert token == "–"
    else:
        assert token.endswith(" %")
        assert float(token[:-2].replace(",", ".")) == pytest.approx(value * 100, abs=0.05)


def test_tc_3_10_top_level_sections_are_details_with_open_flags_and_summaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site_dir, _ = _render(tmp_path, monkeypatch)
    html, data = _read_outputs(site_dir)

    assert html.count("<details") == 7
    for section_id, expected_title in SECTION_TITLES.items():
        assert len(re.findall(rf'<details[^>]*\bid="{re.escape(section_id)}"', html)) == 1
        assert f'<section id="{section_id}"' not in html
        tag = re.search(rf'<details[^>]*\bid="{re.escape(section_id)}"[^>]*>', html)
        assert tag is not None
        assert bool(re.search(r"(?:^|\s)open(?:\s|>)", tag.group(0))) == (
            section_id in OPEN_SECTIONS
        )
        title, hint = _summary_parts(html, section_id)
        assert title == expected_title
        if section_id in OPEN_SECTIONS:
            assert hint == ""
        else:
            assert hint
        assert len(re.findall(rf'href="#{re.escape(section_id)}"', html)) >= 1

    hints = {section_id: _summary_parts(html, section_id)[1] for section_id in SECTION_TITLES}

    falsification_summary = data["backtest"]["falsification"]["summary_de"]
    assert hints["falsifikation"] == falsification_summary
    assert "…" not in hints["falsifikation"]

    datenbasis_hint = hints["datenbasis"]
    assert "ausgewiesen" in datenbasis_hint
    gap_marker = "keine" if len(data["gaps"]) == 0 else str(len(data["gaps"]))
    assert gap_marker in datenbasis_hint

    first_country = data["backtest"]["countries"][0]
    backtest_hint = hints["backtest"]
    assert first_country["country"] in backtest_hint
    precision = re.search(r"Precision\s+([^·]+?)(?=\s*·\s*Recall)", backtest_hint)
    recall = re.search(r"Recall\s+(.+)$", backtest_hint)
    assert precision is not None
    assert recall is not None
    _assert_percent_token(precision.group(1), first_country["overall_precision"])
    _assert_percent_token(recall.group(1), first_country["overall_recall"])

    assert data["ki_schulden"]["weight_display_de"] in hints["ki-schulden"]
    assert "nicht verfügbar" in hints["ki-schulden"]

    assert hints["methodik"]
    assert "Gewichte" in hints["methodik"]

    assert html.count("Gewichte und Signal-Schwellen") == 1
    for header in (
        "Emittent",
        "Finanzierungslücke",
        "Nettoverschuldung",
        "Anleiheemissionen",
        "Kreditspreads",
    ):
        assert header in html

    assert data["schema"] == 1
    assert set(data) == TOP_LEVEL_KEYS


@pytest.mark.parametrize(
    ("gap_count", "expected_hint"),
    [
        (0, "keine Lücken ausgewiesen"),
        (1, "1 Lücke ausgewiesen"),
        (2, "2 Lücken ausgewiesen"),
    ],
)
def test_tc_3_10_datenbasis_hint_reflects_synthetic_gap_count(
    tmp_path: Path,
    gap_count: int,
    expected_hint: str,
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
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
    html = (site_dir / "dashboard.html").read_text(encoding="utf-8")
    _, hint = _summary_parts(html, "datenbasis")

    assert hint == expected_hint
    for gap in gaps:
        assert gap.line() not in hint


def test_tc_3_10_methodik_hint_follows_patched_indicator_weights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = _seed_full_cache(tmp_path)
    patched_specs = tuple(
        replace(spec, weight=0.25) if spec.key == config.KEY_YIELD_CURVE else spec
        for spec in config.INDICATOR_SPECS
    )
    monkeypatch.setattr(config, "INDICATOR_SPECS", patched_specs)

    site_dir = tmp_path / "site"
    render.render_dashboard(cache_dir, AS_OF, site_dir, mode="keyless")
    html = (site_dir / "dashboard.html").read_text(encoding="utf-8")
    _, hint = _summary_parts(html, "methodik")

    assert "0,25" in hint
    assert "0,20" not in hint
