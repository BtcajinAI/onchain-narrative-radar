from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .clients import HTTPClient, TelegramNotifier
from .config import MarketScannerSettings
from .oi_funding import BINANCE_FAPI, load_json, save_json

TZ_UTC8 = timezone(timedelta(hours=8))


@dataclass(slots=True)
class MarketSignal:
    type: str
    direction: str
    strength: str
    reason: str
    sl_pct: float
    tp_pct: float


@dataclass(slots=True)
class EnvironmentCheck:
    passed: bool
    score: int
    analysis: dict[str, str]
    adjusted_strength: str


@dataclass(slots=True)
class OpenCandidate:
    symbol: str
    price: float
    volume_usdt: float
    signal: MarketSignal
    environment: EnvironmentCheck


class MarketScannerClient:
    def __init__(self, http: HTTPClient, logger: logging.Logger | None = None) -> None:
        self.http = http
        self.log = logger or logging.getLogger(__name__)

    def all_tickers(self) -> list[dict[str, Any]]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/ticker/24hr", timeout=10)
        return data if isinstance(data, list) else []

    def funding_rates(self) -> dict[str, float]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/premiumIndex", timeout=10)
        if not isinstance(data, list):
            return {}
        return {
            str(item["symbol"]): _as_float(item.get("lastFundingRate")) * 100
            for item in data
            if item.get("symbol")
        }

    def funding_history(self, symbol: str, *, limit: int = 8) -> list[float]:
        data = self.http.get_json(
            f"{BINANCE_FAPI}/fapi/v1/fundingRate",
            params={"symbol": symbol, "limit": limit},
            timeout=10,
        )
        if not isinstance(data, list):
            return []
        return [_as_float(item.get("fundingRate")) * 100 for item in data]

    def open_interest(self, symbol: str) -> float:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/openInterest", params={"symbol": symbol}, timeout=10)
        return _as_float(data.get("openInterest")) if isinstance(data, dict) else 0.0

    def klines(self, symbol: str, *, interval: str = "1h", limit: int = 6) -> list[list[Any]]:
        data = self.http.get_json(
            f"{BINANCE_FAPI}/fapi/v1/klines",
            params={"symbol": symbol, "interval": interval, "limit": limit},
            timeout=10,
        )
        return data if isinstance(data, list) else []

    def ticker(self, symbol: str) -> dict[str, Any]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/ticker/24hr", params={"symbol": symbol}, timeout=5)
        return data if isinstance(data, dict) else {}

    def fear_greed_index(self) -> int | None:
        data = self.http.get_json("https://api.alternative.me/fng/", timeout=5)
        try:
            if isinstance(data, dict):
                return int(data["data"][0]["value"])
        except (KeyError, IndexError, TypeError, ValueError):
            return None
        return None


class PaperMarketScanner:
    """Signal scanner that records paper trades only.

    It never sends orders to an exchange. The persisted trades are a local
    simulation ledger for reviewing strategy behavior.
    """

    def __init__(
        self,
        settings: MarketScannerSettings,
        *,
        http: HTTPClient | None = None,
        client: MarketScannerClient | None = None,
        notifier: TelegramNotifier | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)
        self.http = http or HTTPClient(settings, self.log)
        self.client = client or MarketScannerClient(self.http, self.log)
        self.notifier = notifier or TelegramNotifier(self.http, settings, self.log)

    def run_once(self) -> tuple[int, int]:
        candidates = self.scan()
        opened = self.open_paper_trades(candidates)
        if opened:
            self.notifier.send(format_opened_trades(opened))
        self.log.info("done: candidates=%d paper_opened=%d", len(candidates), len(opened))
        return len(opened), len(candidates)

    def run_forever(self) -> None:
        self.log.info("paper market scanner started; interval=%ss", self.settings.scan_interval)
        while True:
            try:
                self.run_once()
            except Exception as exc:
                self.log.exception("market scan failed: %s", exc)
            time.sleep(self.settings.scan_interval)

    def scan(self) -> list[OpenCandidate]:
        tickers = self.client.all_tickers()
        funding_rates = self.client.funding_rates()
        filtered = filter_tickers(tickers, min_volume_m=self.settings.min_volume_m)
        if self.settings.max_symbols > 0:
            filtered = filtered[: self.settings.max_symbols]

        self.log.info("market scan: %d symbols after filters", len(filtered))
        candidates: list[OpenCandidate] = []
        for ticker in filtered:
            symbol = str(ticker.get("symbol", ""))
            if not symbol:
                continue
            funding_rate = funding_rates.get(symbol, 0.0)
            signal = first_signal(
                [
                    self.detect_extreme_negative_funding(symbol, funding_rate),
                    self.detect_extreme_positive_funding(symbol, funding_rate),
                    self.detect_crash_bounce(ticker),
                    self.detect_pump_short(ticker),
                ]
            )
            if not signal:
                continue

            environment = self.check_environment(symbol, ticker, signal)
            if not environment.passed:
                self.log.info("skip %s %s: %s", symbol, signal.type, environment.analysis.get("verdict", "failed"))
                continue

            candidates.append(
                OpenCandidate(
                    symbol=symbol,
                    price=_as_float(ticker.get("lastPrice")),
                    volume_usdt=_as_float(ticker.get("quoteVolume")),
                    signal=signal,
                    environment=environment,
                )
            )
        return sorted(candidates, key=lambda item: strength_rank(item.signal.strength), reverse=True)

    def open_paper_trades(self, candidates: list[OpenCandidate]) -> list[dict[str, Any]]:
        data = load_trades(self.settings.initial_balance, self.settings.trades_file)
        state = load_state(self.settings.state_file)
        opened: list[dict[str, Any]] = []
        open_positions = [trade for trade in data["trades"] if trade.get("status") == "open"]
        available_slots = max(0, self.settings.max_open_positions - len(open_positions))
        if available_slots <= 0:
            self.log.info("max open paper positions reached")
            return []

        balance = get_balance(data, self.settings.initial_balance)
        for candidate in candidates:
            if len(opened) >= available_slots:
                break
            if has_open_position(data, candidate.symbol):
                continue
            if in_cooldown(candidate.symbol, state, self.settings.cooldown_hours):
                continue

            trade = build_paper_trade(
                candidate,
                trade_id=next_id(data),
                balance=balance,
                position_pct=self.settings.position_pct,
                leverage=self.settings.leverage,
            )
            opened.append(trade)
            if not self.settings.dry_run:
                data["trades"].append(trade)
                state.setdefault("last_opens", {})[candidate.symbol] = now_str()
                state.setdefault("signals_seen", {})[f"{candidate.symbol}:{candidate.signal.type}"] = now_str()

        if opened and not self.settings.dry_run:
            save_json(self.settings.trades_file, data)
            save_json(self.settings.state_file, state)
        return opened

    def detect_extreme_negative_funding(self, symbol: str, funding_rate: float) -> MarketSignal | None:
        if funding_rate >= -0.08:
            return None
        history = self.client.funding_history(symbol, limit=8)
        if not history:
            return None
        neg_count = sum(1 for rate in history if rate < -0.03)
        if neg_count < 4:
            return None
        avg_rate = sum(history) / len(history)
        strength = "S" if avg_rate < -0.15 else "A" if avg_rate < -0.10 else "B"
        return MarketSignal(
            type="extreme_neg_funding",
            direction="long",
            strength=strength,
            reason=f"费率极端深负 avg:{avg_rate:.4f}% 连续{neg_count}/8期为负，逼空概率高",
            sl_pct=0.08,
            tp_pct=0.12,
        )

    def detect_extreme_positive_funding(self, symbol: str, funding_rate: float) -> MarketSignal | None:
        if funding_rate <= 0.10:
            return None
        history = self.client.funding_history(symbol, limit=8)
        if not history:
            return None
        pos_count = sum(1 for rate in history if rate > 0.05)
        if pos_count < 4:
            return None
        avg_rate = sum(history) / len(history)
        strength = "S" if avg_rate > 0.20 else "A" if avg_rate > 0.12 else "B"
        return MarketSignal(
            type="extreme_pos_funding",
            direction="short",
            strength=strength,
            reason=f"费率极端正 avg:{avg_rate:.4f}% 连续{pos_count}/8期高正，多头过度拥挤",
            sl_pct=0.10,
            tp_pct=0.15,
        )

    def detect_crash_bounce(self, ticker: dict[str, Any]) -> MarketSignal | None:
        change_pct = _as_float(ticker.get("priceChangePercent"))
        if change_pct >= -25:
            return None
        symbol = str(ticker.get("symbol", ""))
        closes = close_prices(self.client.klines(symbol, interval="1h", limit=6))
        if len(closes) >= 2 and closes[-1] >= closes[-2]:
            return MarketSignal(
                type="crash_bounce",
                direction="long",
                strength="B",
                reason=f"24h暴跌{change_pct:.1f}%后企稳，超跌反弹",
                sl_pct=0.10,
                tp_pct=0.15,
            )
        return None

    def detect_pump_short(self, ticker: dict[str, Any]) -> MarketSignal | None:
        change_pct = _as_float(ticker.get("priceChangePercent"))
        if change_pct <= 40:
            return None
        symbol = str(ticker.get("symbol", ""))
        klines = self.client.klines(symbol, interval="1h", limit=6)
        highs = [_as_float(row[2]) for row in klines if isinstance(row, list) and len(row) > 4]
        closes = close_prices(klines)
        if not highs or not closes:
            return None
        peak = max(highs)
        current = closes[-1]
        pullback = (peak - current) / peak * 100 if peak > 0 else 0.0
        if pullback < 10:
            return None
        strength = "A" if change_pct > 80 else "B"
        return MarketSignal(
            type="pump_short",
            direction="short",
            strength=strength,
            reason=f"24h暴涨{change_pct:.1f}%后回落{pullback:.1f}%，回调风险较高",
            sl_pct=0.15,
            tp_pct=0.20,
        )

    def check_environment(self, symbol: str, ticker: dict[str, Any], signal: MarketSignal) -> EnvironmentCheck:
        analysis: dict[str, str] = {"btc_env": "", "sentiment": "", "oi_check": "", "volume_check": "", "verdict": ""}
        score = 0

        btc_ticker = self.client.ticker("BTCUSDT")
        btc_chg = _as_float(btc_ticker.get("priceChangePercent"))
        btc_score, analysis["btc_env"] = score_btc_environment(btc_chg, signal.direction)
        score += btc_score

        fng_value = self.client.fear_greed_index()
        sentiment_score, analysis["sentiment"] = score_sentiment(fng_value, signal.direction)
        score += sentiment_score

        price = _as_float(ticker.get("lastPrice"))
        oi = self.client.open_interest(symbol)
        oi_usd = oi * price
        if oi_usd > 5_000_000:
            score += 1
            analysis["oi_check"] = f"OI={oi_usd / 1e6:.1f}M 有关注度 +1"
        else:
            analysis["oi_check"] = f"OI={oi_usd / 1e6:.1f}M 关注度低 0"

        vol = _as_float(ticker.get("quoteVolume"))
        volume_score, analysis["volume_check"] = score_volume(vol)
        score += volume_score

        if signal.strength == "S":
            score += 2
        elif signal.strength == "A":
            score += 1

        analysis["verdict"] = f"综合得分:{score}/7"
        return EnvironmentCheck(
            passed=score >= 3,
            score=score,
            analysis=analysis,
            adjusted_strength=signal.strength,
        )


def build_paper_trade(
    candidate: OpenCandidate,
    *,
    trade_id: str,
    balance: float,
    position_pct: float,
    leverage: float,
) -> dict[str, Any]:
    margin_usd = balance * position_pct / 100
    notional_usd = margin_usd * leverage
    direction = candidate.signal.direction
    entry = candidate.price
    if direction == "long":
        stop_loss = entry * (1 - candidate.signal.sl_pct)
        take_profit = entry * (1 + candidate.signal.tp_pct)
    else:
        stop_loss = entry * (1 + candidate.signal.sl_pct)
        take_profit = entry * (1 - candidate.signal.tp_pct)

    return {
        "id": trade_id,
        "symbol": candidate.symbol,
        "direction": direction,
        "status": "open",
        "opened_at": now_str(),
        "entry_price": entry,
        "margin_usd": round(margin_usd, 4),
        "notional_usd": round(notional_usd, 4),
        "leverage": leverage,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "signal_type": candidate.signal.type,
        "strength": candidate.signal.strength,
        "reason": candidate.signal.reason,
        "environment": candidate.environment.analysis,
        "pnl_usd": None,
        "closed_at": None,
        "exit_price": None,
    }


def format_opened_trades(trades: list[dict[str, Any]]) -> str:
    lines = ["市场扫描器 - 纸面开仓", ""]
    for trade in trades:
        direction = "做多" if trade["direction"] == "long" else "做空"
        lines.extend(
            [
                f"{trade['id']} {trade['symbol']} {direction} {trade['strength']}",
                f"入场: {trade['entry_price']:.8g}",
                f"保证金: ${trade['margin_usd']:.2f}  名义: ${trade['notional_usd']:.2f}  杠杆: {trade['leverage']}x",
                f"止损: {trade['stop_loss']:.8g}  止盈: {trade['take_profit']:.8g}",
                f"信号: {trade['signal_type']}",
                f"原因: {trade['reason']}",
                "",
            ]
        )
    lines.append("提示: 这是 paper trade 记录，不是真实交易下单。")
    return "\n".join(lines).strip()


def filter_tickers(tickers: list[dict[str, Any]], *, min_volume_m: float) -> list[dict[str, Any]]:
    min_volume = min_volume_m * 1_000_000
    filtered = [
        ticker
        for ticker in tickers
        if str(ticker.get("symbol", "")).endswith("USDT") and _as_float(ticker.get("quoteVolume")) >= min_volume
    ]
    return sorted(filtered, key=lambda item: _as_float(item.get("quoteVolume")), reverse=True)


def first_signal(signals: list[MarketSignal | None]) -> MarketSignal | None:
    for signal in signals:
        if signal is not None:
            return signal
    return None


def close_prices(klines: list[list[Any]]) -> list[float]:
    return [_as_float(row[4]) for row in klines if isinstance(row, list) and len(row) > 4]


def score_btc_environment(btc_chg: float, direction: str) -> tuple[int, str]:
    if direction == "long":
        if btc_chg > -2:
            return 1, f"BTC {btc_chg:+.1f}% 环境正常 +1"
        if btc_chg < -5:
            return -1, f"BTC {btc_chg:+.1f}% 暴跌中做多危险 -1"
        return 0, f"BTC {btc_chg:+.1f}% 偏弱 0"

    if btc_chg < 2:
        return 1, f"BTC {btc_chg:+.1f}% 环境正常 +1"
    if btc_chg > 5:
        return -1, f"BTC {btc_chg:+.1f}% 暴涨中做空危险 -1"
    return 0, f"BTC {btc_chg:+.1f}% 偏强 0"


def score_sentiment(fng_value: int | None, direction: str) -> tuple[int, str]:
    if fng_value is None:
        return 0, "FGI获取失败 0"

    if direction == "long":
        if fng_value <= 25:
            return 1, f"FGI={fng_value} 极度恐惧，逆向做多 +1"
        if fng_value >= 75:
            return -1, f"FGI={fng_value} 极度贪婪，做多风险 -1"
        return 0, f"FGI={fng_value} 中性 0"

    if fng_value >= 75:
        return 1, f"FGI={fng_value} 极度贪婪，逆向做空 +1"
    if fng_value <= 25:
        return -1, f"FGI={fng_value} 极度恐惧，做空风险 -1"
    return 0, f"FGI={fng_value} 中性 0"


def score_volume(volume_usdt: float) -> tuple[int, str]:
    if volume_usdt > 50_000_000:
        return 1, f"24h量={volume_usdt / 1e6:.0f}M 活跃 +1"
    if volume_usdt > 20_000_000:
        return 0, f"24h量={volume_usdt / 1e6:.0f}M 一般 0"
    return -1, f"24h量={volume_usdt / 1e6:.0f}M 冷清 -1"


def has_open_position(data: dict[str, Any], symbol: str) -> bool:
    return any(trade.get("symbol") == symbol and trade.get("status") == "open" for trade in data.get("trades", []))


def in_cooldown(symbol: str, state: dict[str, Any], cooldown_hours: int) -> bool:
    raw = state.get("last_opens", {}).get(symbol)
    if not raw:
        return False
    try:
        last_open = datetime.fromisoformat(raw)
    except ValueError:
        return False
    return (datetime.now(TZ_UTC8) - last_open).total_seconds() < cooldown_hours * 3600


def load_trades(initial_balance: float, path) -> dict[str, Any]:
    data = load_json(path)
    if not data:
        return {"initial_balance": initial_balance, "trades": []}
    data.setdefault("initial_balance", initial_balance)
    data.setdefault("trades", [])
    return data


def load_state(path) -> dict[str, Any]:
    state = load_json(path)
    state.setdefault("last_opens", {})
    state.setdefault("signals_seen", {})
    return state


def get_balance(data: dict[str, Any], initial_balance: float) -> float:
    balance = _as_float(data.get("initial_balance"), initial_balance)
    for trade in data.get("trades", []):
        if trade.get("status") == "closed" and trade.get("pnl_usd") is not None:
            balance += _as_float(trade.get("pnl_usd"))
    return balance


def next_id(data: dict[str, Any]) -> str:
    trades = data.get("trades", [])
    if not trades:
        return "001"
    max_id = max(int(trade.get("id", "0")) for trade in trades)
    return f"{max_id + 1:03d}"


def now_str() -> str:
    return datetime.now(TZ_UTC8).replace(microsecond=0).isoformat()


def strength_rank(strength: str) -> int:
    return {"S": 3, "A": 2, "B": 1}.get(strength, 0)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default
