"""Acceptance-Tests für Ticket [#1.6] nach QA-Testdesign TC-7.3 (FR-Matrix) und
der offline prüfbaren NFR-006-Kennzahl (§ „Lücken" des QA-Designs).

TC-7.1 (Full-Repo-Gates) ist ein einmaliger Lauf, kein pytest-Fall; TC-7.4–TC-7.7
sind live-only (Push, Secret, Pages) und stehen als ausstehend im Ticket. TC-7.2
ist der autouse-Socket-Block in ``conftest.py`` (Canary TC-2.2); TC-7.8 deckt
TC-3.7 (byte-identische Läufe) bereits ab. Die Matrix prüft Präsenz, nie
Abdeckungsqualität (QA-Pin) und keine Inhalte von ``data/``.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "tests"
REQUIREMENTS = REPO_ROOT / "docs" / "requirements.md"
MATRIX = REPO_ROOT / "docs" / "traceability.md"

REQUIREMENT_ROW = re.compile(r"^\| ((?:N?FR)-\d{3}) \|", re.MULTILINE)
TC_REFERENCE = re.compile(r"TC-(\d+)\.(\d+)")
TEST_ID = re.compile(r"def test_tc_(\d+)_(\d+)_")

EXPECTED_FR_COUNT = 21
# FR-020 (KI-Schulden) und FR-021 (Bankaktien) sind am 2026-12-16 spezifiziert,
# aber noch ohne Umsetzung; die Matrix weist beide ohne Ticket/Test aus.
PENDING_REQUIREMENTS = {"FR-020", "FR-021"}
REPO_SIZE_LIMIT_KIB = 1024 * 1024  # NFR-006: Repo-Größe < 1 GB


def _requirement_ids(pattern: re.Pattern[str] | None = None) -> set[str]:
    text = REQUIREMENTS.read_text(encoding="utf-8")
    ids = set(REQUIREMENT_ROW.findall(text))
    if pattern is not None:
        ids = {item for item in ids if pattern.fullmatch(item)}
    return ids


def _matrix_rows() -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in MATRIX.read_text(encoding="utf-8").splitlines():
        match = REQUIREMENT_ROW.match(line)
        if match is None:
            continue
        rows[match.group(1)] = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return rows


def _test_ids_in_suite() -> set[str]:
    found: set[str] = set()
    for path in TESTS_DIR.glob("test_*.py"):
        for number, part in TEST_ID.findall(path.read_text(encoding="utf-8")):
            found.add(f"TC-{number}.{part}")
    return found


# --- TC-7.3: FR-Matrix ohne Deckungslücke --------------------------------


def test_tc_7_3_fr_matrix_lists_every_requirement_with_ticket_and_test() -> None:
    """Jede FR-001–FR-019 steht mit Ticket und Test in der Matrix; FR-020/FR-021 sind offen."""

    functional = _requirement_ids(re.compile(r"FR-\d{3}"))
    rows = _matrix_rows()
    suite = _test_ids_in_suite()

    assert len(functional) == EXPECTED_FR_COUNT, sorted(functional)
    for requirement in sorted(functional - PENDING_REQUIREMENTS):
        assert requirement in rows, f"{requirement} fehlt in docs/traceability.md"
        ticket, test_cell = rows[requirement][1:3]
        assert re.search(r"#1\.\d", ticket), f"{requirement}: Ticket fehlt ({ticket!r})"
        references = {f"TC-{major}.{minor}" for major, minor in TC_REFERENCE.findall(test_cell)}
        assert references, f"{requirement}: keine Test-Referenz ({test_cell!r})"
        missing = sorted(references - suite)
        assert not missing, f"{requirement}: Test fehlt in tests/ ({missing})"
    for requirement in sorted(PENDING_REQUIREMENTS & functional):
        assert requirement in rows, f"{requirement} fehlt in docs/traceability.md"
        assert rows[requirement][1].startswith("—"), f"{requirement}: unerwartetes Ticket"


def test_tc_7_3_nfr_matrix_lists_verification_site_for_each_nfr() -> None:
    """Jede NFR-001–NFR-006 nennt einen Verifikationsort: Test oder Live-Nachweis."""

    nonfunctional = _requirement_ids(re.compile(r"NFR-\d{3}"))
    rows = _matrix_rows()

    assert len(nonfunctional) == 6, sorted(nonfunctional)
    for requirement in sorted(nonfunctional):
        assert requirement in rows, f"{requirement} fehlt in docs/traceability.md"
        ticket, test_cell, live_cell = rows[requirement][1:]
        assert ticket, f"{requirement}: Ticket fehlt"
        assert test_cell != "—" or live_cell != "—", f"{requirement}: kein Verifikationsort"


# --- NFR-006-Kennzahl: Repo-Größe bleibt < 1 GB --------------------------


def _git_count_objects() -> dict[str, int]:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "count-objects", "-v"],
        capture_output=True,
        text=True,
        check=True,
    )
    values: dict[str, int] = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(": ")
        if key in {"size", "size-pack", "size-garbage"}:
            values[key] = int(value)
    return values


def test_nfr_006_repo_size_stays_below_one_gigabyte() -> None:
    """Repo-Größe (Git-Objekte, KiB) bleibt unter 1 GB — die beobachtende Kennzahl."""

    sizes = _git_count_objects()

    total_kib = sum(sizes.values())
    assert total_kib < REPO_SIZE_LIMIT_KIB, (
        f"Repo-Größe {total_kib} KiB ≥ {REPO_SIZE_LIMIT_KIB} KiB (NFR-006, {sizes})"
    )
