"""Cache-Format-Eigentümer (design.md § 3, § 8): ``cache/<serie>.csv`` + ``meta.json``.

Skelett: Lesen/Schreiben und die Meta-Form (Quelle, Serie, Abrufzeitpunkt)
liefert Ticket #1.2.
"""

from __future__ import annotations

from pathlib import Path

SERIES_SUFFIX = ".csv"
META_FILE = "meta.json"


def series_path(cache_dir: Path, series_id: str) -> Path:
    """Pfad der Roh-CSV einer Serie im Cache-Verzeichnis."""

    return cache_dir / f"{series_id}{SERIES_SUFFIX}"


def has_series(cache_dir: Path, series_id: str) -> bool:
    """True, wenn die Serie im Cache liegt."""

    return series_path(cache_dir, series_id).is_file()
