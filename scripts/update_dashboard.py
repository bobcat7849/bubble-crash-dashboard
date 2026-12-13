"""Offline-Einstiegspunkt der Pipeline (design.md § 8, § 9).

Skelett: Führt den Lauf über einen vorhandenen Cache und weist jede Serie aus,
die dort fehlt (FR-004-Form). Die Fetch-, Indikatoren- und Render-Schritte
kommen mit den Tickets #1.2–#1.5.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from core import config, source_ladder


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Offline-Lauf über den Cache; weist Lücken statt Abbruch aus.",
    )
    parser.add_argument("--from-cache", type=Path, required=True, metavar="DIR")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    gaps = source_ladder.gaps_from_cache(args.from_cache, [series.id for series in config.SERIES])

    print(f"Lauf über den Cache {args.from_cache}, Stichtag {args.as_of.isoformat()}")
    print("Lücken-Ausweis:")
    for gap in gaps:
        print(f"  {gap.line()}")
    print(f"{len(gaps)} von {len(config.SERIES)} Serien {source_ladder.MISSING_TEXT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
