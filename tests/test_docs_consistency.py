"""Datei-Test nach Hauskonvention: README-Zusagen gelten als Test (TC-2.4)."""

from __future__ import annotations

from pathlib import Path

README = Path(__file__).resolve().parents[1] / "README.md"

PAGES_COMMAND = (
    "gh api -X POST repos/bobcat7849/bubble-crash-dashboard/pages -f build_type=workflow"
)


def test_tc_2_4_readme_documents_secret_source_and_pages_activation() -> None:
    text = README.read_text(encoding="utf-8")

    assert "Secret" in text
    assert "FRED_API_KEY" in text
    assert "ALPHA_VANTAGE_API_KEY" in text
    assert "bobcat7849/market-signals" in text
    assert "Pages" in text
    assert "vor dem ersten Deploy" in text
    assert PAGES_COMMAND in text
