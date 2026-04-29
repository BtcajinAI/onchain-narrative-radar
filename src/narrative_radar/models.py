from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


@dataclass(slots=True)
class Token:
    address: str
    chain: str
    name: str
    symbol: str
    mc: float
    liq: float
    volume: float = 0.0
    holders: int = 0
    sm: int = 0
    chg_1h: float = 0.0
    chg_24h: float = 0.0
    age_h: float = 999.0
    price: float = 0.0
    buys_1h: int = 0
    sells_1h: int = 0
    buys: int = 0
    sells: int = 0
    buy_ratio: float = 0.0
    support_reason: str = ""
    launchpad: str = ""

    @classmethod
    def from_gmgn(cls, chain: str, raw: dict[str, Any], now: float) -> "Token | None":
        address = str(raw.get("address") or raw.get("token_address") or "").strip()
        if not address:
            return None

        market_cap = _as_float(raw.get("market_cap")) or _as_float(raw.get("fdv"))
        open_ts = _as_float(raw.get("open_timestamp"))
        age_h = (now - open_ts) / 3600 if open_ts > 0 else 999.0

        return cls(
            address=address,
            chain=chain,
            name=str(raw.get("name") or "?"),
            symbol=str(raw.get("symbol") or "?"),
            mc=market_cap,
            liq=_as_float(raw.get("liquidity")),
            volume=_as_float(raw.get("volume")),
            holders=_as_int(raw.get("holder_count")),
            sm=_as_int(raw.get("smart_degen_count")),
            chg_1h=_as_float(raw.get("price_change_percent1h")),
            chg_24h=_as_float(raw.get("price_change_percent")),
            age_h=age_h,
            price=_as_float(raw.get("price")),
            buys_1h=_as_int(raw.get("buys")),
            sells_1h=_as_int(raw.get("sells")),
        )


@dataclass(slots=True)
class TokenDescription:
    description: str = ""
    twitter: str = ""
    telegram: str = ""
    website: str = ""


@dataclass(slots=True)
class MomentumAlert:
    message: str
    token: Token
