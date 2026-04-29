from narrative_radar.narrative import classify_narrative, is_similar_theme, normalize_theme


def test_classifies_musk_trump_on_supported_chain() -> None:
    category, matched = classify_narrative("Elon Mars Colony", "EMC", "sol")
    assert category == "musk_trump"
    assert matched


def test_classifies_binance_cz_only_on_bsc() -> None:
    category, _ = classify_narrative("CZ Dog", "CZDOG", "bsc")
    assert category == "binance_cz"

    wrong_chain, _ = classify_narrative("CZ Dog", "CZDOG", "eth")
    assert wrong_chain == "binance_cz_wrong_chain"


def test_classifies_celebrity_viral() -> None:
    category, matched = classify_narrative("Vitalik Lobster", "VLOB", "base")
    assert category == "celebrity_viral"
    assert matched


def test_classifies_spam_first() -> None:
    category, _ = classify_narrative("Official Airdrop Token", "DROP", "bsc")
    assert category == "spam"


def test_normalize_theme_splits_camel_case() -> None:
    assert normalize_theme("PancakeBunny", "PBUN") == "bunny pancake pbun"


def test_similar_theme_word_overlap() -> None:
    assert is_similar_theme("elon mars colony", "mars colony")
