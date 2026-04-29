from datetime import datetime, timedelta, timezone

from narrative_radar.market_scanner import (
    EnvironmentCheck,
    MarketSignal,
    OpenCandidate,
    build_paper_trade,
    filter_tickers,
    in_cooldown,
    score_btc_environment,
    score_sentiment,
    score_volume,
)


def test_filter_tickers_keeps_usdt_and_volume() -> None:
    tickers = [
        {"symbol": "BTCUSDT", "quoteVolume": "12000000"},
        {"symbol": "ETHUSDT", "quoteVolume": "9000000"},
        {"symbol": "BTCUSD", "quoteVolume": "99999999"},
    ]
    result = filter_tickers(tickers, min_volume_m=10)
    assert [item["symbol"] for item in result] == ["BTCUSDT"]


def test_environment_scoring_helpers() -> None:
    assert score_btc_environment(-1.0, "long")[0] == 1
    assert score_btc_environment(-6.0, "long")[0] == -1
    assert score_btc_environment(1.0, "short")[0] == 1
    assert score_sentiment(20, "long")[0] == 1
    assert score_sentiment(80, "short")[0] == 1
    assert score_volume(60_000_000)[0] == 1
    assert score_volume(5_000_000)[0] == -1


def test_build_paper_trade_long_levels() -> None:
    candidate = OpenCandidate(
        symbol="BTCUSDT",
        price=100.0,
        volume_usdt=100_000_000,
        signal=MarketSignal(
            type="extreme_neg_funding",
            direction="long",
            strength="A",
            reason="test",
            sl_pct=0.08,
            tp_pct=0.12,
        ),
        environment=EnvironmentCheck(True, 4, {"verdict": "ok"}, "A"),
    )
    trade = build_paper_trade(candidate, trade_id="001", balance=100.0, position_pct=30.0, leverage=3.0)
    assert trade["margin_usd"] == 30.0
    assert trade["notional_usd"] == 90.0
    assert trade["stop_loss"] == 92.0
    assert trade["take_profit"] == 112.00000000000001
    assert trade["status"] == "open"


def test_build_paper_trade_short_levels() -> None:
    candidate = OpenCandidate(
        symbol="ETHUSDT",
        price=100.0,
        volume_usdt=100_000_000,
        signal=MarketSignal(
            type="extreme_pos_funding",
            direction="short",
            strength="S",
            reason="test",
            sl_pct=0.10,
            tp_pct=0.15,
        ),
        environment=EnvironmentCheck(True, 5, {"verdict": "ok"}, "S"),
    )
    trade = build_paper_trade(candidate, trade_id="002", balance=100.0, position_pct=30.0, leverage=3.0)
    assert trade["stop_loss"] == 110.00000000000001
    assert trade["take_profit"] == 85.0


def test_cooldown_window() -> None:
    now = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    state = {"last_opens": {"BTCUSDT": now.isoformat()}}
    assert in_cooldown("BTCUSDT", state, cooldown_hours=4)
    old = now - timedelta(hours=5)
    assert not in_cooldown("BTCUSDT", {"last_opens": {"BTCUSDT": old.isoformat()}}, cooldown_hours=4)
