"""Konfigurierte Datenreihen und Abruf-Konstanten (design.md § 3, § 8, D-02, D-05, D-07).

Jede Konstante, die die Methodik-Seite oder den Abruf steuert, lebt hier: Serien mit
ihrer dokumentierten Verfügbarkeitsgrenze, die Endpunkte, die Retry-Regel der
keyless-Degrad-Stufe und die gepinnten Markt-Spans. Schwellen, Gewichte und die
Krisenliste folgen mit #1.3/#1.4.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

FRED = "fred"
YAHOO = "yahoo"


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


# FRED-Serien (design.md § 3, D-02). Haushalts-/Unternehmensquoten und die US-Kreditquote
# sind am 2026-12-13 gegen die FRED-Seiten geprüft (% of GDP, Quartal); die exakten
# Spannen und die Symbolwahl der Marktdaten sind live zu verifizieren in #1.6.
SERIES: tuple[Series, ...] = (
    Series("CRDQJPAPUBIS", FRED, "Kreditquote Japan (BIS, Variante APUBIS)", date(1964, 10, 1)),
    Series("CRDQJPANUBIS", FRED, "Kreditquote Japan (BIS, Variante ANUBIS)", date(1964, 10, 1)),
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
    Series(
        "QJPHAM770A",
        FRED,
        "Haushaltsschuldenquote Japan (BIS, adjusted, % BIP)",
        date(1964, 10, 1),
    ),
    Series(
        "QJPNAM770A",
        FRED,
        "Unternehmensschuldenquote Japan (BIS, adjusted, % BIP)",
        date(1964, 10, 1),
    ),
    Series("TDSP", FRED, "Debt-Service-Ratio der Haushalte, USA", date(1980, 1, 1)),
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
    Series(
        "^N225",
        YAHOO,
        "Nikkei 225 (Referenzindex)",
        date(1969, 1, 1),
        stooq_symbol="^nkx",
    ),
)

SERIES_BY_ID: dict[str, Series] = {series.id: series for series in SERIES}

# --- Abruf-Konstanten (design.md D-02, D-05, § 3, C-005) --------------------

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

FETCH_TIMEOUT_SECONDS = 30.0

# Quellen-Ausweis je Abruf in ``meta.json`` (FR-001, FR-003).
SOURCE_FRED_REST = "FRED (REST-API)"
SOURCE_FRED_KEYLESS = "FRED (fredgraph.csv)"
SOURCE_YAHOO = "Yahoo Finance (Chart API)"
SOURCE_STOOQ = "Stooq"

MODE_KEYED = "keyed"
MODE_KEYLESS = "keyless"
