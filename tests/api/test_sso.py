"""OIDC single sign-on against a fake identity provider (real HTTP, real RSA signatures)."""
import base64
import hashlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import select

from codevow_api.deps import Settings
from codevow_api.mail import MemoryMailer
from codevow_api.main import create_app, migrate
from codevow_api.models import SSOConnection

PASSWORD = "correct horse battery staple"
CLIENT_ID, CLIENT_SECRET = "codevow-test", "idp-secret-value"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class IdP:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "k1"
        self.codes: dict[str, dict] = {}
        self.server = HTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def jwk(self):
        n = self.key.public_key().public_numbers()
        return {"kty": "RSA", "kid": self.kid, "use": "sig", "alg": "RS256",
                "n": b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big")), "e": b64(n.e.to_bytes(3, "big"))}

    def sign(self, claims: dict, alg="RS256", key=None) -> str:
        h = b64(json.dumps({"alg": alg, "kid": self.kid, "typ": "JWT"}).encode())
        p = b64(json.dumps(claims).encode())
        if alg == "none":
            return f"{h}.{p}."
        sig = (key or self.key).sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{h}.{p}.{b64(sig)}"

    def _handler(idp):
        class H(BaseHTTPRequestHandler):
            def _json(self, obj, status=200):
                data = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802
                if self.path == "/.well-known/openid-configuration":
                    self._json({"issuer": idp.url, "authorization_endpoint": idp.url + "/authorize",
                                "token_endpoint": idp.url + "/token", "jwks_uri": idp.url + "/jwks"})
                elif self.path == "/jwks":
                    self._json({"keys": [idp.jwk()]})
                else:
                    self._json({}, 404)

            def do_POST(self):  # noqa: N802
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                auth = base64.b64decode(self.headers.get("Authorization", "Basic ").split()[1] or b"").decode()
                entry = idp.codes.pop(form.get("code", ""), None)
                if auth != f"{CLIENT_ID}:{CLIENT_SECRET}" or entry is None:
                    return self._json({"error": "invalid_grant"}, 400)
                challenge = b64(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
                if challenge != entry["challenge"]:  # PKCE
                    return self._json({"error": "invalid_grant", "error_description": "pkce"}, 400)
                self._json({"access_token": "at", "token_type": "Bearer", "id_token": entry["id_token"]})

            def log_message(self, *a):
                pass
        return H


@pytest.fixture(scope="module")
def idp():
    p = IdP()
    yield p
    p.server.shutdown()


@pytest.fixture(scope="module")
def env(tmp_path_factory, idp):
    url = f"sqlite:///{(tmp_path_factory.mktemp('sso') / 'api.db').as_posix()}"
    migrate(url)
    app = create_app(Settings(database_url=url, public_url="http://testserver", allow_insecure_idp=True,
                              secret_key=Fernet.generate_key().decode()), mailer=MemoryMailer())
    owner = user(app, "owner@acme.test")
    owner.post("/api/v1/organizations", json={"slug": "acme", "name": "Acme"})
    r = owner.put("/api/v1/organizations/acme/sso", json={"issuer": idp.url, "client_id": CLIENT_ID,
                                                           "client_secret": CLIENT_SECRET})
    assert r.status_code == 200, r.text
    return app, owner


def user(app, email):
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"email": email, "name": email.split("@")[0], "password": PASSWORD})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def claims_for(idp, nonce, **over):
    now = int(time.time())
    return {"iss": idp.url, "aud": CLIENT_ID, "sub": "subject-1", "email": "alice@acme.test", "email_verified": True,
            "iat": now, "exp": now + 300, "nonce": nonce, **over}


def sso(client, idp, org="acme", link=False, token=None, **claim_over):
    """Drive the browser part of the flow: start, 'log in' at the IdP, come back to the callback."""
    r = client.post("/api/v1/auth/sso/link" if link else "/api/v1/auth/sso/start", json={"org": org})
    assert r.status_code == 200, r.text
    q = {k: v[0] for k, v in parse_qs(urlparse(r.json()["redirect_url"]).query).items()}
    assert q["code_challenge_method"] == "S256" and q["scope"] == "openid email profile"
    code = f"code-{time.time_ns()}"
    idp.codes[code] = {"challenge": q["code_challenge"],
                       "id_token": token(q["nonce"]) if token else idp.sign(claims_for(idp, q["nonce"], **claim_over))}
    return client.get(f"/api/v1/auth/sso/callback?code={code}&state={q['state']}", follow_redirects=False), q["state"]


def error_of(resp):
    assert resp.status_code == 303
    return parse_qs(urlparse(resp.headers["location"]).query).get("sso_error", [None])[0]


def test_configuration_is_owner_only_and_secret_is_encrypted(env, idp):
    app, owner = env
    admin = user(app, "admin@acme.test")
    owner.post("/api/v1/organizations/acme/members", json={"email": "admin@acme.test", "role": "admin"})
    assert admin.put("/api/v1/organizations/acme/sso", json={"issuer": idp.url, "client_id": "x"}).status_code == 403
    got = admin.get("/api/v1/organizations/acme/sso").json()
    assert got["connection"]["issuer"] == idp.url and "secret" not in json.dumps(got)
    assert got["redirect_uri"] == "http://testserver/api/v1/auth/sso/callback"
    with app.state.sessionmaker() as db:
        stored = db.scalar(select(SSOConnection)).client_secret_enc
    assert CLIENT_SECRET not in stored and len(stored) > 50


def test_invited_user_signs_up_with_sso(env, idp):
    app, owner = env
    owner.post("/api/v1/organizations/acme/invitations", json={"email": "alice@acme.test", "role": "developer"})
    c = TestClient(app)
    resp, _ = sso(c, idp)
    assert resp.status_code == 303 and resp.headers["location"] == "http://testserver/app/acme"
    me = c.get("/api/v1/auth/me").json()
    assert me["user"]["email"] == "alice@acme.test" and me["user"]["email_verified"]
    assert me["organizations"] == [{"slug": "acme", "name": "Acme", "role": "developer"}]
    # an SSO-only account has no password: password sign-in always fails
    assert TestClient(app).post("/api/v1/auth/login", json={"email": "alice@acme.test", "password": "!sso"}).status_code == 401
    # next time the same subject signs straight in
    again, _ = sso(TestClient(app), idp)
    assert again.headers["location"] == "http://testserver/app/acme"


def test_uninvited_and_unverified_emails_are_refused(env, idp):
    app, _ = env
    assert error_of(sso(TestClient(app), idp, sub="s-x", email="mallory@acme.test")[0]) == "not_invited"
    assert error_of(sso(TestClient(app), idp, sub="s-y", email_verified=False)[0]) == "email"


def test_existing_account_is_never_taken_over_by_email(env, idp):
    app, owner = env
    victim = user(app, "victim@acme.test")
    owner.post("/api/v1/organizations/acme/invitations", json={"email": "victim@acme.test", "role": "viewer"})
    resp, _ = sso(TestClient(app), idp, sub="attacker-sub", email="victim@acme.test")
    assert error_of(resp) == "account_exists"
    assert victim.get("/api/v1/organizations").json()["items"] == []  # nothing attached


def test_signed_in_member_links_their_account(env, idp):
    app, owner = env
    bob = user(app, "bob@acme.test")
    owner.post("/api/v1/organizations/acme/members", json={"email": "bob@acme.test", "role": "developer"})
    resp, _ = sso(bob, idp, link=True, sub="bob-sub", email="bob.corp@acme.test")
    assert resp.headers["location"] == "http://testserver/app/account?sso=linked"
    ids = bob.get("/api/v1/auth/sso/identities").json()
    assert ids["items"][0]["org"] == "acme" and ids["has_password"] is True
    fresh = TestClient(app)
    assert sso(fresh, idp, sub="bob-sub", email="anything@else.test")[0].headers["location"].endswith("/app/acme")
    assert fresh.get("/api/v1/auth/me").json()["user"]["email"] == "bob@acme.test"
    # someone else cannot link the same provider account
    eve = user(app, "eve@acme.test")
    owner.post("/api/v1/organizations/acme/members", json={"email": "eve@acme.test", "role": "viewer"})
    assert error_of(sso(eve, idp, link=True, sub="bob-sub")[0]) == "link_conflict"


@pytest.mark.parametrize("bad", ["wrong_nonce", "wrong_aud", "wrong_iss", "expired", "alg_none", "bad_signature", "no_sub"])
def test_invalid_id_tokens_are_rejected(env, idp, bad):
    app, _ = env
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def token(nonce):
        c = claims_for(idp, nonce, sub="token-tests")
        if bad == "wrong_nonce":
            c["nonce"] = "something-else"
        elif bad == "wrong_aud":
            c["aud"] = "another-client"
        elif bad == "wrong_iss":
            c["iss"] = "https://evil.example"
        elif bad == "expired":
            c["exp"] = int(time.time()) - 3600
        elif bad == "no_sub":
            c.pop("sub")
        if bad == "alg_none":
            return idp.sign(c, alg="none")
        return idp.sign(c, key=other if bad == "bad_signature" else None)
    assert error_of(sso(TestClient(app), idp, token=token)[0]) == "token"


def test_state_must_match_browser_and_is_single_use(env, idp):
    app, owner = env
    owner.post("/api/v1/organizations/acme/invitations", json={"email": "carol@acme.test", "role": "viewer"})
    c = TestClient(app)
    resp, state = sso(c, idp, sub="carol", email="carol@acme.test")
    assert resp.status_code == 303 and "sso_error" not in resp.headers["location"]
    # replaying the same state (even from the same browser) fails
    c.cookies.set("codevow_sso_state", state, path="/api/v1/auth/sso")
    assert error_of(c.get(f"/api/v1/auth/sso/callback?code=x&state={state}", follow_redirects=False)) == "expired"
    # a callback without this browser's state cookie (login CSRF) fails
    r = TestClient(app).post("/api/v1/auth/sso/start", json={"org": "acme"})
    st = parse_qs(urlparse(r.json()["redirect_url"]).query)["state"][0]
    assert error_of(TestClient(app).get(f"/api/v1/auth/sso/callback?code=x&state={st}", follow_redirects=False)) == "state"


def test_sso_required_blocks_password_sessions_except_owner(env, idp):
    app, owner = env
    dana = user(app, "dana@acme.test")
    owner.post("/api/v1/organizations/acme/members", json={"email": "dana@acme.test", "role": "developer"})
    sso(dana, idp, link=True, sub="dana-sub")
    password_session = TestClient(app)
    r = password_session.post("/api/v1/auth/login", json={"email": "dana@acme.test", "password": PASSWORD})
    password_session.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    assert owner.put("/api/v1/organizations/acme/sso", json={"issuer": idp.url, "client_id": CLIENT_ID,
                                                             "sso_required": True}).status_code == 200
    r = password_session.get("/api/v1/organizations/acme/runs")
    assert r.status_code == 403 and r.json()["error"]["code"] == "sso_required"
    sso_session = TestClient(app)
    sso(sso_session, idp, sub="dana-sub")
    assert sso_session.get("/api/v1/organizations/acme/runs").status_code == 200
    assert owner.get("/api/v1/organizations/acme/runs").status_code == 200  # break-glass owner
    owner.put("/api/v1/organizations/acme/sso", json={"issuer": idp.url, "client_id": CLIENT_ID, "sso_required": False})


def test_key_rotation_is_followed(env, idp):
    app, _ = env
    old_key, old_kid = idp.key, idp.kid
    idp.key, idp.kid = rsa.generate_private_key(public_exponent=65537, key_size=2048), "k2"
    try:
        resp, _ = sso(TestClient(app), idp, sub="carol", email="carol@acme.test")
        assert resp.status_code == 303 and "sso_error" not in resp.headers["location"]
    finally:
        idp.key, idp.kid = old_key, old_kid


def test_ssrf_guard_and_missing_secret_key(tmp_path, idp):
    url = f"sqlite:///{(tmp_path / 'api.db').as_posix()}"
    migrate(url)
    strict = create_app(Settings(database_url=url, secret_key=Fernet.generate_key().decode()), mailer=MemoryMailer())
    o = user(strict, "o@x.test")
    o.post("/api/v1/organizations", json={"slug": "xorg", "name": "X"})
    for issuer, msg in ((idp.url, "https"), ("https://localhost:9", "non-public"), ("https://10.0.0.1", "non-public")):
        r = o.put("/api/v1/organizations/xorg/sso", json={"issuer": issuer, "client_id": "c", "client_secret": "s"})
        assert r.status_code == 422 and msg in r.json()["error"]["message"], (issuer, r.text)
    nokey = create_app(Settings(database_url=url, allow_insecure_idp=True, secret_key=""), mailer=MemoryMailer())
    o2 = user(nokey, "o2@x.test")
    o2.post("/api/v1/organizations", json={"slug": "yorg", "name": "Y"})
    r = o2.put("/api/v1/organizations/yorg/sso", json={"issuer": idp.url, "client_id": "c", "client_secret": "s"})
    assert r.status_code == 422 and "CODEVOW_SECRET_KEY" in r.json()["error"]["message"]


def test_unknown_org_and_isolation(env, idp):
    app, _ = env
    assert TestClient(app).post("/api/v1/auth/sso/start", json={"org": "nope"}).status_code == 404
    outsider = user(app, "out@other.test")
    assert outsider.get("/api/v1/organizations/acme/sso").status_code == 404
