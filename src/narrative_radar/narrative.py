from __future__ import annotations

import re
from difflib import SequenceMatcher

MUSK_TRUMP_KEYWORDS = {
    "musk",
    "elon",
    "elonmusk",
    "spacex",
    "starship",
    "tesla",
    "cybertruck",
    "roadster",
    "neuralink",
    "boring",
    "hyperloop",
    "xai",
    "grok",
    "floki",
    "shiba",
    "doge father",
    "dogefather",
    "technoking",
    "mars colony",
    "mars",
    "trump",
    "donald",
    "maga",
    "potus",
    "trump47",
    "melania",
    "barron",
    "ivanka",
    "dark maga",
    "darkmaga",
    "ultra maga",
    "save america",
    "truth social",
    "covfefe",
    "doge department",
    "d.o.g.e",
    "government efficiency",
}

MUSK_TRUMP_PATTERNS = [
    r"\belon\b",
    r"\bmusk\b",
    r"\btrump\b",
    r"\bmaga\b",
    r"\bspacex\b",
    r"\bstarship\b",
    r"\btesla\b",
    r"\bgrok\b",
    r"\bmelania\b",
    r"\bbarron\b",
    r"\bdoge\s*department\b",
    r"\bd\.?o\.?g\.?e\b",
    r"\bx\s*ai\b",
    r"\bneuralink\b",
]

BINANCE_CZ_KEYWORDS = {
    "cz",
    "changpeng",
    "zhao",
    "czb",
    "czbinance",
    "heyi",
    "yi he",
    "he yi",
    "何一",
    "yihe",
    "sister yi",
    "yi jie",
    "一姐",
    "何一姐",
    "binance",
    "bnb",
    "pancake",
    "pancakeswap",
    "giggle academy",
    "binance life",
    "bnb chain",
    "principles",
    "cz book",
    "yzi",
    "yzi labs",
    "赵长鹏",
    "币安",
    "长鹏",
    "cz的",
    "何一的",
    "fourmeme",
    "four meme",
    "4meme",
    "czs dog",
    "cz dog",
    "bnb dog",
    "build on bnb",
    "bnb ecosystem",
}

BINANCE_CZ_PATTERNS = [
    r"\bcz\b",
    r"\bbinance\b",
    r"\bbnb\b",
    r"\bheyi\b",
    r"\byi\s*he\b",
    r"\bhe\s*yi\b",
    r"\b何一\b",
    r"\b一姐\b",
    r"\bpancake\b",
    r"\bgiggle\b",
    r"\byzi\b",
    r"\bfourmeme\b",
    r"\b4meme\b",
]

CELEBRITY_VIRAL_KEYWORDS = {
    "vitalik",
    "buterin",
    "sam altman",
    "satoshi",
    "michael saylor",
    "saylor",
    "cathie wood",
    "jack dorsey",
    "zuckerberg",
    "bezos",
    "jensen huang",
    "nvidia",
    "tim cook",
    "justin sun",
    "sun yuchen",
    "孙宇晨",
    "tron",
    "arthur hayes",
    "su zhu",
    "3ac",
    "brian armstrong",
    "coinbase",
    "larry fink",
    "blackrock",
    "gary gensler",
    "sec",
    "michael novogratz",
    "galaxy",
    "biden",
    "obama",
    "putin",
    "xi jinping",
    "kanye",
    "drake",
    "snoop dogg",
    "paris hilton",
    "mark cuban",
    "mr beast",
    "mrbeast",
    "lobster",
    "龙虾",
    "lobsta",
    "hawk tuah",
    "griddy",
    "skibidi",
    "rizz",
    "sigma",
    "gyatt",
    "etf",
    "halving",
    "减半",
    "world war",
    "wwiii",
    "fed",
    "rate cut",
    "降息",
    "tiktok ban",
    "tiktok",
}

CELEBRITY_VIRAL_PATTERNS = [
    r"\bvitalik\b",
    r"\bsaylor\b",
    r"\bblackrock\b",
    r"\bcoinbase\b",
    r"\bjustin\s*sun\b",
    r"\blobster\b",
    r"\betf\b",
    r"\bhalving\b",
    r"\bmrbeast\b",
    r"\bsnoop\b",
    r"\bkanye\b",
    r"\bdrake\b",
]

SPAM_PATTERNS = [
    r"airdrop",
    r"presale",
    r"pre\s*sale",
    r"1000x",
    r"100x guaranteed",
    r"safe\s*moon",
    r"baby\s*\w+",
    r"pornhub",
    r"porn",
    r"xxx",
    r"nsfw",
    r"nigga",
    r"nigger",
    r"faggot",
    r"scam",
    r"rugpull",
    r"rug\s*pull",
    r"official\s*token",
    r"official\s*coin",
]

COMMON_NOISE_WORDS = {
    "nice",
    "good",
    "bad",
    "cool",
    "hot",
    "big",
    "small",
    "life",
    "love",
    "hate",
    "happy",
    "sad",
    "fun",
    "lol",
    "cat",
    "dog",
    "moon",
    "sun",
    "star",
    "king",
    "queen",
    "gold",
    "rich",
    "cash",
    "money",
    "pay",
    "buy",
    "sell",
    "pump",
    "dump",
    "bull",
    "bear",
    "green",
    "red",
    "hello",
    "world",
    "yes",
    "no",
    "wow",
    "omg",
    "lmao",
    "simp",
    "chad",
    "based",
    "cope",
    "seethe",
    "test",
    "new",
    "old",
    "real",
    "fake",
    "shit",
    "shitcoin",
    "fuck",
    "fart",
    "poop",
    "pee",
    "cum",
    "dick",
    "ass",
    "boob",
    "tit",
    "nigga",
    "retard",
    "slop",
    "the",
    "and",
    "for",
    "from",
    "with",
    "this",
    "that",
    "coin",
    "token",
    "meme",
    "pepe",
    "wojak",
    "peg",
    "usd",
    "usdt",
    "usdc",
    "dai",
}

THEME_NOISE_WORDS = {
    "token",
    "coin",
    "inu",
    "swap",
    "finance",
    "protocol",
    "dao",
    "defi",
    "nft",
    "meta",
    "verse",
    "fi",
    "ai",
    "pepe",
    "wojak",
    "chad",
    "based",
}


def normalize_theme(name: str, symbol: str) -> str:
    text = f"{name} {symbol}".strip()
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = text.lower()
    text = re.sub(r"\d+x?", "", text)
    text = re.sub(r"[^a-z\s]", " ", text)
    words = [w for w in text.split() if len(w) > 1 and w not in THEME_NOISE_WORDS]
    if not words:
        return name.lower().strip()
    return " ".join(sorted(set(words)))


def is_similar_theme(theme1: str, theme2: str, threshold: float = 0.7) -> bool:
    if theme1 == theme2:
        return True
    if not theme1 or not theme2:
        return False
    if theme1 in theme2 or theme2 in theme1:
        return True

    words1 = set(theme1.split())
    words2 = set(theme2.split())
    if words1 and words2:
        overlap = len(words1 & words2) / min(len(words1), len(words2))
        if overlap >= 0.6:
            return True

    return SequenceMatcher(None, theme1, theme2).ratio() >= threshold


def _matches(text: str, keywords: set[str], patterns: list[str]) -> list[str]:
    matched: list[str] = []
    for keyword in keywords:
        if keyword.lower() in text:
            matched.append(keyword)
    if matched:
        return matched

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            matched.append(match.group())
    return matched


def classify_narrative(name: str, symbol: str, chain: str) -> tuple[str, list[str]]:
    text = f"{name} {symbol}".lower()
    chain_lower = chain.lower()

    for pattern in SPAM_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return "spam", []

    matched_mt = _matches(text, MUSK_TRUMP_KEYWORDS, MUSK_TRUMP_PATTERNS)
    if matched_mt and chain_lower in {"eth", "ethereum", "sol", "solana", "bsc", "base"}:
        return "musk_trump", matched_mt

    matched_bc = _matches(text, BINANCE_CZ_KEYWORDS, BINANCE_CZ_PATTERNS)
    if matched_bc:
        if chain_lower == "bsc":
            return "binance_cz", matched_bc
        return "binance_cz_wrong_chain", matched_bc

    matched_cv = _matches(text, CELEBRITY_VIRAL_KEYWORDS, CELEBRITY_VIRAL_PATTERNS)
    if matched_cv:
        return "celebrity_viral", matched_cv

    return "check_novelty", []
