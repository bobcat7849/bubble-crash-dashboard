"""Acceptance-Tests für Ticket #2 (TC-2.1, TC-2.2, TC-2.5) und die NFR-002-Messung
aus Ticket [#1.2] (TC-5.9; TC-5.10 ist derselbe ``git check-ignore``-Pfad wie TC-2.5).

Jede Assertion gilt dem Verhalten von CLI oder Repo, nie dem Inhalt von ``data/``
(DoR: keine Shipped-Data-Assertions); der Cache liegt immer unter ``tmp_path``.
TC-2.3 (CI-Run) braucht einen Push und bleibt offen; TC-2.4 liegt in
``tests/test_docs_consistency.py``. Der CLI-Subprozess erbt kein ``FRED_API_KEY``
(Review-Suggestion #1.1), damit die No-Secret-Prämisse nicht am lokalen Env hängt.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from core import config, fetch_fred, source_ladder

REPO_ROOT = Path(__file__).resolve().parents[1]
MARKET_DIR = REPO_ROOT / "tests" / "fixtures" / "market"
AS_OF = date(2025, 1, 1)


def _run_cli(cache_dir: Path, as_of: str = "2026-12-01") -> subprocess.CompletedProcess[str]:
    """Pipeline-Einstieg offline über den Cache (design.md § 9), ohne FRED-Secret."""

    environ = {key: value for key, value in os.environ.items() if key != config.FRED_API_KEY_ENV}
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.update_dashboard",
            "--from-cache",
            str(cache_dir),
            "--as-of",
            as_of,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        env=environ,
    )


# --- TC-2.1 ----------------------------------------------------------------


def test_tc_2_1_offline_stub_over_empty_cache_exits_zero_with_full_gap_list(
    empty_cache_dir: Path,
) -> None:
    result = _run_cli(empty_cache_dir)

    assert result.returncode == 0, result.stderr
    gap_lines = [line for line in result.stdout.splitlines() if line.startswith("  ")]
    # #8.2/TC-10.1: je KI-Korb-Firma eine Firmen-Level-Lücke zusätzlich zu den Serien.
    assert len(gap_lines) == len(config.SERIES) + len(config.AI_BASKET)
    for series in config.SERIES:
        assert f"{series.id}: nicht verfügbar" in result.stdout


# --- TC-2.2 -----------------------------------------------------------------


def test_tc_2_2_network_attempt_in_a_test_turns_it_red() -> None:
    """Negativfall des Designs: der autouse-Socket-Block greift in jedem Test."""

    with pytest.raises(RuntimeError, match="Netzwerkzugriff"):
        socket.socket()


# --- TC-2.5 / TC-5.10 -------------------------------------------------------

# Ticket-Korrektur 2026-12-13: kanonischer Cache-Pfad ist ``cache/`` (design.md
# D-03/§ 8, QA-Pin); ``data/`` bleibt der veröffentlichten JSON vorbehalten.


def _is_ignored(relative_path: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "check-ignore", "-q", "--", relative_path],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


def test_tc_2_5_gitignore_ignores_cache_and_keeps_published_data() -> None:
    assert _is_ignored("cache/T10Y3M.csv")
    assert _is_ignored("cache/meta.json")
    assert not _is_ignored("data/dashboard_data.json")
    assert not _is_ignored("data/history/2026-12.json")


# --- TC-5.9 -----------------------------------------------------------------

# NFR-002 ist offline nur eingeschränkt beweisbar: die Messung mit Fake-Transport
# zeigt die Code-Pfad-Kosten, nicht die reale Netz-Latenz; verbindlich ist der erste
# Live-Lauf (#1.6). Die Schwellen bleiben deshalb großzügig (QA-Pin 2026-12-13).


def _timed_refresh(cache_dir: Path, series: tuple[config.Series, ...]) -> float:
    """Kaltlauf: leerer Cache, alle Quellen über Fake-Transport (kein Netzanteil)."""

    chart = (MARKET_DIR / "chart_gspc_daily.json").read_text(encoding="utf-8")
    fredgraph = "observation_date,WERT\n2025-01-01,1.0\n"

    def fred_transport(url: str, timeout: float) -> fetch_fred.HttpResponse:
        return fetch_fred.HttpResponse(200, fredgraph)

    def market_transport(url: str, timeout: float) -> fetch_fred.HttpResponse:
        return fetch_fred.HttpResponse(200, chart)

    def treasury_transport(url: str, timeout: float) -> fetch_fred.HttpResponse:
        if "interest_expense" in url:
            body = (
                '{"data":[{"record_date":"2024-12-31","expense_type_desc":"Treasury Notes",'
                '"month_expense_amt":"1000000000"}]}'
            )
        elif "debt_held_public_amt" in url:
            body = '{"data":[{"record_date":"2024-12-31","debt_held_public_amt":"900000000000"}]}'
        else:
            body = '{"data":[{"record_date":"2024-12-31","tot_pub_debt_out_amt":"1000000000000"}]}'
        return fetch_fred.HttpResponse(200, body)

    def bis_transport(url: str, timeout: float) -> fetch_fred.HttpResponse:
        body = "TIME_PERIOD,OBS_VALUE\n2024-Q4,1.0\n"
        return fetch_fred.HttpResponse(200, body)

    started = time.perf_counter()
    report = source_ladder.refresh_cache(
        cache_dir,
        AS_OF,
        series=series,
        environ={},
        fred_transport=fred_transport,
        market_transport=market_transport,
        stooq_transport=market_transport,
        treasury_transport=treasury_transport,
        bis_transport=bis_transport,
        sleep=lambda seconds: None,
    )
    elapsed = time.perf_counter() - started
    assert report.gaps == ()
    return elapsed


def test_tc_5_9_cold_and_warm_run_stay_inside_nfr_002(tmp_path: Path) -> None:
    series = tuple(
        replace(item, start=date(2024, 1, 1)) if item.source == config.YAHOO else item
        for item in config.SERIES
    )
    cache_dir = tmp_path / "cache"

    cold_seconds = _timed_refresh(cache_dir, series)

    started = time.perf_counter()
    gaps = source_ladder.gaps_from_cache(cache_dir, series, AS_OF)
    warm_seconds = time.perf_counter() - started

    assert gaps == ()
    assert cold_seconds < 10 * 60
    assert warm_seconds < 60
