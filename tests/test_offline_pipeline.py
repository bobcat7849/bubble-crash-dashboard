"""Acceptance-Tests für Ticket #2 nach QA-Testdesign TC-2.1, TC-2.2, TC-2.5.

Jede Assertion gilt dem Verhalten von CLI oder Repo, nie dem Inhalt von ``data/``
(DoR: keine Shipped-Data-Assertions); der Cache liegt immer unter ``tmp_path``.
TC-2.3 (CI-Run) braucht einen Push und bleibt offen; TC-2.4 liegt in
``tests/test_docs_consistency.py``.
"""

from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

import pytest

from core import config

REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_cli(cache_dir: Path, as_of: str = "2026-12-01") -> subprocess.CompletedProcess[str]:
    """Pipeline-Einstieg offline über den Cache (design.md § 9)."""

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
    )


# --- TC-2.1 ----------------------------------------------------------------


def test_tc_2_1_offline_stub_over_empty_cache_exits_zero_with_full_gap_list(
    empty_cache_dir: Path,
) -> None:
    result = _run_cli(empty_cache_dir)

    assert result.returncode == 0, result.stderr
    gap_lines = [line for line in result.stdout.splitlines() if line.startswith("  ")]
    assert len(gap_lines) == len(config.SERIES)
    for series in config.SERIES:
        assert f"{series.id}: nicht verfügbar" in result.stdout


# --- TC-2.2 -----------------------------------------------------------------


def test_tc_2_2_network_attempt_in_a_test_turns_it_red() -> None:
    """Negativfall des Designs: der autouse-Socket-Block greift in jedem Test."""

    with pytest.raises(RuntimeError, match="Netzwerkzugriff"):
        socket.socket()


# --- TC-2.5 -----------------------------------------------------------------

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
    assert not _is_ignored("data/dashboard_data.json")
    assert not _is_ignored("data/history/2026-12.json")
