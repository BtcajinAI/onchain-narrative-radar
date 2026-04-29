from __future__ import annotations

import logging
import time

from .clients import HTTPClient, MarketDataClient, TelegramNotifier
from .config import Settings
from .models import Token
from .momentum import MomentumTracker
from .narrative import classify_narrative, normalize_theme
from .safety import SafetyChecker
from .storage import NarrativeStore


class NarrativeRadar:
    def __init__(self, settings: Settings, logger: logging.Logger | None = None) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)
        self.http = HTTPClient(settings, self.log)
        self.market = MarketDataClient(self.http)
        self.notifier = TelegramNotifier(self.http, settings, self.log)
        self.safety = SafetyChecker(self.http, self.log)
        self.store = NarrativeStore(settings.db_file)
        self.momentum = MomentumTracker(
            safety_checker=self.safety,
            description_fetcher=self.market.fetch_token_description,
            consecutive_up=settings.momentum_consecutive_up,
            logger=self.log,
        )

    def close(self) -> None:
        self.store.close()

    def run_once(self) -> tuple[int, int]:
        tokens = self.market.fetch_new_tokens()
        self.log.info("scanned %d GMGN tokens", len(tokens))

        flap_tokens: list[Token] = []
        try:
            flap_tokens = self.market.fetch_flap_tokens()
        except Exception as exc:
            self.log.warning("fetch_flap_tokens failed: %s", exc)

        all_momentum_tokens = tokens + flap_tokens
        momentum_alerts = self.momentum.update(all_momentum_tokens)
        self._record_tokens(tokens)

        pushed = 0
        for alert in momentum_alerts[: self.settings.max_alerts_per_scan]:
            if self.notifier.send(alert.message):
                pushed += 1
                time.sleep(1)

        return pushed, len(momentum_alerts)

    def run_forever(self, *, startup_message: bool = True) -> None:
        self.log.info("=" * 50)
        self.log.info("链上雷达 v1 启动")
        self.log.info("扫描间隔: %ss", self.settings.scan_interval)
        self.log.info("推送逻辑: 动量优先，叙事只做分类标签")
        self.log.info("=" * 50)

        if startup_message:
            self.notifier.send(
                "链上雷达 v1 已启动\n\n"
                "核心逻辑: 动量优先\n"
                "连涨3轮+涨幅>5%才推送\n"
                "叙事只做分类标签:\n"
                "★★★ 马斯克/川普 | 币安/CZ | FLAP有社区\n"
                "★★ 名人热点 | FLAP无社区 | 有叙事\n"
                "★ 无明确叙事\n\n"
                f"扫描频率: 每{self.settings.scan_interval}秒"
            )

        scan_count = 0
        total_pushed = 0
        while True:
            scan_count += 1
            try:
                pushed, found = self.run_once()
                total_pushed += pushed
                if pushed > 0:
                    self.log.info(
                        "scan %d: found %d alerts, pushed %d, total pushed %d",
                        scan_count,
                        found,
                        pushed,
                        total_pushed,
                    )
                elif scan_count % 20 == 0:
                    self.log.info("scan %d: no signal, total pushed %d", scan_count, total_pushed)
            except Exception as exc:
                self.log.exception("scan failed: %s", exc)

            time.sleep(self.settings.scan_interval)

    def _record_tokens(self, tokens: list[Token]) -> None:
        for token in tokens:
            theme = normalize_theme(token.name, token.symbol)
            if self.store.is_token_seen(token.address):
                self.store.touch_token(token.address, token.mc, theme)
                continue

            category, _ = classify_narrative(token.name, token.symbol, token.chain)
            if category == "spam":
                self.store.record_token(token.address, token.chain, token.name, token.symbol, "", "spam", token.mc)
                continue

            if token.mc < 1000 or token.liq < 500:
                self.store.record_token(
                    token.address, token.chain, token.name, token.symbol, "", "too_small", token.mc
                )
                continue

            self.store.record_token(
                token.address,
                token.chain,
                token.name,
                token.symbol,
                theme,
                category,
                token.mc,
            )
            self.store.check_narrative_novelty(theme, token.name, token.symbol, token.address, token.chain)
