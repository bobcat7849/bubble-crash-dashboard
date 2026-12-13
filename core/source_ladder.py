"""Source-Ladder (design.md D-04): frisch → stale → fehlend.

Skelett: Der Offline-Stub über einen leeren Cache weist jede konfigurierte
Serie als Lücke aus (FR-004-Form). Frisch/stale und der Fehlertext je Serie
folgen mit Ticket #1.2.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from core import cache

MISSING_TEXT = "nicht verfügbar"
NO_CACHE_ENTRY = "kein Cache-Eintrag"


@dataclass(frozen=True)
class Gap:
    """Eine als Lücke ausgewiesene Serie (FR-004)."""

    series_id: str
    reason: str

    def line(self) -> str:
        return f"{self.series_id}: {MISSING_TEXT} ({self.reason})"


def gaps_from_cache(cache_dir: Path, series_ids: Iterable[str]) -> tuple[Gap, ...]:
    """Lücke für jede konfigurierte Serie, die im Cache fehlt."""

    return tuple(
        Gap(series_id, NO_CACHE_ENTRY)
        for series_id in series_ids
        if not cache.has_series(cache_dir, series_id)
    )
