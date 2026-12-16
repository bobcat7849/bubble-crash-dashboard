"""Acceptance-Tests für Ticket [#8.2] nach QA-Testdesign TC-10.11–TC-10.13.

Deallisten-Validator ausschließlich gegen Fixture-Dateien unter ``tmp_path``; die
committete Datei wird nur über das Validator-Urteil geprüft (DoR).
"""

from __future__ import annotations

import json
from pathlib import Path

from core import ai_debt, config

VALID_ENTRIES = [
    {
        "emittent": "Beispiel AG",
        "betrag_usd": 1_000_000_000,
        "datum": "2025-10-30",
        "quelle": "https://example.invalid/filing-1",
    },
    {
        "emittent": "Test Corp",
        "betrag_usd": 250_000_000.5,
        "datum": "2026-01-15",
        "quelle": "https://example.invalid/filing-2",
    },
]


def _write(path: Path, document: object) -> Path:
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# --- TC-10.11 ----------------------------------------------------------------


def test_tc_10_11_valid_file_loads_all_entries_exactly_and_deterministically(
    tmp_path: Path,
) -> None:
    path = _write(tmp_path / "valid.json", VALID_ENTRIES)
    first = ai_debt.load_deals(path)
    second = ai_debt.load_deals(path)

    assert first.available is True
    assert first.messages == ()
    assert len(first.entries) == 2
    assert first == second
    assert first.entries[0].emittent == "Beispiel AG"
    assert first.entries[0].betrag_usd == 1_000_000_000
    assert first.entries[0].datum == "2025-10-30"
    assert first.entries[0].quelle == "https://example.invalid/filing-1"
    assert first.entries[1].betrag_usd == 250_000_000.5


def test_tc_10_11_invalid_entries_are_skipped_reported_and_never_repaired(
    tmp_path: Path,
) -> None:
    mixed = [
        VALID_ENTRIES[0],
        {"emittent": "Ohne Quelle", "betrag_usd": 10, "datum": "2025-01-01"},
        {"emittent": "String-Betrag", "betrag_usd": "10", "datum": "2025-01-01", "quelle": "q"},
        {"emittent": "Deutsches Datum", "betrag_usd": 10, "datum": "30.10.2025", "quelle": "q"},
        {"emittent": "Negativ", "betrag_usd": -5, "datum": "2025-01-01", "quelle": "q"},
    ]
    path = _write(tmp_path / "mixed.json", mixed)
    result = ai_debt.load_deals(path)

    assert result.available is True
    assert [entry.emittent for entry in result.entries] == ["Beispiel AG"]
    assert len(result.messages) == 4
    for index, message in enumerate(result.messages, start=2):
        assert f"Eintrag {index}" in message
        assert "übersprungen" in message
    assert any("quelle fehlt" in message for message in result.messages)
    assert any("betrag_usd" in message for message in result.messages)
    assert any("datum" in message for message in result.messages)
    assert all(entry.emittent != "Ohne Quelle" for entry in result.entries)


def test_tc_10_11_broken_json_is_unavailable_not_exception(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{kaputt", encoding="utf-8")
    result = ai_debt.load_deals(path)

    assert result.available is False
    assert result.entries == ()
    assert result.messages
    assert "nicht verfügbar" in result.messages[0]
    assert "ungültiges JSON" in result.messages[0]


# --- TC-10.12 ----------------------------------------------------------------


def test_tc_10_12_missing_file_is_unavailable_with_gap_message(tmp_path: Path) -> None:
    result = ai_debt.load_deals(tmp_path / "does-not-exist.json")

    assert result.available is False
    assert result.entries == ()
    assert result.messages
    assert "nicht verfügbar" in result.messages[0]
    assert "KI-Dealliste" in result.messages[0]
    assert isinstance(result, ai_debt.DealsResult)


# --- TC-10.13 ----------------------------------------------------------------


def test_tc_10_13_shipped_file_passes_validator_verdict_only() -> None:
    result = ai_debt.load_deals(config.CURATED_DEALS_PATH)

    assert result.available is True
    assert not any("übersprungen" in message for message in result.messages)
