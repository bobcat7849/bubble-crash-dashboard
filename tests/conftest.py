"""Gemeinsame Fixtures; QA-Testdesign TC-2.2: die Suite läuft ohne Netz."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NoReturn

import pytest

EMPTY_CACHE = Path(__file__).resolve().parent / "fixtures" / "empty_cache"


def summary_parts(html: str, section_id: str) -> tuple[str, str]:
    """Titel und Hinweis einer Sektion markup-agnostisch aus dem Summary lesen."""

    block = re.search(
        rf'<details[^>]*\bid="{re.escape(section_id)}"[^>]*>(.*?)</details>',
        html,
        re.DOTALL,
    )
    assert block is not None
    summary = re.search(r"<summary[^>]*>(.*?)</summary>", block.group(1), re.DOTALL)
    assert summary is not None
    inner = summary.group(1)
    assert len(re.findall(r"<h2\b", inner)) == 1
    heading = re.search(r"<h2[^>]*>(.*?)</h2>", inner, re.DOTALL)
    assert heading is not None
    title = " ".join(re.sub(r"<[^>]+>", " ", heading.group(1)).split())
    rest = inner[: heading.start()] + inner[heading.end() :]
    hint = " ".join(re.sub(r"<[^>]+>", " ", rest).split())
    return title, hint


@pytest.fixture(name="summary_parts")
def _summary_parts_fixture() -> Callable[[str, str], tuple[str, str]]:
    return summary_parts


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Jeder Socket-Aufbau scheitert: kein Test verlässt die Maschine (TC-2.2)."""

    # CLI-Kinder entkommen diesem In-Process-Patch: die No-Netz-Garantie für
    # Subprozesse ruht auf dem --from-cache-Seam (Review-Suggestion #1.1); die
    # #1.2-Tests dürfen diese Lücke nicht stillschweigend aufreißen.

    def blocked(*args: object, **kwargs: object) -> NoReturn:
        raise RuntimeError("Netzwerkzugriff im Test blockiert (TC-2.2)")

    monkeypatch.setattr("socket.socket", blocked)
    yield


@pytest.fixture
def empty_cache_dir(tmp_path: Path) -> Path:
    """Leerer Cache-Baum aus ``tests/fixtures/empty_cache`` unter ``tmp_path``."""

    destination = tmp_path / "cache"
    shutil.copytree(EMPTY_CACHE, destination)
    assert not list(destination.glob("*.csv"))
    return destination
