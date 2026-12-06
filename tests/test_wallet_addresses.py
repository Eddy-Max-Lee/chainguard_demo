from sentinel.wallet_addresses import extract_addresses

EVM = "0x9c86f79d79dc6ef4f7b9ac6c28a836a7474cf0b0"
TRON = "TJRabPrwbZy45sbavfcjinPJC18kjpRTv8"
BTC = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
SOL = "So11111111111111111111111111111111111111112"


def test_common_formats_and_chinese_adjacency():
    values = extract_addresses(f"收款{EVM}請小心\n波場{TRON}，比特幣{BTC}，Solana：{SOL}")
    assert [a["address"] for a in values] == [EVM, TRON, BTC, SOL]
    assert [a["kind"] for a in values] == ["evm", "tron", "bitcoin", "solana_candidate"]
    assert all(a["validation"] in {"format_only", "checksum_valid"} for a in values)


def test_uppercase_prefix_duplicates_explorer_url_and_no_hash_splitting():
    values = extract_addresses(
        f"{EVM.upper()} https://bscscan.com/address/{EVM} 中文0x" + "a" * 64 + "。"
    )
    assert len(values) == 2
    assert values[0]["kind"] == "evm"
    assert values[1]["kind"] == "hex32_candidate"
    assert len(values[1]["address"]) == 66


def test_invalid_checksum_candidates_are_reported_without_claiming_validity():
    bad = TRON[:-1] + "9"
    values = extract_addresses("地址：" + bad + "。")
    assert values[0]["address"] == bad
    assert values[0]["validation"] == "checksum_invalid"


def test_all_addresses_are_detected_not_limited_to_provider_budget():
    values = extract_addresses(" ".join("0x" + f"{n:040x}" for n in range(6)))
    assert len(values) == 6


def test_bitcoin_bip350_vectors_and_case_sensitive_base58():
    valid = [
        "BC1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KV8F3T4",
        "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0",
    ]
    for value in valid:
        assert extract_addresses(value)[0]["validation"] == "checksum_valid"
    invalid = "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqh2y7hd"
    assert extract_addresses(invalid)[0]["validation"] == "checksum_invalid"
    values = extract_addresses(BTC + " " + BTC.replace("A", "a", 1))
    assert len(values) == 2
