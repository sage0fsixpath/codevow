from datetime import date

import pytest

from codevow.diff import Finding
from codevow.policy import compare, evaluate, validate

TODAY = date(2026, 12, 15)


def reg(fid="CV-1", version="1.0.0", cls="confirmed_regression"):
    return Finding(fid, cls, version, "sig", ["c"])


def exc(**k):
    return {"finding": "CV-1", "reason": "customer migration in Q1", "owner": "alice",
            "created": date(2026, 12, 1), "expires": date(2027, 1, 31), **k}


def test_regression_blocks_by_default():
    ev = evaluate([reg()], {}, TODAY)
    assert ev["decision"] == "block" and ev["blocking"] == ["CV-1"] and ev["policy_version"] == 1


def test_active_exception_suppresses_and_is_recorded():
    f = reg()
    ev = evaluate([f], {"exceptions": [exc()]}, TODAY)
    assert ev["decision"] == "safe_under_tested_conditions"
    assert ev["exceptions_applied"][0]["owner"] == "alice" and "alice" in f.exception_reason


def test_expired_exception_never_suppresses():
    ev = evaluate([reg()], {"exceptions": [exc(expires=date(2026, 12, 14))]}, TODAY)
    assert ev["decision"] == "block"
    assert ev["exceptions_expired"] == [{"finding": "CV-1", "owner": "alice", "expired": "2026-12-14"}]


def test_exception_scope_by_version():
    ev = evaluate([reg(version="2.0.0")], {"exceptions": [exc(sdk_version="1.0.0")]}, TODAY)
    assert ev["decision"] == "block"


def test_unsupported_versions_do_not_block():
    ev = evaluate([reg(version="0.9.0")], {"supported_versions": ["1.0.0", "2.0.0"]}, TODAY)
    assert ev["decision"] == "safe_under_tested_conditions" and ev["unsupported_versions"] == ["CV-1"]


def test_block_new_only_uses_baseline():
    old, new = reg("CV-OLD"), reg("CV-NEW")
    ev = evaluate([old], {"block_new_only": True}, TODAY, baseline_ids={"CV-OLD"})
    assert ev["decision"] == "review_required" and ev["known_in_baseline"] == ["CV-OLD"]
    assert evaluate([old, new], {"block_new_only": True}, TODAY, {"CV-OLD"})["blocking"] == ["CV-NEW"]
    # without a baseline the option cannot apply: everything blocks
    assert evaluate([old], {"block_new_only": True}, TODAY)["decision"] == "block"


@pytest.mark.parametrize("setting,decision", [(None, "insufficient_evidence"), ("review", "review_required"),
                                              ("block", "block")])
def test_inconclusive_result_setting(setting, decision):
    policy = {"inconclusive_result": setting} if setting else {}
    assert evaluate([reg(cls="flaky")], policy, TODAY)["decision"] == decision


@pytest.mark.parametrize("policy,msg", [
    ({"blok": True}, "unknown policy key"),
    ({"inconclusive_result": "ignore"}, "inconclusive_result"),
    ({"exceptions": [{"finding": "CV-1", "reason": "x"}]}, "missing"),
    ({"exceptions": [exc(expires="soon")]}, "must be a date"),
    ({"exceptions": [exc(expires=date(2026, 1, 1))]}, "expires before"),
    ({"supported_versions": []}, "supported_versions"),
])
def test_validation(policy, msg):
    with pytest.raises(ValueError, match=msg):
        validate(policy)


def test_compare():
    assert compare([{"id": "A"}, {"id": "B"}], ["B", "C"]) == {"resolved": ["A"], "persisting": ["B"], "new": ["C"]}


def test_date_forms_accepted():
    from datetime import datetime
    p = {"exceptions": [exc(created="2026-12-01", expires=datetime(2027, 1, 31, 10, 0))]}
    validate(p)
    assert p["exceptions"][0]["expires"] == date(2027, 1, 31)
