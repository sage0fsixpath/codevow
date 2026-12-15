from jsonschema import Draft202012Validator

from codevow.minimize import minimize

BIG = {"id": 42, "name": "customer", "email": "example@example.com", "metadata": {"a": [1, 2, 3]}, "count": 10}


def test_reduces_to_the_field_that_matters():
    red = minimize(BIG, lambda b: isinstance(b.get("id"), int), lambda b: True)
    assert red.reduced == {"id": 0}
    assert not red.budget_exhausted


def test_required_fields_kept_and_result_still_valid():
    v = Draft202012Validator({"type": "object", "required": ["name"], "properties": {"name": {"type": "string", "minLength": 1}}})
    red = minimize(BIG, lambda b: isinstance(b.get("id"), int), v.is_valid)
    assert red.reduced == {"id": 0, "name": "a"}
    assert v.is_valid(red.reduced)


def test_failure_signature_must_be_preserved():
    # fails only while the list still has 3 elements: reduction must not drop them
    red = minimize(BIG, lambda b: len(b.get("metadata", {}).get("a", [])) == 3, lambda b: True)
    assert len(red.reduced["metadata"]["a"]) == 3 and "email" not in red.reduced


def test_budget_is_honoured():
    calls = []
    red = minimize(BIG, lambda b: calls.append(1) or True, lambda b: True, budget=3)
    assert len(calls) == 3 and red.budget_exhausted
