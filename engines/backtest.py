"""Backtest-Engine (design.md D-06, D-11, § 6): Crash-Window, Episoden, Kennzahlen.

Reine Funktion über (Preis-Historien, Signal-Historien, Krisen-Config, Stichtag):
die Engine misst, sie kalibriert nie (OQ-003). Ein Crash-Window entsteht aus dem
ersten Schlusskurs, der ≥ 20 % unter dem laufenden Höchststand notiert und
höchstens 12 Monate nach diesem Höchststand liegt (OQ-002); das Window endet am
Episodentief innerhalb der dokumentierten Krisenspanne. Abweichungen vom
Config-Anker und Nicht-Qualifikationen werden gemeldet, nie still korrigiert
(FR-013).

Signale sind Monatswerte; aufeinanderfolgende Signalmonate kollabieren zu einer
Episode. Ein Treffer ist eine Episode, die 3 bis 24 Monate vor einem
Window-Beginn beginnt (D-49); die Lead Time ist der Monatsabstand. Episoden ohne
gültigen Treffer sind Fehlalarme. Nicht prüfbare Krisen
(keine Schulden-/Kredit-Basis am Window-Beginn, C-003/FR-030) stehen als eigene
Zeile und zählen nicht in den Recall (D-11); exogene Schocks zählen nicht in den
Thesen-Backtest, Recall oder Precision (D-49). Composite-Signal ist SDI ≥ 50.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from core import cache, config

COMPOSITE_KEY = "sdi"
COMPOSITE_TITLE_DE = "SDI-Composite"
COMPOSITE_FAMILY = "Composite"


def month_of(day: date) -> date:
    """Erster Tag des Monats, in dem ``day`` liegt (Monatsraster)."""

    return date(day.year, day.month, 1)


def add_months(month: date, count: int) -> date:
    """Das Monatsraster um ``count`` Monate verschieben (nur Jahr/Monat zählen)."""

    index = month.year * 12 + (month.month - 1) + count
    return date(index // 12, index % 12 + 1, 1)


def month_distance(later: date, earlier: date) -> int:
    """Monatsabstand ``later - earlier``; positiv, wenn ``later`` später liegt."""

    return (later.year - earlier.year) * 12 + (later.month - earlier.month)


def _percent_de(value: float) -> str:
    """Prozentwert mit deutschem Dezimalkomma (Anzeige-Texte)."""

    return f"{value:.1f}".replace(".", ",")


@dataclass(frozen=True)
class Episode:
    """Eine Episode aus konsekutiven Signalmonaten (Monatserster)."""

    start: date
    end: date
    months: int


def collapse_episodes(signal_months: Sequence[date]) -> tuple[Episode, ...]:
    """Konsekutive Signalmonate zu je einer Episode zusammenfassen."""

    months = sorted({month_of(day) for day in signal_months})
    if not months:
        return ()
    episodes: list[Episode] = []
    start = previous = months[0]
    for current in months[1:]:
        if month_distance(current, previous) == 1:
            previous = current
            continue
        episodes.append(Episode(start, previous, month_distance(previous, start) + 1))
        start = previous = current
    episodes.append(Episode(start, previous, month_distance(previous, start) + 1))
    return tuple(episodes)


@dataclass(frozen=True)
class SignalHistory:
    """Eine Signal-Historie: Signalmonate plus Verfügbarkeitsspanne.

    Die Monatswerte kommen aus der Indikatoren-/SDI-Schicht; diese Engine wertet
    nur aus, ob ein Monat signalisiert. ``available_from``/``available_until``
    markieren die Abdeckung: liegt der Window-Beginn außerhalb, ist die Krise für
    diese Reihe nicht prüfbar und zählt nicht in ihren Recall-Nenner (D-11).
    """

    key: str
    title_de: str
    family: str
    signal_months: tuple[date, ...]
    available_from: date
    available_until: date
    is_composite: bool = False

    def covers(self, month: date) -> bool:
        """True, wenn die Reihe den Monat abdeckt (Verfügbarkeitsspanne)."""

        point = month_of(month)
        return month_of(self.available_from) <= point <= month_of(self.available_until)


def composite_history(
    observations: Sequence[cache.Observation],
    *,
    available_from: date,
    available_until: date,
) -> SignalHistory:
    """SDI-Composite als Signalreihe: ein Monat signalisiert bei SDI ≥ 50 (D-11)."""

    months = tuple(
        observation.date
        for observation in observations
        if observation.value >= config.SDI_COMPOSITE_SIGNAL_THRESHOLD
    )
    return SignalHistory(
        key=COMPOSITE_KEY,
        title_de=COMPOSITE_TITLE_DE,
        family=COMPOSITE_FAMILY,
        signal_months=months,
        available_from=available_from,
        available_until=available_until,
        is_composite=True,
    )


@dataclass(frozen=True)
class CrashWindow:
    """Das abgeleitete Crash-Window einer Krise samt Ankerabgleich (D-06)."""

    crisis_key: str
    crisis_title_de: str
    index_id: str
    anchor_start: date
    anchor_end: date
    crisis_note_de: str | None
    qualifies: bool
    start: date | None = None
    end: date | None = None
    peak_date: date | None = None
    peak_value: float | None = None
    trough_value: float | None = None
    deviation_de: str | None = None
    note_de: str | None = None
    exogenous_shock: bool = False


def _max_drawdown(points: Sequence[cache.Observation]) -> float:
    """Größter prozentualer Drawdown vom laufenden Höchststand."""

    peak = points[0].value
    worst = 0.0
    for observation in points:
        if observation.value > peak:
            peak = observation.value
        if peak > 0.0:
            worst = max(worst, (peak - observation.value) / peak * 100.0)
    return worst


def derive_crash_window(
    crisis: config.Crisis,
    prices: Sequence[cache.Observation],
    as_of: date,
) -> CrashWindow:
    """Das Crash-Window einer Krise aus den Kursen ableiten und Anker abgleichen."""

    search_start = add_months(month_of(crisis.anchor_start), -config.CRASH_DRAWDOWN_MONTHS)
    search_end = min(crisis.anchor_end, as_of)
    ordered = sorted(
        (observation for observation in prices if observation.date <= as_of),
        key=lambda observation: observation.date,
    )
    candidates = [
        observation for observation in ordered if search_start <= observation.date <= search_end
    ]
    if not candidates:
        return CrashWindow(
            crisis_key=crisis.key,
            crisis_title_de=crisis.title_de,
            index_id=crisis.index_id,
            anchor_start=crisis.anchor_start,
            anchor_end=crisis.anchor_end,
            crisis_note_de=crisis.note_de,
            qualifies=False,
            note_de=f"keine Kursdaten für {crisis.index_id} im Anker-Zeitraum",
            exogenous_shock=crisis.exogenous_shock,
        )

    peak = candidates[0]
    breach: cache.Observation | None = None
    threshold = 1.0 - config.CRASH_DRAWDOWN_PERCENT / 100.0
    for observation in candidates:
        if observation.value > peak.value:
            peak = observation
            continue
        if observation.date == peak.date:
            continue
        within_months = (
            month_distance(month_of(observation.date), month_of(peak.date))
            <= config.CRASH_DRAWDOWN_MONTHS
        )
        if observation.value <= peak.value * threshold and within_months:
            breach = observation
            break

    if breach is None:
        return CrashWindow(
            crisis_key=crisis.key,
            crisis_title_de=crisis.title_de,
            index_id=crisis.index_id,
            anchor_start=crisis.anchor_start,
            anchor_end=crisis.anchor_end,
            crisis_note_de=crisis.note_de,
            qualifies=False,
            peak_date=peak.date,
            peak_value=peak.value,
            note_de=(
                "kein Drawdown ≥ 20 % binnen 12 Monaten "
                f"(maximal {_percent_de(_max_drawdown(candidates))} %)"
            ),
            exogenous_shock=crisis.exogenous_shock,
        )

    trough = min(
        (observation for observation in candidates if observation.date >= breach.date),
        key=lambda observation: (observation.value, observation.date),
    )
    deviations: list[str] = []
    if month_of(breach.date) != month_of(crisis.anchor_start):
        deviations.append(
            f"Window-Beginn {breach.date.isoformat()} statt Anker {crisis.anchor_start.isoformat()}"
        )
    if month_of(trough.date) != month_of(crisis.anchor_end):
        deviations.append(
            f"Window-Ende {trough.date.isoformat()} statt Anker {crisis.anchor_end.isoformat()}"
        )
    deviation_de = "Anker-Abweichung: " + "; ".join(deviations) if deviations else None
    note_de = (
        "Stichtag vor Anker-Ende; Window ggf. unvollständig" if as_of < crisis.anchor_end else None
    )
    return CrashWindow(
        crisis_key=crisis.key,
        crisis_title_de=crisis.title_de,
        index_id=crisis.index_id,
        anchor_start=crisis.anchor_start,
        anchor_end=crisis.anchor_end,
        crisis_note_de=crisis.note_de,
        qualifies=True,
        start=breach.date,
        end=trough.date,
        peak_date=peak.date,
        peak_value=peak.value,
        trough_value=trough.value,
        deviation_de=deviation_de,
        note_de=note_de,
        exogenous_shock=crisis.exogenous_shock,
    )


@dataclass(frozen=True)
class Hit:
    """Ein Treffer: Episode, zugehörige Krise und Lead Time in Monaten (FR-014)."""

    crisis_key: str
    episode: Episode
    lead_months: int


@dataclass(frozen=True)
class SignalMetrics:
    """Kennzahlen einer Signalreihe (FR-015)."""

    key: str
    title_de: str
    family: str
    episodes: tuple[Episode, ...]
    hits: tuple[Hit, ...]
    false_alarms: tuple[Episode, ...]
    omissions: tuple[str, ...]
    checkable_crises: tuple[str, ...]
    precision: float | None
    recall: float | None


def _has_debt_basis(signals: Sequence[SignalHistory], month: date) -> bool:
    """Mindestabdeckung: mindestens ein Schulden-/Kreditindikator (FR-030/FR-012)."""

    return any(
        (history.family == config.FAMILY_DEBT or history.is_composite) and history.covers(month)
        for history in signals
    )


def evaluate_signals(
    history: SignalHistory,
    windows: Sequence[CrashWindow],
    *,
    checkable_crises: Sequence[str],
) -> SignalMetrics:
    """Episoden, Treffer, Fehlalarme, Auslassungen und Kennzahlen einer Reihe."""

    qualifying: list[tuple[CrashWindow, date]] = []
    for window in windows:
        if window.qualifies and window.start is not None:
            qualifying.append((window, window.start))
    qualifying.sort(key=lambda item: item[1])
    checkable = set(checkable_crises)
    row_checkable = tuple(
        window.crisis_key
        for window, window_start in qualifying
        if window.crisis_key in checkable and history.covers(window_start)
    )
    eligible_keys = set(row_checkable)
    eligible = [
        (window, window_start)
        for window, window_start in qualifying
        if window.crisis_key in eligible_keys
    ]
    episodes = collapse_episodes(history.signal_months)

    hits: list[Hit] = []
    false_alarms: list[Episode] = []
    for episode in episodes:
        match: tuple[CrashWindow, date] | None = None
        for window, window_start in eligible:
            distance = month_distance(month_of(window_start), episode.start)
            if config.MIN_LEAD_MONTHS <= distance <= config.SIGNAL_WINDOW_MONTHS:
                match = (window, window_start)
                break
        if match is None:
            false_alarms.append(episode)
        else:
            hits.append(
                Hit(
                    crisis_key=match[0].crisis_key,
                    episode=episode,
                    lead_months=month_distance(month_of(match[1]), episode.start),
                )
            )

    hit_crises = {hit.crisis_key for hit in hits}
    omissions = tuple(key for key in row_checkable if key not in hit_crises)
    precision = len(hits) / len(episodes) if episodes else None
    recall = (
        len(hit_crises.intersection(row_checkable)) / len(row_checkable) if row_checkable else None
    )
    return SignalMetrics(
        key=history.key,
        title_de=history.title_de,
        family=history.family,
        episodes=episodes,
        hits=tuple(hits),
        false_alarms=tuple(false_alarms),
        omissions=omissions,
        checkable_crises=row_checkable,
        precision=precision,
        recall=recall,
    )


@dataclass(frozen=True)
class NonCheckable:
    """Eine qualifizierende, aber für die These nicht prüfbare Krise (C-003, D-11)."""

    crisis_key: str
    crisis_title_de: str
    window_start: date
    available_indicators: tuple[str, ...]
    note_de: str


@dataclass(frozen=True)
class FalseAlarm:
    """Ein Fehlalarm mit Indikator und Zeitraum (FR-015)."""

    indicator_key: str
    indicator_title_de: str
    episode: Episode


@dataclass(frozen=True)
class Omission:
    """Eine Auslassung: prüfbare Krise ohne vorausgehendes Signal (FR-015)."""

    indicator_key: str
    indicator_title_de: str
    crisis_key: str


@dataclass(frozen=True)
class BacktestReport:
    """Der vollständige Backtest-Bericht (FR-013–FR-015)."""

    as_of: date
    windows: tuple[CrashWindow, ...]
    signals: tuple[SignalMetrics, ...]
    composite: SignalMetrics | None
    checkable_crises: tuple[str, ...]
    non_checkable: tuple[NonCheckable, ...]
    non_qualifying: tuple[CrashWindow, ...]
    false_alarms: tuple[FalseAlarm, ...]
    omissions: tuple[Omission, ...]
    overall_precision: float | None
    overall_recall: float | None
    summary_de: str
    limitations: tuple[str, ...]

    def window(self, crisis_key: str) -> CrashWindow:
        """Die Window-Zeile einer Krise (auch wenn sie nicht qualifiziert)."""

        for window in self.windows:
            if window.crisis_key == crisis_key:
                return window
        raise KeyError(crisis_key)

    def signal(self, key: str) -> SignalMetrics:
        """Die Kennzahlen-Zeile einer Signalreihe oder des Composites."""

        for row in self.signals:
            if row.key == key:
                return row
        if self.composite is not None and self.composite.key == key:
            return self.composite
        raise KeyError(key)


def _verdict(recall: float | None, precision: float | None) -> str:
    """Ungeschönte Gesamtbewertung ohne kalibrierte Prozent-Schwellen.

    Nur die Extreme sind festgelegt: keine einzige erkannte Krise widerlegt die
    These; erst lückenlose Erkennung ohne jeden Fehlalarm stärkt sie. Jede
    Auslassung oder jeder Fehlalarm schwächt sie ab.
    """

    if recall is None or precision is None:
        return "nicht bewertbar"
    if recall == 0.0:
        return "widerlegt"
    if recall == 1.0 and precision == 1.0:
        return "gestärkt"
    return "abgeschwächt"


def _exogenous_limitation(active: Sequence[config.Crisis]) -> str | None:
    """Limitationstext der exogenen Schocks, aus den Krisen-Flags abgeleitet.

    Nur tatsächlich aktive Schocks erscheinen; ein Zusatztext kommt aus dem
    ``note_de`` der jeweiligen Krise (design.md § 6.7), nie aus der Engine.
    """

    shocks = tuple(crisis for crisis in active if crisis.exogenous_shock)
    if not shocks:
        return None
    years = "/".join(str(crisis.anchor_start.year) for crisis in shocks)
    text = f"{years}: exogene Schocks"
    for crisis in shocks:
        if crisis.note_de:
            text += f"; {crisis.anchor_start.year} trägt den Zusatz {crisis.note_de}"
    return text + "."


def _limitations(active: Sequence[config.Crisis]) -> tuple[str, ...]:
    """Die festen Einschränkungen des Berichts (design.md § 6.7)."""

    limitations = [
        "C-002: Der Credit-to-GDP-Gap ist lokal nach BIS-Methodik berechnet.",
        (
            "C-003: Die Indikatorabdeckung ist vor 1990 reduziert; nicht prüfbare "
            "Krisen stehen als eigene Zeile und zählen nicht in den Recall."
        ),
        (
            "C-006: Der Backtest läuft auf revidierten Endständen, nicht auf "
            "Echtzeitdaten — die Prognosekraft kann überschätzt sein."
        ),
        "C-007: Der Margin-Debt-Proxy ist grob (Z.1-Receivables).",
        "C-005: Marktdaten sind nachträglich bereinigt; Historientiefe variiert.",
    ]
    exogenous = _exogenous_limitation(active)
    if exogenous is not None:
        limitations.append(exogenous)
    return tuple(limitations)


def run_backtest(
    prices: Mapping[str, Sequence[cache.Observation]],
    signals: Sequence[SignalHistory],
    *,
    as_of: date,
    crises: Sequence[config.Crisis] | None = None,
    include_2022: bool | None = None,
) -> BacktestReport:
    """Den Backtest über alle aktiven Krisen und Signalreihen rechnen."""

    active = tuple(crises) if crises is not None else config.active_crises(include_2022)
    active = tuple(crisis for crisis in active if crisis.anchor_start <= as_of)
    windows = tuple(
        derive_crash_window(crisis, prices.get(crisis.index_id, ()), as_of) for crisis in active
    )
    qualifying: list[tuple[CrashWindow, date]] = []
    for window in windows:
        if window.qualifies and window.start is not None and not window.exogenous_shock:
            qualifying.append((window, window.start))
    qualifying.sort(key=lambda item: item[1])
    checkable_crises = tuple(
        window.crisis_key
        for window, window_start in qualifying
        if _has_debt_basis(signals, window_start)
    )
    checkable = set(checkable_crises)

    indicator_rows = tuple(
        evaluate_signals(history, windows, checkable_crises=checkable_crises)
        for history in signals
        if not history.is_composite
    )
    composite_source = next((history for history in signals if history.is_composite), None)
    composite = (
        evaluate_signals(composite_source, windows, checkable_crises=checkable_crises)
        if composite_source is not None
        else None
    )
    all_rows: tuple[SignalMetrics, ...] = (
        (*indicator_rows, composite) if composite is not None else indicator_rows
    )

    non_checkable = tuple(
        NonCheckable(
            crisis_key=window.crisis_key,
            crisis_title_de=window.crisis_title_de,
            window_start=window_start,
            available_indicators=tuple(
                history.key for history in signals if history.covers(window_start)
            ),
            note_de=(
                "keine Schulden-/Kredit-Basis am Window-Beginn (C-003/FR-030) — "
                "nicht prüfbar, nicht im Recall"
            ),
        )
        for window, window_start in qualifying
        if window.crisis_key not in checkable
    )
    non_qualifying = tuple(window for window in windows if not window.qualifies)
    false_alarms = tuple(
        FalseAlarm(
            indicator_key=row.key,
            indicator_title_de=row.title_de,
            episode=episode,
        )
        for row in all_rows
        for episode in row.false_alarms
    )
    omissions = tuple(
        Omission(
            indicator_key=row.key,
            indicator_title_de=row.title_de,
            crisis_key=crisis_key,
        )
        for row in all_rows
        for crisis_key in row.omissions
    )

    total_episodes = sum(len(row.episodes) for row in indicator_rows)
    total_hits = sum(len(row.hits) for row in indicator_rows)
    overall_precision = total_hits / total_episodes if total_episodes else None
    recalled = {
        hit.crisis_key for row in indicator_rows for hit in row.hits if hit.crisis_key in checkable
    }
    overall_recall = len(recalled) / len(checkable_crises) if checkable_crises else None

    if overall_recall is None or overall_precision is None:
        summary_de = (
            "Keine prüfbare Krise mit Signal — die These ist mit dieser Datenlage nicht bewertbar."
        )
    else:
        summary_de = (
            f"Von {len(checkable_crises)} prüfbaren Krisen hatten {len(recalled)} ein "
            f"vorausgehendes Signal; {total_hits} von {total_episodes} Signal-Episoden "
            f"waren Treffer, {total_episodes - total_hits} Fehlalarme. Die These ist "
            f"damit {_verdict(overall_recall, overall_precision)}."
        )

    return BacktestReport(
        as_of=as_of,
        windows=windows,
        signals=indicator_rows,
        composite=composite,
        checkable_crises=checkable_crises,
        non_checkable=non_checkable,
        non_qualifying=non_qualifying,
        false_alarms=false_alarms,
        omissions=omissions,
        overall_precision=overall_precision,
        overall_recall=overall_recall,
        summary_de=summary_de,
        limitations=_limitations(active),
    )


__all__ = [
    "BacktestReport",
    "CrashWindow",
    "Episode",
    "FalseAlarm",
    "Hit",
    "NonCheckable",
    "Omission",
    "SignalHistory",
    "SignalMetrics",
    "add_months",
    "collapse_episodes",
    "composite_history",
    "derive_crash_window",
    "evaluate_signals",
    "month_distance",
    "month_of",
    "run_backtest",
]
