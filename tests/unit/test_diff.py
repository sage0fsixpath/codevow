from datetime import date

from codevow.diff import classify, observation_diff
from codevow.policy import evaluate


def recommend(findings, policy):
    return evaluate(findings, policy, date(2026, 1, 1))["decision"]
from codevow.generate import Case

OK = lambda **obs: {"kind": "ok", "observations": obs}  # noqa: E731
ERR = lambda sig: {"kind": "error", "error": {"signature": sig}}  # noqa: E731


def case(cid, baseline, candidate, body=None):
    return Case(cid, body or {"id": cid}, "t", [], {"baseline": baseline, "candidate": candidate})


def run(cases, outcomes, versions=("1", "2"), env=None, policy=None, comparison=None):
    env = env or {v: "ready" for v in versions}
    return classify("op", list(versions), env, cases, outcomes, comparison or {}, policy or {})


def test_contract_change_regression():
    cases = [case("a", True, True), case("b", False, True)]
    out = {"1": {"a": OK(x=1), "b": ERR("TypeError")}, "2": {"a": OK(x=1), "b": OK(x=1)}}
    [f] = run(cases, out)
    assert (f.classification, f.cause, f.sdk_version, f.case_ids) == ("confirmed_regression", "contract-change", "1", ["b"])
    assert recommend([f], {}) == "block"
    assert recommend([f], {"block_confirmed_regressions": False}) == "review_required"


def test_existing_baseline_failure_is_not_a_regression():
    cases = [case("a", True, True)]
    out = {"1": {"a": ERR("E")}, "2": {"a": ERR("E")}}
    fs = run(cases, out)
    assert {f.classification for f in fs} == {"existing_baseline_failure"}


def test_newer_sdk_breaking_old_responses_is_sdk_change_regression():
    cases = [case("a", True, True)]
    out = {"1": {"a": OK(x=1)}, "2": {"a": ERR("E")}}
    [f] = run(cases, out)
    assert (f.classification, f.cause, f.sdk_version) == ("confirmed_regression", "sdk-change", "2")


def test_environment_failure_is_never_a_regression():
    cases = [case("a", False, True)]
    fs = run(cases, {"2": {"a": OK(x=1)}}, env={"1": "install_failed", "2": "ready"})
    assert [f.classification for f in fs] == ["environment_failure"]
    assert recommend(fs, {}) == "insufficient_evidence"


def test_timeout_is_inconclusive():
    cases = [case("a", True, True)]
    fs = run(cases, {"1": {"a": {"kind": "timeout", "error": {"signature": "codevow.timeout"}}}}, versions=("1",))
    assert [f.classification for f in fs] == ["inconclusive"]


def test_behavioural_difference_and_expected_difference():
    cases = [case("a", True, True)]
    out = {"1": {"a": OK(d=" x ")}, "2": {"a": OK(d="x")}}
    [f] = run(cases, out)
    assert (f.classification, f.observation_key) == ("potential_behavioral_difference", "d")
    assert recommend([f], {}) == "review_required"
    [g] = run(cases, out, policy={"expected_differences": [{"sdk_version": "2", "observation": "d", "reason": "strip"}]})
    assert (g.classification, g.exception_reason) == ("intentional_change", "strip")
    assert recommend([g], {}) == "safe_under_tested_conditions"


def test_observation_diff_rules():
    assert observation_diff({"a": 1.0, "b": 2}, {"a": 1.05, "b": 2}, tol=0.1) == []
    assert observation_diff({"a": 1}, {"a": True}) == ["a"]          # bool is not int
    assert observation_diff({"a": 1, "t": 5}, {"a": 1, "t": 6}, ignore=["t"]) == []
    assert observation_diff({"a": 1}, {}) == ["a"]


def test_safe_when_nothing_found():
    cases = [case("a", True, True)]
    assert run(cases, {"1": {"a": OK(x=1)}, "2": {"a": OK(x=1)}}) == []
    assert recommend([], {}) == "safe_under_tested_conditions"


def test_failed_environment_is_not_a_passing_reference():
    # 1.0.0 never ran; 2.0.0 failing on baseline-valid input must not be blamed on an SDK change
    cases = [case("a", True, True)]
    fs = run(cases, {"2": {"a": ERR("E")}}, env={"1": "install_failed", "2": "ready"})
    assert sorted(f.classification for f in fs) == ["environment_failure", "existing_baseline_failure"]
