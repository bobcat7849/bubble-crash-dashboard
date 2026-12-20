"""SDI, Gefahrenstatus, Treiber, Stufenwechsel (design.md D-08, § 5).

Thesenfeste Gewichte, familieninterne Renormierung: die Schulden-/Kreditfamilie trägt
immer genau 0,80, solange ein Mitglied verfügbar ist; die Yield Curve bleibt Overlay
mit 0,20 und wird nie hochskaliert. Fehlt die Familie komplett, gibt es keinen Score
und keine Gefahrenstufe („keine Schulden-/Kredit-Basis", FR-011). Unvollständige
Datenbasen erzwingen den Zusatz „eingeschränkte Datenbasis" und die Stufe gelb — nie
still grün (FR-004, NFR-004).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from core import config, indicators


@dataclass(frozen=True)
class SdiResult:
    """Das SDI-Ergebnis eines Landes mit Abdeckungs- und Lücken-Ausweis."""

    score: float | None
    stage: str | None
    coverage: float
    limited_data: bool
    basis_missing: bool
    drivers: tuple[str, ...]
    missing: tuple[str, ...]
    note_de: str | None


def stage_for_score(score: float) -> str:
    """Gefahrenstufe aus dem SDI an den zentralen config-Grenzen (design.md § 5)."""

    for index, upper_bound in enumerate(config.STAGE_BOUNDS):
        if score < upper_bound:
            return config.STAGE_ORDER[index]
    return config.STAGE_ORDER[-1]


def last_stage_change(points: Sequence[tuple[date, str | None]]) -> date | None:
    """Datum des letzten Stufenwechsels aus der monatlichen Historie (kein Zustand, D-08)."""

    last_date: date | None = None
    last_stage: str | None = None
    for point_date, stage in sorted(points, key=lambda item: item[0]):
        if stage is None:
            continue
        if stage != last_stage:
            last_date = point_date
            last_stage = stage
    return last_date


def _by_key(
    readings: Sequence[indicators.IndicatorReading],
) -> dict[str, indicators.IndicatorReading]:
    return {reading.key: reading for reading in readings}


def sdi_from_readings(readings: Sequence[indicators.IndicatorReading]) -> SdiResult:
    """Den SDI nach design.md § 5 aus einem vollständigen Indikator-Ausweis bilden."""

    lookup = _by_key(readings)
    debt_specs = tuple(spec for spec in config.INDICATOR_SPECS if spec.family == config.FAMILY_DEBT)
    available_debt = tuple(
        reading
        for spec in debt_specs
        if (reading := lookup.get(spec.key)) is not None and reading.available
    )
    missing = tuple(
        spec.title_de
        for spec in debt_specs
        if (reading := lookup.get(spec.key)) is None or not reading.available
    )
    coverage = round(sum(reading.weight for reading in readings if reading.available), 10)

    confirmation = lookup.get(config.KEY_YIELD_CURVE)
    confirmation_available = confirmation is not None and confirmation.available

    if not available_debt:
        return SdiResult(
            score=None,
            stage=None,
            coverage=coverage,
            limited_data=False,
            basis_missing=True,
            drivers=(),
            missing=missing,
            note_de="keine Schulden-/Kredit-Basis",
        )

    family_weight = sum(reading.weight for reading in available_debt)
    family_scale = config.SDI_DEBT_FAMILY_WEIGHT / family_weight
    numerator = sum(reading.weight * family_scale for reading in available_debt if reading.signal)
    if confirmation_available and confirmation is not None and confirmation.signal:
        numerator += config.SDI_CONFIRMATION_WEIGHT
    denominator = config.SDI_DEBT_FAMILY_WEIGHT
    if confirmation_available:
        denominator += config.SDI_CONFIRMATION_WEIGHT
    score = 100.0 * numerator / denominator
    stage = stage_for_score(score)

    credit = lookup.get(config.KEY_CREDIT_GAP)
    credit_missing = credit is None or not credit.available
    limited = credit_missing or len(missing) >= 2
    note: str | None = None
    if limited:
        stage = config.STAGE_YELLOW
        note = "eingeschränkte Datenbasis"

    drivers = tuple(
        spec.title_de
        for spec in config.INDICATOR_SPECS
        if (reading := lookup.get(spec.key)) is not None
        and reading.available
        and reading.signal
        and spec.family != config.FAMILY_OBSERVATION
    )
    return SdiResult(
        score=score,
        stage=stage,
        coverage=coverage,
        limited_data=limited,
        basis_missing=False,
        drivers=drivers,
        missing=missing,
        note_de=note,
    )


@dataclass(frozen=True)
class CountryReport:
    """Gefahrenstatus eines Landes samt Indikator-Ausweis und Stufenwechsel-Datum."""

    country: str
    indicators: tuple[indicators.IndicatorReading, ...]
    sdi: SdiResult
    last_change_date: date | None

    def reading(self, key: str) -> indicators.IndicatorReading:
        for reading in self.indicators:
            if reading.key == key:
                return reading
        raise KeyError(key)


@dataclass(frozen=True)
class IndicatorReport:
    """Der vollständige Indikatoren-/SDI-Ausweis eines Laufs."""

    as_of: date
    countries: tuple[CountryReport, ...]

    def country(self, name: str) -> CountryReport:
        for report in self.countries:
            if report.country == name:
                return report
        raise KeyError(name)

    def to_dict(self) -> dict[str, object]:
        """Deterministische JSON-Form (sortierte Schlüssel übernimmt der Renderer)."""

        return {
            "as_of": self.as_of.isoformat(),
            "countries": [
                {
                    "country": report.country,
                    "last_change_date": (
                        report.last_change_date.isoformat()
                        if report.last_change_date is not None
                        else None
                    ),
                    "sdi": {
                        "score": report.sdi.score,
                        "stage": report.sdi.stage,
                        "coverage": report.sdi.coverage,
                        "limited_data": report.sdi.limited_data,
                        "basis_missing": report.sdi.basis_missing,
                        "drivers": list(report.sdi.drivers),
                        "missing": list(report.sdi.missing),
                        "note_de": report.sdi.note_de,
                    },
                    "indicators": [
                        {
                            "key": reading.key,
                            "title_de": reading.title_de,
                            "family": reading.family,
                            "weight": reading.weight,
                            "available": reading.available,
                            "signal": reading.signal,
                            "value": reading.value,
                            "change_3y": reading.change_3y,
                            "change_5y": reading.change_5y,
                            "note_de": reading.note_de,
                            "detail_de": reading.detail_de,
                        }
                        for reading in report.indicators
                    ],
                }
                for report in self.countries
            ],
        }


def build_report(cache_dir: Path, as_of: date) -> IndicatorReport:
    """Alle Länder aus dem Cache auswerten und Stufenwechsel aus der Historie zurückrechnen."""

    reports: list[CountryReport] = []
    for country in config.COUNTRIES:
        history = indicators.country_history(cache_dir, country, as_of)
        sdi = sdi_from_readings(history.current)
        stage_points = tuple(
            (point, sdi_from_readings(readings).stage) for point, readings in history.monthly
        )
        last_change = last_stage_change(stage_points) if sdi.stage is not None else None
        reports.append(
            CountryReport(
                country=country,
                indicators=history.current,
                sdi=sdi,
                last_change_date=last_change,
            )
        )
    return IndicatorReport(as_of=as_of, countries=tuple(reports))


__all__ = [
    "CountryReport",
    "IndicatorReport",
    "SdiResult",
    "build_report",
    "last_stage_change",
    "sdi_from_readings",
    "stage_for_score",
]
