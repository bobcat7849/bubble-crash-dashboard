"""Konfigurierte Datenreihen, Abruf- und Methodik-Konstanten (design.md § 3, § 5, § 8).

Jede Konstante, die die Methodik-Seite oder den Abruf steuert, lebt hier: Serien mit
ihrer dokumentierten Verfügbarkeitsgrenze, die Endpunkte, die Retry-Regel der
keyless-Degrad-Stufe, die gepinnten Markt-Spans sowie die thesenfesten SDI-Gewichte,
absoluten Literatur-Schwellen, Gefahrenstufen, die Länder-Indikator-Zuordnung
(#1.3, OQ-003/OQ-004) und die Referenzkrisen samt Backtest-Konstanten (#1.4,
OQ-002/OQ-007).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FRED = "fred"
YAHOO = "yahoo"
TREASURY = "treasury"
BIS = "bis"
BIS_DSR_SERIES_ID = "Q.US.P"


@dataclass(frozen=True)
class Series:
    """Eine konfigurierte Datenreihe mit Quelle, Anzeigetitel und Zeitraum-Anfang.

    ``start`` ist der Beginn des angeforderten Zeitraums (design.md § 3
    „verfügbar ab"); FRED bekommt ihn als ``observation_start``, die Yahoo-Chart-API
    als ``period1``. ``stooq_symbol`` trägt das Fallback-Symbol der Marktdaten.
    """

    id: str
    source: str
    title: str
    start: date
    stooq_symbol: str | None = None


# FRED-Serien (design.md § 3, D-02). Einheiten und Spannen sind am 2026-12-13 live
# verifiziert (#1.6): die Credit-Gap-Reihe ist die %-BIP-Variante, TDSP beginnt
# 2005-Q1 statt 1980, die Yahoo-Symbole antworten primär.
SERIES: tuple[Series, ...] = (
    Series(
        "QUSPAM770A",
        FRED,
        "Kreditquote privater nichtfinanzieller Sektor USA (BIS, adjusted, % BIP)",
        date(1945, 10, 1),
    ),
    Series(
        "GDP",
        FRED,
        "Bruttoinlandsprodukt USA (nominal, Mrd. USD)",
        date(1947, 1, 1),
    ),
    Series(
        "QUSHAM770A",
        FRED,
        "Haushaltsschuldenquote USA (BIS, adjusted, % BIP)",
        date(1945, 10, 1),
    ),
    Series(
        "QUSNAM770A",
        FRED,
        "Unternehmensschuldenquote USA (BIS, adjusted, % BIP)",
        date(1945, 10, 1),
    ),
    # Fed-DSR-Release beginnt 2005-Q1 (live 2026-12-13); ältere Vintages nur in ALFRED.
    Series("TDSP", FRED, "Debt-Service-Ratio der Haushalte, USA", date(2005, 1, 1)),
    Series(
        "BOGZ1FL663067003Q",
        FRED,
        "Margin Debt (Brokers' Margin Receivables), USA",
        date(1945, 10, 1),
    ),
    Series(
        "NCBEILQ027S",
        FRED,
        "Marktkapitalisierung der Aktienmärkte, USA",
        date(1945, 10, 1),
    ),
    Series("BNKTTLA641N", FRED, "US-Bankausfälle je Jahr (FDIC)", date(1934, 1, 1)),
    Series("T10Y3M", FRED, "Zinsdifferenz 10 Jahre minus 3 Monate, USA", date(1982, 4, 1)),
    Series("T10Y2Y", FRED, "Zinsdifferenz 10 Jahre minus 2 Jahre, USA", date(1976, 6, 1)),
    Series(
        "QUSR628BIS",
        FRED,
        "Realer Hauspreisindex USA (BIS, CPI-deflationiert)",
        date(1970, 1, 1),
    ),
    Series(
        "DRTSCILM",
        FRED,
        "SLOOS: Nettoanteil Banken mit gestrafften C&I-Kreditstandards (große/mittlere Firmen)",
        date(1990, 4, 1),
    ),
    Series(
        BIS_DSR_SERIES_ID,
        BIS,
        "BIS-Debt-Service-Ratio privater nichtfinanzieller Sektor USA",
        date(1999, 1, 1),
    ),
    Series(
        "^GSPC",
        YAHOO,
        "S&P 500 (Referenzindex)",
        date(1969, 1, 1),
        stooq_symbol="^spx",
    ),
    Series(
        "^IXIC",
        YAHOO,
        "NASDAQ Composite (Referenzindex)",
        date(1971, 2, 5),
        stooq_symbol="^ndq",
    ),
    # FR-029/D-17: Bankindex als reine Beobachtung; Yahoo primär, Stooq bewusst nicht
    # konfiguriert (ehrlicher „kein Symbol"-Ausweis statt schlechtem Fallback).
    # Live-Alternative: KBE (SPDR S&P Bank ETF, ETF-Proxy) ab 2005-11-15 verifiziert.
    Series(
        "^BKX",
        YAHOO,
        "Bankindex (^BKX)",
        date(1993, 2, 22),
    ),
)

# FR-029: ICE-BofA-OAS-Kreditspreads über die bestehende FRED-Ladder (D-16).
# ICE liefert FRED seit 2026-04 nur noch rollierend ~3 Jahre — Start-Pin 2023-12-01.
SERIES += (
    Series(
        "BAMLC0A0CM",
        FRED,
        "Kreditspread US-Unternehmensanleihen gesamt (ICE BofA OAS, %)",
        date(2023, 12, 1),
    ),
    Series(
        "BAMLC0A4CBBB",
        FRED,
        "Kreditspread US-Unternehmensanleihen BBB (ICE BofA OAS, %)",
        date(2023, 12, 1),
    ),
    Series(
        "BAMLH0A0HYM2",
        FRED,
        "Kreditspread US-High-Yield-Anleihen (ICE BofA OAS, %)",
        date(2023, 12, 1),
    ),
)

# FR-028–FR-030/FR-029 (design.md D-18): Kreditstress und Staatszinslast als reine
# Beobachtungsreihen — FB-004: keyless über FRED bzw. Treasury Fiscal Data API.
TREASURY_INTEREST_SERIES_ID = "TREASURY_INTEREST"
TREASURY_DEBT_SERIES_ID = "TREASURY_DEBT"
TREASURY_DEBT_PUBLIC_SERIES_ID = "TREASURY_DEBT_PUBLIC"
SERIES += (
    Series(
        "DRCCLACBS",
        FRED,
        "Delinquenzrate Kreditkarten, alle US-Banken (%, Fed)",
        date(1991, 1, 1),
    ),
    Series(
        "DRBLACBS",
        FRED,
        "Delinquenzrate Unternehmenskredite, alle US-Banken (%, Fed)",
        date(1987, 1, 1),
    ),
    Series(
        "BAA10Y",
        FRED,
        "Kreditspread Baa-Unternehmensanleihen minus 10-Jahres-Treasury (pp)",
        date(1986, 1, 2),
    ),
    # Treasury-Serien: der Abruf holt rollierend ~14 Monate (Zinsausgaben) bzw.
    # 45 Tage (Schuldenstand) bis as_of; start ist die Fenster-Untergrenze des
    # Lücken-Ausweises (12-Monats-Summe braucht 12 Monate, design.md D-18).
    Series(
        TREASURY_INTEREST_SERIES_ID,
        TREASURY,
        "US-Zinsausgaben je Monat (Mrd. USD, Treasury Fiscal Data)",
        date(2025, 1, 1),
    ),
    Series(
        TREASURY_DEBT_SERIES_ID,
        TREASURY,
        "US-Gesamtschuldenstand (Mrd. USD, Treasury Fiscal Data)",
        date(2025, 1, 1),
    ),
    Series(
        TREASURY_DEBT_PUBLIC_SERIES_ID,
        TREASURY,
        "Öffentlich gehaltener Bundesschuldenstand (Mrd. USD, Treasury Fiscal Data)",
        date(2025, 1, 1),
    ),
)

SERIES_BY_ID: dict[str, Series] = {series.id: series for series in SERIES}

# --- Indikatoren und SDI (design.md § 5, D-07–D-09; OQ-003/OQ-004-Antworten) ---

# Credit-to-GDP-Gap: einseitiger HP-Filter, λ = 1600 (Quartal), Warm-up 40 Quartale (D-07).
HP_FILTER_LAMBDA = 1600.0
HP_FILTER_WARMUP_QUARTERS = 40
# Hauspreis-Gap: BIS-Methodik mit λ = 400 000 (D-51).
HP_FILTER_LAMBDA_PROPERTY = 400000.0

# Absolute Literatur-Schwellen, hier final gepinnt (TC-4.10, D-09). Keine Kalibrierung.
GAP_SIGNAL_THRESHOLD_PP = 10.0  # BIS-Frühwarn-Referenz
DEBT_GROWTH_3Y_THRESHOLD_PP = 10.0  # Boom-Screen-Größenordnung der BIS-Gap-Skala
DEBT_GROWTH_5Y_THRESHOLD_PP = 15.0  # Boom-Screen-Größenordnung der BIS-Gap-Skala
DSR_SIGNAL_THRESHOLD_PERCENT = 14.0  # Niveau vor 2008 (Fed-DSR-Release)
MARGIN_SIGNAL_THRESHOLD_PERCENT = 2.0  # Boom-Bereiche 2000/2007 (Z.1-Serie)
YIELD_INVERSION_THRESHOLD_PP = 0.0
BANK_FAILURE_EVENT_THRESHOLD_PER_YEAR = 10  # > 10/Jahr = „Umverteilung im Gang" (D-10)
BANK_INDEX_DRAWDOWN_THRESHOLD_PERCENT = 20.0
CREDIT_CARD_DELINQUENCY_THRESHOLD_PERCENT = 3.0
BUSINESS_DELINQUENCY_THRESHOLD_PERCENT = 2.0
BAA_SPREAD_THRESHOLD_PP = 2.0
OAS_TOTAL_THRESHOLD_PP = 1.5
OAS_BBB_THRESHOLD_PP = 2.0
OAS_HIGH_YIELD_THRESHOLD_PP = 5.0
AI_GAP_THRESHOLD_USD = 0.0
AI_NET_DEBT_GROWTH_THRESHOLD_PERCENT = 10.0
AI_EMISSIONS_THRESHOLD_USD = 0.0
AI_DEALS_RECENT_MONTHS = 12
GOV_INTEREST_GDP_THRESHOLD_PERCENT = 3.0
HOUSE_PRICE_GAP_SIGNAL_THRESHOLD_PERCENT = 11.0  # BIS-Frühwarn-Referenz (D-51)
SLOOS_CI_STRENGTHENING_THRESHOLD_PP = 20.0  # IMF WP/08/161 (D-51)
BIS_DSR_DEVIATION_THRESHOLD_PP = 1.4  # BIS Quarterly Review 2018 (D-51)

# Thesenfeste SDI-Gewichte (OQ-003, D-08). Die Schulden-/Kreditfamilie trägt immer 0,80;
# die Yield Curve ist reines Bestätigungs-Overlay mit 0,20 und wird nie hochskaliert.
FAMILY_DEBT = "Schulden/Kredit"
FAMILY_CONFIRMATION = "Bestätigung"
FAMILY_OBSERVATION = "Beobachtung"
SDI_DEBT_FAMILY_WEIGHT = 0.80
SDI_CONFIRMATION_WEIGHT = 0.20

KEY_CREDIT_GAP = "credit_gap"
KEY_HOUSEHOLD_DEBT = "household_debt"
KEY_CORPORATE_DEBT = "corporate_debt"
KEY_DEBT_SERVICE = "debt_service"
KEY_MARGIN_DEBT = "margin_debt"
KEY_YIELD_CURVE = "yield_curve"
KEY_BANK_FAILURES = "bank_failures"
KEY_BANK_INDEX = "bank_index"
KEY_CREDIT_CARD_DELINQUENCY = "credit_card_delinquency"
KEY_BUSINESS_DELINQUENCY = "business_delinquency"
KEY_BAA_SPREAD = "baa_spread"
KEY_GOV_INTEREST = "gov_interest"
KEY_HOUSE_PRICE_GAP = "house_price_gap"
KEY_SLOOS_CI = "sloos_ci"
KEY_BIS_DSR = "bis_dsr"
KEY_YIELD_10Y2Y = "yield_10y2y"


@dataclass(frozen=True)
class IndicatorSpec:
    """Ein Methodik-Indikator: Gewicht, Familie, Schwelle und Herkunft (design.md § 5)."""

    key: str
    title_de: str
    family: str
    weight: float
    threshold_de: str
    source_de: str
    unit_de: str = ""
    value_decimals: int = 1
    has_signal_threshold: bool = True


INDICATOR_SPECS: tuple[IndicatorSpec, ...] = (
    IndicatorSpec(
        KEY_CREDIT_GAP,
        "Credit-to-GDP-Gap",
        FAMILY_DEBT,
        0.30,
        "> 10 pp",
        "BIS-Frühwarn-Referenz (design.md § 5, D-09)",
        unit_de="pp",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_HOUSEHOLD_DEBT,
        "Haushaltsschuldenquote (3 J/5 J)",
        FAMILY_DEBT,
        0.15,
        "3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp",
        "Boom-Screen-Größenordnung der BIS-Gap-Skala (design.md § 5, D-09)",
        unit_de="% des BIP",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_CORPORATE_DEBT,
        "Unternehmensschuldenquote (3 J/5 J)",
        FAMILY_DEBT,
        0.15,
        "3-J-Anstieg > 10 pp oder 5-J-Anstieg > 15 pp",
        "Boom-Screen-Größenordnung der BIS-Gap-Skala (design.md § 5, D-09)",
        unit_de="% des BIP",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_DEBT_SERVICE,
        "Debt-Service-Ratio",
        FAMILY_DEBT,
        0.10,
        "> 14 %",
        "Fed-DSR-Release; Niveau vor 2008 (design.md § 5, D-09)",
        unit_de="%",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_MARGIN_DEBT,
        "Margin Debt / Marktkapitalisierung",
        FAMILY_DEBT,
        0.10,
        "> 2,0 %",
        "Z.1-Serie; Boom-Bereiche 2000/2007 (design.md § 5, D-09)",
        unit_de="%",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_YIELD_CURVE,
        "Yield Curve (10y−3m)",
        FAMILY_CONFIRMATION,
        0.20,
        "≤ 0 pp (Inversion)",
        "Konvention; nur bestätigend (design.md § 5, FR-030)",
        unit_de="pp",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_BANK_FAILURES,
        "Bankausfälle USA (Beobachtung)",
        FAMILY_OBSERVATION,
        0.00,
        '> 10/Jahr = „Umverteilung im Gang"',
        "FDIC via FRED; beobachten statt warnen (design.md § 5, D-10)",
        unit_de="/Jahr",
        value_decimals=0,
    ),
    IndicatorSpec(
        KEY_BANK_INDEX,
        "Bankindex (^BKX)",
        FAMILY_OBSERVATION,
        0.00,
        "Rückgang ≥ 20 % vom 12-Monats-Höchststand",
        "Yahoo Finance Chart API; KBW Bank Index (design.md D-17, FR-029)",
        unit_de="Punkte",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_CREDIT_CARD_DELINQUENCY,
        "Kreditkarten-Delinquenzrate (Beobachtung)",
        FAMILY_OBSERVATION,
        0.00,
        "> 3,0 %",
        "FRED (Fed, DRCCLACBS); Beobachtung (design.md D-18, FR-029)",
        unit_de="%",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_BUSINESS_DELINQUENCY,
        "Unternehmenskredit-Delinquenzrate (Beobachtung)",
        FAMILY_OBSERVATION,
        0.00,
        "> 2,0 %",
        "FRED (Fed, DRBLACBS); Beobachtung (design.md D-18, FR-029)",
        unit_de="%",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_BAA_SPREAD,
        "Kreditspread Baa (Langzeitserie, Beobachtung)",
        FAMILY_OBSERVATION,
        0.00,
        "> 2,0 pp",
        "FRED (Moody's Baa minus 10-Jahres-Treasury, BAA10Y); Beobachtung (design.md D-18, FR-029)",
        unit_de="pp",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_GOV_INTEREST,
        "Staatszinslast 12 Monate (Beobachtung)",
        FAMILY_OBSERVATION,
        0.00,
        "> 3,0 % des BIP",
        "U.S. Treasury Fiscal Data (keyless); Zinsausgaben 12M, Anteil BIP und "
        "effektiver Zins in der Notiz (design.md D-18, FR-028–FR-030)",
        unit_de="Mrd. USD",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_HOUSE_PRICE_GAP,
        "Realer Hauspreis-Gap (BIS)",
        FAMILY_OBSERVATION,
        0.00,
        "> 11 %",
        "BIS via FRED (QUSR628BIS); einseitiger HP-Filter (design.md D-51)",
        unit_de="%",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_SLOOS_CI,
        "SLOOS-Kreditstandards C&I (große/mittlere Firmen)",
        FAMILY_OBSERVATION,
        0.00,
        "> 20 pp Netto-Straffung",
        "FRED (SLOOS, DRTSCILM; design.md D-51)",
        unit_de="pp",
        value_decimals=1,
    ),
    IndicatorSpec(
        KEY_BIS_DSR,
        "BIS-Debt-Service-Ratio (Abweichung vom Mittel)",
        FAMILY_OBSERVATION,
        0.00,
        "> 1,4 pp über langfristigem Mittel",
        "BIS Data Portal (Q.US.P; design.md D-51)",
        unit_de="pp",
        value_decimals=2,
    ),
    IndicatorSpec(
        KEY_YIELD_10Y2Y,
        "Zinsdifferenz 10y−2y (Robustheitscheck)",
        FAMILY_OBSERVATION,
        0.00,
        "≤ 0 pp (Inversion)",
        "FRED (T10Y2Y); Robustheitscheck (design.md D-51)",
        unit_de="pp",
        value_decimals=2,
    ),
)

INDICATOR_BY_KEY: dict[str, IndicatorSpec] = {spec.key: spec for spec in INDICATOR_SPECS}

# Gefahrenstufen [0,25) grün, [25,50) gelb, [50,75) orange, [75,100] rot (design.md § 5).
STAGE_GREEN = "grün"
STAGE_YELLOW = "gelb"
STAGE_ORANGE = "orange"
STAGE_RED = "rot"
STAGE_ORDER: tuple[str, ...] = (STAGE_GREEN, STAGE_YELLOW, STAGE_ORANGE, STAGE_RED)
# Obere Kanten der ersten drei Stufen (exklusiv); die vierte Stufe ist nach oben offen.
# Die Methodik-Seite rendert dieselben Grenzen (#1.5, D-14).
STAGE_BOUNDS: tuple[float, ...] = (25.0, 50.0, 75.0)

# Indikator-Serien je Land (design.md § 3, § 5); leere Tupel = „nicht verfügbar".
# Scope laut Anforderungsänderung 2026-12-13: nur USA (OQ-006 resolved).
COUNTRY_SERIES: dict[str, dict[str, tuple[str, ...]]] = {
    "USA": {
        KEY_CREDIT_GAP: ("QUSPAM770A",),
        KEY_HOUSEHOLD_DEBT: ("QUSHAM770A",),
        KEY_CORPORATE_DEBT: ("QUSNAM770A",),
        KEY_DEBT_SERVICE: ("TDSP",),
        KEY_MARGIN_DEBT: ("BOGZ1FL663067003Q", "NCBEILQ027S"),
        KEY_YIELD_CURVE: ("T10Y3M",),
        KEY_BANK_FAILURES: ("BNKTTLA641N",),
        KEY_BANK_INDEX: ("^BKX",),
        KEY_CREDIT_CARD_DELINQUENCY: ("DRCCLACBS",),
        KEY_BUSINESS_DELINQUENCY: ("DRBLACBS",),
        KEY_BAA_SPREAD: ("BAA10Y",),
        KEY_GOV_INTEREST: (TREASURY_INTEREST_SERIES_ID,),
        KEY_HOUSE_PRICE_GAP: ("QUSR628BIS",),
        KEY_SLOOS_CI: ("DRTSCILM",),
        KEY_BIS_DSR: (BIS_DSR_SERIES_ID,),
        KEY_YIELD_10Y2Y: ("T10Y2Y",),
    },
}
COUNTRIES: tuple[str, ...] = tuple(COUNTRY_SERIES)
# Zusatz-Serien für abgeleitete Ausweise (nicht selbst Indikator): Staatszinslast
# braucht Schuldenstand (effektiver Zins) und nominales BIP (Anteil am BIP).
COUNTRY_AUX_SERIES: dict[str, tuple[str, ...]] = {
    KEY_GOV_INTEREST: (TREASURY_DEBT_PUBLIC_SERIES_ID, "GDP"),
}
GOV_INTEREST_TRAILING_MONTHS = 12

# --- Referenzkrisen und Backtest (design.md D-06, D-11, § 6; OQ-002/OQ-007) --

# Crash-Window: Drawdown ≥ 20 % innerhalb von 12 Monaten (OQ-002).
CRASH_DRAWDOWN_PERCENT = 20.0
CRASH_DRAWDOWN_MONTHS = 12
# Treffer nur bei Signal-Episode 3 bis 24 Monate vor Window-Beginn (D-49).
SIGNAL_WINDOW_MONTHS = 24
MIN_LEAD_MONTHS = 3
# Composite-Signal für den Backtest: SDI ≥ 50 (design.md § 5, D-11).
SDI_COMPOSITE_SIGNAL_THRESHOLD = 50.0
# OQ-007 resolved 2026-12-29: 2022 ist standardmäßig aus (D-49).
INCLUDE_2022 = False
OPTIONAL_FLAG_2022 = "include_2022"


@dataclass(frozen=True)
class Crisis:
    """Eine dokumentierte Referenzkrise mit Anker-Zeitraum und Referenzindex (FR-013).

    ``anchor_start``/``anchor_end`` sind die belegte Krisenspanne. Die Engine
    leitet daraus das tatsächliche Crash-Window ab und meldet Abweichungen, nie
    eine stille Korrektur (design.md § 6.1). ``optional_flag`` bindet die Krise an
    ein Config-Flag; 2022 hängt an ``include_2022`` (OQ-007). ``exogenous_shock``
    markiert exogene Schocks ohne Schuldenereignis im Sinne der These; der
    Falsifikationsbericht leitet daraus seinen Limitationstext ab (design.md § 6.7).
    """

    key: str
    title_de: str
    index_id: str
    anchor_start: date
    anchor_end: date
    note_de: str | None = None
    optional_flag: str | None = None
    exogenous_shock: bool = False


CRISES: tuple[Crisis, ...] = (
    Crisis(
        "1987",
        "Oktoberkrach 1987",
        "^GSPC",
        date(1987, 10, 19),
        date(1987, 12, 4),
    ),
    Crisis(
        "dotcom_2000",
        "Dotcom-Blase 2000",
        "^IXIC",
        date(2000, 3, 10),
        date(2002, 10, 9),
    ),
    Crisis(
        "2008",
        "Finanzkrise 2008",
        "^GSPC",
        date(2008, 9, 15),
        date(2009, 3, 9),
    ),
    Crisis(
        "covid_2020",
        "COVID-19-Crash 2020",
        "^GSPC",
        date(2020, 2, 19),
        date(2020, 3, 23),
        exogenous_shock=True,
    ),
    Crisis(
        "2022",
        "Zins- und Inflationsschock 2022",
        "^GSPC",
        date(2022, 1, 3),
        date(2022, 10, 12),
        note_de="Inflations-/Zinsschock, kein Schuldenereignis im Sinne der These",
        optional_flag=OPTIONAL_FLAG_2022,
        exogenous_shock=True,
    ),
)


def active_crises(include_2022: bool | None = None) -> tuple[Crisis, ...]:
    """Die aktive Krisenliste; das 2022-Flag folgt OQ-007 (Design-Default an)."""

    flag = INCLUDE_2022 if include_2022 is None else include_2022
    return tuple(crisis for crisis in CRISES if crisis.optional_flag != OPTIONAL_FLAG_2022 or flag)


# --- Abruf-Konstanten (design.md D-02, D-05, § 3, C-005) --------------------

BIS_API_BASE = "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_DSR/1.0/"
FRED_API_BASE = "https://api.stlouisfed.org/fred/series/observations"
# Keyless-Degrad: derselbe Datenbestand ohne Zugangsdaten (FR-002, OQ-001-Antwort).
FRED_GRAPHG_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_API_KEY_ENV = "FRED_API_KEY"
# Ein leerer Wert (z. B. ``${{ secrets.X }}`` ohne Secret) gilt wie unset (Contract aus #1.1).
FRED_RETRY_ATTEMPTS = 3
FRED_RETRY_BACKOFF_SECONDS = 2.0

YAHOO_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart"
YAHOO_CHART_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
YAHOO_CHART_MIN_BARS_PER_YEAR = 200
YAHOO_CHART_FIRST_BAR_TOLERANCE_DAYS = 45
STOOQ_CSV_URL = "https://stooq.com/q/d/l/"

# SEC EDGAR companyfacts (D-16, C-001): keyless, deklarierter User-Agent Pflicht
# (SEC Fair-Access), genau ein GET je Korb-Firma (CIK 10-stellig).
SEC_COMPANYFACTS_BASE = "https://data.sec.gov/api/xbrl/companyfacts"
SEC_USER_AGENT = "bubble-crash-dashboard/0.1 (contact: bobcat7849@users.noreply.github.com)"
SEC_TIMEOUT_SECONDS = 30.0

# Alpha Vantage Fundamentals API (FR-028, D-16, C-001): kostenloser API-Key als
# Fallback für die KI-Korb-Firmendaten, wenn SEC EDGAR den Abruf abweist (z. B.
# HTTP 403). Free-Tarif: 25 Abrufe/Tag; 12 Abrufe je Lauf (6 Firmen × 2 Statements).
ALPHA_VANTAGE_API_BASE = "https://www.alphavantage.co/query"
ALPHA_VANTAGE_API_KEY_ENV = "ALPHA_VANTAGE_API_KEY"
ALPHA_VANTAGE_TIMEOUT_SECONDS = 30.0
ALPHA_VANTAGE_MIN_INTERVAL_SECONDS = 1.1
ALPHA_VANTAGE_CASH_FLOW_FUNCTION = "CASH_FLOW"
ALPHA_VANTAGE_BALANCE_SHEET_FUNCTION = "BALANCE_SHEET"

ROOT_DIR = Path(__file__).resolve().parents[1]
DOTENV_PATH = ROOT_DIR / ".env"
DOTENV_KEYS = frozenset({FRED_API_KEY_ENV, ALPHA_VANTAGE_API_KEY_ENV})


def load_dotenv(path: Path | None = None) -> None:
    """Liest .env im Repo-Wurzelverzeichnis; echte Umgebungsvariablen haben Vorrang."""

    env_path = DOTENV_PATH if path is None else path
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        if key in DOTENV_KEYS:
            os.environ.setdefault(key, value.strip().strip('"').strip("'"))


# Parser-Heuristiken für SEC-XBRL-Fakten (D-16): YTD-Spans müssen am
# Geschäftsjahresanfang beginnen (kleine Datumstoleranz für 52/53-Wochen-FYE),
# Monatslängen dienen der Quartalsklassifikation, diskrete Frame-Quartale liegen
# zwischen 60 und 110 Tagen.
SEC_YTD_START_TOLERANCE_DAYS = 7
SEC_YTD_DAYS_PER_MONTH = 30.44
SEC_QUARTER_MONTHS = 3.0
SEC_YTD_MONTHS_TOLERANCE = 1.0
SEC_DISCRETE_QUARTER_MIN_DAYS = 60
SEC_DISCRETE_QUARTER_MAX_DAYS = 110

FETCH_TIMEOUT_SECONDS = 30.0

# Quellen-Ausweis je Abruf in ``meta.json`` (FR-001, FR-003).
SOURCE_FRED_REST = "FRED (REST-API)"
SOURCE_FRED_KEYLESS = "FRED (fredgraph.csv)"
SOURCE_YAHOO = "Yahoo Finance (Chart API)"
SOURCE_STOOQ = "Stooq"
SOURCE_SEC = "SEC EDGAR (XBRL companyfacts)"
SOURCE_ALPHA_VANTAGE = "Alpha Vantage"
SOURCE_TREASURY = "U.S. Treasury Fiscal Data API"
SOURCE_BIS = "BIS Data Portal (Statistik-API)"

# Treasury Fiscal Data API (FR-028–FR-030, D-18): keyless, offizielle JSON-API; der Abruf
# holt nur das rollierende Fenster bis as_of (API-Fensterabfragen über > 1 Jahr
# sind langsam/timeout-gefährdet). Einheiten werden auf Mrd. USD normalisiert.
TREASURY_API_BASE = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"
TREASURY_INTEREST_ENDPOINT = "/v2/accounting/od/interest_expense"
TREASURY_DEBT_ENDPOINT = "/v2/accounting/od/debt_to_penny"
TREASURY_FETCH_WINDOW_DAYS = 420
TREASURY_DEBT_FETCH_WINDOW_DAYS = 45
TREASURY_PAGE_SIZE = 1000
# Zinsausgaben auf öffentliche Schulden: alle Buchungsgruppen der Kategorie
# (accrued interest, amortized discount/premium inkl. Bills, savings bonds, misc).
TREASURY_INTEREST_CATEGORY = "INTEREST EXPENSE ON PUBLIC ISSUES"
TREASURY_EXCLUDED_INTEREST_TYPES = ("Total",)

MODE_KEYED = "keyed"
MODE_KEYLESS = "keyless"

# --- KI-Schulden: fester Korb, Tag-Kandidaten, Dealliste (D-16, FR-028/FR-029) -----

METRIC_CAPEX = "capex"
METRIC_OCF = "ocf"
METRIC_DEBT = "debt"
METRIC_CASH = "cash"
AI_METRICS: tuple[str, ...] = (METRIC_CAPEX, METRIC_OCF, METRIC_DEBT, METRIC_CASH)
AI_METRIC_TITLES_DE: dict[str, str] = {
    METRIC_CAPEX: "Capex",
    METRIC_OCF: "Operativer Cashflow",
    METRIC_DEBT: "Langfristschulden",
    METRIC_CASH: "Cash & Equivalente",
}


@dataclass(frozen=True)
class BasketFirm:
    """Eine Korb-Firma des KI-Schulden-Korbs mit CIK, FYE und Tag-Kandidaten."""

    name: str
    ticker: str
    cik: int
    fye_month: int
    fye_day: int
    start: date
    capex_tags: tuple[str, ...]
    ocf_tags: tuple[str, ...]
    debt_tags: tuple[str, ...]
    cash_tags: tuple[str, ...]

    def tags_for(self, metric: str) -> tuple[str, ...]:
        if metric == METRIC_CAPEX:
            return self.capex_tags
        if metric == METRIC_OCF:
            return self.ocf_tags
        if metric == METRIC_DEBT:
            return self.debt_tags
        if metric == METRIC_CASH:
            return self.cash_tags
        raise KeyError(metric)


# Tag-Matrix live verifiziert 2026-12-16 (companyconcept/companyfacts, design.md D-16).
# Oracle operativer Schulden-Tag: LongTermNotesPayable — einmalig aus companyfacts
# gepinnt am 2026-12-16 (LongTermDebtNoncurrent: 404; LongTermDebt: nur Null-Fakt
# 2022-05-31; LongTermNotesPayable: Quartalsreihe 2009-05-31..2026-05-31, u. a.
# 2025-05-31 85,297 Mrd. USD). Capex-Kandidaten geordnet: PP&E zuerst, Amazon nutzt
# PaymentsToAcquireProductiveAssets (erster Kandidat 404).
# CoreWeave: erstes 10-K 2026-03-02, XBRL-Fakten ab 2024-12-31; übrige Firmen ab
# XBRL-Pflicht 2009 (Konservativer Periodenbeginn für Lücken-Ausweise).
AI_BASKET: tuple[BasketFirm, ...] = (
    BasketFirm(
        name="Alphabet",
        ticker="GOOGL",
        cik=1652044,
        fye_month=12,
        fye_day=31,
        start=date(2009, 1, 1),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermDebtNoncurrent", "LongTermDebt"),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
    BasketFirm(
        name="Amazon",
        ticker="AMZN",
        cik=1018724,
        fye_month=12,
        fye_day=31,
        start=date(2009, 1, 1),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermDebtNoncurrent", "LongTermDebt"),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
    BasketFirm(
        name="Meta",
        ticker="META",
        cik=1326801,
        fye_month=12,
        fye_day=31,
        start=date(2009, 1, 1),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermDebtNoncurrent", "LongTermDebt"),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
    BasketFirm(
        name="Microsoft",
        ticker="MSFT",
        cik=789019,
        fye_month=6,
        fye_day=30,
        start=date(2009, 1, 1),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermDebtNoncurrent", "LongTermDebt"),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
    BasketFirm(
        name="Oracle",
        ticker="ORCL",
        cik=1341439,
        fye_month=5,
        fye_day=31,
        start=date(2009, 1, 1),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermNotesPayable",),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
    BasketFirm(
        name="CoreWeave",
        ticker="CRWV",
        cik=1769628,
        fye_month=12,
        fye_day=31,
        start=date(2024, 12, 31),
        capex_tags=(
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        ocf_tags=("NetCashProvidedByUsedInOperatingActivities",),
        debt_tags=("LongTermDebtNoncurrent", "LongTermDebt"),
        cash_tags=("CashAndCashEquivalentsAtCarryingValue",),
    ),
)
AI_BASKET_BY_NAME: dict[str, BasketFirm] = {firm.name: firm for firm in AI_BASKET}


def ai_series_id(firm: BasketFirm, metric: str) -> str:
    """Deterministische Cache-Serienkennung je Korb-Firma und Größe."""

    return f"{firm.ticker}_{metric}"


CURATED_DEALS_PATH = Path(__file__).resolve().parents[1] / "curated" / "ki_deals.json"

# --- KI-Schulden: deutsche Titel, Definitionen, Notes (D-14, D-16, FR-028/FR-029) ---
# Die Dashboard-Sektion rendert alle Methodik-/Notiz-Strings aus diesen Konstanten;
# ein config-Patch ändert die angezeigte Sektion (Methodik folgt dem Code).

AI_DEBT_SECTION_TITLE_DE = "KI-Schulden (Beobachtung)"
AI_DEBT_UNAVAILABLE_DE = "nicht verfügbar"
AI_DEBT_UNAVAILABLE_QUARTER_DE = "—"
# Anzeige-Fenster der Korb-Größen im Dashboard (NFR-Seitengewicht ≤ 500 KB);
# der Cache behält die volle Historie.
AI_DEBT_HISTORY_QUARTERS = 8
AI_DEBT_HISTORY_NOTE_DE = (
    f"Dashboard zeigt je Firma die letzten {AI_DEBT_HISTORY_QUARTERS} Quartale; "
    "der volle Cache bleibt lokal."
)

AI_DEBT_GAP_KEY = "financing_gap"
AI_DEBT_NET_DEBT_KEY = "net_debt"
AI_DEBT_EMISSIONS_KEY = "emissions"
AI_DEBT_SIZE_KEYS: tuple[str, ...] = (
    AI_DEBT_GAP_KEY,
    AI_DEBT_NET_DEBT_KEY,
    AI_DEBT_EMISSIONS_KEY,
)

AI_DEBT_GAP_TITLE_DE = "Finanzierungslücke"
AI_DEBT_GAP_DEFINITION_DE = (
    "Finanzierungslücke = Capex − operativer Cashflow, je Firma×Quartal und als "
    "Korb-Summe nur über verfügbare Firmen"
)
AI_DEBT_GAP_SOURCE_DE = (
    "SEC EDGAR (XBRL companyfacts, keyless); bei Abweisung Alpha Vantage (Fallback) — "
    "Capex und operativer Cashflow"
)

AI_DEBT_NET_DEBT_TITLE_DE = "Nettoverschuldung"
AI_DEBT_NET_DEBT_DEFINITION_DE = (
    "Nettoverschuldung = Langfristschulden − Cash & Equivalente (bewusst schmale "
    "Definition: Kurzfristschulden und Short-Term-Investments bleiben außen vor)"
)
AI_DEBT_NET_DEBT_SOURCE_DE = (
    "SEC EDGAR (XBRL companyfacts, keyless); bei Abweisung Alpha Vantage (Fallback) — "
    "Langfristschulden und Cash & Equivalente"
)

AI_DEBT_EMISSIONS_TITLE_DE = "Anleiheemissionen"
AI_DEBT_EMISSIONS_DEFINITION_DE = (
    "Anleiheemissionen = QoQ-Anstieg der Langfristschulden (Netto-Neuemission, "
    "Tilgungen saldiert — eine Tilgung bleibt negativ)"
)
AI_DEBT_EMISSIONS_SOURCE_DE = (
    "SEC EDGAR (XBRL companyfacts, keyless); bei Abweisung Alpha Vantage (Fallback) — "
    "Langfristschulden"
)

AI_DEBT_SPREADS_TITLE_DE = "Kreditspreads (ICE BofA OAS)"
AI_DEBT_SPREADS_DEFINITION_DE = (
    "Drei OAS-Serien (gesamt, BBB, High Yield), täglicher Schlusskurs in Prozentpunkten — "
    "keine Schwelle, kein Signal"
)
AI_DEBT_SPREADS_SOURCE_DE = (
    "FRED (ICE BofA OAS) über die D-02-Ladder (keyed primär, keyless Degrad)"
)
AI_DEBT_SPREADS_IDS: tuple[str, ...] = ("BAMLC0A0CM", "BAMLC0A4CBBB", "BAMLH0A0HYM2")

AI_DEBT_SPREAD_NOTE_DE = (
    "Spread-Historie rollierend ~3 Jahre seit 2026-04 (ICE-Lieferung); nie rückwärts geschätzt."
)
AI_DEBT_COREWEAVE_NOTE_DE = (
    "CoreWeave erst ab 2024-12-31 (erstes 10-K 2026-03-02); Aggregate davor laufen "
    "ohne CoreWeave, namentlich ausgewiesen."
)
AI_DEBT_FISCAL_NOTE_DE = (
    "Fiscal-Quartale sind über ihr Enddatum den Kalenderquartalen zugeordnet "
    "(MSFT/ORCL verschieben sich um 1–2 Quartale — Limitation)."
)
AI_DEBT_DEMARCATION_NOTE_DE = (
    "Reine Beobachtung: Gewicht 0,00, nie SDI-Treiber, keine Schwelle, kein "
    "Backtest-Fitting (§ 5, D-16)."
)
AI_DEBT_LIMITATION_NOTE_DE = (
    "Kurzfristschulden und Short-Term-Investments bleiben bewusst außen vor "
    "(schmale, dokumentierte Definition der Nettoverschuldung)."
)

AI_DEBT_DEALS_TITLE_DE = "Kuratierte KI-Dealliste"
AI_DEBT_CURATED_LABEL_DE = "manuell kuratiert"
AI_DEBT_DEALS_SOURCE_DE = "curated/ki_deals.json — manuell kuratiert (Operator-gepflegt)"
AI_DEBT_DEALS_INCOMPLETE_NOTE_DE = (
    "Kuratierte Auswahl — nicht vollständig; Vollständigkeit und Aktualität sind Operator-Pflege."
)
AI_DEBT_DEALS_TOTAL_TITLE_DE = "Summe nach Emittent"
AI_DEBT_DEALS_TIMELINE_TITLE_DE = "Zeitachse der angekündigten Emissionen (kumuliert)"
AI_DEBT_GAP_BRIDGE_TITLE_DE = "Brücke Capex − operativer Cashflow (letztes Quartal)"

# --- Kreditblasen-Board und These-Prüfung (design.md D-18, FR-025) ----------
# Alle Anzeige-Strings des Boards leben hier (D-14); Perzentile und
# Schwellenabstände sind reine Einordnung und ändern nie ein Signal.

BUBBLE_BOARD_TITLE_DE = "Kreditblase USA"
BUBBLE_BOARD_SUMMARY_TITLE_DE = "Lage in einem Satz"
PERCENTILE_MIN_OBSERVATIONS = 24
BUBBLE_BOARD_NOTE_DE = (
    "Perzentile und Schwellenabstände sind reine Einordnung: kein Signal, nicht kalibriert, "
    f"keine Backtest-Grundlage; Perzentile erst ab {PERCENTILE_MIN_OBSERVATIONS} Monatswerten."
)
BUBBLE_BOARD_CLAIMS_TITLE_DE = "Übersicht der Lage zu den drei Thesen"
BUBBLE_BOARD_CLAIMS_THESIS_COLUMN_DE = "These / Lage"
BUBBLE_BOARD_CLAIM_EXPANSION_DE = "Schulden wachsen übermäßig"
BUBBLE_BOARD_CLAIM_SERVICE_DE = "Schulden nicht mehr bedienbar"
BUBBLE_BOARD_CLAIM_BANKS_DE = "Banken gehen bankrott"
BUBBLE_BOARD_CLAIM_BURST_DE = "Die Blase platzt früher oder später"
BUBBLE_BOARD_CLAIM_THESIS_1_DE = "These 1"
BUBBLE_BOARD_CLAIM_THESIS_2_PRE_DE = "These 2, Vorlauf"
BUBBLE_BOARD_CLAIM_THESIS_2_EVENT_DE = "These 2, Ereignis"
BUBBLE_BOARD_CLAIM_THESIS_3_DE = "These 3"
BUBBLE_BOARD_CLAIM_CONFIRMING_DE = "bestätigend"
BUBBLE_BOARD_CLAIM_BURST_REFERENCE_DE = "siehe Backtest und Bewertung von These 3"
BUBBLE_BOARD_LAYERS: tuple[tuple[str, str, str], ...] = (
    (
        "ausweitung",
        "Ausweitung",
        "Kredit wächst schneller als die Wirtschaft; steigende Schuldenquoten (3 J/5 J).",
    ),
    (
        "bestand",
        "Bestand",
        "Schuldenstand der privaten Sektoren in % des BIP und der Bundesschuldenstand absolut.",
    ),
    (
        "last",
        "Last",
        "Zins- und Tilgungslast: DSR, Margin Debt, Staatszinslast und Kreditstress.",
    ),
    (
        "stress",
        "Stress und Banken",
        "Yield Curve, Kreditspreads, Bankausfälle, Bankindex und sein Drawdown.",
    ),
)
BUBBLE_BOARD_OBSERVATION_LABEL_DE = "Beobachtung (Gewicht 0)"
BUBBLE_BOARD_BANK_CONTEXT_TITLE_DE = "Bankstress im Kontext"
BUBBLE_BOARD_BANK_DRAWDOWN_DE = "Drawdown vom Höchststand"
BUBBLE_BOARD_BANK_RELATIVE_DE = "Relativstärke zu ^GSPC (1 Jahr)"
BUBBLE_BOARD_BANK_FAILURES_DE = "Bankausfälle im Vergleich zum historischen Median"
BUBBLE_BOARD_NO_DATA_DE = "nicht verfügbar"
BUBBLE_BOARD_PERCENTILE_LABEL_DE = "Perzentil der Historie"
BUBBLE_BOARD_CARD_GROWTH_DE = "3-J-/5-J-Anstieg"

# --- Kapitelstruktur, Thesen und Bewertung (design.md § 13, D-20–D-25) -----

THESIS_KEY_3 = "these_3"
THESIS_KEYS: tuple[str, ...] = ("these_1", "these_2", THESIS_KEY_3)
THESIS_LABELS_DE: dict[str, str] = {
    "these_1": "These 1",
    "these_2": "These 2",
    "these_3": "These 3",
}
THESIS_STATEMENTS_DE: dict[str, str] = {
    "these_1": "Die Kreditausweitung hat eine Kreditblase gebildet.",
    "these_2": "Die Schuldenlast wird auf die Banken abgewälzt.",
    "these_3": "Die Blase platzt früher oder später.",
}
CHAPTER_KEYS: tuple[str, ...] = (
    "kapitel-1",
    "kapitel-2",
    "kapitel-3",
)
CHAPTER_TITLES_DE: dict[str, str] = {
    "kapitel-1": "1: Backtesting und Bewertung von These 1",
    "kapitel-2": "2: Backtesting und Bewertung von These 2",
    "kapitel-3": "3: Backtesting und Bewertung von These 3",
}
THESIS_BACKTEST_TITLE_DE = "Backtest"
THESIS_RATING_TITLE_DE = "Bewertung"
THESIS_INDICATORS_HEADING_DE = "Indikatoren"
BACKTEST_TABLE_HEADER_ROLE_DE = "Rolle"
BACKTEST_TABLE_HEADER_PRECISION_RECALL_DE = "Precision / Recall"
BACKTEST_TABLE_HEADER_EPISODES_DE = "Episoden-Bilanz"
BACKTEST_TABLE_HEADER_SPARKLINE_DE = "Signalverlauf"
BACKTEST_HITS_PREFIX_DE = "Treffer: "
BACKTEST_HIT_LEAD_TEMPLATE_DE = "{title_de} (Lead {months} M.)"
DASHBOARD_DATA_STAND_LABEL_DE = "Datenstand"

VERDICT_GESTAERKT_DE = "gestärkt"
VERDICT_ABGESCHWAECHT_DE = "abgeschwächt"
VERDICT_WIDERLEGT_DE = "widerlegt"
VERDICT_NICHT_BEURTEILBAR_DE = "nicht beurteilbar"
THESIS_VERDICT_BADGE_CLASSES: dict[str, str] = {
    VERDICT_GESTAERKT_DE: "red",
    VERDICT_ABGESCHWAECHT_DE: "orange",
    VERDICT_WIDERLEGT_DE: "green",
    VERDICT_NICHT_BEURTEILBAR_DE: "unknown",
}
THESIS_3_HISTORICAL_SUFFIX_DE = "historisch belegt"
THESIS_3_NO_COURSE_DATA_DE = "keine Kursdaten"
THESIS_3_QUALIFIES_DE = "qualifiziert"
THESIS_3_NOT_QUALIFIES_DE = "qualifiziert nicht"
THESIS_COUNTRY_LABEL_DE = "Bewertungsland"
THESIS_3_BASIS_DE = "Crash-Fenster-Bilanz aus dem Backtest (aktive Referenzkrisen mit Kursdaten)"
THESIS_3_COUNT_LABEL_DE = "Crash-Fenster mit Kursdaten"
THESIS_3_TABLE_REFERENCE_DE = "siehe Crash-Fenster-Tabelle im Backtest"
THESIS_3_NOT_QUALIFYING_LABEL_DE = "Nicht qualifiziert"
THESIS_3_WITHOUT_PRICE_LABEL_DE = "Ohne Kursdaten"

THESIS_THRESHOLDED_INDICATORS: dict[str, tuple[str, ...]] = {
    "these_1": (KEY_MARGIN_DEBT, KEY_HOUSE_PRICE_GAP),
    "these_2": (
        KEY_MARGIN_DEBT,
        KEY_BANK_FAILURES,
        KEY_BANK_INDEX,
        KEY_BUSINESS_DELINQUENCY,
        KEY_BAA_SPREAD,
        KEY_SLOOS_CI,
        KEY_BIS_DSR,
        KEY_HOUSE_PRICE_GAP,
    ),
    "these_3": (KEY_YIELD_CURVE,),
}
THESIS_OBSERVATION_INDICATORS: dict[str, tuple[str, ...]] = {
    "these_1": (),
    "these_2": (),
    "these_3": (),
}
THESIS_CROSS_CUTTING_INDICATORS: tuple[str, ...] = ()
THESIS_OBSERVATION_GROUPS: dict[str, tuple[tuple[str, str], ...]] = {
    "these_1": (
        (AI_DEBT_GAP_KEY, AI_DEBT_GAP_TITLE_DE),
        (AI_DEBT_NET_DEBT_KEY, AI_DEBT_NET_DEBT_TITLE_DE),
        (AI_DEBT_EMISSIONS_KEY, AI_DEBT_EMISSIONS_TITLE_DE),
    ),
    "these_2": (),
    "these_3": (),
}
THESIS_ROBUSTNESS_INDICATORS: dict[str, tuple[str, ...]] = {
    "these_1": (),
    "these_2": (),
    "these_3": (KEY_YIELD_10Y2Y,),
}
THESIS_CROSS_CUTTING_SDI_KEY = "sdi"
THESIS_CROSS_CUTTING_SDI_TITLE_DE = "SDI/Gefahrenstatus"
THESIS_CROSS_CUTTING_SDI_NOTE_DE = "thesenfest gewichtet · Composite-Signal ≥ 50 (D-08, § 5)"

THESIS_GROUP_THRESHOLD_DE: dict[str, str] = {
    AI_DEBT_GAP_KEY: "> 0 Mrd. USD",
    AI_DEBT_NET_DEBT_KEY: "Anstieg > 10 % gegenüber Vorjahresquartal",
    AI_DEBT_EMISSIONS_KEY: "> 0 Mrd. USD",
    "deals": "mindestens eine gelistete Emission in den letzten 12 Monaten",
    "oas_spreads": "gesamt > 1,5 pp, BBB > 2,0 pp oder High Yield > 5,0 pp",
}


def thesis_indicator_keys(thesis_key: str) -> tuple[str, ...]:
    """Alle Indikatoren einer These in Anzeigereihenfolge (FR-028–FR-030)."""

    keys: list[str] = list(THESIS_THRESHOLDED_INDICATORS.get(thesis_key, ()))
    for key in THESIS_OBSERVATION_INDICATORS.get(thesis_key, ()):
        if key not in keys:
            keys.append(key)
    for group_key, _title in THESIS_OBSERVATION_GROUPS.get(thesis_key, ()):
        if group_key not in keys:
            keys.append(group_key)
    for key in THESIS_CROSS_CUTTING_INDICATORS:
        if key not in keys:
            keys.append(key)
    return tuple(keys)


def backtest_indicator_keys(thesis_key: str) -> tuple[str, ...]:
    """Indikatoren einer These plus Robustheitschecks für die Backtest-Anzeige (D-51)."""

    keys: list[str] = list(thesis_indicator_keys(thesis_key))
    for key in THESIS_ROBUSTNESS_INDICATORS.get(thesis_key, ()):
        if key not in keys:
            keys.append(key)
    return tuple(keys)


def thesis_indicator_title_de(key: str) -> str:
    """Titel eines Thesis-Indikators inkl. Gruppen und SDI (FR-028–FR-030)."""

    spec = INDICATOR_BY_KEY.get(key)
    if spec is not None:
        return spec.title_de
    for groups in THESIS_OBSERVATION_GROUPS.values():
        for group_key, group_title in groups:
            if group_key == key:
                return group_title
    if key == THESIS_CROSS_CUTTING_SDI_KEY:
        return THESIS_CROSS_CUTTING_SDI_TITLE_DE
    return key


THESIS_ROLE_BASIS_DE = "Schwellen-Indikator"
THESIS_ROLE_OBSERVATION_DE = "Schwellen-Indikator"
THESIS_ROLE_CONFIRMING_DE = "Schwellen-Indikator"
THESIS_ROLE_KI_OBSERVATION_DE = "Schwellen-Indikator"
THESIS_ROLE_CROSS_CUTTING_DE = "Thesenübergreifend"
THESIS_ROLE_ROBUSTNESS_DE = "Robustheitscheck (nicht Urteilsbasis)"

_THESIS_RULE_DE = (
    "Urteilsbasis sind alle der These zugeordneten Indikatoren. "
    "Gestärkt, wenn alle verfügbar sind und alle signalisieren; widerlegt, wenn alle "
    "verfügbar sind und keines signalisiert; abgeschwächt bei Mischung oder unvollständiger "
    "Basis mit mindestens einem verfügbaren Indikator; nicht beurteilbar, wenn kein Indikator "
    "verfügbar ist. Das Urteil gilt zum heutigen Datenstand."
)
THESIS_RULES_DE: dict[str, str] = {
    "these_1": _THESIS_RULE_DE,
    "these_2": _THESIS_RULE_DE,
    "these_3": _THESIS_RULE_DE,
}
THESIS_NOTES_DE: dict[str, str] = {
    "these_1": (
        "Urteil zum heutigen Datenstand (USA) — die These behauptet einen Ist-Zustand, "
        "keine Prognose."
    ),
    "these_2": (
        "Urteil zum heutigen Datenstand (USA) — die These behauptet einen Ist-Zustand, "
        "keine Prognose."
    ),
    "these_3": (
        "Urteil zum heutigen Datenstand (USA) — die These behauptet, dass die Blase einmal "
        "platzt; das Urteil stützt sich auf die Indikatoren der These, die "
        "Crash-Fenster-Bilanz steht im Backtest."
    ),
}

BACKTEST_NO_SIGNAL_ROW_DE = "keine Signalreihe (Beobachtung)"
BACKTEST_NOT_BACKTESTABLE_DE = "nicht backtestbar (Historie zu kurz)"
BACKTEST_KI_REFERENCE_DE = (
    "KI-Größen: nicht backtestbar — die Historie beginnt 2006/2009 und deckt die "
    "Referenzkrisen nicht ab; Details im KI-Schulden-Block unten."
)
BACKTEST_OAS_REFERENCE_DE = (
    "OAS-Kreditspreads: Beobachtung ohne Signalreihe — Details im Kreditspreads-Block unten."
)
BACKTEST_CROSS_REFERENCE_TEMPLATE_DE = "{title_de}: Signalreihe bei {label_de}"
BACKTEST_ROLE_NOT_ASSIGNED_DE = "nicht dieser These zugeordnet"

# Erklärungssatz je Backtest-Zeile und These (D-38, D-51, FR-025): ein kurzer Satz in
# einfachen Worten, der nennt, was der Eintrag misst oder ist (nur bestehende
# Definitionen, Titel, Schwellen, Quellen, Glossar) und welchen Zusammenhang er
# mit der jeweiligen These hat. Schlüssel je These sind die Spec-Keys aus
# INDICATOR_SPECS (inkl. Robustheits- und Beobachtungs-Indikatoren), die
# Gruppen-Keys aus THESIS_OBSERVATION_GROUPS und der SDI-Key.
BACKTEST_CONTEXT_SENTENCES_DE: dict[str, dict[str, str]] = {
    "these_1": {
        KEY_CREDIT_GAP: (
            "Der Credit-to-GDP-Gap misst den Kreditbestand des privaten nichtfinanziellen "
            "Sektors in Prozent des BIP bezogen auf seinen langfristigen Trend; er ist "
            "Urteilsbasis für diese These."
        ),
        KEY_HOUSEHOLD_DEBT: (
            "Die Haushaltsschuldenquote misst den Schuldenstand der Haushalte in Prozent des "
            "BIP samt Wachstum über 3 und 5 Jahre; sie ist Urteilsbasis für diese These."
        ),
        KEY_CORPORATE_DEBT: (
            "Die Unternehmensschuldenquote misst den Schuldenstand der nichtfinanziellen "
            "Unternehmen in Prozent des BIP samt Wachstum über 3 und 5 Jahre; sie ist "
            "Urteilsbasis für diese These."
        ),
        KEY_DEBT_SERVICE: (
            "Die Debt-Service-Ratio misst Zins- und Tilgungszahlungen eines Sektors in "
            "Prozent seines Einkommens; in dieser These steht sie nur der Vollständigkeit "
            "halber."
        ),
        KEY_MARGIN_DEBT: (
            "Margin Debt im Verhältnis zur Marktkapitalisierung misst die Kredite von "
            "Wertpapierkunden gegen Depotwerte; dieser Indikator ist Urteilsbasis für diese "
            "und für These 2."
        ),
        KEY_YIELD_CURVE: (
            "Die Yield Curve vergleicht den 10-Jahres-Zins mit dem 3-Monats-Zins; in dieser "
            "These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BANK_FAILURES: (
            "Die Bankausfälle zählen die jährlichen Bankausfälle in den USA; in dieser These "
            "stehen sie nur der Vollständigkeit halber."
        ),
        KEY_BANK_INDEX: (
            "Der Bankindex misst die Kursentwicklung US-amerikanischer Bankaktien; in dieser "
            "These steht er nur der Vollständigkeit halber."
        ),
        KEY_CREDIT_CARD_DELINQUENCY: (
            "Die Kreditkarten-Delinquenzrate misst den Anteil notleidender Kreditkartenkredite; "
            "in dieser These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BUSINESS_DELINQUENCY: (
            "Die Unternehmenskredit-Delinquenzrate misst den Anteil notleidender "
            "Unternehmenskredite; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BAA_SPREAD: (
            "Der Baa-Spread misst den Zinsabstand von Baa-Unternehmensanleihen zur "
            "10-Jahres-Treasury; in dieser These steht er nur der Vollständigkeit halber."
        ),
        KEY_GOV_INTEREST: (
            "Die Staatszinslast misst die Zinsausgaben der US-Bundesregierung der letzten 12 "
            "Monate; sie ist thesenübergreifend und steht hier als Kontext."
        ),
        KEY_HOUSE_PRICE_GAP: (
            "Der reale Hauspreis-Gap misst die Abweichung realer Wohnimmobilienpreise vom "
            "langfristigen Trend; er ist Urteilsbasis für diese These."
        ),
        AI_DEBT_GAP_KEY: (
            "Die Finanzierungslücke misst Capex minus operativen Cashflow der KI-Firmen; sie "
            "ist Urteilsbasis für diese These, aber nicht backtestbar (Historie zu kurz)."
        ),
        AI_DEBT_NET_DEBT_KEY: (
            "Die Nettoverschuldung misst Langfristschulden minus Cash & Equivalente der "
            "KI-Firmen; sie ist Urteilsbasis für diese These, aber nicht backtestbar "
            "(Historie zu kurz)."
        ),
        AI_DEBT_EMISSIONS_KEY: (
            "Die Anleiheemissionen messen den Quartalsanstieg der Langfristschulden der "
            "KI-Firmen; sie sind Urteilsbasis für diese These, aber nicht backtestbar "
            "(Historie zu kurz)."
        ),
        "deals": (
            "Die Kuratierte KI-Dealliste sammelt große KI-Schuldenemissionen mit Betrag, "
            "Datum und Quelle; sie ist in dieser These Kontext zu den KI-Schulden."
        ),
        "oas_spreads": (
            "Die Kreditspreads (ICE BofA OAS) messen den Zinsabstand dreier OAS-Serien "
            "(gesamt, BBB, High Yield) für US-Unternehmensanleihen; in dieser These stehen "
            "sie nur der Vollständigkeit halber."
        ),
        THESIS_CROSS_CUTTING_SDI_KEY: (
            "Der Schuldendruck-Index fasst die Indikatoren thesenfest gewichtet zu einem "
            "Score je Land zusammen; er ist thesenübergreifend und steht hier als Kontext."
        ),
    },
    "these_2": {
        KEY_CREDIT_GAP: (
            "Der Credit-to-GDP-Gap misst den Kreditbestand des privaten nichtfinanziellen "
            "Sektors in Prozent des BIP bezogen auf seinen langfristigen Trend; in dieser "
            "These steht er nur der Vollständigkeit halber."
        ),
        KEY_HOUSEHOLD_DEBT: (
            "Die Haushaltsschuldenquote misst den Schuldenstand der Haushalte in Prozent des "
            "BIP samt Wachstum über 3 und 5 Jahre; in dieser These steht sie nur der "
            "Vollständigkeit halber."
        ),
        KEY_CORPORATE_DEBT: (
            "Die Unternehmensschuldenquote misst den Schuldenstand der nichtfinanziellen "
            "Unternehmen in Prozent des BIP samt Wachstum über 3 und 5 Jahre; in dieser These "
            "steht sie nur der Vollständigkeit halber."
        ),
        KEY_DEBT_SERVICE: (
            "Die Debt-Service-Ratio misst Zins- und Tilgungszahlungen eines Sektors in "
            "Prozent seines Einkommens; sie ist Urteilsbasis für diese These."
        ),
        KEY_MARGIN_DEBT: (
            "Margin Debt im Verhältnis zur Marktkapitalisierung misst die Kredite von "
            "Wertpapierkunden gegen Depotwerte; dieser Indikator ist Urteilsbasis für diese "
            "und für These 1."
        ),
        KEY_YIELD_CURVE: (
            "Die Yield Curve vergleicht den 10-Jahres-Zins mit dem 3-Monats-Zins; in dieser "
            "These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BANK_FAILURES: (
            "Die Bankausfälle zählen die jährlichen Bankausfälle in den USA; mit der "
            "dokumentierten Kennzahl von mehr als 10 pro Jahr sind sie Urteilsbasis für diese "
            "These."
        ),
        KEY_BANK_INDEX: (
            "Der Bankindex misst die Kursentwicklung US-amerikanischer Bankaktien; er ist in "
            "dieser These Beobachtung im Kontext."
        ),
        KEY_CREDIT_CARD_DELINQUENCY: (
            "Die Kreditkarten-Delinquenzrate misst den Anteil notleidender Kreditkartenkredite; "
            "sie ist in dieser These Beobachtung im Kontext."
        ),
        KEY_BUSINESS_DELINQUENCY: (
            "Die Unternehmenskredit-Delinquenzrate misst den Anteil notleidender "
            "Unternehmenskredite; sie ist in dieser These Beobachtung im Kontext."
        ),
        KEY_BAA_SPREAD: (
            "Der Baa-Spread misst den Zinsabstand von Baa-Unternehmensanleihen zur "
            "10-Jahres-Treasury; er ist in dieser These Beobachtung im Kontext."
        ),
        KEY_GOV_INTEREST: (
            "Die Staatszinslast misst die Zinsausgaben der US-Bundesregierung der letzten 12 "
            "Monate; sie ist thesenübergreifend und steht hier als Kontext."
        ),
        KEY_SLOOS_CI: (
            "Die SLOOS-Kreditstandards messen den Nettoanteil der Banken, die Standards für "
            "C&I-Kredite an große und mittlere Firmen straffen; sie sind Urteilsbasis für "
            "diese These."
        ),
        KEY_BIS_DSR: (
            "Die BIS-Debt-Service-Ratio misst den Schuldendienst des privaten nichtfinanziellen "
            "Sektors am Einkommen als Abweichung vom langfristigen Mittel; sie ist "
            "Urteilsbasis für diese These."
        ),
        KEY_HOUSE_PRICE_GAP: (
            "Der reale Hauspreis-Gap misst die Abweichung realer Wohnimmobilienpreise vom "
            "langfristigen Trend; er ist Urteilsbasis für diese These."
        ),
        AI_DEBT_GAP_KEY: (
            "Die Finanzierungslücke misst Capex minus operativen Cashflow der KI-Firmen; in "
            "dieser These steht sie nur der Vollständigkeit halber."
        ),
        AI_DEBT_NET_DEBT_KEY: (
            "Die Nettoverschuldung misst Langfristschulden minus Cash & Equivalente der "
            "KI-Firmen; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        AI_DEBT_EMISSIONS_KEY: (
            "Die Anleiheemissionen messen den Quartalsanstieg der Langfristschulden der "
            "KI-Firmen; in dieser These stehen sie nur der Vollständigkeit halber."
        ),
        "deals": (
            "Die Kuratierte KI-Dealliste sammelt große KI-Schuldenemissionen mit Betrag, "
            "Datum und Quelle; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        "oas_spreads": (
            "Die Kreditspreads (ICE BofA OAS) messen den Zinsabstand dreier OAS-Serien "
            "(gesamt, BBB, High Yield) für US-Unternehmensanleihen; sie sind in dieser These "
            "Beobachtung im Kontext."
        ),
        THESIS_CROSS_CUTTING_SDI_KEY: (
            "Der Schuldendruck-Index fasst die Indikatoren thesenfest gewichtet zu einem "
            "Score je Land zusammen; er ist thesenübergreifend und steht hier als Kontext."
        ),
    },
    "these_3": {
        KEY_CREDIT_GAP: (
            "Der Credit-to-GDP-Gap misst den Kreditbestand des privaten nichtfinanziellen "
            "Sektors in Prozent des BIP bezogen auf seinen langfristigen Trend; in dieser "
            "These steht er nur der Vollständigkeit halber."
        ),
        KEY_HOUSEHOLD_DEBT: (
            "Die Haushaltsschuldenquote misst den Schuldenstand der Haushalte in Prozent des "
            "BIP samt Wachstum über 3 und 5 Jahre; in dieser These steht sie nur der "
            "Vollständigkeit halber."
        ),
        KEY_CORPORATE_DEBT: (
            "Die Unternehmensschuldenquote misst den Schuldenstand der nichtfinanziellen "
            "Unternehmen in Prozent des BIP samt Wachstum über 3 und 5 Jahre; in dieser These "
            "steht sie nur der Vollständigkeit halber."
        ),
        KEY_DEBT_SERVICE: (
            "Die Debt-Service-Ratio misst Zins- und Tilgungszahlungen eines Sektors in "
            "Prozent seines Einkommens; in dieser These steht sie nur der Vollständigkeit "
            "halber."
        ),
        KEY_MARGIN_DEBT: (
            "Margin Debt im Verhältnis zur Marktkapitalisierung misst die Kredite von "
            "Wertpapierkunden gegen Depotwerte; in dieser These steht der Indikator nur der "
            "Vollständigkeit halber."
        ),
        KEY_YIELD_CURVE: (
            "Die Yield Curve vergleicht den 10-Jahres-Zins mit dem 3-Monats-Zins; sie ist in "
            "dieser These bestätigender Kontext, nie Urteilsbasis."
        ),
        KEY_BANK_FAILURES: (
            "Die Bankausfälle zählen die jährlichen Bankausfälle in den USA; in dieser These "
            "stehen sie nur der Vollständigkeit halber."
        ),
        KEY_BANK_INDEX: (
            "Der Bankindex misst die Kursentwicklung US-amerikanischer Bankaktien; in dieser "
            "These steht er nur der Vollständigkeit halber."
        ),
        KEY_CREDIT_CARD_DELINQUENCY: (
            "Die Kreditkarten-Delinquenzrate misst den Anteil notleidender Kreditkartenkredite; "
            "in dieser These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BUSINESS_DELINQUENCY: (
            "Die Unternehmenskredit-Delinquenzrate misst den Anteil notleidender "
            "Unternehmenskredite; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        KEY_BAA_SPREAD: (
            "Der Baa-Spread misst den Zinsabstand von Baa-Unternehmensanleihen zur "
            "10-Jahres-Treasury; in dieser These steht er nur der Vollständigkeit halber."
        ),
        KEY_GOV_INTEREST: (
            "Die Staatszinslast misst die Zinsausgaben der US-Bundesregierung der letzten 12 "
            "Monate; sie ist thesenübergreifend und steht hier als Kontext."
        ),
        KEY_YIELD_10Y2Y: (
            "Die Zinsdifferenz 10y−2y vergleicht den 10-Jahres-Zins mit dem 2-Jahres-Zins; "
            "sie ist in dieser These Robustheitscheck, nicht Urteilsbasis."
        ),
        AI_DEBT_GAP_KEY: (
            "Die Finanzierungslücke misst Capex minus operativen Cashflow der KI-Firmen; in "
            "dieser These steht sie nur der Vollständigkeit halber."
        ),
        AI_DEBT_NET_DEBT_KEY: (
            "Die Nettoverschuldung misst Langfristschulden minus Cash & Equivalente der "
            "KI-Firmen; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        AI_DEBT_EMISSIONS_KEY: (
            "Die Anleiheemissionen messen den Quartalsanstieg der Langfristschulden der "
            "KI-Firmen; in dieser These stehen sie nur der Vollständigkeit halber."
        ),
        "deals": (
            "Die Kuratierte KI-Dealliste sammelt große KI-Schuldenemissionen mit Betrag, "
            "Datum und Quelle; in dieser These steht sie nur der Vollständigkeit halber."
        ),
        "oas_spreads": (
            "Die Kreditspreads (ICE BofA OAS) messen den Zinsabstand dreier OAS-Serien "
            "(gesamt, BBB, High Yield) für US-Unternehmensanleihen; in dieser These stehen "
            "sie nur der Vollständigkeit halber."
        ),
        THESIS_CROSS_CUTTING_SDI_KEY: (
            "Der Schuldendruck-Index fasst die Indikatoren thesenfest gewichtet zu einem "
            "Score je Land zusammen; er ist thesenübergreifend und steht hier als Kontext."
        ),
    },
}
