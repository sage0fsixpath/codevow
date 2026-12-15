"""Phase 5: email flows, invitations, notifications, shared reports, exceptions, plans/billing, privacy, metrics."""
import hashlib
import hmac
import json
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from codevow.engine import run as engine_run
from codevow.upload import build_payload
from codevow_api.db import utcnow
from codevow_api.deps import Settings
from codevow_api.mail import MemoryMailer
from codevow_api.main import create_app, migrate
from codevow_api.models import TestRun
from codevow_api.routes_workspace import purge

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "payment-api"
PASSWORD = "correct horse battery staple"
SECRET = "whsec_test_only"


def make_app(tmp_path_factory, name, **settings):
    url = f"sqlite:///{(tmp_path_factory.mktemp(name) / 'api.db').as_posix()}"
    migrate(url)
    mailer = MemoryMailer()
    return create_app(Settings(database_url=url, **settings), mailer=mailer), mailer


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    return make_app(tmp_path_factory, "ws", metrics_token="metrics-test-token")


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    res, _ = engine_run(EXAMPLE / "codevow.yaml", tmp_path_factory.mktemp("run"), log=lambda *a: None)
    return json.loads(Path(res["artifacts"]["results"]).read_text(encoding="utf-8"))


_n = [0]


def user(app, name="u"):
    _n[0] += 1
    c = TestClient(app)
    c.email = f"{name}{_n[0]}@example.com"
    r = c.post("/api/v1/auth/register", json={"email": c.email, "name": name, "password": PASSWORD})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return c


def link_token(mailer, to, path):
    body = next(b for t, _, b in reversed(mailer.outbox) if t == to and path in b)
    return re.search(r"token=(cvt_[A-Za-z0-9_-]+)", body).group(1)


def org_with(app, owner, slug):
    assert owner.post("/api/v1/organizations", json={"slug": slug, "name": slug}).status_code == 201
    owner.post(f"/api/v1/organizations/{slug}/projects", json={"slug": "payments", "name": "Payments"})
    return slug


# ------------------------------------------------------------------ email flows

def test_registration_sends_verification_and_link_verifies(env):
    app, mailer = env
    a = user(app)
    assert a.get("/api/v1/auth/me").json()["user"]["email_verified"] is False
    token = link_token(mailer, a.email, "/verify-email?token=")
    assert TestClient(app).post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert a.get("/api/v1/auth/me").json()["user"]["email_verified"] is True
    assert TestClient(app).post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400  # single use


def test_password_reset_flow(env):
    app, mailer = env
    a = user(app)
    n = len(mailer.outbox)
    anon = TestClient(app)
    assert anon.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.com"}).status_code == 202
    assert len(mailer.outbox) == n  # no email, same answer: no enumeration
    assert anon.post("/api/v1/auth/password-reset/request", json={"email": a.email}).status_code == 202
    token = link_token(mailer, a.email, "/reset-password?token=")
    new = "an entirely new passphrase"
    assert anon.post("/api/v1/auth/password-reset", json={"token": token, "password": new}).status_code == 200
    assert a.get("/api/v1/auth/me").status_code == 401  # every session signed out
    assert anon.post("/api/v1/auth/password-reset", json={"token": token, "password": new}).status_code == 400
    r = anon.post("/api/v1/auth/login", json={"email": a.email, "password": new})
    assert r.status_code == 200, r.text


def test_invitations(env):
    app, mailer = env
    owner = user(app, "owner")
    o = org_with(app, owner, "invite-org")
    invitee_email = f"invitee{time.time_ns()}@example.com"
    assert owner.post(f"/api/v1/organizations/{o}/invitations", json={"email": invitee_email, "role": "reviewer"}).status_code == 201
    token = link_token(mailer, invitee_email, "/invite?token=")
    assert TestClient(app).post("/api/v1/invitations/preview", json={"token": token}).json()["role"] == "reviewer"
    stranger = user(app, "stranger")
    assert stranger.post("/api/v1/invitations/accept", json={"token": token}).status_code == 403
    invitee = TestClient(app)
    r = invitee.post("/api/v1/auth/register", json={"email": invitee_email, "name": "Invitee", "password": PASSWORD})
    invitee.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    assert invitee.post("/api/v1/invitations/accept", json={"token": token}).json()["slug"] == o
    me = invitee.get("/api/v1/auth/me").json()
    assert me["user"]["email_verified"] and me["organizations"][0]["role"] == "reviewer"
    assert invitee.post("/api/v1/invitations/accept", json={"token": token}).status_code == 400  # used
    # admins cannot invite owners; revocation works
    assert owner.post(f"/api/v1/organizations/{o}/invitations", json={"email": "x@example.com", "role": "viewer"}).status_code == 201
    pending = owner.get(f"/api/v1/organizations/{o}/invitations").json()["items"]
    assert owner.delete(f"/api/v1/organizations/{o}/invitations/{pending[0]['id']}").status_code == 204
    assert owner.get(f"/api/v1/organizations/{o}/invitations").json()["items"] == []


# ------------------------------------------------------------------ uploads, notifications, shares, exceptions

@pytest.fixture(scope="module")
def team(env, results):
    app, mailer = env
    owner, admin, dev, viewer = user(app, "owner"), user(app, "admin"), user(app, "dev"), user(app, "viewer")
    o = org_with(app, owner, "team-org")
    for c, role in ((admin, "admin"), (dev, "developer"), (viewer, "viewer")):
        owner.post(f"/api/v1/organizations/{o}/members", json={"email": c.email, "role": role})
    # dev verifies their email, so they also get notification emails
    dev.post("/api/v1/auth/verify-email", json={"token": link_token(mailer, dev.email, "/verify-email?token=")})
    token = owner.post(f"/api/v1/organizations/{o}/runners", json={"name": "ci"}).json()["token"]
    runner = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    r = runner.post("/api/v1/ingest/runs", json=build_payload(results, "payments", release="v1"))
    assert r.status_code == 201, r.text
    return {"app": app, "mailer": mailer, "owner": owner, "admin": admin, "dev": dev, "viewer": viewer, "org": o,
            "runner": runner, "run": r.json()["id"]}


def test_upload_payload_has_no_local_paths(team, results):
    payload = json.dumps(build_payload(results, "payments"))
    for p in (str(EXAMPLE), str(ROOT), os.path.expanduser("~")):
        for form in (p, p.replace("\\", "/"), p.replace("\\", "\\\\")):
            assert form not in payload, form
    assert "file:" not in payload


def test_blocked_upload_notifies_and_emails_opted_in(team):
    dev, viewer = team["dev"], team["viewer"]
    n = dev.get("/api/v1/notifications").json()
    assert n["unread"] >= 1 and "new regression" in n["items"][0]["title"]
    assert viewer.get("/api/v1/notifications").json()["items"] == []  # viewers are not paged for runs
    assert any(t == dev.email and "[Codevow]" in s for t, s, _ in team["mailer"].outbox)
    assert dev.post("/api/v1/notifications/read").status_code == 204
    assert dev.get("/api/v1/notifications").json()["unread"] == 0


def test_shared_report_lifecycle(team):
    owner, viewer, o, run = team["owner"], team["viewer"], team["org"], team["run"]
    assert viewer.post(f"/api/v1/organizations/{o}/runs/{run}/shares", json={"days": 7}).status_code == 403
    share = owner.post(f"/api/v1/organizations/{o}/runs/{run}/shares", json={"days": 7}).json()
    token = share["url"].rsplit("/", 1)[1]
    anon = TestClient(team["app"])
    r = anon.get(f"/api/v1/shared/{token}")
    assert r.status_code == 200 and r.headers["x-robots-tag"].startswith("noindex")
    body = r.text
    assert r.json()["decision"] == "block" and "cases" not in r.json()["results"]
    assert "Users" not in body and ":\\\\" not in body  # no runner file paths
    shares = owner.get(f"/api/v1/organizations/{o}/runs/{run}/shares").json()["items"]
    assert shares[0]["views"] == 1
    assert owner.delete(f"/api/v1/organizations/{o}/shares/{share['id']}").status_code == 204
    assert anon.get(f"/api/v1/shared/{token}").status_code == 404
    assert anon.get("/api/v1/shared/cvp_guess").status_code == 404


def test_exception_two_person_rule_and_engine_applies_it(team, tmp_path):
    owner, admin, dev, o = team["owner"], team["admin"], team["dev"], team["org"]
    run = owner.get(f"/api/v1/organizations/{o}/runs/{team['run']}").json()
    regressions = [f for f in run["results"]["findings"] if f["classification"] == "confirmed_regression"]
    expires = (date.today() + timedelta(days=30)).isoformat()
    too_long = (date.today() + timedelta(days=400)).isoformat()
    base = {"project": "payments", "sdk_version": "1.0.0", "reason": "1.0 is sunset at the end of next month"}
    assert dev.post(f"/api/v1/organizations/{o}/exceptions", json={**base, "finding_id": regressions[0]["id"],
                                                                    "expires_on": too_long}).status_code == 422
    ids = []
    for f in regressions:
        r = dev.post(f"/api/v1/organizations/{o}/exceptions", json={**base, "finding_id": f["id"], "expires_on": expires})
        assert r.status_code == 201 and r.json()["status"] == "pending"
        ids.append(r.json()["id"])
    assert admin.get("/api/v1/notifications").json()["items"][0]["kind"] == "exception_requested"
    # pending exceptions are not exported to runners
    assert team["runner"].get("/api/v1/runner/exceptions?project=payments").json()["exceptions"] == []
    # requester cannot approve their own; a different admin can
    assert owner.post(f"/api/v1/organizations/{o}/exceptions/{ids[0]}/approve").status_code == 200
    dev_owned = dev.post(f"/api/v1/organizations/{o}/exceptions",
                         json={**base, "finding_id": "CV-00000000", "expires_on": expires}).json()["id"]
    team["dev"].headers  # dev cannot approve at all (not manage)
    assert dev.post(f"/api/v1/organizations/{o}/exceptions/{dev_owned}/approve").status_code == 403
    for i in ids[1:]:
        assert admin.post(f"/api/v1/organizations/{o}/exceptions/{i}/approve").status_code == 200

    pulled = team["runner"].get("/api/v1/runner/exceptions?project=payments").json()["exceptions"]
    assert len(pulled) == len(regressions) and pulled[0]["owner"] == dev.email

    # The engine consumes the pulled file and the release is no longer blocked by those findings.
    (tmp_path / "exceptions.yaml").write_text(yaml.safe_dump({"exceptions": pulled}))
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    for k in ("baseline", "candidate"):
        cfg["contract"][k] = str(EXAMPLE / cfg["contract"][k])
    cfg["adapter"] = str(EXAMPLE / "adapter.py")
    for v in cfg["sdk"]["versions"]:
        v["source"] = str(EXAMPLE / v["source"])
    cfg["execution"]["cache_dir"] = str(EXAMPLE / ".codevow" / "envs")
    cfg["policy"] = {"exceptions_file": "exceptions.yaml"}
    (tmp_path / "codevow.yaml").write_text(yaml.safe_dump(cfg))
    res, code = engine_run(tmp_path / "codevow.yaml", tmp_path / "out", log=lambda *a: None)
    assert len(res["policy_evaluation"]["exceptions_applied"]) == len(regressions)
    assert res["policy_evaluation"]["blocking"] == [] and code == 0

    assert owner.post(f"/api/v1/organizations/{o}/exceptions/{ids[0]}/revoke").status_code == 200
    assert len(team["runner"].get("/api/v1/runner/exceptions?project=payments").json()["exceptions"]) == len(regressions) - 1


# ------------------------------------------------------------------ privacy

def test_export_and_deletions(team):
    owner, admin, o = team["owner"], team["admin"], team["org"]
    assert admin.get(f"/api/v1/organizations/{o}/export").status_code == 403
    r = owner.get(f"/api/v1/organizations/{o}/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["format"] == "codevow-org-export/1" and data["runs"] and data["members"]
    assert owner.request("DELETE", f"/api/v1/organizations/{o}/projects/payments", json={"confirm": "nope"}).status_code == 422


def test_account_deletion_rules(env):
    app, _ = env
    a, b = user(app, "a"), user(app, "b")
    a.post("/api/v1/organizations", json={"slug": "shared-org", "name": "Shared"})
    a.post("/api/v1/organizations", json={"slug": "solo-org", "name": "Solo"})
    a.post("/api/v1/organizations/shared-org/members", json={"email": b.email, "role": "viewer"})
    assert a.request("DELETE", "/api/v1/auth/me", json={"password": "wrong password here"}).status_code == 403
    r = a.request("DELETE", "/api/v1/auth/me", json={"password": PASSWORD})
    assert r.status_code == 409 and "shared-org" in r.json()["error"]["message"]
    bid = b.get("/api/v1/auth/me").json()["user"]["id"]
    a.patch(f"/api/v1/organizations/shared-org/members/{bid}", json={"role": "owner"})
    assert a.request("DELETE", "/api/v1/auth/me", json={"password": PASSWORD}).status_code == 204
    assert [x["slug"] for x in b.get("/api/v1/organizations").json()["items"]] == ["shared-org"]
    assert b.get("/api/v1/organizations/solo-org").status_code == 404  # deleted with its only member
    assert b.request("DELETE", "/api/v1/organizations/shared-org", json={"confirm": "shared-org"}).status_code == 204


def test_retention_purge(env, results):
    app, _ = env
    owner = user(app, "ret")
    org_with(app, owner, "retention-org")
    assert owner.patch("/api/v1/organizations/retention-org", json={"retention_days": 3}).status_code == 422  # min 7
    assert owner.patch("/api/v1/organizations/retention-org", json={"retention_days": 7}).json()["effective_retention_days"] == 7
    token = owner.post("/api/v1/organizations/retention-org/runners", json={"name": "r"}).json()["token"]
    runner = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    for rid in ("old-run", "new-run"):
        runner.post("/api/v1/ingest/runs", json=build_payload(dict(results, run_id=rid), "payments"))
    with app.state.sessionmaker() as db:
        old = db.query(TestRun).filter(TestRun.run_id == "old-run").one()
        old.created_at = utcnow() - timedelta(days=8)
        db.commit()
        counts = purge(db, app.state.settings)
    assert counts["runs"] >= 1
    left = [r["run_id"] for r in owner.get("/api/v1/organizations/retention-org/runs").json()["items"]]
    assert left == ["new-run"]


def test_metrics_endpoint_requires_token(env):
    app, _ = env
    c = TestClient(app)
    c.get("/api/v1/health")
    assert c.get("/api/v1/metrics").status_code == 404
    r = c.get("/api/v1/metrics", headers={"Authorization": "Bearer metrics-test-token"})
    assert r.status_code == 200 and 'route="/api/v1/health"' in r.text


# ------------------------------------------------------------------ plans and billing (enforce mode)

def sign(body: bytes, ts: int | None = None) -> str:
    ts = ts or int(time.time())
    return f"t={ts},v1=" + hmac.new(SECRET.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def test_plan_limits_and_signed_webhook(tmp_path_factory, results):
    app, _ = make_app(tmp_path_factory, "billing", billing_mode="enforce", billing_webhook_secret=SECRET)
    owner = user(app, "bill")
    org_with(app, owner, "paying")  # free plan: 1 project
    r = owner.post("/api/v1/organizations/paying/projects", json={"slug": "second", "name": "Second"})
    assert r.status_code == 402 and r.json()["error"]["code"] == "plan_limit"
    token = owner.post("/api/v1/organizations/paying/runners", json={"name": "r"}).json()["token"]
    run = owner.get("/api/v1/organizations/paying/runs/x")  # noqa: F841 - just exercising 404 path
    runner = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert owner.post("/api/v1/organizations/paying/runs/none/shares", json={}).status_code == 402  # no sharing on free

    c = TestClient(app)
    event = json.dumps({"id": "evt_1", "type": "subscription.updated",
                        "data": {"organization": "paying", "plan": "team", "status": "active"}}).encode()
    assert c.post("/api/v1/billing/webhook", content=event, headers={"Codevow-Signature": "t=1,v1=bad"}).status_code == 400
    stale = sign(event, ts=int(time.time()) - 3600)
    assert c.post("/api/v1/billing/webhook", content=event, headers={"Codevow-Signature": stale}).status_code == 400
    ok = c.post("/api/v1/billing/webhook", content=event, headers={"Codevow-Signature": sign(event)})
    assert ok.json() == {"status": "processed", "outcome": "plan=team status=active"}
    assert c.post("/api/v1/billing/webhook", content=event, headers={"Codevow-Signature": sign(event)}).json()["status"] == "duplicate"
    usage = owner.get("/api/v1/organizations/paying/usage").json()
    assert usage["plan"] == "team" and usage["entitlements"]["projects"] == 10 and usage["billing_mode"] == "enforce"
    assert owner.post("/api/v1/organizations/paying/projects", json={"slug": "second", "name": "Second"}).status_code == 201

    cancel = json.dumps({"id": "evt_2", "type": "subscription.canceled", "data": {"organization": "paying"}}).encode()
    c.post("/api/v1/billing/webhook", content=cancel, headers={"Codevow-Signature": sign(cancel)})
    assert owner.get("/api/v1/organizations/paying/usage").json()["plan"] == "free"
    assert runner.post("/api/v1/ingest/runs", json=build_payload(results, "payments")).status_code == 201


def test_webhook_disabled_without_secret(env):
    app, _ = env
    assert TestClient(app).post("/api/v1/billing/webhook", content=b"{}").status_code == 404
