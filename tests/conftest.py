"""Gemeinsame Fixtures; QA-Testdesign TC-2.2: die Suite läuft ohne Netz."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest

EMPTY_CACHE = Path(__file__).resolve().parent / "fixtures" / "empty_cache"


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
