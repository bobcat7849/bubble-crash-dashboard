"""Thesen-Bewertung (design.md D-22, FR-027): reine Urteilslogik ohne Engine-Import.

Jede These wird ausschließlich aus allen ihr zugeordneten Indikatoren (FR-028–FR-030)
bewertet. Jeder Indikator liefert „verfügbar“ und „signalisiert“; daraus folgen
gestärkt, abgeschwächt, widerlegt oder „nicht beurteilbar“. Datenlücken bleiben
sichtbar (FR-004); nichts wird geschätzt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from core import config


@dataclass(frozen=True)
class ThesisIndicator:
    """Ein Indikator-Ausweis für die Thesen-Bewertung."""

    key: str
    title_de: str
    available: bool
    signal: bool


@dataclass(frozen=True)
class ThesisAssessment:
    """Das Urteil einer These samt Indikator-Auszählung und Datenlücken."""

    key: str
    nr: int
    statement_de: str
    verdict_de: str
    indicator_keys: tuple[str, ...]
    indicator_total: int
    indicator_available: int
    indicator_signaling: int
    indicators_de: str
    summary_de: str
    missing: tuple[str, ...]
    missing_note_de: str | None
    rule_de: str
    note_de: str


def _thesis_nr(key: str) -> int:
    return config.THESIS_KEYS.index(key) + 1


def _verdict(total: int, available: int, signaling: int) -> str:
    if available == 0:
        return config.VERDICT_NICHT_BEURTEILBAR_DE
    if available == total:
        if signaling == total:
            return config.VERDICT_GESTAERKT_DE
        if signaling == 0:
            return config.VERDICT_WIDERLEGT_DE
    return config.VERDICT_ABGESCHWAECHT_DE


def evaluate_thesis(
    thesis_key: str,
    indicators_view: Sequence[ThesisIndicator],
) -> ThesisAssessment:
    """Eine These aus allen ihr zugeordneten Indikatoren bewerten."""

    thesis_keys = config.thesis_indicator_keys(thesis_key)
    lookup = {indicator.key: indicator for indicator in indicators_view}
    available_keys: list[str] = []
    signaling_keys: list[str] = []
    missing_keys: list[str] = []
    for key in thesis_keys:
        outcome = lookup.get(key)
        title = outcome.title_de if outcome is not None else config.thesis_indicator_title_de(key)
        if outcome is not None and outcome.available:
            available_keys.append(title)
            if outcome.signal:
                signaling_keys.append(title)
        else:
            missing_keys.append(title)
    total = len(thesis_keys)
    available = len(available_keys)
    signaling = len(signaling_keys)
    verdict = _verdict(total, available, signaling)
    indicators_de = f"{available} von {total} Indikatoren verfügbar, {signaling} signalisieren"
    if signaling_keys:
        indicators_de += f": {', '.join(signaling_keys)}."
    else:
        indicators_de += "."
    missing = tuple(missing_keys)
    missing_note = (
        f"Nicht verfügbar: {', '.join(missing)} ({config.THESIS_DATA_BASIS_REFERENCE_DE})."
        if missing
        else None
    )
    summary_de = (
        f"{config.THESIS_LABELS_DE.get(thesis_key, thesis_key)} ist {verdict}: {indicators_de}"
    )
    if missing_note is not None:
        summary_de += f" {missing_note}"
    return ThesisAssessment(
        key=thesis_key,
        nr=_thesis_nr(thesis_key),
        statement_de=config.THESIS_STATEMENTS_DE[thesis_key],
        verdict_de=verdict,
        indicator_keys=thesis_keys,
        indicator_total=total,
        indicator_available=available,
        indicator_signaling=signaling,
        indicators_de=indicators_de,
        summary_de=summary_de,
        missing=missing,
        missing_note_de=missing_note,
        rule_de=config.THESIS_RULES_DE[thesis_key],
        note_de=config.THESIS_NOTES_DE[thesis_key],
    )


def evaluate_theses(
    indicators_by_thesis: Mapping[str, Sequence[ThesisIndicator]],
) -> tuple[ThesisAssessment, ...]:
    """Die drei Thesen-Bewertungen in fester Reihenfolge these_1…these_3."""

    return tuple(
        evaluate_thesis(thesis_key, indicators_by_thesis.get(thesis_key, ()))
        for thesis_key in config.THESIS_KEYS
    )


__all__ = [
    "ThesisAssessment",
    "ThesisIndicator",
    "evaluate_theses",
    "evaluate_thesis",
]
