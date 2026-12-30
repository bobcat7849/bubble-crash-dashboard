"""Source-Ladder (design.md D-04): frisch → stale → fehlend.

Eine Seam für alle Quellen: jeder Fehler des Fetchers (Transport, Parser, unerwartete
Ausnahme) degradiert zur nächsten Rung statt den Lauf abzubrechen (NFR-004). Eine als
fehlend ausgewiesene Serie erscheint in der Lückenliste mit Serienkennung und Zeitraum
(FR-004). Nur wenn keine einzige Quelle etwas liefert, ist der Lauf ein Totalausfall —
das entscheidet der Einstiegspunkt (D-04).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from core import (
    cache,
    config,
    fetch_alpha,
    fetch_bis,
    fetch_fred,
    fetch_market,
    fetch_sec,
    fetch_treasury,
)

FRESH = "fresh"
STALE = "stale"
MISSING = "missing"
MISSING_TEXT = "nicht verfügbar"
NO_CACHE_ENTRY = "kein Cache-Eintrag"

LadderFetcher = Callable[[], cache.FetchedSeries]
Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Gap:
    """Eine als Lücke ausgewiesene Serie mit betroffenem Zeitraum (FR-004, NFR-004)."""

    series_id: str
    period_start: date
    period_end: date
    reason: str

    def line(self) -> str:
        return (
            f"{self.series_id}: {MISSING_TEXT} "
            f"({self.period_start.isoformat()}..{self.period_end.isoformat()}: {self.reason})"
        )


@dataclass(frozen=True)
class SeriesReport:
    """Was die Ladder für eine Serie in diesem Lauf tat, samt ``meta.json``-Eintrag."""

    series_id: str
    status: str
    observation_date: date | None
    note_de: str | None
    entry: dict[str, object]


@dataclass(frozen=True)
class FetchReport:
    """Das Ergebnis eines Abruf-Laufs über alle konfigurierten Serien."""

    series: tuple[SeriesReport, ...]
    mode: str

    def get(self, series_id: str) -> SeriesReport:
        for report in self.series:
            if report.series_id == series_id:
                return report
        raise KeyError(series_id)

    @property
    def gaps(self) -> tuple[Gap, ...]:
        gaps: list[Gap] = []
        for report in self.series:
            if report.status != MISSING:
                continue
            span = report.entry.get("span")
            start, end = _span_dates(span)
            reason = report.entry.get("error")
            gaps.append(Gap(report.series_id, start, end, str(reason) if reason else MISSING_TEXT))
        return tuple(gaps)

    @property
    def all_missing(self) -> bool:
        """True, wenn keine einzige Quelle eine Serie geliefert oder erhalten hat."""

        return all(report.status == MISSING for report in self.series)


def _span_dates(span: object) -> tuple[date, date]:
    if isinstance(span, Mapping):
        start = span.get("start")
        end = span.get("end")
        if isinstance(start, str) and isinstance(end, str):
            return date.fromisoformat(start), date.fromisoformat(end)
    raise ValueError(f"meta.json-Eintrag ohne gültigen Span: {span!r}")


def gaps_from_cache(
    cache_dir: Path,
    series: Iterable[config.Series],
    as_of: date,
    *,
    firms: Sequence[config.BasketFirm] = (),
) -> tuple[Gap, ...]:
    """Lücke für jede konfigurierte Serie, die im Cache fehlt (Offline-Stub, TC-2.1).

    Für SEC-Korb-Firmen ohne jede Firmen-CSV ist die Lücke eine Firmen-Level-Lücke
    (D-16-Rung, TC-10.1); fehlen nur einzelne Größen, wird die Größe gemeldet.
    """

    gaps = [
        Gap(item.id, item.start, as_of, NO_CACHE_ENTRY)
        for item in series
        if not cache.has_series(cache_dir, item.id)
    ]
    for firm in firms:
        metric_ids = [config.ai_series_id(firm, metric) for metric in config.AI_METRICS]
        if not any(cache.has_series(cache_dir, series_id) for series_id in metric_ids):
            gaps.append(Gap(firm.name, firm.start, as_of, NO_CACHE_ENTRY))
            continue
        for series_id in metric_ids:
            if not cache.has_series(cache_dir, series_id):
                gaps.append(Gap(series_id, firm.start, as_of, NO_CACHE_ENTRY))
    return tuple(gaps)


def _failure_label(error: Exception) -> str:
    return f"{error.__class__.__name__}: {error}"


def run_source_ladder(
    cache_dir: Path,
    *,
    series: config.Series,
    as_of: date,
    fetcher: LadderFetcher,
    mode: str,
    now: Clock = _utc_now,
) -> SeriesReport:
    """D-04 auf eine Serie anwenden: frisch schreiben, sonst stale, sonst fehlend.

    Ein frischer Abruf ohne Beobachtungen zählt als Fehler; eine vorhandene Cache-Serie
    bleibt dabei unangetastet und wird ``stale`` mit Datum und Fehlertext. Ohne
    Cache-Serie wird die Serie ``missing`` und die Lücke nennt den angeforderten Zeitraum
    (``series.start``..``as_of``) plus Fehlertext.
    """

    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache.series_path(cache_dir, series.id)
    previous = cache.read_series_csv(path)
    previous_entry = cache.read_series_entries(cache_dir).get(series.id, {})
    fetched_at = now().isoformat(timespec="seconds")

    failure: Exception | None = None
    fetched: cache.FetchedSeries | None = None
    try:
        fetched = fetcher()
    except Exception as error:  # noqa: BLE001 - die Ladder-Seam muss jede Quellen-Ausnahme absorbieren
        failure = error

    observations: list[cache.Observation] = list(fetched.observations) if fetched else []
    if fetched is not None and not observations:
        failure = fetch_fred.SourceUnavailable("keine Beobachtungen")

    if observations:
        assert fetched is not None
        cache.write_series_csv(path, observations)
        newest = observations[-1].date
        entry = cache.series_entry(
            series_id=series.id,
            title=series.title,
            source=fetched.source,
            url=fetched.url,
            mode=fetched.mode,
            status=FRESH,
            fetched_at=fetched_at,
            period_start=observations[0].date,
            period_end=newest,
            file_name=path.name,
        )
        return SeriesReport(series.id, FRESH, newest, None, entry)

    if previous:
        newest = previous[-1].date
        note = f"Quelle seit {newest.isoformat()} nicht aktualisiert"
        if failure is not None:
            note = f"{note} ({_failure_label(failure)})"
        entry = cache.series_entry(
            series_id=series.id,
            title=series.title,
            source=_previous_source(previous_entry, series, mode),
            url=_previous_url(previous_entry, series, mode),
            mode=_previous_mode(previous_entry, mode),
            status=STALE,
            fetched_at=fetched_at,
            period_start=previous[0].date,
            period_end=newest,
            file_name=path.name,
            note_de=note,
            error=_failure_label(failure) if failure is not None else None,
        )
        return SeriesReport(series.id, STALE, newest, note, entry)

    note = f"Quelle nicht verfügbar ({_failure_label(failure)})" if failure else None
    entry = cache.series_entry(
        series_id=series.id,
        title=series.title,
        source=_default_source(series),
        url=_default_url(series, mode),
        mode=mode,
        status=MISSING,
        fetched_at=fetched_at,
        period_start=series.start,
        period_end=as_of,
        file_name=None,
        note_de=note,
        error=_failure_label(failure) if failure is not None else None,
    )
    return SeriesReport(series.id, MISSING, None, note, entry)


def _default_source(series: config.Series) -> str:
    if series.source == config.YAHOO:
        return config.SOURCE_YAHOO
    if series.source == config.TREASURY:
        return config.SOURCE_TREASURY
    if series.source == config.BIS:
        return config.SOURCE_BIS
    return config.SOURCE_FRED_REST


def _default_url(series: config.Series, mode: str) -> str:
    if series.source == config.YAHOO:
        return config.YAHOO_CHART_BASE
    if series.source == config.TREASURY:
        return config.TREASURY_API_BASE
    if series.source == config.BIS:
        return fetch_bis.bis_series_url(series.id)
    if mode == config.MODE_KEYED:
        return config.FRED_API_BASE
    return config.FRED_GRAPHG_CSV_URL


def _previous_url(
    previous_entry: Mapping[str, object],
    series: config.Series,
    mode: str,
) -> str:
    url = previous_entry.get("url")
    if isinstance(url, str) and url:
        return url
    return _default_url(series, mode)


def _previous_source(
    previous_entry: Mapping[str, object],
    series: config.Series,
    mode: str,
) -> str:
    source = previous_entry.get("source")
    if isinstance(source, str) and source:
        return source
    if series.source == config.FRED:
        return config.SOURCE_FRED_REST if mode == config.MODE_KEYED else config.SOURCE_FRED_KEYLESS
    if series.source == config.TREASURY:
        return config.SOURCE_TREASURY
    if series.source == config.BIS:
        return config.SOURCE_BIS
    return _default_source(series)


def _previous_mode(previous_entry: Mapping[str, object], mode: str) -> str:
    previous_mode = previous_entry.get("mode")
    return previous_mode if isinstance(previous_mode, str) and previous_mode else mode


def refresh_cache(
    cache_dir: Path,
    as_of: date,
    *,
    series: Sequence[config.Series] | None = None,
    basket: Sequence[config.BasketFirm] | None = None,
    environ: Mapping[str, str] | None = None,
    fred_transport: fetch_fred.Transport = fetch_fred.http_get,
    market_transport: fetch_fred.Transport = fetch_market.chart_http_get,
    stooq_transport: fetch_fred.Transport = fetch_market.stooq_http_get,
    sec_transport: fetch_fred.Transport = fetch_sec.sec_http_get,
    alpha_transport: fetch_fred.Transport = fetch_fred.http_get,
    treasury_transport: fetch_fred.Transport = fetch_fred.http_get,
    bis_transport: fetch_fred.Transport = fetch_fred.http_get,
    timeout: float = config.FETCH_TIMEOUT_SECONDS,
    sleep: fetch_fred.Sleep = time.sleep,
    now: Clock = _utc_now,
) -> FetchReport:
    """Alle konfigurierten Serien durch die Ladder schicken und ``meta.json`` einmal schreiben.

    Ohne ``FRED_API_KEY`` (auch als leerer String) läuft der Lauf keyless; der Modus
    steht danach je Serie und als Lauf-Stempel in ``meta.json`` (D-02, TC-5.6).
    Der SEC-Korb läuft nur beim vollen Kaltlauf (oder explizit über ``basket``) —
    Aufrufer mit eigener Serienliste berühren SEC nicht (Anfrage-Budget, TC-10.2).
    Ist SEC EDGAR nicht verfügbar und ``ALPHA_VANTAGE_API_KEY`` gesetzt, versucht
    die Ladder Alpha Vantage als Fallback für die vier Korb-Größen (D-16, FR-028).
    """

    configured = config.SERIES if series is None else series
    if basket is not None:
        configured_firms = basket
    elif series is None:
        configured_firms = config.AI_BASKET
    else:
        configured_firms = ()
    fred_api_key = fetch_fred.load_api_key(environ)
    alpha_api_key = fetch_alpha.load_api_key(environ)
    mode = (
        config.MODE_KEYED
        if fred_api_key is not None or alpha_api_key is not None
        else config.MODE_KEYLESS
    )

    reports: list[SeriesReport] = []
    for item in configured:
        if item.source == config.FRED:
            fetcher: LadderFetcher = _fred_fetcher(
                item,
                fred_api_key,
                fred_transport=fred_transport,
                timeout=timeout,
                sleep=sleep,
            )
            item_mode = config.MODE_KEYED if fred_api_key is not None else config.MODE_KEYLESS
        elif item.source == config.TREASURY:
            fetcher = _treasury_fetcher(
                item,
                as_of,
                treasury_transport=treasury_transport,
                timeout=timeout,
            )
            item_mode = config.MODE_KEYLESS
        elif item.source == config.BIS:
            fetcher = _bis_fetcher(
                item,
                bis_transport=bis_transport,
                timeout=timeout,
            )
            item_mode = config.MODE_KEYLESS
        else:
            fetcher = _market_fetcher(
                item,
                as_of,
                market_transport=market_transport,
                stooq_transport=stooq_transport,
                timeout=timeout,
            )
            item_mode = config.MODE_KEYLESS
        reports.append(
            run_source_ladder(
                cache_dir,
                series=item,
                as_of=as_of,
                fetcher=fetcher,
                mode=item_mode,
                now=now,
            )
        )
    for firm in configured_firms:
        sec_reports = run_sec_firm_ladder(
            cache_dir,
            firm=firm,
            as_of=as_of,
            fetcher=lambda firm=firm: fetch_sec.fetch_firm_metrics(
                firm,
                transport=sec_transport,
                timeout=timeout,
            ),
            now=now,
        )
        if alpha_api_key is None or any(report.status == FRESH for report in sec_reports):
            reports.extend(sec_reports)
            continue
        try:
            alpha_reports = _run_alpha_firm_reports(
                cache_dir,
                firm=firm,
                as_of=as_of,
                fetcher=lambda firm=firm: fetch_alpha.fetch_firm_metrics(
                    firm,
                    alpha_api_key,
                    transport=alpha_transport,
                    timeout=timeout,
                    sleep=sleep,
                ),
                now=now,
            )
        except Exception:  # noqa: BLE001 - Fallback-Fehler lässt SEC-Bericht stehen
            alpha_reports = None
        reports.extend(alpha_reports if alpha_reports is not None else sec_reports)

    cache.write_meta(
        cache_dir,
        {report.series_id: report.entry for report in reports},
        mode=mode,
        as_of=as_of,
        fetched_at=now().isoformat(timespec="seconds"),
    )
    return FetchReport(tuple(reports), mode)


def run_sec_firm_ladder(
    cache_dir: Path,
    *,
    firm: config.BasketFirm,
    as_of: date,
    fetcher: Callable[[], Mapping[str, Sequence[cache.Observation]]],
    now: Clock = _utc_now,
) -> tuple[SeriesReport, ...]:
    """D-16-Firmen-Rung: ein companyfacts-Fehler degradiert zur Firmen-Lücke (D-04).

    Bei Erfolg entsteht je Größe eine Cache-Serie (fehlender Tag → ``missing`` je
    Firma×Größe, ohne Firmen-Lücke). Bei vorhandenem Cache bleiben die CSVs
    unangetastet und werden ``stale``; ohne Cache gibt es genau eine Firmen-Lücke.
    """

    cache_dir.mkdir(parents=True, exist_ok=True)
    fetched_at = now().isoformat(timespec="seconds")
    url = fetch_sec.companyfacts_url(firm.cik)
    failure: Exception | None = None
    metrics: Mapping[str, Sequence[cache.Observation]] | None = None
    try:
        metrics = fetcher()
    except Exception as error:  # noqa: BLE001 - die Ladder-Seam absorbiert jede Quellen-Ausnahme
        failure = error

    if failure is not None or metrics is None:
        label = _failure_label(failure) if failure is not None else "keine Beobachtungen"
        previous_entries = cache.read_series_entries(cache_dir)
        stale_reports: list[SeriesReport] = []
        for metric in config.AI_METRICS:
            series_id = config.ai_series_id(firm, metric)
            if not cache.has_series(cache_dir, series_id):
                continue
            path = cache.series_path(cache_dir, series_id)
            previous = cache.read_series_csv(path)
            if not previous:
                continue
            newest = previous[-1].date
            note = f"Quelle seit {newest.isoformat()} nicht aktualisiert ({label})"
            title = f"{firm.name}: {config.AI_METRIC_TITLES_DE[metric]}"
            previous_entry = previous_entries.get(series_id, {})
            previous_source = previous_entry.get("source")
            previous_url = previous_entry.get("url")
            previous_mode = previous_entry.get("mode")
            entry = cache.series_entry(
                series_id=series_id,
                title=title,
                source=(
                    str(previous_source)
                    if isinstance(previous_source, str) and previous_source
                    else config.SOURCE_SEC
                ),
                url=str(previous_url) if isinstance(previous_url, str) and previous_url else url,
                mode=(
                    str(previous_mode)
                    if isinstance(previous_mode, str) and previous_mode
                    else config.MODE_KEYLESS
                ),
                status=STALE,
                fetched_at=fetched_at,
                period_start=previous[0].date,
                period_end=newest,
                file_name=path.name,
                note_de=note,
                error=label,
            )
            stale_reports.append(SeriesReport(series_id, STALE, newest, note, entry))
        if stale_reports:
            return tuple(stale_reports)

        note = f"Quelle nicht verfügbar ({label})"
        firm_entry = cache.series_entry(
            series_id=firm.name,
            title=f"SEC EDGAR companyfacts {firm.name}",
            source=config.SOURCE_SEC,
            url=url,
            mode=config.MODE_KEYLESS,
            status=MISSING,
            fetched_at=fetched_at,
            period_start=firm.start,
            period_end=as_of,
            file_name=None,
            note_de=note,
            error=label,
        )
        return (SeriesReport(firm.name, MISSING, None, note, firm_entry),)

    reports: list[SeriesReport] = []
    for metric in config.AI_METRICS:
        series_id = config.ai_series_id(firm, metric)
        title = f"{firm.name}: {config.AI_METRIC_TITLES_DE[metric]}"
        observations = sorted(metrics.get(metric, ()), key=lambda observation: observation.date)
        path = cache.series_path(cache_dir, series_id)
        if observations:
            cache.write_series_csv(path, observations)
            newest = observations[-1].date
            entry = cache.series_entry(
                series_id=series_id,
                title=title,
                source=config.SOURCE_SEC,
                url=url,
                mode=config.MODE_KEYLESS,
                status=FRESH,
                fetched_at=fetched_at,
                period_start=observations[0].date,
                period_end=newest,
                file_name=path.name,
            )
            reports.append(SeriesReport(series_id, FRESH, newest, None, entry))
        else:
            note = f"{config.AI_METRIC_TITLES_DE[metric]}: nicht verfügbar (Tag fehlt)"
            entry = cache.series_entry(
                series_id=series_id,
                title=title,
                source=config.SOURCE_SEC,
                url=url,
                mode=config.MODE_KEYLESS,
                status=MISSING,
                fetched_at=fetched_at,
                period_start=firm.start,
                period_end=as_of,
                file_name=None,
                note_de=note,
                error="Tag nicht verfügbar",
            )
            reports.append(SeriesReport(series_id, MISSING, None, note, entry))
    return tuple(reports)


def _run_alpha_firm_reports(
    cache_dir: Path,
    *,
    firm: config.BasketFirm,
    as_of: date,
    fetcher: Callable[[], Mapping[str, Sequence[cache.Observation]]],
    now: Clock = _utc_now,
) -> tuple[SeriesReport, ...] | None:
    """Alpha-Vantage-Fallback je Korb-Firma; ``None`` heißt: nichts Verwertbares."""

    metrics = fetcher()
    if not any(metrics.get(metric) for metric in config.AI_METRICS):
        return None
    fetched_at = now().isoformat(timespec="seconds")
    reports: list[SeriesReport] = []
    for metric in config.AI_METRICS:
        series_id = config.ai_series_id(firm, metric)
        title = f"{firm.name}: {config.AI_METRIC_TITLES_DE[metric]}"
        function = (
            config.ALPHA_VANTAGE_CASH_FLOW_FUNCTION
            if metric in (config.METRIC_CAPEX, config.METRIC_OCF)
            else config.ALPHA_VANTAGE_BALANCE_SHEET_FUNCTION
        )
        url = fetch_alpha.public_url(function, firm.ticker)
        observations = sorted(metrics.get(metric, ()), key=lambda observation: observation.date)
        path = cache.series_path(cache_dir, series_id)
        if observations:
            cache.write_series_csv(path, observations)
            newest = observations[-1].date
            entry = cache.series_entry(
                series_id=series_id,
                title=title,
                source=config.SOURCE_ALPHA_VANTAGE,
                url=url,
                mode=config.MODE_KEYED,
                status=FRESH,
                fetched_at=fetched_at,
                period_start=observations[0].date,
                period_end=newest,
                file_name=path.name,
            )
            reports.append(SeriesReport(series_id, FRESH, newest, None, entry))
        else:
            note = (
                f"{config.AI_METRIC_TITLES_DE[metric]}: nicht verfügbar "
                "(Feld fehlt bei Alpha Vantage)"
            )
            entry = cache.series_entry(
                series_id=series_id,
                title=title,
                source=config.SOURCE_ALPHA_VANTAGE,
                url=url,
                mode=config.MODE_KEYED,
                status=MISSING,
                fetched_at=fetched_at,
                period_start=firm.start,
                period_end=as_of,
                file_name=None,
                note_de=note,
                error="Feld nicht verfügbar",
            )
            reports.append(SeriesReport(series_id, MISSING, None, note, entry))
    return tuple(reports)


def _fred_fetcher(
    series: config.Series,
    api_key: str | None,
    *,
    fred_transport: fetch_fred.Transport,
    timeout: float,
    sleep: fetch_fred.Sleep,
) -> LadderFetcher:
    def fetcher() -> cache.FetchedSeries:
        return fetch_fred.fetch_fred_series(
            series.id,
            api_key,
            start=series.start,
            transport=fred_transport,
            timeout=timeout,
            sleep=sleep,
        )

    return fetcher


def _treasury_fetcher(
    series: config.Series,
    as_of: date,
    *,
    treasury_transport: fetch_fred.Transport,
    timeout: float,
) -> LadderFetcher:
    def fetcher() -> cache.FetchedSeries:
        return fetch_treasury.fetch_treasury_series(
            series.id,
            as_of=as_of,
            transport=treasury_transport,
            timeout=timeout,
        )

    return fetcher


def _bis_fetcher(
    series: config.Series,
    *,
    bis_transport: fetch_fred.Transport,
    timeout: float,
) -> LadderFetcher:
    def fetcher() -> cache.FetchedSeries:
        return fetch_bis.fetch_bis_series(
            series.id,
            transport=bis_transport,
            timeout=timeout,
        )

    return fetcher


def _market_fetcher(
    series: config.Series,
    as_of: date,
    *,
    market_transport: fetch_fred.Transport,
    stooq_transport: fetch_fred.Transport,
    timeout: float,
) -> LadderFetcher:
    def fetcher() -> cache.FetchedSeries:
        return fetch_market.fetch_market_series(
            series,
            period2=as_of,
            transport=market_transport,
            stooq_transport=stooq_transport,
            timeout=timeout,
        )

    return fetcher


__all__ = [
    "FRESH",
    "MISSING",
    "MISSING_TEXT",
    "NO_CACHE_ENTRY",
    "STALE",
    "FetchReport",
    "Gap",
    "SeriesReport",
    "gaps_from_cache",
    "refresh_cache",
    "run_sec_firm_ladder",
    "run_source_ladder",
]
