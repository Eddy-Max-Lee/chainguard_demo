"""Text address discovery, separate from chain attribution and risk queries."""

import hashlib
import re

BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def decode58(value):
    n = 0
    for char in value:
        n = n * 58 + BASE58.index(char)
    return b"\0" * (len(value) - len(value.lstrip("1"))) + n.to_bytes(
        (n.bit_length() + 7) // 8, "big"
    )


def check58(value, versions):
    raw = decode58(value)
    return (
        len(raw) == 25
        and raw[0] in versions
        and hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] == raw[-4:]
    )


def bech32_checksum(value):
    if value.lower() != value and value.upper() != value:
        return False
    value = value.lower()
    hrp, _, tail = value.rpartition("1")
    if not hrp or len(tail) < 7 or any(c not in ALPHABET for c in tail):
        return False
    values = (
        [ord(c) >> 5 for c in hrp]
        + [0]
        + [ord(c) & 31 for c in hrp]
        + [ALPHABET.index(c) for c in tail]
    )
    chk = 1
    generators = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    for symbol in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ symbol
        for i, generator in enumerate(generators):
            if top >> i & 1:
                chk ^= generator
    # Check the witness version, decoded program length and padding as well as
    # the version-specific BIP173/BIP350 checksum. This does not establish ownership.
    data = [ALPHABET.index(c) for c in tail]
    version = data[0]
    if len(value) > 90 or version > 16 or chk != (1 if version == 0 else 0x2BC830A3):
        return False
    acc = bits = 0
    decoded = []
    for symbol in data[1:-6]:
        acc = (acc << 5) | symbol
        bits += 5
        if bits >= 8:
            bits -= 8
            decoded.append((acc >> bits) & 255)
    if bits >= 5 or (bits and (acc << (8 - bits)) & 255):
        return False
    return 2 <= len(decoded) <= 40 and (version != 0 or len(decoded) in {20, 32})


def extract_addresses(text):
    found = []

    def add(match, kind, label, validation="format_only"):
        value = match.group()
        if value[:2].lower() == "0x":
            value = "0x" + value[2:]
        found.append(
            (
                match.start(),
                match.end(),
                {"address": value, "kind": kind, "format_label": label, "validation": validation},
            )
        )

    boundary_left = r"(?<![A-Za-z0-9_])"
    boundary_right = r"(?![A-Za-z0-9_])"
    for m in re.finditer(
        boundary_left + r"0[xX](?:[a-fA-F0-9]{64}|[a-fA-F0-9]{40})" + boundary_right, text
    ):
        is_evm = len(m.group()) == 42
        add(
            m,
            "evm" if is_evm else "hex32_candidate",
            "EVM 格式／鏈別待確認" if is_evm else "32-byte hex 候選／鏈別待確認",
        )
    for m in re.finditer(boundary_left + r"41[a-fA-F0-9]{40}" + boundary_right, text):
        add(m, "tron_hex", "TRON hex 格式")
    for m in re.finditer(
        boundary_left
        + r"(?:bc1|tb1|bcrt1|cosmos1|osmo1|addr1|addr_test1|bitcoincash:)[A-Za-z0-9]{10,110}"
        + boundary_right,
        text,
        re.I,
    ):
        value = m.group()
        btc = value.lower().startswith(("bc1", "tb1", "bcrt1"))
        add(
            m,
            "bitcoin" if btc else "bech32_candidate",
            "Bitcoin Bech32 候選" if btc else "Bech32／CashAddr 格式候選",
            ("checksum_valid" if bech32_checksum(value) else "checksum_invalid")
            if btc
            else "format_only",
        )
    for m in re.finditer(boundary_left + r"[" + BASE58 + r"]{26,44}" + boundary_right, text):
        value = m.group()
        # Already matched a longer hex or bech32 token.
        if any(start <= m.start() and m.end() <= end for start, end, _ in found):
            continue
        raw = decode58(value)
        if value.startswith("T") and len(value) == 34:
            add(
                m,
                "tron",
                "TRON Base58Check",
                "checksum_valid" if check58(value, {0x41}) else "checksum_invalid",
            )
        elif len(raw) == 32:
            add(m, "solana_candidate", "Solana 相容 Base58 格式／鏈別待確認")
        elif value[0] in "13mn2" and 26 <= len(value) <= 35:
            add(
                m,
                "bitcoin",
                "Bitcoin Base58Check",
                "checksum_valid" if check58(value, {0, 5, 111, 196}) else "checksum_invalid",
            )
        elif value.startswith("r") and 25 <= len(value) <= 35:
            add(m, "xrp_candidate", "XRP 格式候選／尚未驗證")
    for m in re.finditer(boundary_left + r"[EU]Q[A-Za-z0-9_-]{46}" + boundary_right, text):
        add(m, "ton_candidate", "TON 格式候選／尚未驗證")
    results = []
    seen = set()
    for _, _, item in sorted(found, key=lambda row: row[0]):
        key = address_key(item)
        if key not in seen:
            results.append(item)
            seen.add(key)
    return results


def address_key(item):
    value = item.get("address", "")
    # Base58 addresses are case-sensitive; only hex and Bech32 forms normalize case.
    return (
        value.lower()
        if value.lower().startswith(("0x", "bc1", "tb1", "bcrt1")) or item.get("kind") == "tron_hex"
        else value
    )
