"""Konfigurierte Datenreihen und ihre Quelle (design.md § 3, § 8).

Skelett: Nur Serienkennungen, die design.md § 3 belegt. Die Serienfamilien
Haushalts-/Unternehmensquote und Credit-Gap US verifiziert Ticket #1.2 live und
trägt sie hier ein; Schwellen, Gewichte und Krisenliste folgen mit #1.3/#1.4.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Series:
    """Eine konfigurierte Datenreihe mit Quelle und Anzeigetitel."""

    id: str
    source: str
    title: str


# Konfigurierte Serien (design.md § 3). Die JP-Gap-Varianten und der Margin-Proxy
# werden in Ticket #1.2 live gegen FRED verifiziert.
SERIES: tuple[Series, ...] = (
    Series("CRDQJPAPUBIS", "fred", "Kreditquote Japan (BIS, unadjusted, Variante APUBIS)"),
    Series("CRDQJPANUBIS", "fred", "Kreditquote Japan (BIS, unadjusted, Variante ANUBIS)"),
    Series("TDSP", "fred", "Debt-Service-Ratio der Haushalte, USA"),
    Series("BOGZ1FL663067003Q", "fred", "Margin Debt (Brokers' Margin Receivables), USA"),
    Series("NCBEILQ027S", "fred", "Marktkapitalisierung der Aktienmärkte, USA"),
    Series("BNKTTLA641N", "fred", "US-Bankausfälle je Jahr (FDIC)"),
    Series("T10Y3M", "fred", "Zinsdifferenz 10 Jahre minus 3 Monate, USA"),
    Series("T10Y2Y", "fred", "Zinsdifferenz 10 Jahre minus 2 Jahre, USA"),
    Series("^GSPC", "yahoo", "S&P 500 (Referenzindex)"),
    Series("^IXIC", "yahoo", "NASDAQ Composite (Referenzindex)"),
    Series("^N225", "yahoo", "Nikkei 225 (Referenzindex)"),
)
