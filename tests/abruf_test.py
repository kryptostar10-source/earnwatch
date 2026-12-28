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
from earnwatch import cognito, db, fetch, prices, services, stats, wallets  # noqa: E402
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
              ("/sn/wallet", {"wallets": []}), ("/sn/ledger/account", ledger)) as f:
        check("URnetwork: Verdienst ohne Wallet, zweiter Abruf ohne neue Anmeldung", get("urnetwork", email="a@b.de", password="gut") == 2.0
              == get("urnetwork", email="a@b.de", password="gut") and sum("login" in c[0] for c in f.calls) == 1)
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
    with Fake(("solana", rpc(getTokenAccountsByOwner=tokens_of(2500000, 500000)))):
        check("Nosana: Summe mehrerer Konten", get("nosana", address=SOL) == 3.0)
    with Fake(("solana", rpc(getTokenAccountsByOwner=tokens_of(), getAccountInfo={"value": {"lamports": 1}}))):
        check("Helium: Wallet ohne HNT ist 0", get("helium", address=SOL) == 0)
    with Fake(("solana", rpc(getTokenAccountsByOwner=tokens_of(), getAccountInfo={"value": None}))):
        check("io.net: unbekannte Adresse fällt auf", "stimmt sie" in str(get("ionet", address=SOL)))
    check("Solana: Tippfehler", "Solana" in str(get("helium", address="0OIl" * 9)))
    with Fake(("publicnode", (429, {})), ("polygon.drpc", rpc(eth_call="0x" + f"{15 * 10 ** 17:064x}"))) as f:
        check("Golem: Stand, zweiter Zugang springt ein", get("golem", address=ETH) == 1.5 and f.calls[0][1]["params"][0]["data"] == "0x70a08231" + "0" * 24 + "ab" * 20)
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
        for sig in wallets._rpc(wallets._SOLANA, "Solana", "getSignaturesForAddress", [mint, {"limit": 20}]):   # Besitzer aus den letzten Überweisungen
            time.sleep(1.5)
            try:
                tx = wallets._rpc(wallets._SOLANA, "Solana", "getTransaction", [sig["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
            except fetch.CollectError as e:
                print("   ", sig["signature"][:12], e)
                continue
            for b in ((tx or {}).get("meta") or {}).get("postTokenBalances") or []:
                if b["mint"] == mint and (b["uiTokenAmount"]["uiAmount"] or 0) > 0:
                    return is_amount(pf, b["owner"])
        check(f"{PLATFORMS[pf]['name']}: Stand einer Wallet", False, "keine Überweisung gefunden")

    def erc(pf, urls, token, span):
        head, tries = int(wallets._rpc(urls, pf, "eth_blockNumber", []), 16), 60
        for i in range(tries):
            logs = wallets._rpc(urls, pf, "eth_getLogs", [{"address": token, "fromBlock": hex(head - span * (i + 1)), "toBlock": hex(head - span * i - 1),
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

    def urnetwork():
        check("URnetwork: falsches Passwort", "Passwort falsch" in str(m := get("urnetwork", email="earnwatch-test@example.invalid", password="falsches-passwort-1")), f"→ {m}")
        check("URnetwork: fremde Adresse", "kennt diese Adresse noch nicht" in str(m := get("urnetwork", address=ALICE)), f"→ {m}")

    def coins():
        with_coin = {pf: m["coin"] for pf, m in PLATFORMS.items() if m.get("coin")}
        prices.update(with_coin)
        missing = [f"{pf} ({c})" for pf, c in with_coin.items() if not db.get_setting(f"price_{pf}", "")]
        check("Kurse für alle Coins", not missing, f"→ fehlt: {missing}" if missing else f"→ SN25 = {db.get_setting('price_urnetwork', '')} $")

    def refused(pf, want, **creds):
        got = str(get(pf, **creds))
        check(f"{PLATFORMS[pf]['name']}: falscher Zugang wird erkannt", want in got, f"→ {got}")

    for pf in ("helium", "nosana", "ionet"):
        step(PLATFORMS[pf]["name"], lambda pf=pf: sol(pf))
    step("Golem", lambda: erc("golem", ("https://1rpc.io/matic", *wallets._POLYGON), "0x0B220b82F3eA3B7F6d9A1D8ab58930C064A2b5Bf", 1000))
    step("Nodle", lambda: erc("nodle", wallets._ZKSYNC, "0xBD4372e44c5eE654dd838304006E1f0f69983154", 9000))
    step("Sentinel", sentinel)
    step("Flux", flux)
    step("URnetwork", urnetwork)
    step("Kurse", coins)
    step("Wipter", lambda: refused("wipter", "Passwort falsch", email="earnwatch-test@example.invalid", password="falsches-passwort-1"))
    step("eBesucher", lambda: refused("ebesucher", "lehnt den Zugang ab", user="earnwatchtest", key="falscher-schluessel"))
    step("Teneo", lambda: refused("teneo", "abgelaufen", token="falsches.token.wert"))


def switching():
    """Vom Eintragen von Hand zum Abruf: Der Wechsel selbst darf weder als Einnahme noch als Auszahlung zählen."""
    now = int(time.time())

    def put(pf, days, value, auto=False):
        meta = PLATFORMS[pf]
        db.add_snapshot(pf, value, services.series(meta if auto else services.by_hand(meta)), now - days * 86400)

    def view(pf):
        d = stats.compute()
        return next(p for p in d["platforms"] if p["id"] == pf), d

    for pf, a, b in (("urnetwork", 2.0, 3.0), ("helium", 1.0, 1.5), ("sia", 500.0, 520.0), ("wipter", 4.0, 4.5)):
        put(pf, 5, a)
        put(pf, 3, b)
    p, d = view("urnetwork")
    check("Von Hand: weiter in Dollar", p["manual"] and p["can_auto"] and p["configured"] and p["unit"] == "USD" and p["balance"] == 3.0 and abs(p["all"] - 1) < 1e-9)
    check("Von Hand: zählt zum Guthaben", abs(d["totals"]["balance"] - 7.5) < 1e-9, f"→ {d['totals']['balance']}")   # 3 $ URnetwork + 4,50 $ Wipter; HNT und SC noch ohne Kurs
    for pf, price in (("urnetwork", .5), ("helium", 2.0), ("sia", .004)):
        db.set_setting(f"price_{pf}", str(price))
        db.save_credentials(pf, {"address": "x"})
    db.save_credentials("wipter", {"email": "a@b.de", "password": "x"})
    p, _ = view("urnetwork")
    check("Zugang gespeichert, noch kein Abruf: alter Stand umgerechnet", not p["manual"] and p["unit"] == "SN25" and p["balance"] == 6.0)
    put("urnetwork", 0, 40.0, True)
    put("helium", 0, 1.7, True)
    put("sia", 0, 90.0, True)
    put("wipter", 0, 4.8, True)
    p, d = view("urnetwork")
    check("Andere Einheit: Sprung zählt nicht, Früheres bleibt", p["balance"] == 40.0 and abs(p["all"] - 2.0) < 1e-9 and not p["paid_out"], f"→ {p['all']}")
    check("Gleiche Einheit: Zuwachs seit der letzten Eingabe zählt", abs(view("helium")[0]["today"] - .2) < 1e-9 and abs(view("wipter")[0]["today"] - .3) < 1e-9)
    p = view("sia")[0]
    check("Sia: Gesamtverdienst statt Wallet-Stand", p["lifetime"] and abs(p["all"] - 20) < 1e-9 and not p["paid_out"])
    db.delete_credentials("urnetwork")
    p = view("urnetwork")[0]
    check("Zugang gelöscht: wieder von Hand in Dollar", p["manual"] and p["unit"] == "USD" and p["balance"] == 20.0)


if __name__ == "__main__":
    db.init()
    if "netz" in sys.argv:
        live()
    else:
        offline()
        switching()
    print("Fehlgeschlagen: " + ", ".join(bad) if bad else "Alles in Ordnung.")
    sys.exit(bool(bad))
