from __future__ import annotations

import logging
from typing import Any

from .clients import HTTPClient


class SafetyChecker:
    def __init__(self, http: HTTPClient, logger: logging.Logger | None = None) -> None:
        self.http = http
        self.log = logger or logging.getLogger(__name__)

    def check_token_safety(self, chain: str, address: str) -> dict[str, Any]:
        if chain in {"sol", "solana"}:
            data = self.http.get_json(f"https://api.rugcheck.xyz/v1/tokens/{address}/report", timeout=10)
            if data:
                mint = data.get("mintAuthority")
                freeze = data.get("freezeAuthority")
                return {
                    "safe": not mint and not freeze,
                    "score": data.get("score", 999),
                    "mint": mint is not None,
                    "freeze": freeze is not None,
                }
            return {"safe": False, "reason": "rugcheck unavailable"}

        chain_map = {"ethereum": "1", "eth": "1", "bsc": "56", "base": "8453"}
        chain_id = chain_map.get(chain, "1")
        data = self.http.get_json(
            f"https://api.gopluslabs.io/api/v1/token_security/{chain_id}?contract_addresses={address}",
            timeout=10,
        )
        result = data.get("result", {}) if data else {}
        token_data = result.get(address.lower(), {})
        if not token_data:
            return {"safe": False, "reason": "goplus unavailable"}

        honeypot = token_data.get("is_honeypot", "0") == "1"
        mintable = token_data.get("is_mintable", "0") == "1"
        sell_tax = _safe_float(token_data.get("sell_tax"))
        buy_tax = _safe_float(token_data.get("buy_tax"))
        return {
            "safe": not honeypot and not mintable,
            "honeypot": honeypot,
            "mintable": mintable,
            "sell_tax": sell_tax,
            "buy_tax": buy_tax,
        }


def _safe_float(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0
