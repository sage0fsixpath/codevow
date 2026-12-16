from jsonschema import Draft202012Validator

from codevow.analysis import components, contract_changes, groups, priority, triggers


def kinds(base, cand):
    return {(c["path"], c["kind"], c["risk"]) for c in contract_changes(base, cand)}


def obj(props, required=(), **kw):
    return {"type": "object", "properties": props, "required": list(required), **kw}


def test_widening_and_nullability_are_risky_narrowing_is_safe():
    assert ("$.id", "type_widened", "may_break_clients") in kinds(obj({"id": {"type": "string"}}),
                                                                   obj({"id": {"type": ["string", "integer"]}}))
    assert ("$.n", "nullable_added", "may_break_clients") in kinds(obj({"n": {"type": "string"}}),
                                                                    obj({"n": {"type": ["string", "null"]}}))
    assert ("$.id", "type_narrowed", "usually_safe") in kinds(obj({"id": {"type": ["string", "integer"]}}),
                                                               obj({"id": {"type": "string"}}))


def test_enum_required_and_properties():
    base = obj({"s": {"enum": ["a", "b"]}, "e": {"type": "string"}, "gone": {"type": "string"}}, required=["e"])
    cand = obj({"s": {"enum": ["a", "c"]}, "e": {"type": "string"}, "new": {"type": "string"}},
               additionalProperties=True)
    k = kinds(base, cand)
    assert ("$.s", "enum_values_added", "may_break_clients") in k
    assert ("$.s", "enum_values_removed", "usually_safe") in k
    assert ("$.e", "field_now_optional", "may_break_clients") in k
    assert ("$.gone", "property_removed", "may_break_clients") in k
    assert ("$.new", "property_added", "usually_safe") in k


def test_bounds_and_nested_arrays():
    base = obj({"xs": {"type": "array", "items": {"type": "integer", "maximum": 10}}}, additionalProperties=False)
    cand = obj({"xs": {"type": "array", "items": {"type": "integer", "maximum": 100}}})
    k = kinds(base, cand)
    assert ("$.xs[]", "constraint_relaxed", "may_break_clients") in k
    assert ("$", "additional_properties_allowed", "may_break_clients") in k


def test_integer_to_number_is_widening_only():
    assert {c["kind"] for c in contract_changes(obj({"a": {"type": "integer"}}), obj({"a": {"type": "number"}}))} == {"type_widened"}


def test_bound_on_new_branch_is_not_reported():
    base = obj({"id": {"type": "string", "minLength": 1}})
    cand = obj({"id": {"oneOf": [{"type": "string", "minLength": 1}, {"type": "integer", "minimum": 1}]}})
    assert {c["kind"] for c in contract_changes(base, cand)} == {"type_widened"}


def test_no_changes():
    s = obj({"a": {"type": "string"}}, required=["a"])
    assert contract_changes(s, s) == []


def test_triggers_point_at_fields():
    v = Draft202012Validator(obj({"id": {"type": "string"}, "s": {"enum": ["a"]}}, required=["id", "s"]))
    t = triggers({"id": 1}, v)
    assert {x["path"] for x in t} == {"$.id", "$.s"}
    assert triggers({"id": "x", "s": "a"}, v) == []


def test_composite_findings_are_grouped():
    f = lambda i, sig: {"id": i, "sdk_version": "1", "classification": "confirmed_regression", "signature": sig,  # noqa: E731
                        "severity": "high", "case_ids": ["c"] * 5, "reproducible": True}
    fs = [f("A", "E[x:t]"), f("B", "E[y:t]"), f("AB", "E[x:t;y:t]"), f("C", "Other@fn")]
    assert components("E[x:t;y:t]") == ["x:t", "y:t"] and components("Other@fn") == ["Other@fn"]
    g = groups(fs)
    assert g == [{"sdk_version": "1", "finding": "AB", "combines": ["A", "B"], "note": g[0]["note"]}]
    order = [r["finding"] for r in priority(fs, g)]
    assert order.index("AB") > order.index("A")  # combined failures rank below their parts


def test_execution_contradicts_safe_rating():
    from codevow.analysis import analyze
    from codevow.contracts import Contract
    from codevow.generate import Case
    base = obj({"id": {"type": "string"}}, required=["id"], additionalProperties=False)
    cand = obj({"id": {"type": "string"}, "nick": {"type": "string"}}, required=["id"], additionalProperties=False)
    contracts = {"baseline": Contract("b", "json-schema", "", base), "candidate": Contract("c", "json-schema", "", cand)}
    case = Case("c1", {"id": "a", "nick": "x"}, "candidate:boundary", [], {"baseline": False, "candidate": True})
    finding = {"id": "CV-1", "classification": "confirmed_regression", "sdk_version": "3", "signature": "E[nick:unknown]",
               "severity": "high", "case_ids": ["c1"], "reproducible": True, "reduced": {"id": "a", "nick": "x"}}
    a = analyze(contracts, [case], [finding], {"c1": case.body})
    [ch] = a["contract_changes"]
    assert ch["kind"] == "property_added" and ch["risk"] == "usually_safe"
    assert ch["contradicted_by_execution"] is True and ch["failing_findings"] == ["CV-1"]


def test_root_causes_merge_components_across_findings_and_versions():
    from codevow.analysis import root_causes
    f = lambda i, v, sig, n: {"id": i, "sdk_version": v, "classification": "confirmed_regression",  # noqa: E731
                             "signature": sig, "case_ids": ["c"] * n}
    rows = root_causes([f("A", "1", "E[x:missing;y:enum]", 3), f("B", "1", "E[x:missing]", 2), f("C", "2", "E[x:missing]", 4),
                        f("D", "1", "E[a;+3 more]", 1)])
    assert rows[0] == {"cause": "x:missing", "versions": {"1": 5, "2": 4}, "findings": ["A", "B", "C"],
                       "classifications": ["confirmed_regression"]}
    assert [r["cause"] for r in rows] == ["x:missing", "y:enum", "a"]  # "+N more" is not a cause
