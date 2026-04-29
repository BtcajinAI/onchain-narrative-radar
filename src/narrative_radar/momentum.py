from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from .formatting import format_momentum_alert
from .models import MomentumAlert, Token, TokenDescription
from .narrative import COMMON_NOISE_WORDS, classify_narrative, normalize_theme
from .safety import SafetyChecker


@dataclass(slots=True)
class Snapshot:
    ts: float
    mc: float
    vol: float
    price: float
    buys: int


class MomentumTracker:
    def __init__(
        self,
        *,
        safety_checker: SafetyChecker,
        description_fetcher: Callable[[str, str], TokenDescription],
        consecutive_up: int = 3,
        logger: logging.Logger | None = None,
    ) -> None:
        self.safety_checker = safety_checker
        self.description_fetcher = description_fetcher
        self.consecutive_up = consecutive_up
        self.log = logger or logging.getLogger(__name__)
        self.snapshots: dict[str, list[Snapshot]] = {}
        self.pushed: dict[str, dict[str, float]] = {}

    def update(self, tokens: list[Token]) -> list[MomentumAlert]:
        now = time.time()
        alerts: list[MomentumAlert] = []
        current_addrs: set[str] = set()

        for token in tokens:
            addr = token.address
            current_addrs.add(addr)
            if token.mc < 1000 or token.liq < 500 or token.mc > 10_000_000:
                continue

            token_snapshots = self.snapshots.setdefault(addr, [])
            buys = token.buys_1h or token.buys
            current = Snapshot(ts=now, mc=token.mc, vol=token.volume, price=token.price, buys=buys)

            if token_snapshots and token_snapshots[-1].mc == current.mc and token_snapshots[-1].vol == current.vol:
                continue

            token_snapshots.append(current)
            if len(token_snapshots) > 20:
                del token_snapshots[:-20]

            if len(token_snapshots) < self.consecutive_up:
                continue

            recent = token_snapshots[-self.consecutive_up :]
            if not self._is_consecutive_up(recent):
                continue

            pct_gain = ((recent[-1].mc - recent[0].mc) / recent[0].mc * 100) if recent[0].mc > 0 else 0.0
            if pct_gain < 5:
                continue

            push_info = self.pushed.get(addr, {"count": 0.0, "last_ts": 0.0, "last_mc": 0.0})
            if push_info["count"] > 0 and recent[-1].mc <= push_info["last_mc"]:
                continue

            safety = self.safety_checker.check_token_safety(token.chain, addr)
            if not safety.get("safe"):
                self.log.debug("skip unsafe token %s on %s: %s", addr, token.chain, safety)
                continue

            push_info["count"] += 1
            push_info["last_ts"] = now
            push_info["last_mc"] = recent[-1].mc
            self.pushed[addr] = push_info

            volume_up = self._is_volume_up(recent)
            stars, narrative_tag = self._score_narrative(token)
            desc = self.description_fetcher(token.chain, addr)
            if token.launchpad == "flap":
                stars, narrative_tag = self._adjust_flap_score(stars, narrative_tag, desc)

            message = format_momentum_alert(
                token,
                pct_gain=pct_gain,
                rounds=len(recent),
                volume_up=volume_up,
                stars=stars,
                narrative_tag=narrative_tag,
                desc=desc,
                signal_count=int(push_info["count"]),
            )
            alerts.append(MomentumAlert(message=message, token=token))
            self.log.info(
                "[momentum %d] %s (%s) on %s +%.1f%%",
                int(push_info["count"]),
                token.name,
                token.symbol,
                token.chain,
                pct_gain,
            )

        self._cleanup(now, current_addrs)
        return alerts

    @staticmethod
    def _is_consecutive_up(recent: list[Snapshot]) -> bool:
        for previous, current in zip(recent, recent[1:]):
            if previous.mc <= 0 or current.mc <= previous.mc:
                return False
        return True

    @staticmethod
    def _is_volume_up(recent: list[Snapshot]) -> bool:
        for previous, current in zip(recent, recent[1:]):
            if current.buys < previous.buys * 0.8:
                return False
        return True

    @staticmethod
    def _score_narrative(token: Token) -> tuple[int, str]:
        category, matched = classify_narrative(token.name, token.symbol, token.chain)
        if category == "musk_trump":
            return 3, f"马斯克/川普概念 ({', '.join(matched[:3])})"
        if category == "binance_cz":
            return 3, f"币安/CZ概念 ({', '.join(matched[:3])})"
        if category == "celebrity_viral":
            return 2, f"名人/热点 ({', '.join(matched[:3])})"
        if token.launchpad == "flap":
            return 2, "FLAP社区币"

        theme = normalize_theme(token.name, token.symbol)
        theme_words = [word for word in theme.split() if word not in COMMON_NOISE_WORDS and len(word) > 2]
        if len(theme_words) >= 2:
            return 2, f"叙事: {theme}"
        return 1, "无明确叙事"

    @staticmethod
    def _adjust_flap_score(stars: int, narrative_tag: str, desc: TokenDescription) -> tuple[int, str]:
        tags: list[str] = []
        if desc.twitter:
            tags.append("有推特")
        if desc.telegram:
            tags.append("有TG群")
        if desc.website:
            tags.append("有官网")
        if tags:
            return min(3, stars + 1), f"{narrative_tag} | {' '.join(tags)}"
        return stars, f"{narrative_tag} | 无社区链接"

    def _cleanup(self, now: float, current_addrs: set[str]) -> None:
        for address in list(self.snapshots):
            token_snapshots = self.snapshots[address]
            if address not in current_addrs and token_snapshots and now - token_snapshots[-1].ts > 600:
                del self.snapshots[address]

        self.pushed = {
            address: info for address, info in self.pushed.items() if now - info.get("last_ts", 0.0) < 3600
        }
