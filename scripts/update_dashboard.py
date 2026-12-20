"""Einstiegspunkt der Pipeline (design.md § 2, § 7, § 8): holen, auswerten, rendern.

``--refresh`` holt zuerst alle Serien (FRED keyed bzw. keyless, Yahoo/Stooq) in den
Cache; ohne ``--refresh`` läuft der Lauf rein offline über einen vorhandenen Cache und
weist jede Serie aus, die dort fehlt (FR-004-Form). Danach bilden die Indikatoren/SDI-
und Backtest-Schicht den Ausweis, und ``generators/render.py`` schreibt
``site/dashboard.html`` + ``site/data/dashboard_data.json`` (FR-018).

``--publish`` bereitet den monatlichen Snapshot-Commit lokal vor (ersetzt
``dashboard.html`` + ``data/dashboard_data.json``, hängt ``data/history/YYYY-MM.json``
an) und meldet den ausstehenden Push; gepusht wird nie (Fleet-Politik, C-008).
Nur ein Totalausfall aller Quellen endet mit Exit 1 (D-04).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from datetime import date
from pathlib import Path

from core import cache, config, source_ladder
from generators import render

DEFAULT_OUT_DIR = Path("site")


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
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_DIR,
        metavar="DIR",
        help="Ausgabeverzeichnis des Pages-Artifacts (Default: site).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Snapshot-Commit lokal vorbereiten und den ausstehenden Push melden (pusht nie).",
    )
    return parser


def _git(repo_root: Path, *arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repo_root), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"git {' '.join(arguments)} fehlgeschlagen: {detail}")
    return result


def publish_snapshot(site_dir: Path, as_of: date, repo_root: Path | None = None) -> bool:
    """Snapshot-Dateien ersetzen/anhängen und lokal committen; nie pushen (D-12).

    Wiederholung im selben Monat ersetzt ``data/history/YYYY-MM.json`` statt ein
    zweites File anzulegen (NFR-006-Drossel). Unveränderte Inhalte erzeugen keinen
    Commit.
    """

    root = Path.cwd() if repo_root is None else repo_root
    month = as_of.strftime("%Y-%m")
    dashboard_source = site_dir / render.DASHBOARD_NAME
    data_source = site_dir / render.DATA_DIR_NAME / render.DATA_NAME
    targets = (
        (dashboard_source, root / render.DASHBOARD_NAME),
        (data_source, root / render.DATA_DIR_NAME / render.DATA_NAME),
        (data_source, root / render.DATA_DIR_NAME / "history" / f"{month}.json"),
    )
    for source, destination in targets:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)

    paths = (
        render.DASHBOARD_NAME,
        f"{render.DATA_DIR_NAME}/{render.DATA_NAME}",
        f"{render.DATA_DIR_NAME}/history/{month}.json",
    )
    _git(root, "add", "--", *paths)
    staged = _git(root, "diff", "--cached", "--quiet", "--", *paths, check=False)
    if staged.returncode == 0:
        print("Snapshot unverändert — kein Commit (NFR-006-Drossel)")
        return False
    _git(root, "commit", "-m", f"Dashboard-Snapshot {month}", "--", *paths)
    print(f"Commit lokal erzeugt: Dashboard-Snapshot {month}")
    print("Ausstehender Push: Fleet-Politik — der Mensch pusht (git push).")
    return True


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    total_failure = False

    if args.refresh:
        report = source_ladder.refresh_cache(args.from_cache, args.as_of)
        gaps = report.gaps
        total_failure = report.all_missing
        mode = report.mode
        mode_line = f", Modus {mode}"
    else:
        gaps = source_ladder.gaps_from_cache(
            args.from_cache,
            config.SERIES,
            args.as_of,
            firms=config.AI_BASKET,
        )
        meta_mode = cache.read_meta(args.from_cache).get("mode")
        mode = str(meta_mode) if meta_mode else "offline"
        mode_line = ", offline über den Cache"

    print(f"Lauf über den Cache {args.from_cache}, Stichtag {args.as_of.isoformat()}{mode_line}")
    print("Lücken-Ausweis:")
    for gap in gaps:
        print(f"  {gap.line()}")
    print(f"{len(gaps)} von {len(config.SERIES)} Serien {source_ladder.MISSING_TEXT}")

    result = render.render_dashboard(
        args.from_cache,
        args.as_of,
        args.out,
        gaps=gaps,
        mode=mode,
    )
    print(f"Dashboard: {result.html_path} + {result.json_path}")

    if args.publish:
        try:
            publish_snapshot(args.out, args.as_of)
        except RuntimeError as error:
            print(str(error))
            return 1

    if total_failure:
        print("Totalausfall: keine Quelle lieferte eine Serie (D-04)")
        return 1
    return 0


if __name__ == "__main__":
    config.load_dotenv()
    raise SystemExit(main())
