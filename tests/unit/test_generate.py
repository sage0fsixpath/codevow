from codevow.contracts import Contract
from codevow.generate import candidates, generate_cases

OLD = {"type": "object", "required": ["id", "status"], "properties": {
    "id": {"type": "string", "minLength": 1, "maxLength": 8},
    "status": {"enum": ["a", "b"]},
    "n": {"type": "integer", "minimum": 0, "maximum": 10},
    "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 2}}}
NEW = {**OLD, "properties": {**OLD["properties"], "id": {"oneOf": [
    {"type": "string", "minLength": 1, "maxLength": 8}, {"type": "integer", "minimum": 1}]},
    "status": {"enum": ["a", "b", "c"]}}}


def contracts():
    return {"baseline": Contract("old", "json-schema", "", OLD), "candidate": Contract("new", "json-schema", "", NEW)}


def test_same_seed_same_cases():
    a, b = generate_cases(contracts(), 7, 60), generate_cases(contracts(), 7, 60)
    assert [c.id for c in a.cases] == [c.id for c in b.cases]


def test_every_case_valid_and_labelled_correctly():
    cs = contracts()
    res = generate_cases(cs, 1, 100)
    assert 0 < len(res.cases) <= 100
    for c in res.cases:
        for role, contract in cs.items():
            assert contract.validator().is_valid(c.body) == c.valid_under[role]
        assert any(c.valid_under.values())


def test_contract_difference_cases_first_and_found():
    res = generate_cases(contracts(), 1, 100)
    flags = [c.contract_difference for c in res.cases]
    assert any(flags)
    assert flags == sorted(flags, reverse=True)
    assert any(isinstance(c.body["id"], int) for c in res.cases if c.contract_difference)
    assert any(c.body["status"] == "c" for c in res.cases if c.contract_difference)


def test_bounds_respected_and_boundaries_present():
    vals = [v for v, _ in candidates({"type": "integer", "minimum": 3, "maximum": 9})]
    assert all(3 <= v <= 9 for v in vals) and {3, 9} <= set(vals)
    strs = [v for v, _ in candidates({"type": "string", "minLength": 2, "maxLength": 4})]
    assert all(2 <= len(s) <= 4 for s in strs) and "aa" in strs and "xxxx" in strs


def test_budget_respected():
    assert len(generate_cases(contracts(), 3, 5).cases) == 5


def test_unsatisfiable_constraint_is_filtered_not_executed():
    s = {"type": "object", "required": ["code"], "properties": {"code": {"type": "string", "pattern": "^Z{3}$"}}}
    res = generate_cases({"baseline": Contract("p", "json-schema", "", s), "candidate": Contract("p", "json-schema", "", s)}, 0, 20)
    assert res.cases == [] and res.invalid_filtered > 0


def test_examples_make_pattern_fields_possible():
    s = {"type": "object", "required": ["code"], "properties": {
        "code": {"type": "string", "pattern": "^Z{3}$", "examples": ["ZZZ"]}}}
    res = generate_cases({"baseline": Contract("p", "json-schema", "", s), "candidate": Contract("p", "json-schema", "", s)}, 0, 20)
    assert {"code": "ZZZ"} in [c.body for c in res.cases]


def test_known_formats_only_produce_well_formed_values():
    from codevow.generate import candidates
    vals = [v for v, _ in candidates({"type": "string", "format": "date-time"})]
    assert vals and all("T" in v and v[:4].isdigit() for v in vals)
    assert "sample" in [v for v, _ in candidates({"type": "string", "format": "made-up-format"})]
