from codevow.report import render

XSS = "<script>alert(1)</script>"


def test_untrusted_values_are_escaped():
    results = {
        "project": XSS, "run_id": "r", "started_at": "t", "codevow_version": "0", "seed": 1, "operation": XSS,
        "package": "p", "recommendation": "block",
        "summary": {"by_classification": {"confirmed_regression": 1}, "cases": 1, "executions": 2, "invalid_filtered": 0},
        "environments": [{"sdk_version": "1", "status": "install_failed", "error": XSS, "runtime": "", "source": XSS,
                          "artifact_sha256": "", "freeze": []}],
        "contracts": {"baseline": {"path": XSS, "kind": "k", "sha256": "", "unsupported": [XSS]}},
        "coverage": {}, "matrix": {},
        "findings": [{"id": "CV-1", "classification": "confirmed_regression", "severity": "high", "sdk_version": "1",
                      "explanation": XSS, "signature": XSS, "cause": XSS, "case_ids": ["c"], "reproducible": True,
                      "repeat_signatures": [], "exception_reason": "", "regression_test": "", "regression_verification": {},
                      "representative": "c", "reduced": {"k": XSS}, "reduction": {}, "reduced_outcomes": {}}],
        "cases": {"c": {"body": {"k": XSS}, "outcomes": {"1": {"kind": "error", "error": {"message": XSS}}}}},
        "reproduce": XSS, "limitations": [XSS],
    }
    html = render(results)
    assert "<script" not in html
    assert "&lt;script&gt;" in html
