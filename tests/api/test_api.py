"""Control-plane API: auth, CSRF, tenant isolation, roles, runner ingestion, read APIs.

Ingestion uses a real engine run of examples/payment-api, so the API schema and engine output are
checked against each other.
"""
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codevow.engine import run as engine_run
from codevow.upload import UploadError, build_payload, check_server
from codevow_api.deps import Settings
from codevow_api.main import create_app, migrate

ROOT = Path(__file__).resolve().parents[2]
PASSWORD = "correct horse battery staple"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    # CI also runs this module against PostgreSQL by setting CODEVOW_TEST_DATABASE_URL to an empty database.
    url = os.environ.get("CODEVOW_TEST_DATABASE_URL") or \
        f"sqlite:///{(tmp_path_factory.mktemp('db') / 'api.db').as_posix()}"
    migrate(url)  # the real migrations, not create_all
    return create_app(Settings(database_url=url))


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    res, _ = engine_run(ROOT / "examples" / "payment-api" / "codevow.yaml", tmp_path_factory.mktemp("run"),
                        log=lambda *a: None)
    return json.loads(Path(res["artifacts"]["results"]).read_text(encoding="utf-8"))


_n = [0]


def user(app, name="u"):
    """A signed-in client with its own cookie jar and CSRF header."""
    _n[0] += 1
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"email": f"{name}{_n[0]}@example.com", "name": name,
                                              "password": PASSWORD})
    assert r.status_code == 201, r.text
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    c.email = f"{name}{_n[0]}@example.com"
    return c


def org(c, slug):
    r = c.post("/api/v1/organizations", json={"slug": slug, "name": slug.title()})
    assert r.status_code == 201, r.text
    return slug


def test_health_and_ready(app):
    c = TestClient(app)
    assert c.get("/api/v1/health").json()["status"] == "ok"
    assert c.get("/api/v1/ready").json()["status"] == "ready"
    r = c.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-request-id"]


def test_register_login_logout_and_errors(app):
    c = TestClient(app)
    weak = c.post("/api/v1/auth/register", json={"email": "w@example.com", "name": "w", "password": "short"})
    assert weak.status_code == 422 and weak.json()["error"]["code"] == "invalid_request"
    a = user(app)
    assert a.get("/api/v1/auth/me").json()["user"]["email"] == a.email
    dup = TestClient(app).post("/api/v1/auth/register", json={"email": a.email, "name": "x", "password": PASSWORD})
    assert dup.status_code == 409
    fresh = TestClient(app)
    assert fresh.post("/api/v1/auth/login", json={"email": a.email, "password": "wrong password!!"}).status_code == 401
    assert fresh.post("/api/v1/auth/login", json={"email": a.email, "password": PASSWORD}).status_code == 200
    assert a.post("/api/v1/auth/logout").status_code == 204
    assert a.get("/api/v1/auth/me").status_code == 401


def test_session_cookie_flags(app):
    r = TestClient(app).post("/api/v1/auth/register", json={"email": "cookie@example.com", "name": "c",
                                                            "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_login_rate_limited(app):
    a = user(app)
    c = TestClient(app)
    codes = [c.post("/api/v1/auth/login", json={"email": a.email, "password": "nope nope nope"}).status_code
             for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_csrf_and_origin_enforced(app):
    a = user(app)
    token = a.headers.pop("X-CSRF-Token")
    assert a.post("/api/v1/organizations", json={"slug": "csrf-org", "name": "x"}).status_code == 403
    a.headers["X-CSRF-Token"] = token
    r = a.post("/api/v1/organizations", json={"slug": "csrf-org", "name": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "origin_rejected"
    assert a.post("/api/v1/organizations", json={"slug": "csrf-org", "name": "x"},
                  headers={"Origin": "http://localhost:3000"}).status_code == 201


def test_session_revocation(app):
    a = user(app)
    other = TestClient(app)
    other.post("/api/v1/auth/login", json={"email": a.email, "password": PASSWORD})
    sessions = a.get("/api/v1/auth/sessions").json()["items"]
    victim = next(s for s in sessions if not s["current"])
    assert a.delete(f"/api/v1/auth/sessions/{victim['id']}").status_code == 204
    assert other.get("/api/v1/auth/me").status_code == 401


def test_roles_and_owner_rules(app):
    owner, admin, dev, viewer = user(app, "owner"), user(app, "admin"), user(app, "dev"), user(app, "viewer")
    o = org(owner, "roles-org")
    for c, role in ((admin, "admin"), (dev, "developer"), (viewer, "viewer")):
        assert owner.post(f"/api/v1/organizations/{o}/members", json={"email": c.email, "role": role}).status_code == 201
    assert viewer.post(f"/api/v1/organizations/{o}/projects", json={"slug": "p-viewer", "name": "x"}).status_code == 403
    assert dev.post(f"/api/v1/organizations/{o}/projects", json={"slug": "p-dev", "name": "x"}).status_code == 201
    assert dev.post(f"/api/v1/organizations/{o}/runners", json={"name": "r"}).status_code == 403
    assert dev.get(f"/api/v1/organizations/{o}/audit-logs").status_code == 403
    # admins cannot create or touch owners
    assert admin.post(f"/api/v1/organizations/{o}/members", json={"email": "x@example.com", "role": "owner"}).status_code == 403
    owner_id = owner.get("/api/v1/auth/me").json()["user"]["id"]
    assert admin.patch(f"/api/v1/organizations/{o}/members/{owner_id}", json={"role": "viewer"}).status_code == 403
    # the last owner cannot step down or leave
    assert owner.patch(f"/api/v1/organizations/{o}/members/{owner_id}", json={"role": "admin"}).status_code == 409
    assert owner.delete(f"/api/v1/organizations/{o}/members/{owner_id}").status_code == 409
    # anyone may leave
    viewer_id = viewer.get("/api/v1/auth/me").json()["user"]["id"]
    assert viewer.delete(f"/api/v1/organizations/{o}/members/{viewer_id}").status_code == 204
    actions = [e["action"] for e in owner.get(f"/api/v1/organizations/{o}/audit-logs").json()["items"]]
    assert {"organization.created", "member.added", "project.created", "member.removed"} <= set(actions)


@pytest.fixture(scope="module")
def tenant(app, results):
    """Org A with a project, a runner and two uploaded runs (releases v1 and v2)."""
    a = user(app, "alice")
    o = org(a, "acme")
    a.post(f"/api/v1/organizations/{o}/projects", json={"slug": "payments", "name": "Payments"})
    token = a.post(f"/api/v1/organizations/{o}/runners", json={"name": "ci", "project": "payments"}).json()["token"]
    runner = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    first = build_payload(results, "payments", release="v1.0.0", commit="a" * 40)
    r1 = runner.post("/api/v1/ingest/runs", json=first)
    assert r1.status_code == 201, r1.text
    second = build_payload(dict(results, run_id=results["run_id"] + "-b",
                                findings=[f for f in results["findings"] if f["sdk_version"] == "2.0.0"]),
                           "payments", release="v2.0.0")
    r2 = runner.post("/api/v1/ingest/runs", json=second)
    assert r2.status_code == 201, r2.text
    return {"client": a, "org": o, "runner": runner, "token": token, "first": first, "run1": r1.json()["id"],
            "run2": r2.json()["id"]}


def test_ingest_idempotency_and_conflict(tenant):
    runner, first = tenant["runner"], tenant["first"]
    again = runner.post("/api/v1/ingest/runs", json=first)
    assert again.status_code == 200 and again.json() == {"id": tenant["run1"], "duplicate": True}
    changed = json.loads(json.dumps(first))
    changed["results"]["summary"]["cases"] = 1
    assert runner.post("/api/v1/ingest/runs", json=changed).status_code == 409


def test_ingest_validation_and_limits(app, tenant):
    runner, first = tenant["runner"], tenant["first"]
    bad = json.loads(json.dumps(first))
    bad["results"]["findings"][0]["id"] = "<script>"
    r = runner.post("/api/v1/ingest/runs", json=bad)
    assert r.status_code == 422 and "findings" in r.json()["error"]["message"]
    big = runner.post("/api/v1/ingest/runs", content=b"x" * (app.state.settings.max_upload_bytes + 1),
                      headers={"Content-Type": "application/json"})
    assert big.status_code == 413
    assert TestClient(app).post("/api/v1/ingest/runs", json=first).status_code == 401
    assert TestClient(app, headers={"Authorization": "Bearer cvr_wrong"}).post(
        "/api/v1/ingest/runs", json=first).status_code == 401


def test_runner_scope_and_revocation(app, tenant, results):
    a, o = tenant["client"], tenant["org"]
    a.post(f"/api/v1/organizations/{o}/projects", json={"slug": "other", "name": "Other"})
    other = build_payload(dict(results, run_id="scoped"), "other")
    assert tenant["runner"].post("/api/v1/ingest/runs", json=other).status_code == 404  # runner bound to payments
    r = a.post(f"/api/v1/organizations/{o}/runners", json={"name": "temp"}).json()
    temp = TestClient(app, headers={"Authorization": f"Bearer {r['token']}"})
    assert a.delete(f"/api/v1/organizations/{o}/runners/{r['id']}").status_code == 204
    assert temp.post("/api/v1/ingest/runs", json=other).status_code == 401
    listed = a.get(f"/api/v1/organizations/{o}/runners").json()["items"]
    assert all("token" not in x and "token_hash" not in x for x in listed)


def test_cross_tenant_isolation(app, tenant, results):
    mallory = user(app, "mallory")
    org(mallory, "evil")
    mallory.post("/api/v1/organizations/evil/projects", json={"slug": "payments", "name": "Same slug"})
    o, run1 = tenant["org"], tenant["run1"]
    for path in (f"/api/v1/organizations/{o}", f"/api/v1/organizations/{o}/runs", f"/api/v1/organizations/{o}/members",
                 f"/api/v1/organizations/{o}/runs/{run1}", f"/api/v1/organizations/{o}/dashboard",
                 f"/api/v1/organizations/{o}/insights", f"/api/v1/organizations/{o}/exceptions"):
        assert mallory.get(path).status_code == 404, path
    # another org's run id through the attacker's own org
    assert mallory.get(f"/api/v1/organizations/evil/runs/{run1}").status_code == 404
    assert mallory.post(f"/api/v1/organizations/{o}/projects", json={"slug": "x-proj", "name": "x"}).status_code == 404
    # a runner token of org A cannot write into org B's project with the same slug: it lands in A or nowhere
    tok = mallory.post("/api/v1/organizations/evil/runners", json={"name": "r"}).json()["token"]
    evil_runner = TestClient(app, headers={"Authorization": f"Bearer {tok}"})
    assert evil_runner.post("/api/v1/ingest/runs", json=build_payload(dict(results, run_id="evil-1"),
                                                                       "payments")).status_code == 201
    assert tenant["client"].get(f"/api/v1/organizations/{o}/runs?project=payments").json()["total"] == 2


def test_read_apis(tenant):
    a, o = tenant["client"], tenant["org"]
    runs = a.get(f"/api/v1/organizations/{o}/runs").json()
    assert runs["total"] == 2 and {r["release"] for r in runs["items"]} == {"v1.0.0", "v2.0.0"}
    detail = a.get(f"/api/v1/organizations/{o}/runs/{tenant['run1']}").json()
    assert detail["decision"] == "block" and "cases" not in detail["results"] and detail["results"]["matrix"]
    f = next(x for x in detail["results"]["findings"] if x["classification"] == "confirmed_regression")
    fd = a.get(f"/api/v1/organizations/{o}/runs/{tenant['run1']}/findings/{f['id']}").json()
    assert fd["representative_case"]["body"] and fd["history"][0]["release"] == "v1.0.0"
    rel = a.get(f"/api/v1/organizations/{o}/releases?project=payments").json()["items"]
    assert [r["release"] for r in rel] == ["v2.0.0", "v1.0.0"]
    assert rel[0]["compared_to_previous"]["resolved"] and not rel[0]["compared_to_previous"]["new"]
    dash = a.get(f"/api/v1/organizations/{o}/dashboard").json()
    assert dash["totals"]["runs"] == 2 and dash["totals"]["active_runners"] >= 1 and dash["trend"]
    assert a.get(f"/api/v1/organizations/{o}/runs?limit=500").status_code == 422


def test_upload_payload_privacy_and_transport():
    results = {"run_id": "r", "findings": [{"representative": "c1"}], "cases": {"c1": {}, "c2": {}},
               "artifacts": {"dir": "C:/secret/path"}}
    p = build_payload(results, "proj")
    assert set(p["results"]["cases"]) == {"c1"} and "artifacts" not in p["results"]
    assert set(build_payload(results, "proj", include_all_cases=True)["results"]["cases"]) == {"c1", "c2"}
    with pytest.raises(UploadError, match="plain http"):
        check_server("http://codevow.example.com")
    assert check_server("http://localhost:8000/") == "http://localhost:8000"


def test_insights_history(tenant):
    a, o = tenant["client"], tenant["org"]
    ins = a.get(f"/api/v1/organizations/{o}/insights?project=payments").json()
    assert ins["runs"] == 2 and ins["distinct_findings"] >= 5
    # v2.0.0 upload kept only the 2.0.0 findings: the 1.0.0 ones count as resolved
    assert ins["resolved_findings"] >= 3 and ins["median_days_to_resolve"] is not None
    open_ids = {r["finding_id"] for r in ins["recurring"] if r["open"]}
    assert all(r["sdk_version"] == "2.0.0" for r in ins["recurring"] if r["finding_id"] in open_ids)
    assert any(v["sdk_version"] == "1.0.0" and v.get("confirmed_regression") for v in ins["by_sdk_version"])
    assert a.get(f"/api/v1/organizations/{o}/insights?days=0").status_code == 422
