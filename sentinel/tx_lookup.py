"""Read one BNB Chain transaction as evidence, without a fraud verdict."""

import re
import time
from datetime import UTC, datetime

import httpx

DEFAULT_BNB_RPC = "https://bsc-dataseed.bnbchain.org"
TXID_PATTERN = re.compile(r"0x[0-9a-fA-F]{64}\Z")
ADDRESS_PATTERN = re.compile(r"0x[0-9a-fA-F]{40}\Z")
VALUE_NOTICE = "金額僅為交易 value 的原生 BNB；本功能未解析 BEP-20 代幣轉帳。0 BNB 不代表沒有資產移動。"
EVIDENCE_NOTICE = "鏈上交易執行狀態不代表收款者安全、已確認詐騙或資金可以追回。"


class InvalidTxID(ValueError):
    pass


class TransactionNotFound(Exception):
    pass


class ChainUnavailable(Exception):
    pass


def normalize_txid(raw: str) -> str:
    if not isinstance(raw, str):
        raise InvalidTxID("TxID 格式錯誤")
    txid = raw.strip()
    if not TXID_PATTERN.fullmatch(txid):
        raise InvalidTxID("TxID 格式錯誤")
    return txid.lower()


def _hex_number(value: object) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
        raise ChainUnavailable("RPC 回應格式錯誤")
    return int(value, 16)


def _address(value: object, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not ADDRESS_PATTERN.fullmatch(value):
        raise ChainUnavailable("RPC 回應格式錯誤")
    return value


def _bnb_from_wei(wei: int) -> str:
    whole, fraction = divmod(wei, 10**18)
    if not fraction:
        return str(whole)
    return f"{whole}.{fraction:018d}".rstrip("0")


class BNBTransactionReader:
    def __init__(self, url: str = DEFAULT_BNB_RPC, client=None):
        self.url = url
        self.client = client or httpx.Client(timeout=5)

    def _rpc(self, method: str, params: list, deadline: float):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ChainUnavailable("查詢逾時")
        try:
            response = self.client.post(
                self.url,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                timeout=min(5, remaining),
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("error") is not None or "result" not in payload:
                raise ChainUnavailable("RPC 回應格式錯誤")
            return payload["result"]
        except (httpx.HTTPError, ValueError, TypeError) as error:
            raise ChainUnavailable("BNB Chain RPC 暫不可用") from error

    def lookup(self, raw_txid: str) -> dict:
        txid = normalize_txid(raw_txid)
        deadline = time.monotonic() + 25
        if _hex_number(self._rpc("eth_chainId", [], deadline)) != 56:
            raise ChainUnavailable("RPC 鏈別不是 BNB Chain")

        transaction = self._rpc("eth_getTransactionByHash", [txid], deadline)
        if transaction is None:
            raise TransactionNotFound("目前在 BNB Chain 查無這筆交易")
        if (
            not isinstance(transaction, dict)
            or not isinstance(transaction.get("hash"), str)
            or transaction["hash"].lower() != txid
        ):
            raise ChainUnavailable("RPC 交易回應格式錯誤")

        from_address = _address(transaction.get("from"))
        to_address = _address(transaction.get("to"), optional=True)
        value_wei = _hex_number(transaction.get("value"))
        block_raw = transaction.get("blockNumber")
        block_number = _hex_number(block_raw) if block_raw is not None else None
        data = transaction.get("input")
        if not isinstance(data, str) or not re.fullmatch(r"0x[0-9a-fA-F]*", data):
            raise ChainUnavailable("RPC 交易回應格式錯誤")

        receipt = self._rpc("eth_getTransactionReceipt", [txid], deadline)
        if receipt is None:
            execution_status = "unavailable"
        elif isinstance(receipt, dict) and receipt.get("status") in {"0x1", "0x0"}:
            execution_status = "success" if receipt["status"] == "0x1" else "failed"
        else:
            raise ChainUnavailable("RPC 收據回應格式錯誤")

        block_time = None
        if block_number is not None:
            try:
                block = self._rpc("eth_getBlockByNumber", [hex(block_number), False], deadline)
                if isinstance(block, dict):
                    stamp = _hex_number(block.get("timestamp"))
                    block_time = datetime.fromtimestamp(stamp, UTC).isoformat()
            except (ChainUnavailable, OverflowError, OSError):
                # Block time is supplementary: preserve the verified transaction and receipt.
                pass

        interaction_kind = (
            "contract_creation" if to_address is None else
            "contract_interaction" if data != "0x" else "native_transfer"
        )
        return {
            "txid": txid,
            "chain": "BNB Chain",
            "chain_id": 56,
            "checked_at": datetime.now(UTC).isoformat(),
            "from_address": from_address,
            "to_address": to_address,
            "native_value_wei": str(value_wei),
            "native_value_bnb": _bnb_from_wei(value_wei),
            "block_number": block_number,
            "block_time": block_time,
            "execution_status": execution_status,
            "interaction_kind": interaction_kind,
            "bscscan_url": f"https://bscscan.com/tx/{txid}",
            "value_notice": VALUE_NOTICE,
            "evidence_notice": EVIDENCE_NOTICE,
        }
