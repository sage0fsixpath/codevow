"""DEVELOPMENT ONLY: a tiny OpenID Connect provider that signs everyone in as one configured user.

Use it to try Codevow single sign-on locally without a real identity provider:

    python scripts/dev-oidc-provider.py --port 9010 --email you@example.test --sub dev-user-1
    # API: CODEVOW_ALLOW_INSECURE_IDP=true CODEVOW_SECRET_KEY=<fernet key> codevow-api serve
    # In Codevow: Settings > Single sign-on: issuer http://127.0.0.1:9010, client id "dev", secret "dev"

It binds to 127.0.0.1 only, skips any login screen and must never be exposed or used in production.
Needs the `cryptography` package (installed with codevow-api).
"""
import argparse
import base64
import hashlib
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9010)
    ap.add_argument("--email", required=True)
    ap.add_argument("--sub", default="dev-user-1")
    ap.add_argument("--client-id", default="dev")
    ap.add_argument("--client-secret", default="dev")
    a = ap.parse_args()
    issuer = f"http://127.0.0.1:{a.port}"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nums = key.public_key().public_numbers()
    jwk = {"kty": "RSA", "kid": "dev", "use": "sig", "alg": "RS256", "e": b64(nums.e.to_bytes(3, "big")),
           "n": b64(nums.n.to_bytes((nums.n.bit_length() + 7) // 8, "big"))}
    codes: dict[str, dict] = {}

    def id_token(nonce: str) -> str:
        now = int(time.time())
        h = b64(json.dumps({"alg": "RS256", "kid": "dev", "typ": "JWT"}).encode())
        p = b64(json.dumps({"iss": issuer, "aud": a.client_id, "sub": a.sub, "email": a.email, "email_verified": True,
                            "name": a.email.split("@")[0], "iat": now, "exp": now + 300, "nonce": nonce}).encode())
        return f"{h}.{p}.{b64(key.sign(f'{h}.{p}'.encode(), padding.PKCS1v15(), hashes.SHA256()))}"

    class H(BaseHTTPRequestHandler):
        def _json(self, obj, status=200):
            data = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == "/.well-known/openid-configuration":
                return self._json({"issuer": issuer, "authorization_endpoint": issuer + "/authorize",
                                   "token_endpoint": issuer + "/token", "jwks_uri": issuer + "/jwks"})
            if u.path == "/jwks":
                return self._json({"keys": [jwk]})
            if u.path == "/authorize" and q.get("client_id") == a.client_id:
                code = secrets.token_urlsafe(16)
                codes[code] = {"nonce": q.get("nonce", ""), "challenge": q.get("code_challenge", "")}
                self.send_response(302)
                self.send_header("Location", q["redirect_uri"] + "?" + urlencode({"code": code, "state": q.get("state", "")}))
                self.end_headers()
                return None
            return self._json({"error": "not_found"}, 404)

        def do_POST(self):  # noqa: N802
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
            auth = base64.b64decode((self.headers.get("Authorization") or "Basic ").split()[-1] or b"").decode()
            entry = codes.pop(form.get("code", ""), None)
            if auth != f"{a.client_id}:{a.client_secret}" or entry is None or \
                    b64(hashlib.sha256(form.get("code_verifier", "").encode()).digest()) != entry["challenge"]:
                return self._json({"error": "invalid_grant"}, 400)
            return self._json({"access_token": "dev", "token_type": "Bearer", "id_token": id_token(entry["nonce"])})

        def log_message(self, fmt, *args):
            print("dev-oidc:", fmt % args)

    print(f"DEV ONLY OpenID provider at {issuer}, signing in as {a.email} (sub {a.sub})")
    HTTPServer(("127.0.0.1", a.port), H).serve_forever()


if __name__ == "__main__":
    main()
