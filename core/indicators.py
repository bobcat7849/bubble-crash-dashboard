"""Indikatoren aus dem Cache je Stichtag (design.md § 3, § 5, D-07).

Reine Funktionen über der Cache-Grenze: je Land ein Ausweis mit Credit-to-GDP-Gap
(einseitiger HP-Filter, λ = 1600, Warm-up 40 Quartale), Haushalts- und
Unternehmensquote samt 3-J/5-J-Anstieg, Debt-Service-Ratio, Margin-Debt-Verhältnis,
Yield Curve und Bankausfällen. Jeder fehlende Wert bleibt „nicht verfügbar" statt
gefüllt (FR-004); die Signale sind absolute Literatur-Schwellen (OQ-004), nie
perzentil- oder backtest-kalibriert.
"""

from __future__ import annotations

import calendar
import math
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from core import cache, config


@dataclass(frozen=True)
class IndicatorReading:
    """Ein Indikator-Ausweis je Land: Wert, Verfügbarkeit, Signal und Wachstumsraten."""

    key: str
    title_de: str
    family: str
    weight: float
    available: bool
    signal: bool
    value: float | None = None
    change_3y: float | None = None
    change_5y: float | None = None
    note_de: str | None = None
    detail_de: str | None = None


def _reading(
    key: str,
    *,
    available: bool,
    signal: bool,
    value: float | None = None,
    change_3y: float | None = None,
    change_5y: float | None = None,
    note_de: str | None = None,
    detail_de: str | None = None,
) -> IndicatorReading:
    spec = config.INDICATOR_BY_KEY[key]
    return IndicatorReading(
        key=key,
        title_de=spec.title_de,
        family=spec.family,
        weight=spec.weight,
        available=available,
        signal=signal,
        value=value,
        change_3y=change_3y,
        change_5y=change_5y,
        note_de=note_de,
        detail_de=detail_de,
    )


# --- Signal-Schwellen (TC-4.1, design.md § 5, OQ-004) ----------------------


def is_gap_signal(gap_pp: float) -> bool:
    """Gap > 10 pp; genau 10,00 pp ist noch kein Signal (halboffen)."""

    return gap_pp > config.GAP_SIGNAL_THRESHOLD_PP


def is_growth_signal(change_3y: float | None, change_5y: float | None) -> bool:
    """3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp; die Kanten selbst zählen nicht."""

    over_3y = change_3y is not None and change_3y > config.DEBT_GROWTH_3Y_THRESHOLD_PP
    over_5y = change_5y is not None and change_5y > config.DEBT_GROWTH_5Y_THRESHOLD_PP
    return over_3y or over_5y


def is_dsr_signal(value_percent: float) -> bool:
    """DSR > 14 %; 14,00 % ist noch kein Signal."""

    return value_percent > config.DSR_SIGNAL_THRESHOLD_PERCENT


def is_margin_signal(value_percent: float) -> bool:
    """Margin Debt / Marktkapitalisierung > 2,0 %; 2,00 % ist noch kein Signal."""

    return value_percent > config.MARGIN_SIGNAL_THRESHOLD_PERCENT


def is_yield_signal(spread_pp: float) -> bool:
    """Yield 10y−3m ≤ 0 pp; 0,00 pp ist bereits eine Inversion."""

    return spread_pp <= config.YIELD_INVERSION_THRESHOLD_PP


def is_bank_failure_event(count_per_year: float) -> bool:
    """> 10 Ausfälle/Jahr = „Umverteilung im Gang" (D-10); nie Teil des SDI."""

    return count_per_year > config.BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR


def is_bank_index_signal(drawdown_percent: float) -> bool:
    """Bankindex: Rückgang ≥ 20 % vom 12-Monats-Höchststand."""

    return drawdown_percent >= config.BANK_INDEX_DRAWDOWN_THRESHOLD_PERCENT


def is_credit_card_delinquency_signal(value_percent: float) -> bool:
    return value_percent > config.CREDIT_CARD_DELINQUENCY_THRESHOLD_PERCENT


def is_business_delinquency_signal(value_percent: float) -> bool:
    return value_percent > config.BUSINESS_DELINQUENCY_THRESHOLD_PERCENT


def is_baa_spread_signal(value_pp: float) -> bool:
    return value_pp > config.BAA_SPREAD_THRESHOLD_PP


def is_gov_interest_gdp_signal(share_percent: float) -> bool:
    return share_percent > config.GOV_INTEREST_GDP_THRESHOLD_PERCENT


def is_house_price_gap_signal(gap_percent: float) -> bool:
    """Realer Hauspreis-Gap > 11 %; genau 11,0 % ist noch kein Signal (D-51)."""

    return gap_percent > config.HOUSE_PRICE_GAP_SIGNAL_THRESHOLD_PERCENT


def is_sloos_ci_signal(value_pp: float) -> bool:
    """SLOOS-Nettostraffung > 20 pp; genau 20,0 pp ist noch kein Signal (D-51)."""

    return value_pp > config.SLOOS_CI_STRENGTHENING_THRESHOLD_PP


def is_bis_dsr_signal(deviation_pp: float) -> bool:
    """BIS-DSR-Abweichung > 1,4 pp über langfristigem Mittel (D-51)."""

    return deviation_pp > config.BIS_DSR_DEVIATION_THRESHOLD_PP


def is_yield_2y_signal(spread_pp: float) -> bool:
    """Zinsdifferenz 10y−2y ≤ 0 pp; 0,00 pp ist bereits eine Inversion (D-51)."""

    return spread_pp <= config.YIELD_INVERSION_THRESHOLD_PP


# --- Einseitiger HP-Filter (TC-4.5, D-07) ----------------------------------


def _hp_trend(values: Sequence[float], lam: float) -> list[float]:
    """HP-Trend für genau die übergebenen Werte, bandweise Cholesky.

    ``A = I + λ·DᵀD`` ist symmetrisch positiv definit und pentadiagonal; gelöst wird
    ``A·τ = y`` ohne Pivotisierung. Für n < 3 gibt es keine Krümmungsstrafe, der Trend
    ist die Reihe selbst.
    """

    size = len(values)
    if size < 3:
        return [float(value) for value in values]

    diagonal = [1.0] * size
    off_one = [0.0] * size  # A[i+1, i]
    off_two = [0.0] * size  # A[i+2, i]
    for row in range(2, size):
        columns = (row - 2, row - 1, row)
        coefficients = (1.0, -2.0, 1.0)
        for first in range(3):
            diagonal[columns[first]] += lam * coefficients[first] * coefficients[first]
            for second in range(first + 1, 3):
                distance = columns[second] - columns[first]
                contribution = lam * coefficients[first] * coefficients[second]
                if distance == 1:
                    off_one[columns[first]] += contribution
                else:
                    off_two[columns[first]] += contribution

    # Bandweise Cholesky-Zerlegung L·Lᵀ = A (untere Bandbreite 2).
    lower_diagonal = [0.0] * size
    lower_one = [0.0] * size  # L[i, i-1]
    lower_two = [0.0] * size  # L[i, i-2]
    for index in range(size):
        total = diagonal[index]
        if index >= 1:
            total -= lower_one[index] * lower_one[index]
        if index >= 2:
            total -= lower_two[index] * lower_two[index]
        lower_diagonal[index] = math.sqrt(max(total, 0.0))
        if lower_diagonal[index] == 0.0:
            raise ValueError("HP-Filter: singuläre Bandmatrix")
        if index + 1 < size:
            value = off_one[index]
            if index >= 1:
                value -= lower_two[index + 1] * lower_one[index]
            lower_one[index + 1] = value / lower_diagonal[index]
        if index + 2 < size:
            lower_two[index + 2] = off_two[index] / lower_diagonal[index]

    forward = [0.0] * size
    for index in range(size):
        value = float(values[index])
        if index >= 1:
            value -= lower_one[index] * forward[index - 1]
        if index >= 2:
            value -= lower_two[index] * forward[index - 2]
        forward[index] = value / lower_diagonal[index]

    trend = [0.0] * size
    for index in range(size - 1, -1, -1):
        value = forward[index]
        if index + 1 < size:
            value -= lower_one[index + 1] * trend[index + 1]
        if index + 2 < size:
            value -= lower_two[index + 2] * trend[index + 2]
        trend[index] = value / lower_diagonal[index]
    return trend


def one_sided_hp_gap(
    values: Sequence[float],
    *,
    lam: float | None = None,
    warmup: int | None = None,
) -> list[float | None]:
    """Gap = Wert − einseitiger HP-Trend; vor dem Warm-up 40 Quartale ``None``.

    Jeder Punkt benutzt ausschließlich seine eigene Vergangenheit; später angehängte
    Werte können frühere Gaps nicht verändern (Lookahead-Wächter, TC-4.5).
    """

    lam_value = config.HP_FILTER_LAMBDA if lam is None else lam
    warmup_quarters = config.HP_FILTER_WARMUP_QUARTERS if warmup is None else warmup
    gaps: list[float | None] = [None] * len(values)
    for index in range(warmup_quarters - 1, len(values)):
        trend = _hp_trend(values[: index + 1], lam_value)[-1]
        gaps[index] = float(values[index]) - trend
    return gaps


def _expanding_mean_deviation(series: _Series) -> _Series:
    """Abweichung jeder Beobachtung vom laufenden Mittel ihrer eigenen Vergangenheit."""

    points: list[cache.Observation] = []
    total = 0.0
    for index, observation in enumerate(series.observations, start=1):
        total += observation.value
        mean = total / index
        points.append(cache.Observation(observation.date, observation.value - mean))
    return _Series.from_observations(points)


# --- Cache-lesende Ausweise -------------------------------------------------


@dataclass(frozen=True)
class _Series:
    """Eine sortierte Cache-Serie mit schnellem Zugriff auf den letzten Wert ≤ Stichtag."""

    observations: tuple[cache.Observation, ...]
    dates: tuple[date, ...]
    values: tuple[float, ...]
    by_date: Mapping[date, float]

    @classmethod
    def from_observations(cls, observations: Iterable[cache.Observation]) -> _Series:
        ordered = tuple(sorted(observations, key=lambda observation: observation.date))
        return cls(
            observations=ordered,
            dates=tuple(observation.date for observation in ordered),
            values=tuple(observation.value for observation in ordered),
            by_date={observation.date: observation.value for observation in ordered},
        )

    def at_or_before(self, target: date) -> cache.Observation | None:
        index = bisect_right(self.dates, target) - 1
        if index < 0:
            return None
        return self.observations[index]


@dataclass(frozen=True)
class _CountryData:
    """Alle Indikator-Serien eines Landes plus abgeleitete Reihen und Zusatz-Serien."""

    series: Mapping[str, _Series]
    gap: _Series | None
    derived: Mapping[str, _Series]
    aux: Mapping[str, _Series]


def _load_series(cache_dir: Path, series_id: str, as_of: date) -> _Series:
    observations = [
        observation
        for observation in cache.read_series_csv(cache.series_path(cache_dir, series_id))
        if observation.date <= as_of
    ]
    return _Series.from_observations(observations)


def _ratio_series(numerator: _Series, denominator: _Series) -> _Series:
    points: list[cache.Observation] = []
    for observation in numerator.observations:
        base = denominator.by_date.get(observation.date)
        if base is None or base == 0.0:
            continue
        points.append(cache.Observation(observation.date, observation.value / base * 100.0))
    return _Series.from_observations(points)


def _load_country(cache_dir: Path, country: str, as_of: date) -> _CountryData:
    configured = config.COUNTRY_SERIES[country]
    series: dict[str, _Series] = {}
    for key, series_ids in configured.items():
        if not series_ids:
            continue
        if key == config.KEY_MARGIN_DEBT and len(series_ids) == 2:
            numerator = _load_series(cache_dir, series_ids[0], as_of)
            denominator = _load_series(cache_dir, series_ids[1], as_of)
            series[key] = _ratio_series(numerator, denominator)
        else:
            series[key] = _load_series(cache_dir, series_ids[0], as_of)

    gap: _Series | None = None
    credit = series.get(config.KEY_CREDIT_GAP)
    if credit is not None and credit.observations:
        gaps = one_sided_hp_gap(credit.values)
        gap_points = [
            cache.Observation(observation.date, gap_value)
            for observation, gap_value in zip(credit.observations, gaps, strict=True)
            if gap_value is not None
        ]
        gap = _Series.from_observations(gap_points)
    derived: dict[str, _Series] = {}
    if gap is not None:
        derived[config.KEY_CREDIT_GAP] = gap
    property_prices = series.get(config.KEY_HOUSE_PRICE_GAP)
    if property_prices is not None and property_prices.observations:
        property_gaps = one_sided_hp_gap(
            property_prices.values,
            lam=config.HP_FILTER_LAMBDA_PROPERTY,
        )
        gap_points_property = [
            cache.Observation(observation.date, gap_value)
            for observation, gap_value in zip(
                property_prices.observations, property_gaps, strict=True
            )
            if gap_value is not None
        ]
        derived[config.KEY_HOUSE_PRICE_GAP] = _Series.from_observations(gap_points_property)
    dsr = series.get(config.KEY_BIS_DSR)
    if dsr is not None and dsr.observations:
        derived[config.KEY_BIS_DSR] = _expanding_mean_deviation(dsr)
    aux_ids: list[str] = []
    for key in configured:
        aux_ids.extend(config.COUNTRY_AUX_SERIES.get(key, ()))
    aux = {
        series_id: _load_series(cache_dir, series_id, as_of) for series_id in dict.fromkeys(aux_ids)
    }
    return _CountryData(series=series, gap=gap, derived=derived, aux=aux)


def _growth_change(series: _Series | None, latest: cache.Observation, years: int) -> float | None:
    if series is None:
        return None
    try:
        target = latest.date.replace(year=latest.date.year - years)
    except ValueError:  # 29. Februar
        target = date(latest.date.year - years, 3, 1)
    base = series.by_date.get(target)
    if base is None:
        return None
    return latest.value - base


def _read_debt_growth(key: str, series: _Series | None, as_of: date) -> IndicatorReading:
    latest = series.at_or_before(as_of) if series is not None else None
    if latest is None:
        return _reading(key, available=False, signal=False, note_de="nicht verfügbar")
    change_3y = _growth_change(series, latest, 3)
    change_5y = _growth_change(series, latest, 5)
    available = change_3y is not None or change_5y is not None
    if not available:
        return _reading(
            key,
            available=False,
            signal=False,
            value=latest.value,
            note_de="nicht verfügbar (zu kurze Historie)",
        )
    return _reading(
        key,
        available=True,
        signal=is_growth_signal(change_3y, change_5y),
        value=latest.value,
        change_3y=change_3y,
        change_5y=change_5y,
    )


def _readings_at(data: _CountryData, country: str, as_of: date) -> tuple[IndicatorReading, ...]:
    configured = config.COUNTRY_SERIES[country]
    readings: list[IndicatorReading] = []
    for spec in config.INDICATOR_SPECS:
        if not configured.get(spec.key):
            readings.append(
                _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
            )
            continue

        if spec.key == config.KEY_CREDIT_GAP:
            gap = data.gap.at_or_before(as_of) if data.gap is not None else None
            if gap is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_gap_signal(gap.value),
                        value=gap.value,
                    )
                )
        elif spec.key in (config.KEY_HOUSEHOLD_DEBT, config.KEY_CORPORATE_DEBT):
            readings.append(_read_debt_growth(spec.key, data.series.get(spec.key), as_of))
        elif spec.key == config.KEY_DEBT_SERVICE:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_dsr_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key == config.KEY_MARGIN_DEBT:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_margin_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key == config.KEY_YIELD_CURVE:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_yield_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key == config.KEY_BANK_FAILURES:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                flagged = is_bank_failure_event(latest.value)
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=flagged,
                        value=latest.value,
                        note_de="Umverteilung im Gang" if flagged else None,
                    )
                )
        elif spec.key == config.KEY_BANK_INDEX:
            series = data.series[spec.key]
            latest = series.at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                window_start = as_of - timedelta(days=365)
                window_values = [
                    observation.value
                    for observation in series.observations
                    if window_start <= observation.date <= as_of
                ]
                peak = max(window_values) if window_values else latest.value
                drawdown = (peak - latest.value) / peak * 100.0 if peak > 0.0 else 0.0
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_bank_index_signal(drawdown),
                        value=latest.value,
                        detail_de=f"Rückgang {_format_de(drawdown, 1)} % vom 12-Monats-Hoch",
                    )
                )
        elif spec.key == config.KEY_GOV_INTEREST:
            readings.append(_read_gov_interest(data, as_of))
        elif spec.key == config.KEY_HOUSE_PRICE_GAP:
            series = data.derived.get(config.KEY_HOUSE_PRICE_GAP)
            latest = series.at_or_before(as_of) if series is not None else None
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_house_price_gap_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key == config.KEY_BIS_DSR:
            series = data.derived.get(config.KEY_BIS_DSR)
            latest = series.at_or_before(as_of) if series is not None else None
            raw_series = data.series.get(spec.key)
            raw_latest = raw_series.at_or_before(as_of) if raw_series is not None else None
            raw_observations = (
                [observation.value for observation in raw_series.observations]
                if raw_series is not None
                else []
            )
            if latest is None or raw_latest is None or not raw_observations:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                mean = sum(raw_observations) / len(raw_observations)
                note = f"DSR {_format_de(raw_latest.value, 1)} % · Mittel {_format_de(mean, 1)} %"
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_bis_dsr_signal(latest.value),
                        value=latest.value,
                        note_de=note,
                    )
                )
        elif spec.key == config.KEY_SLOOS_CI:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_sloos_ci_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key == config.KEY_YIELD_10Y2Y:
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                readings.append(
                    _reading(
                        spec.key,
                        available=True,
                        signal=is_yield_2y_signal(latest.value),
                        value=latest.value,
                    )
                )
        elif spec.key in (
            config.KEY_CREDIT_CARD_DELINQUENCY,
            config.KEY_BUSINESS_DELINQUENCY,
            config.KEY_BAA_SPREAD,
        ):
            latest = data.series[spec.key].at_or_before(as_of)
            if latest is None:
                readings.append(
                    _reading(spec.key, available=False, signal=False, note_de="nicht verfügbar")
                )
            else:
                if spec.key == config.KEY_CREDIT_CARD_DELINQUENCY:
                    signal = is_credit_card_delinquency_signal(latest.value)
                elif spec.key == config.KEY_BUSINESS_DELINQUENCY:
                    signal = is_business_delinquency_signal(latest.value)
                else:
                    signal = is_baa_spread_signal(latest.value)
                readings.append(
                    _reading(spec.key, available=True, signal=signal, value=latest.value)
                )
        else:  # pragma: no cover - config und Ausweis sind absichtlich deckungsgleich
            raise AssertionError(f"unbekannter Indikator {spec.key}")
    return tuple(readings)


def _consecutive_months(observations: Sequence[cache.Observation], count: int) -> bool:
    """True, wenn die letzten ``count`` Beobachtungen Monat für Monat aufeinanderfolgen."""

    if len(observations) < count:
        return False
    tail = observations[-count:]
    return all(
        (later.date.year - earlier.date.year) * 12 + (later.date.month - earlier.date.month) == 1
        for earlier, later in zip(tail, tail[1:], strict=False)
    )


def _format_de(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def _read_gov_interest(data: _CountryData, as_of: date) -> IndicatorReading:
    """Staatszinslast: Summe der letzten 12 Monats-Zinsausgaben plus Einordnung."""

    interest = data.series.get(config.KEY_GOV_INTEREST)
    observations = (
        [observation for observation in interest.observations if observation.date <= as_of]
        if interest is not None
        else []
    )
    if not _consecutive_months(observations, config.GOV_INTEREST_TRAILING_MONTHS):
        return _reading(
            config.KEY_GOV_INTEREST,
            available=False,
            signal=False,
            note_de="nicht verfügbar (unvollständige Monatsreihe)",
        )
    total = sum(
        observation.value for observation in observations[-config.GOV_INTEREST_TRAILING_MONTHS :]
    )
    details: list[str] = []
    gdp_share: float | None = None
    debt = data.aux.get(config.TREASURY_DEBT_PUBLIC_SERIES_ID)
    latest_debt = debt.at_or_before(as_of) if debt is not None else None
    if latest_debt is not None and latest_debt.value > 0.0:
        details.append(f"effektiver Zins {_format_de(total / latest_debt.value * 100.0, 2)} %")
    gdp = data.aux.get("GDP")
    latest_gdp = gdp.at_or_before(as_of) if gdp is not None else None
    if latest_gdp is not None and latest_gdp.value > 0.0:
        gdp_share = total / latest_gdp.value * 100.0
        details.append(f"{_format_de(gdp_share, 1)} % des BIP")
    if gdp_share is None:
        details.append("Anteil am BIP nicht verfügbar")
    return _reading(
        config.KEY_GOV_INTEREST,
        available=True,
        signal=is_gov_interest_gdp_signal(gdp_share) if gdp_share is not None else False,
        value=round(total, 6),
        detail_de=" · ".join(details) if details else None,
    )


def _history_start(data: _CountryData) -> date | None:
    starts: list[date] = []
    for key, series in data.series.items():
        spec = config.INDICATOR_BY_KEY[key]
        if spec.family == config.FAMILY_DEBT and series.observations:
            starts.append(series.observations[0].date)
    return min(starts) if starts else None


def _month_ends(start: date, end: date) -> list[date]:
    points: list[date] = []
    year, month = start.year, start.month
    while True:
        day = calendar.monthrange(year, month)[1]
        month_end = date(year, month, day)
        if month_end > end:
            break
        points.append(month_end)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    if end >= start and (not points or points[-1] != end):
        points.append(end)
    return points


@dataclass(frozen=True)
class CountryHistory:
    """Aktueller Ausweis eines Landes und seine monatliche SDI-Historie."""

    country: str
    as_of: date
    current: tuple[IndicatorReading, ...]
    monthly: tuple[tuple[date, tuple[IndicatorReading, ...]], ...]


def country_history(cache_dir: Path, country: str, as_of: date) -> CountryHistory:
    """Alle Indikatoren eines Landes zum Stichtag plus monatliche Ausweise davor."""

    data = _load_country(cache_dir, country, as_of)
    current = _readings_at(data, country, as_of)
    start = _history_start(data)
    monthly: list[tuple[date, tuple[IndicatorReading, ...]]] = []
    if start is not None and start <= as_of:
        for point in _month_ends(start, as_of):
            monthly.append((point, _readings_at(data, country, point)))
    return CountryHistory(
        country=country,
        as_of=as_of,
        current=current,
        monthly=tuple(monthly),
    )


__all__ = [
    "CountryHistory",
    "IndicatorReading",
    "country_history",
    "is_bank_failure_event",
    "is_bis_dsr_signal",
    "is_dsr_signal",
    "is_gap_signal",
    "is_growth_signal",
    "is_house_price_gap_signal",
    "is_margin_signal",
    "is_sloos_ci_signal",
    "is_yield_2y_signal",
    "is_yield_signal",
    "one_sided_hp_gap",
]
