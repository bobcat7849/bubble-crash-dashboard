"""Thesen-Bewertung (design.md D-22, FR-027): reine Urteilslogik ohne Engine-Import.

Die Bewertung ist eine reine Funktion der aktuellen ``IndicatorReading``-Ausweise
und der Crash-Fenster-Datensätze der aktiven Referenzkrisen. These 1 und 2 folgen
der ``_verdict``-Semantik des Backtests (nur die Extreme sind fest, jede Mischung
oder unvollständige Basis schwächt ab); These 3 urteilt ausschließlich über die
Crash-Fenster-Bilanz mit Kursdaten (N = 0 ist „nicht beurteilbar", nie „gestärkt"
aus 0/0; „widerlegt" ist strukturell nicht erreichbar und wird ausgewiesen).
Datenlücken bleiben sichtbar (FR-004); nichts wird geschätzt.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from core import config, indicators


@dataclass(frozen=True)
class ThesisWindow:
    """Ein Crash-Fenster-Datensatz für die These-3-Bilanz (Adapter aus der Engine).

    ``kursdaten`` ist True, sobald die Engine im Anker-Zeitraum Kurse hatte
    (``CrashWindow.peak_date`` ist nicht None); nur solche Krisen zählen in den
    Nenner N.
    """

    crisis_key: str
    title_de: str
    qualifies: bool
    kursdaten: bool
    note_de: str | None = None


@dataclass(frozen=True)
class ThesisAssessment:
    """Das Urteil einer These samt Basis-Auszählung und Datenlücken."""

    key: str
    nr: int
    statement_de: str
    verdict_de: str
    basis_keys: tuple[str, ...]
    observation_keys: tuple[str, ...]
    basis_total: int
    basis_available: int
    basis_signaling: int
    basis_de: str
    summary_de: str
    missing: tuple[str, ...]
    missing_note_de: str | None
    rule_de: str
    note_de: str
    windows: tuple[ThesisWindow, ...] = ()
    priced_count: int = 0
    qualified_count: int = 0
    non_qualifying: tuple[str, ...] = ()
    without_price_data: tuple[str, ...] = ()
    historical_suffix_de: str | None = None


def _thesis_nr(key: str) -> int:
    return config.THESIS_KEYS.index(key) + 1


def _lookup(
    readings: Sequence[indicators.IndicatorReading],
) -> dict[str, indicators.IndicatorReading]:
    return {reading.key: reading for reading in readings}


def _available_and_signal(
    lookup: dict[str, indicators.IndicatorReading], key: str
) -> tuple[bool, bool]:
    reading = lookup.get(key)
    if reading is None or not reading.available:
        return False, False
    return True, bool(reading.signal)


def _verdict(total: int, available: int, signaling: int) -> str:
    if available == 0:
        return config.VERDICT_NICHT_BEURTEILBAR_DE
    if available == total:
        if signaling == total:
            return config.VERDICT_GESTAERKT_DE
        if signaling == 0:
            return config.VERDICT_WIDERLEGT_DE
    return config.VERDICT_ABGESCHWAECHT_DE


def _title(key: str) -> str:
    spec = config.INDICATOR_BY_KEY.get(key)
    return spec.title_de if spec is not None else key


def _evaluate_thresholded(
    thesis_key: str,
    lookup: dict[str, indicators.IndicatorReading],
) -> ThesisAssessment:
    basis_keys = tuple(config.THESIS_THRESHOLDED_INDICATORS.get(thesis_key, ()))
    observation_keys = tuple(config.THESIS_OBSERVATION_INDICATORS.get(thesis_key, ()))
    total = len(basis_keys)
    available_keys: list[str] = []
    signaling_keys: list[str] = []
    missing_keys: list[str] = []
    for key in basis_keys:
        available, signal = _available_and_signal(lookup, key)
        if available:
            available_keys.append(key)
            if signal:
                signaling_keys.append(key)
        else:
            missing_keys.append(key)
    available = len(available_keys)
    signaling = len(signaling_keys)
    verdict = _verdict(total, available, signaling)
    signaling_titles = ", ".join(_title(key) for key in signaling_keys)
    basis_de = f"{available} von {total} Schwellen-Indikatoren verfügbar, {signaling} signalisieren"
    basis_de += f": {signaling_titles}" if signaling_titles else "."
    if signaling_titles:
        basis_de += "."
    missing = tuple(_title(key) for key in missing_keys)
    missing_note = (
        f"Nicht verfügbar: {', '.join(missing)} ({config.THESIS_DATA_BASIS_REFERENCE_DE})."
        if missing
        else None
    )
    summary_de = f"{config.THESIS_LABELS_DE.get(thesis_key, thesis_key)} ist {verdict}: {basis_de}"
    if missing_note is not None:
        summary_de += f" {missing_note}"
    return ThesisAssessment(
        key=thesis_key,
        nr=_thesis_nr(thesis_key),
        statement_de=config.THESIS_STATEMENTS_DE[thesis_key],
        verdict_de=verdict,
        basis_keys=basis_keys,
        observation_keys=observation_keys,
        basis_total=total,
        basis_available=available,
        basis_signaling=signaling,
        basis_de=basis_de,
        summary_de=summary_de,
        missing=missing,
        missing_note_de=missing_note,
        rule_de=config.THESIS_RULES_DE[thesis_key],
        note_de=config.THESIS_NOTES_DE[thesis_key],
    )


def evaluate_thesis_1(
    readings: Sequence[indicators.IndicatorReading],
) -> ThesisAssessment:
    """These 1 „Es gibt eine Kreditblase." aus den Schwellen-Indikatoren."""

    return _evaluate_thresholded(config.THESIS_KEYS[0], _lookup(readings))


def evaluate_thesis_2(
    readings: Sequence[indicators.IndicatorReading],
) -> ThesisAssessment:
    """These 2 „Schulden werden umverteilt an die Banken." aus der Basis."""

    return _evaluate_thresholded(config.THESIS_KEYS[1], _lookup(readings))


def evaluate_thesis_3(windows: Sequence[ThesisWindow]) -> ThesisAssessment:
    """These 3 „Einmal platzt die Blase." aus der Crash-Fenster-Bilanz."""

    thesis_key = config.THESIS_KEYS[2]
    priced = tuple(window for window in windows if window.kursdaten)
    unpriced = tuple(window for window in windows if not window.kursdaten)
    qualified = tuple(window for window in priced if window.qualifies)
    non_qualifying = tuple(window for window in priced if not window.qualifies)
    priced_count = len(priced)
    qualified_count = len(qualified)
    non_qualifying_titles = tuple(window.title_de for window in non_qualifying)
    without_price_titles = tuple(window.title_de for window in unpriced)
    historical_suffix: str | None = None
    if priced_count == 0:
        verdict = config.VERDICT_NICHT_BEURTEILBAR_DE
        summary_de = (
            f"{config.THESIS_LABELS_DE.get(thesis_key, thesis_key)} ist {verdict}: "
            f"keine aktiven Referenzkrisen mit Kursdaten (N = 0; "
            f"{config.THESIS_DATA_BASIS_REFERENCE_DE})."
        )
        basis_de = "0 von 0 aktiven Krisen mit Kursdaten; N = 0."
    elif qualified_count == priced_count:
        verdict = config.VERDICT_GESTAERKT_DE
        historical_suffix = config.THESIS_3_HISTORICAL_SUFFIX_DE
        summary_de = (
            f"{config.THESIS_LABELS_DE.get(thesis_key, thesis_key)} ist {verdict} — "
            f"{historical_suffix} ({qualified_count}/{priced_count} Crash-Fenster)."
        )
        basis_de = (
            f"{qualified_count} von {priced_count} aktiven Krisen mit Kursdaten qualifizieren."
        )
    else:
        verdict = config.VERDICT_ABGESCHWAECHT_DE
        named = ", ".join(non_qualifying_titles)
        summary_de = (
            f"{config.THESIS_LABELS_DE.get(thesis_key, thesis_key)} ist {verdict}: "
            f"{qualified_count} von {priced_count} aktiven Krisen mit Kursdaten "
            f"qualifizieren; nicht qualifiziert: {named}."
        )
        basis_de = (
            f"{qualified_count} von {priced_count} aktiven Krisen mit Kursdaten "
            f"qualifizieren; nicht qualifiziert: {named}."
        )
    missing_note: str | None = None
    if without_price_titles:
        named_missing = ", ".join(without_price_titles)
        missing_note = (
            f"Datenlücke ohne Kursdaten: {named_missing} ({config.THESIS_DATA_BASIS_REFERENCE_DE})."
        )
        summary_de += f" {missing_note}"
        basis_de += f" {missing_note}"
    return ThesisAssessment(
        key=thesis_key,
        nr=_thesis_nr(thesis_key),
        statement_de=config.THESIS_STATEMENTS_DE[thesis_key],
        verdict_de=verdict,
        basis_keys=(),
        observation_keys=tuple(config.THESIS_OBSERVATION_INDICATORS.get(thesis_key, ())),
        basis_total=priced_count,
        basis_available=priced_count,
        basis_signaling=qualified_count,
        basis_de=basis_de,
        summary_de=summary_de,
        missing=without_price_titles,
        missing_note_de=missing_note,
        rule_de=config.THESIS_RULES_DE[thesis_key],
        note_de=config.THESIS_NOTES_DE[thesis_key],
        windows=tuple(windows),
        priced_count=priced_count,
        qualified_count=qualified_count,
        non_qualifying=non_qualifying_titles,
        without_price_data=without_price_titles,
        historical_suffix_de=historical_suffix,
    )


def evaluate_theses(
    readings: Sequence[indicators.IndicatorReading],
    windows: Sequence[ThesisWindow],
) -> tuple[ThesisAssessment, ...]:
    """Die drei Thesen-Bewertungen in fester Reihenfolge these_1…these_3."""

    return (
        evaluate_thesis_1(readings),
        evaluate_thesis_2(readings),
        evaluate_thesis_3(windows),
    )


__all__ = [
    "ThesisAssessment",
    "ThesisWindow",
    "evaluate_theses",
    "evaluate_thesis_1",
    "evaluate_thesis_2",
    "evaluate_thesis_3",
]
