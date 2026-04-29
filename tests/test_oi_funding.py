from datetime import datetime, timedelta

from narrative_radar.oi_funding import (
    calculate_oi_change,
    calculate_oi_segments,
    fmt_mcap,
    fmt_views,
    is_duplicate,
    is_strong_oi_rising,
)


def test_calculates_four_oi_segments() -> None:
    values = [100.0] * 12 + [110.0] * 12 + [120.0] * 12 + [130.0] * 12
    assert calculate_oi_segments(values) == [100.0, 110.0, 120.0, 130.0]


def test_strong_oi_rising_requires_increasing_segments_and_threshold() -> None:
    segments = [100.0, 103.0, 107.0, 109.0]
    assert is_strong_oi_rising(segments, min_change_pct=8)
    assert not is_strong_oi_rising([100.0, 111.0, 109.0, 120.0], min_change_pct=8)
    assert not is_strong_oi_rising([100.0, 101.0, 102.0, 103.0], min_change_pct=8)


def test_calculates_oi_change() -> None:
    assert calculate_oi_change([100.0, 110.0, 120.0, 130.0]) == 30.0
    assert calculate_oi_change([]) == 0.0


def test_duplicate_window() -> None:
    recent = datetime.now().isoformat()
    old = (datetime.now() - timedelta(hours=25)).isoformat()
    assert is_duplicate("BTCUSDT", {"BTCUSDT": recent}, 24)
    assert not is_duplicate("BTCUSDT", {"BTCUSDT": old}, 24)
    assert not is_duplicate("ETHUSDT", {"BTCUSDT": recent}, 24)


def test_format_helpers() -> None:
    assert fmt_mcap(1_500_000_000) == "$1.50B"
    assert fmt_mcap(42_000_000) == "$42.0M"
    assert fmt_views(1_250_000) == "1.2M"
    assert fmt_views(12_300) == "12K"
