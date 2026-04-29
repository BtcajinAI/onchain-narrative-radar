from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .clients import HTTPClient, TelegramNotifier
from .config import OIFundingSettings

BINANCE_FAPI = "https://fapi.binance.com"
BINANCE_SPOT = "https://api.binance.com"
BINANCE_WEB = "https://www.binance.com"


@dataclass(slots=True)
class OIFundingSignal:
    symbol: str
    price: float
    price_chg_24h: float
    volume: float
    oi_change: float
    oi_segments: list[float]
    oi_rising: bool
    current_fr: float
    prev_fr: float


class BinanceDerivativesClient:
    def __init__(self, http: HTTPClient, logger: logging.Logger | None = None) -> None:
        self.http = http
        self.log = logger or logging.getLogger(__name__)

    def perpetual_usdt_symbols(self) -> list[str]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/exchangeInfo", timeout=10)
        symbols = data.get("symbols", []) if isinstance(data, dict) else []
        return [
            item["symbol"]
            for item in symbols
            if item.get("contractType") == "PERPETUAL"
            and item.get("quoteAsset") == "USDT"
            and item.get("status") == "TRADING"
        ]

    def ticker_map(self) -> dict[str, dict[str, Any]]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/ticker/24hr", timeout=10)
        if not isinstance(data, list):
            return {}
        return {str(item.get("symbol", "")): item for item in data if item.get("symbol")}

    def current_funding_rates(self) -> dict[str, float]:
        data = self.http.get_json(f"{BINANCE_FAPI}/fapi/v1/premiumIndex", timeout=10)
        if not isinstance(data, list):
            return {}
        rates: dict[str, float] = {}
        for item in data:
            symbol = item.get("symbol")
            if not symbol:
                continue
            rates[str(symbol)] = _as_float(item.get("lastFundingRate"))
        return rates

    def open_interest_history(self, symbol: str, *, period: str = "1h", limit: int = 48) -> list[float]:
        data = self.http.get_json(
            f"{BINANCE_FAPI}/futures/data/openInterestHist",
            params={"symbol": symbol, "period": period, "limit": limit},
            timeout=10,
        )
        if not isinstance(data, list):
            return []
        return [_as_float(item.get("sumOpenInterestValue")) for item in data]

    def market_caps(self) -> dict[str, float]:
        data = self.http.get_json(f"{BINANCE_WEB}/bapi/composite/v1/public/marketing/symbol/list", timeout=10)
        rows = data.get("data", []) if isinstance(data, dict) else []
        caps: dict[str, float] = {}
        for item in rows:
            name = item.get("name")
            market_cap = _as_float(item.get("marketCap"))
            if name and market_cap:
                caps[str(name)] = market_cap
        return caps

    def spot_symbols(self) -> set[str]:
        data = self.http.get_json(f"{BINANCE_SPOT}/api/v3/exchangeInfo", timeout=10)
        symbols = data.get("symbols", []) if isinstance(data, dict) else []
        return {
            item["baseAsset"]
            for item in symbols
            if item.get("quoteAsset") == "USDT" and item.get("status") == "TRADING" and item.get("baseAsset")
        }

    def square_discussion(self, coin: str) -> tuple[int, int]:
        data = self.http.get_json(
            f"{BINANCE_WEB}/bapi/composite/v4/friendly/pgc/content/queryByHashtag",
            params={"hashtag": f"#{coin.lower()}", "pageIndex": 1, "pageSize": 1, "orderBy": "HOT"},
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.binance.com/en/square"},
            timeout=8,
        )
        hashtag = data.get("data", {}).get("hashtag", {}) if isinstance(data, dict) else {}
        return int(_as_float(hashtag.get("contentCount"))), int(_as_float(hashtag.get("viewCount")))


class OIFundingRadar:
    def __init__(
        self,
        settings: OIFundingSettings,
        *,
        http: HTTPClient | None = None,
        client: BinanceDerivativesClient | None = None,
        notifier: TelegramNotifier | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)
        self.http = http or HTTPClient(settings, self.log)
        self.client = client or BinanceDerivativesClient(self.http, self.log)
        self.notifier = notifier or TelegramNotifier(self.http, settings, self.log)

    def run_once(self) -> tuple[int, int]:
        signals = self.scan()
        strong = [signal for signal in signals if signal.current_fr < 0 and signal.oi_rising]
        fresh = self.filter_deduped(strong)

        if not fresh:
            if signals:
                self.log.info("%d symbols turned negative, but no fresh OI-rising signal", len(signals))
            else:
                self.log.info("no signal")
            return 0, len(signals)

        message = self.format_alert(fresh)
        if not message:
            return 0, len(signals)

        sent = self.notifier.send(message)
        if sent:
            self.mark_alerted([signal.symbol for signal in fresh])
            self.log.info("pushed %d OI funding signals", len(fresh))
            return len(fresh), len(signals)
        return 0, len(signals)

    def run_forever(self) -> None:
        self.log.info("OI funding radar started; interval=%ss", self.settings.scan_interval)
        while True:
            try:
                self.run_once()
            except Exception as exc:
                self.log.exception("OI funding scan failed: %s", exc)
            time.sleep(self.settings.scan_interval)

    def scan(self) -> list[OIFundingSignal]:
        started = time.time()
        symbols = self.client.perpetual_usdt_symbols()
        ticker_map = self.client.ticker_map()
        active = [
            symbol
            for symbol in symbols
            if _as_float(ticker_map.get(symbol, {}).get("quoteVolume")) > self.settings.min_volume_usdt
        ]

        current_rates = self.client.current_funding_rates()
        previous_rates = load_json(self.settings.funding_snapshot_file)
        save_json(self.settings.funding_snapshot_file, current_rates)

        if not previous_rates:
            self.log.info("first run; saved funding-rate snapshot, next scan will compare changes")
            return []

        turned_negative = [
            symbol
            for symbol in active
            if previous_rates.get(symbol) is not None
            and current_rates.get(symbol) is not None
            and float(previous_rates[symbol]) >= 0
            and float(current_rates[symbol]) < 0
        ]

        if not turned_negative:
            self.log.info("scan completed: %d symbols / %.1fs, no newly negative funding", len(active), time.time() - started)
            return []

        self.log.info("newly negative funding: %s", ", ".join(turned_negative))
        signals: list[OIFundingSignal] = []
        for symbol in turned_negative:
            oi_values = self.client.open_interest_history(symbol)
            segments = calculate_oi_segments(oi_values)
            oi_change = calculate_oi_change(segments)
            oi_rising = is_strong_oi_rising(segments, min_change_pct=self.settings.min_oi_change_pct)
            ticker = ticker_map.get(symbol, {})
            signals.append(
                OIFundingSignal(
                    symbol=symbol,
                    price=_as_float(ticker.get("lastPrice")),
                    price_chg_24h=_as_float(ticker.get("priceChangePercent")),
                    volume=_as_float(ticker.get("quoteVolume")),
                    oi_change=oi_change,
                    oi_segments=segments,
                    oi_rising=oi_rising,
                    current_fr=float(current_rates.get(symbol, 0)),
                    prev_fr=float(previous_rates.get(symbol, 0)),
                )
            )

        self.log.info("scan completed: %d symbols / %.1fs, signals=%d", len(active), time.time() - started, len(signals))
        return signals

    def filter_deduped(self, signals: list[OIFundingSignal]) -> list[OIFundingSignal]:
        history = load_json(self.settings.alert_history_file)
        return [signal for signal in signals if not is_duplicate(signal.symbol, history, self.settings.dedup_hours)]

    def mark_alerted(self, symbols: list[str]) -> None:
        history = load_json(self.settings.alert_history_file)
        now = datetime.now()
        for symbol in symbols:
            history[symbol] = now.isoformat()
        cutoff = now - timedelta(hours=self.settings.dedup_hours * 2)
        history = {
            symbol: timestamp
            for symbol, timestamp in history.items()
            if _parse_iso(timestamp) and _parse_iso(timestamp) > cutoff
        }
        save_json(self.settings.alert_history_file, history)

    def format_alert(self, signals: list[OIFundingSignal]) -> str | None:
        if not signals:
            return None

        signals = sorted(signals, key=lambda item: (-int(item.oi_rising), item.current_fr))
        market_caps = self.client.market_caps()
        spot_symbols = self.client.spot_symbols()
        now = datetime.now().strftime("%m-%d %H:%M")
        lines = [f"[费率刚转负 + OI持续放大] {now}", ""]

        for signal in signals:
            coin = signal.symbol.replace("USDT", "")
            square_posts, square_views = self.client.square_discussion(coin)
            lines.extend(
                [
                    coin,
                    f"  价格: {signal.price:.4f}  24h: {signal.price_chg_24h:+.1f}%",
                    f"  费率: {signal.prev_fr:+.4%} -> {signal.current_fr:+.4%}",
                ]
            )
            if signal.oi_segments:
                oi_segments = " > ".join(f"{value / 1e6:.1f}M" for value in signal.oi_segments)
                lines.append(f"  OI: +{signal.oi_change:.1f}%  ({oi_segments})")
            lines.extend(
                [
                    f"  成交额: ${signal.volume / 1e6:.1f}M",
                    f"  市值: {fmt_mcap(market_caps.get(coin, 0)) if market_caps.get(coin, 0) > 0 else '未知'}"
                    f"  现货: {'有' if coin in spot_symbols else '仅合约'}",
                    f"  广场: {square_posts}帖 / {fmt_views(square_views)}浏览"
                    if square_posts > 0
                    else "  广场: 无讨论",
                    "",
                ]
            )

        return "\n".join(lines).strip()


def calculate_oi_segments(values: list[float]) -> list[float]:
    if len(values) < 12:
        return []
    seg_len = len(values) // 4
    if seg_len < 3:
        return []
    return [
        sum(values[:seg_len]) / seg_len,
        sum(values[seg_len : seg_len * 2]) / seg_len,
        sum(values[seg_len * 2 : seg_len * 3]) / seg_len,
        sum(values[seg_len * 3 :]) / max(1, len(values[seg_len * 3 :])),
    ]


def calculate_oi_change(segments: list[float]) -> float:
    if len(segments) != 4 or segments[0] <= 0:
        return 0.0
    return (segments[3] - segments[0]) / segments[0] * 100


def is_strong_oi_rising(segments: list[float], *, min_change_pct: float) -> bool:
    if len(segments) != 4:
        return False
    if any(current <= previous for previous, current in zip(segments, segments[1:])):
        return False
    return calculate_oi_change(segments) >= min_change_pct


def is_duplicate(symbol: str, history: dict[str, Any], dedup_hours: int) -> bool:
    last_alert = _parse_iso(history.get(symbol))
    if not last_alert:
        return False
    return (datetime.now() - last_alert).total_seconds() < dedup_hours * 3600


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def fmt_mcap(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:.2f}B"
    if value >= 1e6:
        return f"${value / 1e6:.1f}M"
    if value >= 1e3:
        return f"${value / 1e3:.0f}K"
    return f"${value:.0f}"


def fmt_views(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.0f}K"
    return str(value)


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_iso(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None
