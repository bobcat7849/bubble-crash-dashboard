"""Einstiegspunkt der Pipeline (design.md § 8, § 9): ``--refresh`` holt, ``--from-cache`` liest.

Ohne ``--refresh`` läuft der Lauf rein offline über einen vorhandenen Cache und weist jede
Serie aus, die dort fehlt (FR-004-Form). Mit ``--refresh`` holt die Pipeline zuerst alle
Serien (FRED keyed bzw. keyless, Yahoo/Stooq) in den Cache und weist Lücken danach aus.
Nur ein Totalausfall aller Quellen endet mit Exit 1 (D-04); ein Lauf über einen leeren
Cache ist kein Ausfall und endet mit 0.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from core import config, source_ladder


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Pipeline-Lauf über den Cache; weist Lücken statt Abbruch aus.",
    )
    parser.add_argument("--from-cache", type=Path, required=True, metavar="DIR")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Quellen vorher abrufen und den Cache füllen (FRED keyed/keyless, Yahoo/Stooq).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    total_failure = False

    if args.refresh:
        report = source_ladder.refresh_cache(args.from_cache, args.as_of)
        gaps = report.gaps
        total_failure = report.all_missing
        mode_line = f", Modus {report.mode}"
    else:
        gaps = source_ladder.gaps_from_cache(args.from_cache, config.SERIES, args.as_of)
        mode_line = ", offline über den Cache"

    print(f"Lauf über den Cache {args.from_cache}, Stichtag {args.as_of.isoformat()}{mode_line}")
    print("Lücken-Ausweis:")
    for gap in gaps:
        print(f"  {gap.line()}")
    print(f"{len(gaps)} von {len(config.SERIES)} Serien {source_ladder.MISSING_TEXT}")

    if total_failure:
        print("Totalausfall: keine Quelle lieferte eine Serie (D-04)")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
