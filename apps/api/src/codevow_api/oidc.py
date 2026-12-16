"""OpenID Connect primitives: guarded HTTP to identity providers, secret encryption, ID token checks."""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

MAX_BYTES = 1024 * 1024
CLOCK_SKEW = 120


class OIDCError(ValueError):
    pass


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


# ------------------------------------------------------------------ outbound HTTP (SSRF guard)

def check_url(url: str, allow_insecure: bool) -> str:
    """Identity provider URLs are typed by org admins: never let them point the server at internal hosts."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" and not (allow_insecure and u.scheme == "http"):
        raise OIDCError(f"identity provider URLs must use https: {url}")
    if not u.hostname or u.username or u.password:
        raise OIDCError(f"invalid identity provider URL: {url}")
    if not allow_insecure:
        try:
            addrs = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)}
        except socket.gaierror:
            raise OIDCError(f"cannot resolve {u.hostname}") from None
        for a in addrs:
            ip = ipaddress.ip_address(a.split("%")[0])
            if not ip.is_global:
                raise OIDCError(f"{u.hostname} resolves to a non-public address ({ip}); refusing to connect")
    return url


def http_json(url: str, allow_insecure: bool, data: dict | None = None, auth: tuple[str, str] | None = None) -> dict:
    check_url(url, allow_insecure)
    headers = {"Accept": "application/json", "User-Agent": "codevow-oidc"}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if auth:  # client_secret_basic (RFC 6749 2.3.1: form-encode, then base64)
        cred = f"{urllib.parse.quote(auth[0], safe='')}:{urllib.parse.quote(auth[1], safe='')}"
        headers["Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()

    class NoRedirect(urllib.request.HTTPRedirectHandler):  # a redirect could bypass check_url
        def redirect_request(self, *a, **k):
            return None

    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=10) as r:
            raw = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        detail = e.read(2000).decode(errors="replace")
        raise OIDCError(f"identity provider answered {e.code} for {url}: {detail[:300]}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise OIDCError(f"cannot reach identity provider at {url}: {getattr(e, 'reason', e)}") from None
    if len(raw) > MAX_BYTES:
        raise OIDCError("identity provider response too large")
    try:
        out = json.loads(raw)
    except ValueError:
        raise OIDCError(f"identity provider returned invalid JSON from {url}") from None
    if not isinstance(out, dict):
        raise OIDCError(f"identity provider returned unexpected JSON from {url}")
    return out


def discover(issuer: str, allow_insecure: bool) -> dict:
    issuer = issuer.rstrip("/")
    doc = http_json(issuer + "/.well-known/openid-configuration", allow_insecure)
    if doc.get("issuer", "").rstrip("/") != issuer:  # OIDC Discovery 4.3
        raise OIDCError(f"discovery document issuer {doc.get('issuer')!r} does not match {issuer!r}")
    for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not isinstance(doc.get(k), str):
            raise OIDCError(f"discovery document has no {k}")
        check_url(doc[k], allow_insecure)
    return {"issuer": doc["issuer"], "authorization_endpoint": doc["authorization_endpoint"],
            "token_endpoint": doc["token_endpoint"], "jwks_uri": doc["jwks_uri"]}


# ------------------------------------------------------------------ secrets at rest

def fernet(key: str) -> Fernet:
    if not key:
        raise OIDCError("CODEVOW_SECRET_KEY is not set; it is required to store identity provider secrets "
                        "(generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")")
    try:
        return Fernet(key.encode())
    except ValueError:
        raise OIDCError("CODEVOW_SECRET_KEY is not a valid Fernet key") from None


def decrypt(key: str, token: str) -> str:
    try:
        return fernet(key).decrypt(token.encode()).decode()
    except InvalidToken:
        raise OIDCError("stored identity provider secret cannot be decrypted (was CODEVOW_SECRET_KEY changed?)") from None


# ------------------------------------------------------------------ PKCE / state

def new_login() -> dict:
    verifier = secrets.token_urlsafe(48)
    return {"state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32), "verifier": verifier,
            "challenge": _b64e(hashlib.sha256(verifier.encode()).digest())}


# ------------------------------------------------------------------ ID token

def _key(jwk: dict):
    if jwk.get("kty") == "RSA":
        return rsa.RSAPublicNumbers(int.from_bytes(_b64d(jwk["e"]), "big"), int.from_bytes(_b64d(jwk["n"]), "big")).public_key()
    if jwk.get("kty") == "EC" and jwk.get("crv") == "P-256":
        return ec.EllipticCurvePublicNumbers(int.from_bytes(_b64d(jwk["x"]), "big"), int.from_bytes(_b64d(jwk["y"]), "big"),
                                             ec.SECP256R1()).public_key()
    raise OIDCError(f"unsupported key type {jwk.get('kty')}/{jwk.get('crv')}")


def _verify_signature(alg: str, jwk: dict, signed: bytes, sig: bytes) -> None:
    key = _key(jwk)
    try:
        if alg == "RS256" and isinstance(key, rsa.RSAPublicKey):
            key.verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
        elif alg == "PS256" and isinstance(key, rsa.RSAPublicKey):
            key.verify(sig, signed, padding.PSS(padding.MGF1(hashes.SHA256()), 32), hashes.SHA256())
        elif alg == "ES256" and isinstance(key, ec.EllipticCurvePublicKey) and len(sig) == 64:
            der = encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
            key.verify(der, signed, ec.ECDSA(hashes.SHA256()))
        else:
            raise OIDCError(f"signature algorithm {alg} does not match the key")
    except InvalidSignature:
        raise OIDCError("ID token signature is invalid") from None


def verify_id_token(token: str, *, jwks: dict, issuer: str, client_id: str, nonce: str, now: float | None = None) -> dict:
    """OIDC Core 3.1.3.7. Only asymmetric algorithms: `none` and HMAC are refused."""
    try:
        h64, p64, s64 = token.split(".")
        header, claims, sig = json.loads(_b64d(h64)), json.loads(_b64d(p64)), _b64d(s64)
    except (ValueError, TypeError):
        raise OIDCError("ID token is malformed") from None
    alg = header.get("alg")
    if alg not in ("RS256", "PS256", "ES256"):
        raise OIDCError(f"ID token algorithm {alg!r} is not accepted")
    keys = [k for k in jwks.get("keys", []) if k.get("use", "sig") == "sig" and
            (header.get("kid") is None or k.get("kid") == header.get("kid"))]
    if not keys:
        raise OIDCError("no matching signing key for the ID token")
    _verify_signature(alg, keys[0], f"{h64}.{p64}".encode(), sig)

    now = now if now is not None else time.time()
    if str(claims.get("iss", "")).rstrip("/") != issuer.rstrip("/"):
        raise OIDCError("ID token issuer does not match")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds or (len(auds) > 1 and claims.get("azp") != client_id):
        raise OIDCError("ID token audience does not match this client")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - CLOCK_SKEW:
        raise OIDCError("ID token has expired")
    if isinstance(claims.get("iat"), (int, float)) and claims["iat"] > now + CLOCK_SKEW:
        raise OIDCError("ID token was issued in the future")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise OIDCError("ID token nonce does not match this sign-in")
    if not claims.get("sub"):
        raise OIDCError("ID token has no subject")
    return claims
