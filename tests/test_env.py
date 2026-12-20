"""Tests für den lokalen .env-Loader (Fleet-Konvention; echte Env hat Vorrang)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from core import config


def test_load_dotenv_reads_known_keys_and_ignores_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(config.ALPHA_VANTAGE_API_KEY_ENV, raising=False)
    monkeypatch.delenv(config.FRED_API_KEY_ENV, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Kommentar\n"
        f'{config.ALPHA_VANTAGE_API_KEY_ENV}="from-dotenv"\n'
        f"{config.FRED_API_KEY_ENV}='fred-dotenv'\n"
        "UNKNOWN_KEY=ignored\n",
        encoding="utf-8",
    )

    config.load_dotenv(env_file)

    assert os.environ[config.ALPHA_VANTAGE_API_KEY_ENV] == "from-dotenv"
    assert os.environ[config.FRED_API_KEY_ENV] == "fred-dotenv"
    assert "UNKNOWN_KEY" not in os.environ


def test_load_dotenv_existing_environment_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(config.ALPHA_VANTAGE_API_KEY_ENV, "from-env")
    env_file = tmp_path / ".env"
    env_file.write_text(f"{config.ALPHA_VANTAGE_API_KEY_ENV}=from-dotenv\n", encoding="utf-8")

    config.load_dotenv(env_file)

    assert os.environ[config.ALPHA_VANTAGE_API_KEY_ENV] == "from-env"


def test_load_dotenv_missing_file_is_a_noop(tmp_path: Path) -> None:
    config.load_dotenv(tmp_path / "does-not-exist.env")
