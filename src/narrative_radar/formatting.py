from __future__ import annotations

from .models import Token, TokenDescription


def chain_label(chain: str) -> str:
    return {
        "sol": "SOL",
        "solana": "SOL",
        "eth": "ETH",
        "ethereum": "ETH",
        "bsc": "BSC",
        "base": "BASE",
    }.get(chain.lower(), chain.upper())


def trim(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def format_momentum_alert(
    token: Token,
    pct_gain: float,
    rounds: int,
    volume_up: bool,
    stars: int,
    narrative_tag: str,
    desc: TokenDescription,
    signal_count: int,
) -> str:
    star_str = "★" * stars + "☆" * (3 - stars)
    volume_tag = " 放量" if volume_up else ""

    lines = [
        "链上雷达",
        f"链: {chain_label(token.chain)}",
        "",
        f"{token.name} ({token.symbol})",
        token.address,
        "",
    ]

    if desc.description:
        lines.extend([f"故事: {trim(desc.description, 200)}", ""])

    lines.extend(
        [
            f"叙事: {narrative_tag}",
            f"连涨{rounds}轮 +{pct_gain:.1f}%{volume_tag}",
            "",
            f"市值     ${token.mc:,.0f}",
            f"流动性   ${token.liq:,.0f}",
            f"1h涨幅   {token.chg_1h:+.1f}%",
        ]
    )
    if token.sm > 0:
        lines.append(f"聪明钱   {token.sm:d}")
    lines.extend(
        [
            f"币龄     {token.age_h:.1f}h",
            "",
            f"评星: {star_str}  信号次数: {signal_count}",
        ]
    )

    if desc.twitter:
        lines.append(f"Twitter: {desc.twitter}")
    if desc.telegram:
        lines.append(f"TG: {desc.telegram}")
    if desc.website:
        lines.append(f"Web: {desc.website}")

    return "\n".join(lines)
