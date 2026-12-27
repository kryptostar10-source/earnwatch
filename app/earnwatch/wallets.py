"""Guthaben von Wallets aus öffentlichen Blockchain-Daten: Nur die Adresse ist nötig, kein Passwort und kein Schlüssel.

Es wird nur gelesen, und nur von festen Adressen. Gibt es für ein Netz mehrere öffentliche Zugänge, ist der nächste dran,
wenn einer nicht antwortet. Adressen mit Prüfsumme werden vorher geprüft, damit ein Tippfehler auffällt und nicht als 0 endet.
"""
from __future__ import annotations

import hashlib
import re
import urllib.parse

from .fetch import _MISSING, CollectError, _dict, _get, _num, _opener

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _typed(creds: dict) -> str:
    return (creds.get("address") or "").strip()


def b58decode(text: str) -> bytes:
    n = 0
    for ch in text:
        n = n * 58 + _B58.index(ch)   # ValueError bei falschen Zeichen
    return b"\0" * (len(text) - len(text.lstrip("1"))) + n.to_bytes((n.bit_length() + 7) // 8, "big")


def ss58_key(text: str, prefix: int = 42) -> bytes | None:
    """Schlüssel aus einer Adresse wie 5Grw… (Bittensor, Deeper) – None, wenn sie nicht stimmt."""
    try:
        raw = b58decode(text)
    except ValueError:
        return None
    good = len(raw) == 35 and raw[0] == prefix and hashlib.blake2b(b"SS58PRE" + raw[:33]).digest()[:2] == raw[33:]
    return raw[1:33] if good else None


def _polymod(values) -> int:
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i, gen in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            chk ^= gen if top >> i & 1 else 0
    return chk


def _expand(hrp: str) -> list[int]:
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def bech32_data(text: str) -> tuple[str, list[int]] | None:
    """Vorsilbe und Inhalt einer Adresse wie sent1… – None, wenn die Prüfsumme nicht passt."""
    hrp, sep, rest = text.lower().rpartition("1")
    if not sep or not hrp or len(rest) < 7 or any(c not in _B32 for c in rest):
        return None
    data = [_B32.index(c) for c in rest]
    return (hrp, data[:-6]) if _polymod(_expand(hrp) + data) == 1 else None


def bech32_make(hrp: str, data: list[int]) -> str:
    chk = _polymod(_expand(hrp) + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(_B32[d] for d in data + [chk >> 5 * (5 - i) & 31 for i in range(6)])


def _first(urls, ask):
    """Fragt die Zugänge der Reihe nach, bis einer antwortet."""
    err = None
    for url in urls:
        try:
            return ask(url)
        except CollectError as e:
            err = e
    raise err


def _rpc(urls, name: str, method: str, params: list):
    def ask(url: str):
        d = _dict(_get(_opener(), url, name, method="POST", body={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                       login=f"{name} antwortet gerade nicht"))
        if "result" not in d:
            raise CollectError(f"{name} antwortet gerade nicht – nächster Versuch beim nächsten Abruf")
        return d["result"]
    return _first(urls, ask)


_UNKNOWN = "Auf dieser Adresse ist noch nie etwas eingegangen – stimmt sie?"


# --- Solana: Helium, Nosana, io.net -------------------------------------------
_SOLANA = ("https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com")
_SOLANA_HINT = "Bitte die Adresse deiner Solana-Wallet eintragen (32 bis 44 Zeichen)"


def solana(mint: str, creds: dict):
    a = _typed(creds)
    if not re.fullmatch(rf"[{_B58}]{{32,44}}", a) or len(b58decode(a)) != 32:
        raise CollectError(_SOLANA_HINT)
    rows = _dict(_rpc(_SOLANA, "Solana", "getTokenAccountsByOwner", [a, {"mint": mint}, {"encoding": "jsonParsed"}])).get("value")
    if not isinstance(rows, list):
        raise CollectError(_MISSING.format("Der Kontostand"))
    total = 0.0
    for r in rows:
        info = _dict(_dict(_dict(_dict(_dict(r).get("account")).get("data")).get("parsed")).get("info"))
        amount = _dict(info.get("tokenAmount"))
        total += _num(amount.get("amount")) / 10 ** int(_num(amount.get("decimals")))
    if not rows and _dict(_rpc(_SOLANA, "Solana", "getAccountInfo", [a, {"encoding": "base64"}])).get("value") is None:
        raise CollectError(_UNKNOWN)
    return total, {}


# --- Netze wie Ethereum: Golem (Polygon), Nodle (ZKsync Era) ------------------
_POLYGON = ("https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com")
_ZKSYNC = ("https://mainnet.era.zksync.io",)


def _hex(v) -> int:
    if not isinstance(v, str) or not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", v):
        raise CollectError(_MISSING.format("Der Kontostand"))
    return int(v, 16)


def erc20(urls, name: str, token: str, creds: dict):
    a = _typed(creds)
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", a):
        raise CollectError("Bitte die Adresse deiner Wallet eintragen (0x… mit 42 Zeichen)")
    units = _hex(_rpc(urls, name, "eth_call", [{"to": token, "data": "0x70a08231" + a[2:].lower().rjust(64, "0")}, "latest"]))
    if not units and not _hex(_rpc(urls, name, "eth_getTransactionCount", [a, "latest"])):
        raise CollectError(_UNKNOWN)
    return units / 1e18, {}


def golem(creds: dict):
    return erc20(_POLYGON, "Polygon", "0x0B220b82F3eA3B7F6d9A1D8ab58930C064A2b5Bf", creds)


def nodle(creds: dict):
    return erc20(_ZKSYNC, "ZKsync", "0xBD4372e44c5eE654dd838304006E1f0f69983154", creds)


# --- Sentinel -----------------------------------------------------------------
_SENTINEL = ("https://sentinel-rest.publicnode.com", "https://sentinel-api.polkachu.com", "https://api.sentinel.quokkastake.io")


def sentinel(creds: dict):
    got = bech32_data(_typed(creds))
    if not got or got[0] not in ("sent", "sentnode"):
        raise CollectError("Bitte die Adresse deines Nodes eintragen (sent1… oder sentnode1…)")
    a = bech32_make("sent", got[1])   # Node und Wallet haben denselben Schlüssel, nur die Vorsilbe ist anders
    d = _dict(_first(_SENTINEL, lambda url: _get(_opener(), f"{url}/cosmos/bank/v1beta1/balances/{a}/by_denom?denom=udvpn", "Sentinel")))
    return _num(_dict(d.get("balance")).get("amount")) / 1e6, {}


# --- Flux -----------------------------------------------------------------------
_FLUX = "https://api.runonflux.io"


def flux(creds: dict):
    a, hint = _typed(creds), "Bitte deine Flux-Adresse eintragen (t1… oder t3…)"
    if not re.fullmatch(rf"t[13][{_B58}]{{33}}", a):
        raise CollectError(hint)
    raw = b58decode(a)
    if hashlib.sha256(hashlib.sha256(raw[:-4]).digest()).digest()[:4] != raw[-4:]:
        raise CollectError(hint)

    def ask(path: str):
        d = _dict(_get(_opener(), f"{_FLUX}/{path}{urllib.parse.quote(a)}", "Flux"))
        if d.get("status") != "success":
            raise CollectError("Flux antwortet gerade nicht – nächster Versuch beim nächsten Abruf")
        return d.get("data")

    total = _num(ask("explorer/balance?address=")) / 1e8
    # Das Pfand eigener Nodes liegt auf derselben Adresse. Es ist kein Verdienst, darum zählt es nicht mit.
    nodes = ask("daemon/listfluxnodes?filter=")
    nodes = [n for n in nodes if isinstance(n, dict) and n.get("payment_address") == a] if isinstance(nodes, list) else []
    total -= sum(_num(n.get("amount"), "Das Pfand") for n in nodes)
    return max(0.0, total), {"geraete": len(nodes), "online": len(nodes)} if nodes else {}


# --- Deeper Network ---------------------------------------------------------------
_DEEPER = ("https://mainnet-deeper-chain.deeper.network",)
_ACCOUNT = "0x26aa394eea5630e07c48ae0c9558cef7b99d880ec681799c0cf30e8886371da9"   # Speicherplatz „System.Account“, in jedem Substrate-Netz gleich


def deeper(creds: dict):
    key = ss58_key(_typed(creds))
    if not key:
        raise CollectError("Bitte die Adresse deiner Deeper-Wallet eintragen (beginnt mit 5, 48 Zeichen)")
    v = _rpc(_DEEPER, "Deeper Chain", "state_getStorage", [_ACCOUNT + hashlib.blake2b(key, digest_size=16).hexdigest() + key.hex()])
    if v is None:
        raise CollectError(_UNKNOWN)
    if not isinstance(v, str) or not re.fullmatch(r"0x[0-9a-fA-F]{160}", v):   # 4 Zähler (je 4 Byte), dann 4 Beträge (je 16 Byte)
        raise CollectError(_MISSING.format("Der Kontostand"))
    raw = bytes.fromhex(v[2:])
    free, reserved = (int.from_bytes(raw[i:i + 16], "little") for i in (16, 32))
    return (free + reserved) / 1e18, {}
