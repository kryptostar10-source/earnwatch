"""Anmeldung bei Amazon Cognito mit E-Mail und Passwort (SRP). Wipter nutzt diesen Dienst.

SRP heißt: Das Passwort verlässt EarnWatch nie. Beide Seiten beweisen sich mit einer Rechnung, dass sie es kennen –
genau so meldet sich auch die Wipter-App an. Ablauf und Konstanten sind öffentlich (RFC 5054 und die Amplify-Bibliothek).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import secrets

from .fetch import CollectError, _dict, _json, _opener, _request

# 3072-Bit-Primzahl aus RFC 5054
_N = int("FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD129024E088A67CC74020BBEA63B139B22514A08798E3404DD"
         "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
         "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3DC2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
         "83655D23DCA3AD961C62F356208552BB9ED529077096966D670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
         "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
         "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
         "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6BF12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
         "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB3143DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF", 16)
_G = 2
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _pad(n: int) -> bytes:
    """Zahl als Bytes, mit führender Null, wenn sie sonst negativ aussähe."""
    return n.to_bytes(n.bit_length() // 8 + 1, "big")


def _h(*parts: bytes) -> int:
    return int.from_bytes(hashlib.sha256(b"".join(parts)).digest(), "big")


_K = _h(_pad(_N), _pad(_G))


def proof(pool: str, user: str, password: str, a: int, big_b: int, salt: int, block: bytes, stamp: str) -> str:
    """Unterschrift, die nur mit dem richtigen Passwort stimmt. pool: Kennung des Nutzer-Pools ohne die Region davor."""
    big_a = pow(_G, a, _N)
    u = _h(_pad(big_a), _pad(big_b))
    if big_b % _N == 0 or u == 0:   # so ein Wert käme nur von einem Betrüger
        raise CollectError("Der Anmeldedienst hat ungültig geantwortet")
    x = _h(_pad(salt), hashlib.sha256(f"{pool}{user}:{password}".encode()).digest())
    s = pow(big_b - _K * pow(_G, x, _N), a + u * x, _N)
    key = hmac.new(hmac.new(_pad(u), _pad(s), "sha256").digest(), b"Caldera Derived Key\x01", "sha256").digest()[:16]
    return base64.b64encode(hmac.new(key, f"{pool}{user}".encode() + block + stamp.encode(), "sha256").digest()).decode()


_ERRORS = {
    "NotAuthorizedException": "Anmeldung fehlgeschlagen – E-Mail oder Passwort falsch",
    "UserNotFoundException": "Anmeldung fehlgeschlagen – E-Mail oder Passwort falsch",
    "UserNotConfirmedException": "Bitte erst deine E-Mail-Adresse bei {} bestätigen, dann klappt die Anmeldung",
    "PasswordResetRequiredException": "{} verlangt ein neues Passwort – bitte dort zurücksetzen",
    "TooManyRequestsException": "{} bremst gerade Anmeldungen – nächster Versuch beim nächsten Abruf",
    "LimitExceededException": "{} bremst gerade Anmeldungen – nächster Versuch beim nächsten Abruf",
}


def login(pool_id: str, client: str, email: str, password: str, name: str) -> str:
    """Meldet sich an und gibt den Zugriffsschlüssel (Access-Token) zurück."""
    region, pool = pool_id.split("_", 1)
    op = _opener()

    def ask(what: str, body: dict) -> dict:
        st, raw, _ = _request(op, f"https://cognito-idp.{region}.amazonaws.com/", method="POST", error_body=True, body={"ClientId": client, **body},
                              headers={"Content-Type": "application/x-amz-json-1.1", "X-Amz-Target": f"AWSCognitoIdentityProviderService.{what}"})
        try:
            d = _dict(_json(raw))
        except CollectError:
            d = {}
        if st != 200:
            code = str(d.get("__type") or "").split("#")[-1]
            raise CollectError(_ERRORS.get(code, "{}-Anmeldung nicht möglich (HTTP " + str(st) + ")").format(name))
        return d

    a = secrets.randbits(1024) | 1 << 1023
    d = ask("InitiateAuth", {"AuthFlow": "USER_SRP_AUTH", "AuthParameters": {"USERNAME": email, "SRP_A": f"{pow(_G, a, _N):x}"}})
    c = _dict(d.get("ChallengeParameters"))
    try:
        user, block = str(c["USER_ID_FOR_SRP"]), str(c["SECRET_BLOCK"])
        big_b, salt, secret = int(c["SRP_B"], 16), int(c["SALT"], 16), base64.b64decode(block)
    except (KeyError, TypeError, ValueError):
        raise CollectError(f"{name} hat die Anmeldung geändert – bitte ein Update von EarnWatch abwarten") from None
    now = dt.datetime.now(dt.timezone.utc)
    stamp = f"{_DAYS[now.weekday()]} {_MONTHS[now.month - 1]} {now.day} {now:%H:%M:%S} UTC {now.year}"
    answer = {"ChallengeName": "PASSWORD_VERIFIER", "ChallengeResponses": {
        "USERNAME": str(c.get("USERNAME") or user), "PASSWORD_CLAIM_SECRET_BLOCK": block, "TIMESTAMP": stamp,
        "PASSWORD_CLAIM_SIGNATURE": proof(pool, user, password, a, big_b, salt, secret, stamp)}}
    d = ask("RespondToAuthChallenge", answer | ({"Session": d["Session"]} if d.get("Session") else {}))
    token = str(_dict(d.get("AuthenticationResult")).get("AccessToken") or "")
    if not token:   # zum Beispiel Zwei-Faktor-Code verlangt
        raise CollectError(f"{name} verlangt beim Anmelden noch eine zweite Bestätigung – das kann EarnWatch nicht")
    return token
