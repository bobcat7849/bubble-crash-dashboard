"""Leading-Indikatoren aus D-51 (FR-028–FR-030): Schwellen, Ableitung, Rendering."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest

from core import cache, config, indicators
from generators import render

REPO_ROOT = Path(__file__).resolve().parents[1]
CORE_FIXTURES = REPO_ROOT / "tests" / "fixtures" / "core"
AS_OF = date(2026, 12, 1)

CORE_SERIES: dict[str, str] = {
    "credit_us": "QUSPAM770A",
    "household_us": "QUSHAM770A",
    "corp_us": "QUSNAM770A",
    "tdsp_us": "TDSP",
    "margin_us": "BOGZ1FL663067003Q",
    "mktcap_us": "NCBEILQ027S",
    "bankfail_us": "BNKTTLA641N",
    "t10y3m_us": "T10Y3M",
    "gdp_us": "GDP",
}


def _quarter_dates(start_year: int, count: int) -> list[date]:
    dates: list[date] = []
    year, month = start_year, 1
    for _ in range(count):
        dates.append(date(year, month, 1))
        month += 3
        if month > 12:
            year, month = year + 1, month - 12
    return dates


def _seed(tmp_path: Path) -> Path:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for name, series_id in CORE_SERIES.items():
        shutil.copyfile(CORE_FIXTURES / f"{name}.csv", cache_dir / f"{series_id}.csv")
    return cache_dir


def test_tc_d51_new_indicator_config_pins() -> None:
    assert config.SERIES_BY_ID["QUSR628BIS"].source == config.FRED
    assert config.SERIES_BY_ID["QUSR628BIS"].start == date(1970, 1, 1)
    assert config.SERIES_BY_ID["DRTSCILM"].source == config.FRED
    assert config.SERIES_BY_ID["DRTSCILM"].start == date(1990, 4, 1)
    assert config.SERIES_BY_ID[config.BIS_DSR_SERIES_ID].source == config.BIS
    assert config.SERIES_BY_ID[config.BIS_DSR_SERIES_ID].start == date(1999, 1, 1)
    assert config.COUNTRY_SERIES["USA"][config.KEY_HOUSE_PRICE_GAP] == ("QUSR628BIS",)
    assert config.COUNTRY_SERIES["USA"][config.KEY_SLOOS_CI] == ("DRTSCILM",)
    assert config.COUNTRY_SERIES["USA"][config.KEY_BIS_DSR] == (config.BIS_DSR_SERIES_ID,)
    assert config.COUNTRY_SERIES["USA"][config.KEY_YIELD_10Y2Y] == ("T10Y2Y",)

    for key in (
        config.KEY_HOUSE_PRICE_GAP,
        config.KEY_SLOOS_CI,
        config.KEY_BIS_DSR,
        config.KEY_YIELD_10Y2Y,
    ):
        spec = config.INDICATOR_BY_KEY[key]
        assert spec.family == config.FAMILY_OBSERVATION
        assert spec.weight == 0.0
        assert spec.has_signal_threshold is True

    assert config.KEY_HOUSE_PRICE_GAP in config.thesis_indicator_keys("these_1")
    assert config.KEY_HOUSE_PRICE_GAP in config.thesis_indicator_keys("these_2")
    assert config.KEY_SLOOS_CI in config.thesis_indicator_keys("these_2")
    assert config.KEY_BIS_DSR in config.thesis_indicator_keys("these_2")
    assert config.KEY_YIELD_10Y2Y not in config.thesis_indicator_keys("these_3")
    assert config.KEY_YIELD_10Y2Y in config.backtest_indicator_keys("these_3")
    assert config.THESIS_ROLE_ROBUSTNESS_DE == "Robustheitscheck (nicht Urteilsbasis)"


def test_tc_d51_house_price_gap_uses_one_sided_hp_and_has_signal(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    values = [100.0] * 41 + [200.0]
    dates = _quarter_dates(2015, len(values))
    cache.write_series_csv(
        cache.series_path(cache_dir, "QUSR628BIS"),
        [cache.Observation(day, value) for day, value in zip(dates, values, strict=True)],
    )
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    reading = next(item for item in history.current if item.key == config.KEY_HOUSE_PRICE_GAP)
    assert reading.available is True
    assert reading.value is not None
    assert reading.value > config.HOUSE_PRICE_GAP_SIGNAL_THRESHOLD_PERCENT
    assert reading.signal is True

    # Lookahead-Wächter: spätere Werte ändern frühere Gaps nicht.
    base = indicators.one_sided_hp_gap(values, lam=config.HP_FILTER_LAMBDA_PROPERTY)
    extended = values + [500.0]
    assert (
        indicators.one_sided_hp_gap(extended, lam=config.HP_FILTER_LAMBDA_PROPERTY)[: len(base)]
        == base
    )
    assert base[config.HP_FILTER_WARMUP_QUARTERS - 2] is None


def test_tc_d51_sloos_signal_edges_and_unavailable(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    dates = _quarter_dates(2024, 2)
    cache.write_series_csv(
        cache.series_path(cache_dir, "DRTSCILM"),
        [cache.Observation(dates[0], 20.0), cache.Observation(dates[1], 20.0)],
    )
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    reading = next(item for item in history.current if item.key == config.KEY_SLOOS_CI)
    assert reading.available is True
    assert reading.signal is False

    cache.write_series_csv(
        cache.series_path(cache_dir, "DRTSCILM"),
        [cache.Observation(dates[0], 20.0), cache.Observation(dates[1], 20.1)],
    )
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    reading = next(item for item in history.current if item.key == config.KEY_SLOOS_CI)
    assert reading.signal is True

    missing = indicators.country_history(tmp_path / "empty", "USA", AS_OF)
    reading = next(item for item in missing.current if item.key == config.KEY_SLOOS_CI)
    assert reading.available is False
    assert reading.note_de == "nicht verfügbar"


def test_tc_d51_bis_dsr_deviation_uses_expanding_mean(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    dates = _quarter_dates(2024, 3)
    cache.write_series_csv(
        cache.series_path(cache_dir, config.BIS_DSR_SERIES_ID),
        [
            cache.Observation(dates[0], 10.0),
            cache.Observation(dates[1], 10.0),
            cache.Observation(dates[2], 13.0),
        ],
    )
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    reading = next(item for item in history.current if item.key == config.KEY_BIS_DSR)
    assert reading.available is True
    assert reading.value == pytest.approx(13.0 - (10.0 + 10.0 + 13.0) / 3)
    assert reading.signal is True
    assert reading.note_de is not None
    assert "DSR 13,0 %" in reading.note_de
    assert "Mittel 11,0 %" in reading.note_de

    cache.write_series_csv(
        cache.series_path(cache_dir, config.BIS_DSR_SERIES_ID),
        [
            cache.Observation(dates[0], 10.0),
            cache.Observation(dates[1], 10.0),
            cache.Observation(dates[2], 12.0),
        ],
    )
    history = indicators.country_history(cache_dir, "USA", AS_OF)
    reading = next(item for item in history.current if item.key == config.KEY_BIS_DSR)
    assert reading.value == pytest.approx(12.0 - (10.0 + 10.0 + 12.0) / 3)
    assert reading.signal is False


def test_tc_d51_robustness_check_is_not_verdict_basis(tmp_path: Path) -> None:
    cache_dir = _seed(tmp_path)
    dates = _quarter_dates(2025, 2)
    cache.write_series_csv(
        cache.series_path(cache_dir, "T10Y2Y"),
        [cache.Observation(dates[0], -0.5), cache.Observation(dates[1], -0.5)],
    )
    result = render.render_dashboard(cache_dir, AS_OF, tmp_path / "site", mode="offline")
    document = result.document
    html = result.html_path.read_text(encoding="utf-8")

    assert config.KEY_YIELD_10Y2Y not in [
        row["key"] for row in document["theses"]["these_3"]["evidence"]
    ]
    table = render._js_config()["backtest_tables"]["these_3"]
    robustness_row = next(row for row in table if row["key"] == config.KEY_YIELD_10Y2Y)
    assert robustness_row["role_de"] == config.THESIS_ROLE_ROBUSTNESS_DE
    assert robustness_row["sentence_de"]
    ratings = document["backtest"]["countries"][0]["indicator_ratings"]
    rating = next(row for row in ratings if row["key"] == config.KEY_YIELD_10Y2Y)
    assert rating["role_de"] == config.THESIS_ROLE_ROBUSTNESS_DE
    assert rating["theses"] == ["these_3"]
    assert "Robustheitscheck" in html
