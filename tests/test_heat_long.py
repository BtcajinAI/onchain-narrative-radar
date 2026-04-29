from narrative_radar.heat_long import (
    OIChange,
    build_coin_data,
    funding_trend,
    mcap_str,
    normalize_tickers,
    symbol_to_coin,
    volume_surge_ratio,
)


def test_volume_surge_ratio_uses_previous_days() -> None:
    assert volume_surge_ratio(300.0, [100.0, 100.0, 100.0, 100.0, 300.0]) == 3.0
    assert volume_surge_ratio(300.0, [100.0, 100.0]) == 0.0


def test_funding_trend_labels() -> None:
    assert funding_trend(-0.06) == "加速恶化"
    assert funding_trend(-0.02) == "转负"
    assert funding_trend(0.0) == "持平"
    assert funding_trend(0.02) == "回升"


def test_normalize_tickers_filters_usdt() -> None:
    tickers = normalize_tickers(
        {
            "BTCUSDT": {"priceChangePercent": "5", "quoteVolume": "1000", "lastPrice": "65000"},
            "BTCUSD": {"priceChangePercent": "5", "quoteVolume": "1000", "lastPrice": "65000"},
        }
    )
    assert list(tickers) == ["BTCUSDT"]
    assert tickers["BTCUSDT"]["px_chg"] == 5.0


def test_build_coin_data_combines_heat_and_oi() -> None:
    data = build_coin_data(
        ticker_map={"BTCUSDT": {"px_chg": 4.0, "vol": 100_000_000, "price": 65_000}},
        funding_map={"BTCUSDT": -0.0003},
        market_caps={"BTC": 1_200_000_000_000},
        heat_map={"BTC": 50},
        oi_map={"BTCUSDT": OIChange(oi_usd=5_000_000, d1h=2.0, d6h=9.0)},
        cg_trending={"BTC"},
        square_trending=set(),
        volume_surge={"BTC"},
    )
    coin = data["BTCUSDT"]
    assert coin.coin == "BTC"
    assert coin.fr_pct == -0.03
    assert coin.heat == 50
    assert coin.in_cg
    assert coin.vol_surge


def test_format_helpers() -> None:
    assert symbol_to_coin("ETHUSDT") == "ETH"
    assert mcap_str(1_500_000_000) == "$1.5B"
