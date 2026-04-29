from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .clients import HTTPClient, TelegramNotifier
from .config import HeatLongSettings
from .oi_funding import BINANCE_FAPI, BINANCE_WEB, BinanceDerivativesClient, load_json, save_json

COINGECKO_TRENDING = "https://api.coingecko.com/api/v3/search/trending"


@dataclass(slots=True)
class OIChange:
    oi_usd: float = 0.0
    d1h: float = 0.0
    d6h: float = 0.0


@dataclass(slots=True)
class HeatCoin:
    coin: str
    symbol: str
    px_chg: float
    volume: float
    fr_pct: float
    d1h: float
    d6h: float
    oi_usd: float
    est_mcap: float
    heat: float
    in_cg: bool
    in_square: bool
    vol_surge: bool


@dataclass(slots=True)
class ChaseSignal:
    coin: str
    symbol: str
    px_chg: float
    fr_pct: float
    fr_delta: float
    trend: str
    rates: str
    est_mcap: float


class HeatLongClient:
    def __init__(self, http: HTTPClient, logger: logging.Logger | None = None) -> None:
        self.http = http
        self.derivatives = BinanceDerivativesClient(http, logger)
        self.log = logger or logging.getLogger(__name__)

    def ticker_map(self) -> dict[str, dict[str, Any]]:
        return self.derivatives.ticker_map()

    def funding_map(self) -> dict[str, float]:
        return self.derivatives.current_funding_rates()

    def market_caps(self) -> dict[str, float]:
        return self.derivatives.market_caps()

    def coin_gecko_trending(self) -> dict[str, float]:
        data = self.http.get_json(COINGECKO_TRENDING, timeout=10)
        coins = data.get("coins", []) if isinstance(data, dict) else []
        heat: dict[str, float] = {}
        for item in coins:
            info = item.get("item", {})
            symbol = str(info.get("symbol", "")).upper()
            if not symbol:
                continue
            rank = _as_float(info.get("score"), 99)
            heat[symbol] = max(50 - rank * 3, 10)
        return heat

    def daily_quote_volumes(self, symbol: str, *, limit: int = 8) -> list[float]:
        data = self.http.get_json(
            f"{BINANCE_FAPI}/fapi/v1/klines",
            params={"symbol": symbol, "interval": "1d", "limit": limit},
            timeout=10,
        )
        if not isinstance(data, list):
            return []
        return [_as_float(row[7]) for row in data if isinstance(row, list) and len(row) > 7]

    def oi_change(self, symbol: str) -> OIChange:
        values = self.derivatives.open_interest_history(symbol, period="1h", limit=6)
        if len(values) < 2:
            return OIChange()
        current = values[-1]
        prev_1h = values[-2]
        prev_6h = values[0]
        d1h = ((current - prev_1h) / prev_1h * 100) if prev_1h > 0 else 0.0
        d6h = ((current - prev_6h) / prev_6h * 100) if prev_6h > 0 else 0.0
        return OIChange(oi_usd=current, d1h=d1h, d6h=d6h)

    def funding_history_pct(self, symbol: str, *, limit: int = 5) -> list[float]:
        data = self.http.get_json(
            f"{BINANCE_FAPI}/fapi/v1/fundingRate",
            params={"symbol": symbol, "limit": limit},
            timeout=10,
        )
        if not isinstance(data, list):
            return []
        return [_as_float(row.get("fundingRate")) * 100 for row in data]

    def square_heat(self, candidates: list[str], *, limit: int) -> dict[str, dict[str, float]]:
        heat: dict[str, dict[str, float]] = {}
        for coin in candidates[:limit]:
            posts, views = self.derivatives.square_discussion(coin)
            if posts <= 0 and views <= 0:
                continue
            score = min(50.0, posts * 2 + views / 20_000)
            heat[coin] = {"score": max(score, 5.0), "posts": float(posts), "views": float(views)}
            time.sleep(0.05)
        return heat


class HeatLongRadar:
    def __init__(
        self,
        settings: HeatLongSettings,
        *,
        http: HTTPClient | None = None,
        client: HeatLongClient | None = None,
        notifier: TelegramNotifier | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)
        self.http = http or HTTPClient(settings, self.log)
        self.client = client or HeatLongClient(self.http, self.log)
        self.notifier = notifier or TelegramNotifier(self.http, settings, self.log)

    def run_once(self) -> tuple[int, int]:
        report, count = self.build_report()
        if not report:
            self.log.info("no heat-long report generated")
            return 0, count
        sent = self.notifier.send(report)
        return (1 if sent else 0), count

    def run_forever(self) -> None:
        self.log.info("heat long radar started; interval=%ss", self.settings.scan_interval)
        while True:
            try:
                self.run_once()
            except Exception as exc:
                self.log.exception("heat long scan failed: %s", exc)
            time.sleep(self.settings.scan_interval)

    def build_report(self) -> tuple[str | None, int]:
        self.log.info("heat long scan started")
        ticker_map = normalize_tickers(self.client.ticker_map())
        funding_map = self.client.funding_map()
        if not ticker_map or not funding_map:
            self.log.warning("market data unavailable")
            return None, 0

        market_caps = self.client.market_caps()
        cg_heat = self.client.coin_gecko_trending()
        cg_trending = set(cg_heat)

        heat_map: dict[str, float] = dict(cg_heat)
        volume_surge = self.detect_volume_surge(ticker_map, heat_map)

        square_candidates = self.square_candidates(ticker_map, cg_trending)
        square_heat = self.client.square_heat(square_candidates, limit=self.settings.square_candidate_limit)
        square_trending = set(square_heat)
        for coin, data in square_heat.items():
            heat_map[coin] = heat_map.get(coin, 0) + data["score"]

        multi_heat = (cg_trending & volume_surge) | (square_trending & volume_surge)
        triple_heat = cg_trending & volume_surge & square_trending
        for coin in multi_heat:
            heat_map[coin] = heat_map.get(coin, 0) + 20
        for coin in triple_heat:
            heat_map[coin] = heat_map.get(coin, 0) + 30

        oi_map = self.scan_open_interest(ticker_map, heat_map)
        coin_data = build_coin_data(
            ticker_map=ticker_map,
            funding_map=funding_map,
            market_caps=market_caps,
            heat_map=heat_map,
            oi_map=oi_map,
            cg_trending=cg_trending,
            square_trending=square_trending,
            volume_surge=volume_surge,
        )

        hot_coins = sorted([item for item in coin_data.values() if item.heat > 0], key=lambda item: item.heat, reverse=True)
        new_entries = self.detect_new_entries(hot_coins)
        chase = self.detect_chase_signals(coin_data)
        report = format_heat_long_report(
            hot_coins=hot_coins,
            new_entries=new_entries,
            chase=chase,
            oi_alerts=detect_oi_alerts(coin_data),
            now=datetime.now(timezone(timedelta(hours=8))),
        )

        self.log.info(
            "heat long scan completed: hot=%d new=%d chase=%d oi=%d",
            len(hot_coins),
            len(new_entries),
            len(chase),
            len(oi_map),
        )
        return report, len(hot_coins)

    def detect_volume_surge(self, ticker_map: dict[str, dict[str, float]], heat_map: dict[str, float]) -> set[str]:
        volume_surge: set[str] = set()
        symbols = [
            (symbol, ticker)
            for symbol, ticker in sorted(ticker_map.items(), key=lambda item: item[1]["vol"], reverse=True)
            if ticker["vol"] >= self.settings.min_vol_usd
        ][: self.settings.max_volume_scan]

        for symbol, ticker in symbols:
            vols = self.client.daily_quote_volumes(symbol)
            ratio = volume_surge_ratio(ticker["vol"], vols)
            if ratio >= self.settings.vol_surge_mult:
                coin = symbol_to_coin(symbol)
                volume_surge.add(coin)
                heat_map[coin] = heat_map.get(coin, 0) + min(ratio * 10, 50)
            time.sleep(0.03)

        self.log.info("volume surge coins: %d", len(volume_surge))
        return volume_surge

    def square_candidates(self, ticker_map: dict[str, dict[str, float]], cg_trending: set[str]) -> list[str]:
        top_volume = [symbol_to_coin(symbol) for symbol, _ in sorted(ticker_map.items(), key=lambda item: item[1]["vol"], reverse=True)]
        seen: set[str] = set()
        candidates: list[str] = []
        for coin in list(cg_trending) + top_volume:
            if coin and coin not in seen:
                candidates.append(coin)
                seen.add(coin)
        return candidates

    def scan_open_interest(self, ticker_map: dict[str, dict[str, float]], heat_map: dict[str, float]) -> dict[str, OIChange]:
        scan_symbols: set[str] = set()
        for coin in heat_map:
            symbol = f"{coin}USDT"
            if symbol in ticker_map:
                scan_symbols.add(symbol)

        top_by_vol = sorted(ticker_map.items(), key=lambda item: item[1]["vol"], reverse=True)[:100]
        for symbol, _ in top_by_vol:
            scan_symbols.add(symbol)

        oi_map: dict[str, OIChange] = {}
        for index, symbol in enumerate(sorted(scan_symbols)):
            oi = self.client.oi_change(symbol)
            if oi.oi_usd >= self.settings.min_oi_usd or abs(oi.d6h) >= self.settings.min_oi_delta_pct:
                oi_map[symbol] = oi
            if (index + 1) % 10 == 0:
                time.sleep(0.3)

        self.log.info("OI scanned: %d symbols", len(oi_map))
        return oi_map

    def detect_new_entries(self, hot_coins: list[HeatCoin]) -> list[HeatCoin]:
        history = load_json(self.settings.heat_history_file)
        now = datetime.now(timezone(timedelta(hours=8)))
        now_text = now.strftime("%Y-%m-%d %H:%M")
        new_entries: list[HeatCoin] = []

        for item in hot_coins:
            if item.coin not in history:
                history[item.coin] = {"first_seen": now_text, "price_chg": item.px_chg}
                new_entries.append(item)

        cutoff = (now - timedelta(days=7)).strftime("%Y-%m-%d")
        history = {coin: row for coin, row in history.items() if row.get("first_seen", "9999") >= cutoff}
        save_json(self.settings.heat_history_file, history)
        return new_entries

    def detect_chase_signals(self, coin_data: dict[str, HeatCoin]) -> list[ChaseSignal]:
        chase: list[ChaseSignal] = []
        for symbol, item in coin_data.items():
            if item.px_chg <= 3 or item.fr_pct >= -0.005 or item.volume <= 1_000_000:
                continue
            rates = self.client.funding_history_pct(symbol, limit=5) or [item.fr_pct]
            previous = rates[-2] if len(rates) >= 2 else item.fr_pct
            delta = item.fr_pct - previous
            trend = funding_trend(delta)
            chase.append(
                ChaseSignal(
                    coin=item.coin,
                    symbol=symbol,
                    px_chg=item.px_chg,
                    fr_pct=item.fr_pct,
                    fr_delta=delta,
                    trend=trend,
                    rates=" -> ".join(f"{rate:.3f}" for rate in rates[-3:]),
                    est_mcap=item.est_mcap,
                )
            )
            time.sleep(0.1)
        return sorted(chase, key=lambda item: item.fr_pct)


def normalize_tickers(raw: dict[str, dict[str, Any]]) -> dict[str, dict[str, float]]:
    normalized: dict[str, dict[str, float]] = {}
    for symbol, ticker in raw.items():
        if not symbol.endswith("USDT"):
            continue
        normalized[symbol] = {
            "px_chg": _as_float(ticker.get("priceChangePercent")),
            "vol": _as_float(ticker.get("quoteVolume")),
            "price": _as_float(ticker.get("lastPrice")),
        }
    return normalized


def build_coin_data(
    *,
    ticker_map: dict[str, dict[str, float]],
    funding_map: dict[str, float],
    market_caps: dict[str, float],
    heat_map: dict[str, float],
    oi_map: dict[str, OIChange],
    cg_trending: set[str],
    square_trending: set[str],
    volume_surge: set[str],
) -> dict[str, HeatCoin]:
    coin_data: dict[str, HeatCoin] = {}
    for symbol, ticker in ticker_map.items():
        coin = symbol_to_coin(symbol)
        oi = oi_map.get(symbol, OIChange())
        est_mcap = market_caps.get(coin) or (max(ticker["vol"] * 0.3, oi.oi_usd * 2) if oi.oi_usd > 0 else ticker["vol"] * 0.3)
        coin_data[symbol] = HeatCoin(
            coin=coin,
            symbol=symbol,
            px_chg=ticker["px_chg"],
            volume=ticker["vol"],
            fr_pct=funding_map.get(symbol, 0.0) * 100,
            d1h=oi.d1h,
            d6h=oi.d6h,
            oi_usd=oi.oi_usd,
            est_mcap=est_mcap,
            heat=heat_map.get(coin, 0.0),
            in_cg=coin in cg_trending,
            in_square=coin in square_trending,
            vol_surge=coin in volume_surge,
        )
    return coin_data


def detect_oi_alerts(coin_data: dict[str, HeatCoin]) -> list[HeatCoin]:
    alerts = [item for item in coin_data.values() if abs(item.d6h) >= 8 and item.heat == 0]
    return sorted(alerts, key=lambda item: abs(item.d6h), reverse=True)


def format_heat_long_report(
    *,
    hot_coins: list[HeatCoin],
    new_entries: list[HeatCoin],
    chase: list[ChaseSignal],
    oi_alerts: list[HeatCoin],
    now: datetime,
) -> str:
    lines = [
        "热度做多雷达",
        f"{now.strftime('%Y-%m-%d %H:%M')} CST",
    ]

    if new_entries:
        lines.extend(["", "[首次上榜] 新出现的热度币，重点关注", heat_table(new_entries)])

    if hot_coins:
        lines.extend(["", "[热度榜]", heat_table(hot_coins[:10])])
    else:
        lines.extend(["", "[热度榜] 暂无热点"])

    lines.extend(["", "[追多] 涨了 + 费率负 = 空头燃料"])
    if chase:
        lines.append(chase_table(chase[:8]))
    else:
        lines.append("暂无符合条件的标的")

    if oi_alerts:
        lines.extend(["", "[OI异动] 6小时持仓变化 >= 8%", oi_table(oi_alerts[:6])])

    highlights = build_highlights(hot_coins, chase)
    if highlights:
        lines.extend(["", "[值得关注]"])
        lines.extend(highlights[:5])

    lines.extend(["", "广场=Binance Square hashtag heat / CG=CoinGecko global trending", "费率负=做空多，拉盘时容易形成空头燃料"])
    return "\n".join(lines)


def heat_table(items: list[HeatCoin]) -> str:
    rows = ["```", f"{'币种':<10} {'市值':>8} {'涨幅':>7} {'来源'}", f"{'-' * 10} {'-' * 8} {'-' * 7} {'-' * 20}"]
    for item in items:
        sources = []
        if item.in_square:
            sources.append("广场")
        if item.in_cg:
            sources.append("CG")
        if item.vol_surge:
            sources.append("放量")
        extra = []
        if abs(item.d6h) >= 3:
            extra.append(f"OI{item.d6h:+.0f}%")
        if item.fr_pct < -0.03:
            extra.append(f"费率{item.fr_pct:.2f}%")
        source_text = "/".join(sources) or "-"
        if extra:
            source_text += " " + " ".join(extra)
        rows.append(f"{item.coin:<10} {mcap_str(item.est_mcap):>8} {item.px_chg:>+6.0f}%  {source_text}")
    rows.append("```")
    return "\n".join(rows)


def chase_table(items: list[ChaseSignal]) -> str:
    rows = ["```", f"{'币种':<10} {'费率':>10} {'趋势':>8} {'涨幅':>7} {'市值':>8}", f"{'-' * 10} {'-' * 10} {'-' * 8} {'-' * 7} {'-' * 8}"]
    for item in items:
        rows.append(f"{item.coin:<10} {item.fr_pct:>+9.3f}% {item.trend:>8} {item.px_chg:>+6.0f}%  {mcap_str(item.est_mcap):>7}")
    rows.append("```")
    return "\n".join(rows)


def oi_table(items: list[HeatCoin]) -> str:
    rows = ["```", f"{'币种':<10} {'方向':>4} {'OI变化':>8} {'涨幅':>7} {'市值':>8}", f"{'-' * 10} {'-' * 4} {'-' * 8} {'-' * 7} {'-' * 8}"]
    for item in items:
        direction = "增仓" if item.d6h > 0 else "减仓"
        rows.append(f"{item.coin:<10} {direction:>4} {item.d6h:>+7.1f}% {item.px_chg:>+6.0f}%  {mcap_str(item.est_mcap):>7}")
    rows.append("```")
    return "\n".join(rows)


def build_highlights(hot_coins: list[HeatCoin], chase: list[ChaseSignal]) -> list[str]:
    highlights: list[str] = []
    for item in sorted([coin for coin in hot_coins if coin.d6h > 5], key=lambda coin: coin.d6h, reverse=True)[:3]:
        highlights.append(f"{item.coin} - 热度高 + OI涨{item.d6h:+.0f}%，资金涌入")

    seen = " ".join(highlights)
    for item in sorted([coin for coin in hot_coins if coin.fr_pct < -0.03], key=lambda coin: coin.fr_pct)[:2]:
        if item.coin not in seen:
            highlights.append(f"{item.coin} - 热度高 + 费率{item.fr_pct:.2f}%，空头燃料足")

    seen = " ".join(highlights)
    for item in [signal for signal in chase[:5] if "加速" in signal.trend][:2]:
        if item.coin not in seen:
            highlights.append(f"{item.coin} - 费率{item.fr_pct:.3f}%持续恶化，逼空概率上升")
    return highlights


def volume_surge_ratio(current_volume: float, daily_volumes: list[float]) -> float:
    if len(daily_volumes) < 5:
        return 0.0
    previous = daily_volumes[:-1]
    avg_previous = sum(previous) / len(previous) if previous else 0.0
    return current_volume / avg_previous if avg_previous > 0 else 0.0


def funding_trend(delta: float) -> str:
    if delta < -0.05:
        return "加速恶化"
    if delta < -0.01:
        return "转负"
    if abs(delta) < 0.01:
        return "持平"
    return "回升"


def format_usd(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:.1f}B"
    if value >= 1e6:
        return f"${value / 1e6:.1f}M"
    if value >= 1e3:
        return f"${value / 1e3:.0f}K"
    return f"${value:.0f}"


def mcap_str(value: float) -> str:
    if value >= 1e9:
        return f"${value / 1e9:.1f}B"
    if value >= 1e6:
        return f"${value / 1e6:.0f}M"
    if value >= 1e3:
        return f"${value / 1e3:.0f}K"
    return f"${value:.0f}"


def symbol_to_coin(symbol: str) -> str:
    return symbol[:-4] if symbol.endswith("USDT") else symbol


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default
