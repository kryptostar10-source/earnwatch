"""Prüft die Abrufe, die eine Wallet-Adresse oder einen Zugang brauchen.

  python tests/abruf_test.py         ohne Internet, mit nachgestellten Antworten der Anbieter
  python tests/abruf_test.py netz    gegen die echten Anbieter: öffentliche Adressen, und Anmeldungen mit falschem Passwort
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import tempfile
import time
import traceback
from pathlib import Path

os.environ.setdefault("EW_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from earnwatch import cognito, db, fetch, prices, services, wallets  # noqa: E402
from earnwatch.collectors import PLATFORMS  # noqa: E402

bad = []


def check(what, ok, extra=""):
    print("ok    " if ok else "FEHLER", what, extra, flush=True)
    if not ok:
        bad.append(what)


def get(pf, **creds):
    r = PLATFORMS[pf]["collect"](creds)
    return r.balance if r.ok else r.message


# --- ohne Internet ------------------------------------------------------------
class Fake:
    """Antwortet statt der Anbieter: answers = [(Teil der Adresse, Antwort oder Funktion), …]"""
    def __init__(self, *answers):
        self.answers, self.calls = answers, []

    def __call__(self, opener, url, *, method="GET", body=None, headers=None, **_):
        self.calls.append((url, body, headers or {}))
        for part, answer in self.answers:
            if part in url:
                got = answer(url, body, headers or {}) if callable(answer) else answer
                st, data = got if isinstance(got, tuple) else (200, got)
                return st, json.dumps(data).encode(), url
        raise fetch.CollectError("unerwartete Adresse " + url)

    def __enter__(self):
        self.old = fetch._request
        for m in (fetch, services, cognito):
            m._request = self
        return self

    def __exit__(self, *_):
        for m in (fetch, services, cognito):
            m._request = self.old


SOL, ETH = "So11111111111111111111111111111111111111112", "0x" + "ab" * 20
ALICE = "5GrwvaEF5zXb26Fz9rcQpDWS57CtERHpNehXCPcNoHGKutQY"   # bekannte Testadresse
T1 = "t1Z6mWoCrFC2g3iTCFdFkYdTfwtG84E3y2o"                    # aus den Tests von Flux


def rpc(**results):
    return lambda url, body, head: {"jsonrpc": "2.0", "id": 1, "result": results[body["method"]]}


def cognito_server(email, password, tokens):
    """Die Gegenseite der Anmeldung: kennt nur den Prüfwert zum Passwort und rechnet selbst nach."""
    n, pool, user, state = cognito._N, "ErAI4NHT1", "sub-1", {}
    salt = secrets.randbits(128)
    v = pow(2, cognito._h(cognito._pad(salt), hashlib.sha256(f"{pool}{user}:{password}".encode()).digest()), n)

    def answer(url, body, head):
        assert head["Content-Type"] == "application/x-amz-json-1.1" and password not in json.dumps(body)
        if head["X-Amz-Target"].endswith("InitiateAuth"):
            b, state["A"], state["block"] = secrets.randbits(1024), int(body["AuthParameters"]["SRP_A"], 16), secrets.token_bytes(500)
            state["b"], state["B"] = b, (cognito._K * v + pow(2, b, n)) % n
            return {"ChallengeName": "PASSWORD_VERIFIER", "ChallengeParameters": {
                "USER_ID_FOR_SRP": user, "USERNAME": user, "SALT": f"{salt:x}", "SRP_B": f"{state['B']:x}", "SECRET_BLOCK": base64.b64encode(state["block"]).decode()}}
        r = body["ChallengeResponses"]
        u = cognito._h(cognito._pad(state["A"]), cognito._pad(state["B"]))
        s = pow(state["A"] * pow(v, u, n), state["b"], n)
        key = hmac.new(hmac.new(cognito._pad(u), cognito._pad(s), "sha256").digest(), b"Caldera Derived Key\x01", "sha256").digest()[:16]
        want = hmac.new(key, f"{pool}{user}".encode() + state["block"] + r["TIMESTAMP"].encode(), "sha256").digest()
        if not hmac.compare_digest(want, base64.b64decode(r["PASSWORD_CLAIM_SIGNATURE"])):
            return 400, {"__type": "NotAuthorizedException", "message": "Incorrect username or password."}
        tokens.append(f"zugang-{len(tokens)}")
        return {"AuthenticationResult": {"AccessToken": tokens[-1], "ExpiresIn": 86400}}
    return answer


def offline():
    # Wipter: Anmeldung, Wiederverwenden des Zugangs, neue Anmeldung nach Ablauf
    tokens, seen = [], []

    def pending(url, body, head):
        seen.append(head["Authorization"])
        return {"amount_in_cents": 1234, "traffic_in_bytes": 5, "sign_up_bonus_cents": 500} if head["Authorization"] == f"Bearer {tokens[-1]}" and len(seen) != 3 else (401, {})
    with Fake(("cognito-idp.us-west-2", cognito_server("a@b.de", "Pä55wort", tokens)), ("balance/pending", pending)):
        check("Wipter: Kontostand", get("wipter", email="a@b.de", password="Pä55wort") == 12.34)
        check("Wipter: zweiter Abruf ohne neue Anmeldung", get("wipter", email="a@b.de", password="Pä55wort") == 12.34 and len(tokens) == 1)
        check("Wipter: abgelaufen → meldet sich neu an", get("wipter", email="a@b.de", password="Pä55wort") == 12.34 and len(tokens) == 2)
        check("Wipter: falsches Passwort", "Passwort falsch" in str(get("wipter", email="a@b.de", password="falsch")))
    check("Wipter: leer", "eintragen" in str(get("wipter")))

    # URnetwork
    epochs = {"epochs": [{"epoch": 9, "amount_rao": "1500000000", "points": 3}, {"epoch": 8, "points": 7}, {"epoch": 7, "amount_rao": "500000000"}]}
    ledger = {"coldkey": "0x", "accounts": [{"cumulative": "5000000000", "claimed": "1500000000"}, {"cumulative": "0", "claimed": "0"}], "unavailable_pools": []}
    login = ("login-with-password", lambda u, b, h: {"network": {"by_jwt": "jwt"}} if b["password"] == "gut" else {"error": {"message": "Invalid user or password."}})
    with Fake(login, ("/account/epochs", lambda u, b, h: epochs if h["Authorization"] in ("Bearer jwt", "Bearer urn_abc") else (401, {})),
              ("/sn/wallet", {"wallets": []}), ("/sn/ledger/account", ledger)):
        check("URnetwork: Verdienst ohne Wallet", get("urnetwork", email="a@b.de", password="gut") == 2.0)
        check("URnetwork: API-Schlüssel", get("urnetwork", password="urn_abc") == 2.0)
        check("URnetwork: falsches Passwort", "Passwort falsch" in str(get("urnetwork", email="a@b.de", password="nein")))
        check("URnetwork: nur Adresse", get("urnetwork", address=ALICE) == 3.5)
        check("URnetwork: Tippfehler in der Adresse", "stimmt nicht" in str(get("urnetwork", address=ALICE[:-1] + "Z")))
    with Fake(login, ("/account/epochs", epochs), ("/sn/wallet", {"wallet": {"coldkey_ss58": ALICE}}), ("/sn/ledger/account", ledger)):
        check("URnetwork: verbundene Wallet zählt", get("urnetwork", email="a@b.de", password="gut") == 3.5)
    with Fake(("/sn/ledger/account", ledger | {"unavailable_pools": [{"no_id": 1}]})):
        check("URnetwork: halbe Antwort wird nicht als Auszahlung gewertet", "rechnet gerade ab" in str(get("urnetwork", address=ALICE)))

    # eBesucher
    now = int(time.time())
    rows = [{"from": now - 60, "to": now, "value": "1987.200000", "task_earnings": 0}, {"from": now, "to": now, "value": "1384.000000", "task_earnings": 1000}]
    with Fake(("ebesucher.de", lambda u, b, h: rows if h["Authorization"] == "Basic " + base64.b64encode(b"max:schluessel123").decode() else (401, {}))) as f:
        r = PLATFORMS["ebesucher"]["collect"]({"user": "max", "key": "schluessel123", "points": "1.000.000", "euro": "0,92"})
        check("eBesucher: BTP des Monats", abs(r.balance - 4371.2) < 1e-6 and abs(sum(r.history.values()) - 4371.2) < 1e-6 and abs(r.price_usd - 1e-6) < 1e-9)
        start = int(f.calls[0][0].rsplit("/", 1)[1].split("-")[0])
        check("eBesucher: ab dem Monatsersten", time.localtime(start + 43200).tm_mday == 1 and start <= now)
        check("eBesucher: falscher Schlüssel", "lehnt den Zugang ab" in str(get("ebesucher", user="max", key="falsch123")))
    for text, want in (("1.234.567", 1234567), ("250.000", 250000), ("1.234,56", 1234.56), ("0,42", .42), ("0.420", .42), ("12,5 €", 12.5), ("", 0)):
        check(f"Zahl „{text}“", services._german(text) == want)

    # Sia
    earned = {"rpc": "1" + "0" * 24, "storage": "25" + "0" * 23, "ingress": "0", "egress": "5" + "0" * 23, "registryRead": "0", "registryWrite": "0"}
    with Fake(("192.168.1.9:9980/api/metrics", lambda u, b, h: {"revenue": {"earned": earned, "potential": {}}} if h["Authorization"] == "Basic " + base64.b64encode(b":geheim").decode() else (401, {}))):
        check("Sia: Verdienst", get("sia", node="192.168.1.9", password="geheim") == 4.0)
        check("Sia: falsches Passwort", "Passwort" in str(get("sia", node="192.168.1.9", password="x")))
        check("Sia: keine Internet-Adresse", "Heimnetz" in str(get("sia", node="8.8.8.8", password="geheim")))

    # Teneo
    with Fake(("gateway.teneo.pro", lambda u, b, h: {"fragments": 5965.4, "unclaimedFragments": 30, "connectedNodes": 1} if h["Authorization"] == "Bearer abcdefgh.ij" else (401, {}))):
        check("Teneo: Fragmente", get("teneo", token="Bearer abcdefgh.ij") == 5965.4 and "abgelaufen" in str(get("teneo", token="anderes-token")))

    # Wallets
    def tokens_of(*amounts):
        return {"value": [{"account": {"data": {"parsed": {"info": {"tokenAmount": {"amount": str(a), "decimals": 6}}}}}} for a in amounts]}
    with Fake(("api.mainnet-beta", (429, {})), ("publicnode", rpc(getTokenAccountsByOwner=tokens_of(2500000, 500000)))):
        check("Nosana: Summe, zweiter Zugang springt ein", get("nosana", address=SOL) == 3.0)
    with Fake(("solana", rpc(getTokenAccountsByOwner=tokens_of(), getAccountInfo={"value": {"lamports": 1}}))):
        check("Helium: Wallet ohne HNT ist 0", get("helium", address=SOL) == 0)
    with Fake(("solana", rpc(getTokenAccountsByOwner=tokens_of(), getAccountInfo={"value": None}))):
        check("io.net: unbekannte Adresse fällt auf", "stimmt sie" in str(get("ionet", address=SOL)))
    check("Solana: Tippfehler", "Solana" in str(get("helium", address="0OIl" * 9)))
    with Fake(("polygon", rpc(eth_call="0x" + f"{15 * 10 ** 17:064x}"))) as f:
        check("Golem: Stand", get("golem", address=ETH) == 1.5 and f.calls[0][1]["params"][0]["data"] == "0x70a08231" + "0" * 24 + "ab" * 20)
    with Fake(("zksync", rpc(eth_call="0x" + "0" * 64, eth_getTransactionCount="0x0"))):
        check("Nodle: unbekannte Adresse fällt auf", "stimmt sie" in str(get("nodle", address=ETH)))
    data = [i % 32 for i in range(32)]
    with Fake(("/balances/" + wallets.bech32_make("sent", data), {"balance": {"denom": "udvpn", "amount": "2500000"}})):
        check("Sentinel: Node-Adresse wird umgerechnet", get("sentinel", address=wallets.bech32_make("sentnode", data)) == 2.5)
        check("Sentinel: Tippfehler", "eintragen" in str(get("sentinel", address=wallets.bech32_make("sent", data)[:-1] + "q")))
    with Fake(("explorer/balance", {"status": "success", "data": 100312345678}), ("listfluxnodes", {"status": "success", "data": [
            {"payment_address": T1, "amount": "1000.00"}, {"payment_address": "t1anders", "amount": "1000.00"}]})):
        check("Flux: ohne Pfand", abs(get("flux", address=T1) - 3.12345678) < 1e-9)
    with Fake(("explorer/balance", {"status": "success", "data": 100312345678}), ("listfluxnodes", (502, {}))):
        check("Flux: ohne Angabe zum Pfand kein falscher Stand", isinstance(get("flux", address=T1), str))
    check("Flux: Tippfehler", "Flux-Adresse" in str(get("flux", address=T1[:-1] + "p")))
    amounts = b"".join(x.to_bytes(16, "little") for x in (7 * 10 ** 18, 5 * 10 ** 17, 0, 0))
    with Fake(("deeper", rpc(state_getStorage="0x" + (b"\1\0\0\0" * 4 + amounts).hex()))) as f:
        check("Deeper: frei und reserviert", get("deeper", address=ALICE) == 7.5 and f.calls[0][1]["params"][0].endswith(wallets.ss58_key(ALICE).hex()))


# --- gegen die echten Anbieter ------------------------------------------------
def live():
    def step(name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 – jede Plattform einzeln prüfen
            traceback.print_exc(limit=3)
            check(name, False, f"({type(e).__name__}: {e})")

    def is_amount(pf, address, least=0.0):
        got = get(pf, address=address)
        check(f"{PLATFORMS[pf]['name']}: Stand von {address[:10]}…", isinstance(got, float) and got >= least and got > 0, f"→ {got}")

    def sol(pf):
        mint = PLATFORMS[pf]["collect"].__closure__[0].cell_contents.args[0]
        big = wallets._rpc(wallets._SOLANA[::-1], "Solana", "getTokenLargestAccounts", [mint])["value"]
        owner = wallets._rpc(wallets._SOLANA, "Solana", "getAccountInfo", [big[1]["address"], {"encoding": "jsonParsed"}])["value"]["data"]["parsed"]["info"]["owner"]
        is_amount(pf, owner, float(big[1]["uiAmount"]) * .9)

    def erc(pf, urls, token, span):
        head = int(wallets._rpc(urls, pf, "eth_blockNumber", []), 16)
        for i in range(40):
            logs = wallets._rpc(urls, pf, "eth_getLogs", [{"address": token, "fromBlock": hex(head - span * (i + 1)), "toBlock": hex(head - span * i),
                                                          "topics": ["0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"]}])
            for e in logs[::-1]:
                if isinstance(got := get(pf, address="0x" + e["topics"][2][-40:]), float) and got > 0:
                    return check(f"{PLATFORMS[pf]['name']}: Stand einer Wallet", True, f"→ {got}")
        check(f"{PLATFORMS[pf]['name']}: Stand einer Wallet", False, "keine Überweisung gefunden")

    def sentinel():
        v = wallets._first(wallets._SENTINEL, lambda u: fetch._get(fetch._opener(), u + "/cosmos/staking/v1beta1/validators?pagination.limit=3", "Sentinel"))
        data = wallets.bech32_data(v["validators"][0]["operator_address"])[1]
        got = [get("sentinel", address=wallets.bech32_make(p, data)) for p in ("sent", "sentnode")]
        check("Sentinel: Stand", isinstance(got[0], float) and got[0] == got[1], f"→ {got}")
        for u in wallets._SENTINEL:
            st = fetch._request(fetch._opener(), f"{u}/cosmos/bank/v1beta1/balances/{wallets.bech32_make('sent', data)}/by_denom?denom=udvpn")[0]
            print("       ", u, st)

    def flux():
        n = fetch._get(fetch._opener(), wallets._FLUX + "/daemon/listfluxnodes?limit=3", "Flux")["data"][0]
        got = get("flux", address=n["payment_address"])
        check("Flux: Stand", isinstance(got, float), f"→ {got} (Pfand {n['amount']})")

    def deeper():
        keys = wallets._rpc(wallets._DEEPER, "Deeper", "state_getKeysPaged", [wallets._ACCOUNT, 5, None])
        for k in keys:
            raw = b"\x2a" + bytes.fromhex(k[-64:])
            raw += hashlib.blake2b(b"SS58PRE" + raw).digest()[:2]
            n, text = int.from_bytes(raw, "big"), ""
            while n:
                n, r = divmod(n, 58)
                text = wallets._B58[r] + text
            got = get("deeper", address=text)
            check(f"Deeper: Stand von {text[:8]}…", isinstance(got, float), f"→ {got}")

    def urnetwork():
        top = fetch._get(fetch._opener(), services._UR + "/sn/top", "URnetwork")
        keys = [w for w in json.dumps(top).split('"') if wallets.ss58_key(w)]
        got = [get("urnetwork", address=k) for k in dict.fromkeys(keys)][:5]
        check("URnetwork: Stand einer Wallet", any(isinstance(g, float) for g in got), f"→ {got}")
        check("URnetwork: falsches Passwort", "Passwort falsch" in str(m := get("urnetwork", email="earnwatch-test@example.invalid", password="falsches-passwort-1")), f"→ {m}")

    def coins():
        ids = {m["coin"]: pf for pf, m in PLATFORMS.items() if m.get("coin")}
        prices.update(ids.values())
        missing = [f"{pf} ({c})" for c, pf in ids.items() if not db.get_setting(f"price_{pf}", "")]
        check("Kurse für alle Coins", not missing, f"→ fehlt: {missing}" if missing else f"→ {len(ids)} Kurse, SN25 = {db.get_setting('price_urnetwork', '')} $")

    def refused(pf, want, **creds):
        got = str(get(pf, **creds))
        check(f"{PLATFORMS[pf]['name']}: falscher Zugang wird erkannt", want in got, f"→ {got}")

    def flows():
        def ask(url, **kw):
            t = time.time()
            try:
                st, raw, _ = fetch._request(fetch._opener(), url, error_body=True, timeout=15, **kw)
            except fetch.CollectError as e:
                st, raw = str(e), b""
            print("  ", url[:90], st, f"{time.time() - t:.1f}s", raw[:260])
            return raw
        owner = "9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM"
        for u in ("https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com", "https://solana.drpc.org", "https://solana.api.onfinality.io/public",
                  "https://public.rpc.solanavibestation.com", "https://solana.leorpc.com/?api_key=FREE", "https://api.mainnet.solana.com", "https://solana-mainnet.public.blastapi.io"):
            for m, p in (("getTokenAccountsByOwner", [owner, {"mint": "hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux"}, {"encoding": "jsonParsed"}]),
                         ("getSignaturesForAddress", ["hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux", {"limit": 2}])):
                ask(u, method="POST", body={"jsonrpc": "2.0", "id": 1, "method": m, "params": p})
        for u in ("https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com", "https://polygon.drpc.org", "https://1rpc.io/matic", "https://polygon-public.nodies.app"):
            ask(u, method="POST", body={"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": "0x0B220b82F3eA3B7F6d9A1D8ab58930C064A2b5Bf", "data": "0x18160ddd"}, "latest"]})
        for u in ("https://api.stats.golem.network/v1/network/online", "https://api.stats.golem.network/v2/network/online", "https://api.sentineldao.com/cosmos/base/tendermint/v1beta1/node_info",
                  "https://api.coingecko.com/api/v3/search?query=tari", "https://api.coingecko.com/api/v3/simple/price?vs_currencies=usd&ids=minotari-tari,tari,mainframe-2,sn25,deeper-network",
                  "https://api.bringyour.com/sn/top", "https://api.bringyour.com/sn/epoch"):
            ask(u)
    step("Wege", flows)
    for pf in ("helium", "nosana", "ionet"):
        step(PLATFORMS[pf]["name"], lambda pf=pf: sol(pf))
    step("Golem", lambda: erc("golem", wallets._POLYGON, "0x0B220b82F3eA3B7F6d9A1D8ab58930C064A2b5Bf", 5000))
    step("Nodle", lambda: erc("nodle", wallets._ZKSYNC, "0xBD4372e44c5eE654dd838304006E1f0f69983154", 9000))
    step("Sentinel", sentinel)
    step("Flux", flux)
    step("Deeper", deeper)
    step("URnetwork", urnetwork)
    step("Kurse", coins)
    step("Wipter", lambda: refused("wipter", "Passwort falsch", email="earnwatch-test@example.invalid", password="falsches-passwort-1"))
    step("eBesucher", lambda: refused("ebesucher", "lehnt den Zugang ab", user="earnwatchtest", key="falscher-schluessel"))
    step("Teneo", lambda: refused("teneo", "abgelaufen", token="falsches.token.wert"))


if __name__ == "__main__":
    db.init()
    live() if "netz" in sys.argv else offline()
    print("Fehlgeschlagen: " + ", ".join(bad) if bad else "Alles in Ordnung.")
    sys.exit(bool(bad))
