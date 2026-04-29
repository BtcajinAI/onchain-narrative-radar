from __future__ import annotations

import logging
import time
from typing import Any

import requests

from .config import Settings
from .models import Token, TokenDescription

GMGN_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://gmgn.ai/",
}


class HTTPClient:
    def __init__(self, settings: Settings, logger: logging.Logger | None = None) -> None:
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)
        self.session = requests.Session()

    def get_json(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any] | list[Any]:
        try:
            response = self.session.get(
                url,
                headers=headers,
                params=params,
                timeout=timeout or self.settings.request_timeout,
            )
            if response.status_code == 200:
                return response.json()
            self.log.debug("GET %s returned HTTP %s", url, response.status_code)
        except requests.RequestException as exc:
            self.log.debug("GET %s failed: %s", url, exc)
        except ValueError as exc:
            self.log.debug("GET %s returned invalid JSON: %s", url, exc)
        return {}

    def post_json(self, url: str, payload: dict[str, Any], *, timeout: float | None = None) -> dict[str, Any]:
        try:
            response = self.session.post(url, json=payload, timeout=timeout or self.settings.request_timeout)
            if response.status_code == 200:
                return response.json()
            self.log.debug("POST %s returned HTTP %s", url, response.status_code)
        except requests.RequestException as exc:
            self.log.debug("POST %s failed: %s", url, exc)
        except ValueError as exc:
            self.log.debug("POST %s returned invalid JSON: %s", url, exc)
        return {}


class MarketDataClient:
    def __init__(self, http: HTTPClient) -> None:
        self.http = http

    def gmgn_data(self, url: str) -> dict[str, Any]:
        return self.http.get_json(url, headers=GMGN_HEADERS).get("data", {})

    def fetch_new_tokens(self) -> list[Token]:
        tokens: list[Token] = []
        seen_addrs: set[str] = set()
        now = time.time()

        for chain in ["eth", "bsc", "base"]:
            urls = [
                f"https://gmgn.ai/defi/quotation/v1/rank/{chain}/swaps/1h?orderby=open_timestamp&direction=desc&limit=100",
                f"https://gmgn.ai/defi/quotation/v1/rank/{chain}/swaps/1h?orderby=swaps&direction=desc&limit=50",
            ]

            for url in urls:
                data = self.gmgn_data(url)
                for raw in data.get("rank", []):
                    token = Token.from_gmgn(chain, raw, now)
                    if token is None or token.address in seen_addrs:
                        continue
                    if token.mc < 1000 or token.liq < 500 or token.mc > 10_000_000:
                        continue
                    seen_addrs.add(token.address)
                    tokens.append(token)
                time.sleep(0.3)

        return tokens

    def fetch_flap_tokens(self) -> list[Token]:
        data = self.gmgn_data(
            "https://gmgn.ai/defi/quotation/v1/rank/bsc/swaps/24h?launchpad=flap&orderby=volume&direction=desc&limit=30"
        )
        candidates: list[Token] = []
        now = time.time()

        for raw in data.get("rank", []):
            token = Token.from_gmgn("bsc", raw, now)
            if token is None:
                continue
            if token.mc < 1000 or token.liq < 500 or token.holders < 5:
                continue

            buys = token.buys_1h
            sells = token.sells_1h
            buy_ratio = buys / max(sells, 1)
            is_support = False
            reason = ""

            if token.chg_24h < -10 and token.chg_1h > token.chg_24h * 0.3:
                is_support = True
                reason = f"24h跌{token.chg_24h:.0f}%但1h企稳{token.chg_1h:+.0f}%"
            if -10 <= token.chg_24h <= 30 and token.chg_1h > -5 and buy_ratio > 1.1:
                is_support = True
                reason = f"底部横盘 买卖比{buy_ratio:.2f}"
            if token.chg_24h < -30 and token.chg_1h > 10:
                is_support = True
                reason = f"大跌{token.chg_24h:.0f}%后反弹{token.chg_1h:+.0f}%"

            if is_support and buy_ratio >= 1.0:
                token.buys = buys
                token.sells = sells
                token.buy_ratio = buy_ratio
                token.support_reason = reason
                token.launchpad = "flap"
                candidates.append(token)

        candidates.sort(key=lambda item: item.mc, reverse=True)
        return candidates

    def fetch_token_description(self, chain: str, address: str) -> TokenDescription:
        if chain in {"sol", "solana"}:
            data = self.http.get_json(f"https://frontend-api-v3.pump.fun/coins/{address}", timeout=8)
            if data:
                return TokenDescription(
                    description=str(data.get("description") or "").strip(),
                    twitter=str(data.get("twitter") or ""),
                    telegram=str(data.get("telegram") or ""),
                    website=str(data.get("website") or ""),
                )

        data = self.http.get_json(f"https://api.dexscreener.com/latest/dex/tokens/{address}", timeout=8)
        pairs = data.get("pairs", []) if data else []
        if not pairs:
            return TokenDescription()

        info = pairs[0].get("info", {})
        twitter = ""
        telegram = ""
        website = ""
        for social in info.get("socials", []):
            if social.get("type") == "twitter":
                twitter = social.get("url", "")
            elif social.get("type") == "telegram":
                telegram = social.get("url", "")
        for item in info.get("websites", []):
            if item.get("label", "").lower() == "website":
                website = item.get("url", "")

        return TokenDescription(twitter=twitter, telegram=telegram, website=website)


class TelegramNotifier:
    def __init__(self, http: HTTPClient, settings: Settings, logger: logging.Logger | None = None) -> None:
        self.http = http
        self.settings = settings
        self.log = logger or logging.getLogger(__name__)

    def send(self, text: str) -> bool:
        if self.settings.dry_run:
            self.log.info("[dry-run] Telegram alert:\n%s", text)
            return True
        if not self.settings.telegram_bot_token or not self.settings.telegram_chat_id:
            self.log.warning("[telegram] TELEGRAM_BOT_TOKEN or TG_CHAT_ID is missing; skipped alert")
            return False

        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
        chunks = [text[index : index + 4000] for index in range(0, len(text), 4000)] or [text]
        for chunk in chunks:
            result = self.http.post_json(
                url,
                {
                    "chat_id": self.settings.telegram_chat_id,
                    "text": chunk,
                    "disable_web_page_preview": True,
                },
                timeout=10,
            )
            if not result.get("ok"):
                self.log.warning("[telegram] send failed: %s", result.get("description", "unknown error"))
                return False
        return True
