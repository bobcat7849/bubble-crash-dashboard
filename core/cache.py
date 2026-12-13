"""Cache-Format-Eigentümer (design.md D-03, § 8): ``cache/<serie>.csv`` + ``meta.json``.

Eine Verantwortlichkeit, ein Eigentümer: dieses Modul schreibt und liest die Roh-CSV
je Serie und die eine ``meta.json`` des Laufs — Quelle, Serie, Zeitraum (Span),
Abrufzeitpunkt, Modus und Ladder-Status (FR-001, FR-003, TC-5.6). Der Cache ist
git-ignored und nie committet (NFR-006). Fehlende Marker (``.``, ``NA``, leer) werden
nie aufgefüllt, sondern verworfen (FR-004).
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

MISSING_MARKERS = frozenset({"", ".", "NA", "N/A", "NaN"})
SERIES_SUFFIX = ".csv"
META_FILE = "meta.json"
META_SCHEMA = 1


@dataclass(frozen=True, order=True)
class Observation:
    """Ein normalisierter Datum/Wert-Punkt einer Cache-Serie."""

    date: date
    value: float


@dataclass(frozen=True)
class FetchedSeries:
    """Ergebnis eines frischen Abrufs, so geformt, dass ``meta.json`` es aufnehmen kann."""

    observations: Sequence[Observation]
    source: str
    url: str
    mode: str


def series_path(cache_dir: Path, series_id: str) -> Path:
    """Pfad der Roh-CSV einer Serie im Cache-Verzeichnis."""

    return cache_dir / f"{series_id}{SERIES_SUFFIX}"


def has_series(cache_dir: Path, series_id: str) -> bool:
    """True, wenn die Serie im Cache liegt."""

    return series_path(cache_dir, series_id).is_file()


def format_value(value: float) -> str:
    """Feste Dezimalprägung der Roh-CSV (NFR-003)."""

    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return text or "0"


def write_series_csv(path: Path, observations: Sequence[Observation]) -> None:
    """Eine deterministische ``date,value``-CSV schreiben, nach Datum sortiert."""

    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(observations, key=lambda observation: observation.date)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("date,value\n")
        for observation in ordered:
            handle.write(f"{observation.date.isoformat()},{format_value(observation.value)}\n")


def read_series_csv(path: Path) -> list[Observation]:
    """Eine ``date,value``-CSV lesen; fehlende Marker und Müll werden verworfen."""

    by_date: dict[date, float] = {}
    try:
        handle = path.open(newline="", encoding="utf-8")
    except OSError:
        return []
    with handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames or []
        if "date" not in fields or "value" not in fields:
            return []
        for row in reader:
            raw_date = (row.get("date") or "").strip()
            raw_value = (row.get("value") or "").strip()
            if not raw_date or raw_value in MISSING_MARKERS:
                continue
            try:
                observation_date = date.fromisoformat(raw_date)
                value = float(raw_value)
            except ValueError:
                continue
            if math.isfinite(value):
                by_date[observation_date] = value
    return [
        Observation(observation_date, by_date[observation_date])
        for observation_date in sorted(by_date)
    ]


def read_meta(cache_dir: Path) -> dict[str, Any]:
    """Die ``meta.json`` eines Cache-Verzeichnisses; fehlend oder kaputt liest als ``{}``."""

    path = cache_dir / META_FILE
    if not path.is_file():
        return {}
    try:
        document: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return document if isinstance(document, dict) else {}


def read_series_entries(cache_dir: Path) -> dict[str, dict[str, Any]]:
    """Die Serien-Einträge aus ``meta.json``, keyed nach Serienkennung."""

    entries = read_meta(cache_dir).get("series")
    if not isinstance(entries, dict):
        return {}
    return {str(key): value for key, value in entries.items() if isinstance(value, dict)}


def series_entry(
    *,
    series_id: str,
    title: str,
    source: str,
    url: str,
    mode: str,
    status: str,
    fetched_at: str,
    period_start: date,
    period_end: date,
    file_name: str | None,
    note_de: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Einen Serien-Eintrag in der gepinnten ``meta.json``-Form bauen (TC-5.6)."""

    return {
        "series": series_id,
        "title": title,
        "source": source,
        "url": url,
        "mode": mode,
        "status": status,
        "span": {"start": period_start.isoformat(), "end": period_end.isoformat()},
        "fetched_at": fetched_at,
        "file": file_name,
        "note_de": note_de,
        "error": error,
    }


def write_meta(
    cache_dir: Path,
    entries: Mapping[str, Mapping[str, Any]],
    *,
    mode: str,
    as_of: date,
    fetched_at: str,
) -> None:
    """Die eine ``meta.json`` des Laufs schreiben (sortierte Keys, feste Form)."""

    document: dict[str, Any] = {
        "schema": META_SCHEMA,
        "as_of": as_of.isoformat(),
        "fetched_at": fetched_at,
        "mode": mode,
        "series": {series_id: dict(entry) for series_id, entry in entries.items()},
    }
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / META_FILE).write_text(
        json.dumps(document, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
