import pytest
import yaml

from codevow.contracts import ContractError, load_contract

OP = {"path": "/x", "method": "get", "status": "200"}


def spec(tmp_path, schema, version="3.1.0", components=None):
    doc = {"openapi": version, "info": {"title": "t", "version": "1"},
           "paths": {"/x": {"get": {"responses": {"200": {"description": "ok", "content": {
               "application/json": {"schema": schema}}}}}}},
           "components": {"schemas": components or {}}}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(doc))
    return p


def test_openapi_30_nullable_and_exclusive_bounds_are_normalized(tmp_path):
    c = load_contract(spec(tmp_path, {"type": "object", "properties": {
        "a": {"type": "string", "nullable": True},
        "n": {"type": "integer", "minimum": 0, "exclusiveMinimum": True}}}, "3.0.3"), OP)
    assert c.kind == "openapi-3.0"
    assert c.schema["properties"]["a"]["type"] == ["string", "null"]
    assert c.schema["properties"]["n"]["exclusiveMinimum"] == 0
    assert c.validator().is_valid({"a": None, "n": 1})
    assert not c.validator().is_valid({"n": 0})


def test_local_refs_resolved(tmp_path):
    c = load_contract(spec(tmp_path, {"$ref": "#/components/schemas/A"},
                           components={"A": {"type": "object", "properties": {"b": {"$ref": "#/components/schemas/B"}}},
                                       "B": {"type": "integer"}}), OP)
    assert c.schema["properties"]["b"] == {"type": "integer"}


def test_remote_ref_rejected(tmp_path):
    with pytest.raises(ContractError, match="only local references"):
        load_contract(spec(tmp_path, {"$ref": "http://169.254.169.254/latest/meta-data"}), OP)


def test_recursive_ref_reported_not_looped(tmp_path):
    with pytest.raises(ContractError, match="recursive"):
        load_contract(spec(tmp_path, {"$ref": "#/components/schemas/N"},
                           components={"N": {"type": "object", "properties": {"next": {"$ref": "#/components/schemas/N"}}}}), OP)


def test_unknown_operation_is_an_error(tmp_path):
    with pytest.raises(ContractError, match="not found"):
        load_contract(spec(tmp_path, {"type": "string"}), {"path": "/nope", "method": "get"})


def test_constructs_not_targeted_are_reported(tmp_path):
    c = load_contract(spec(tmp_path, {"type": "string", "pattern": "^[a-z]+$"}), OP)
    assert any("pattern" in u for u in c.unsupported)


def test_plain_json_schema(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}}}')
    c = load_contract(p)
    assert c.kind == "json-schema" and c.validator().is_valid({"id": 1})


def test_oversized_file_rejected(tmp_path, monkeypatch):
    import codevow.contracts as m
    monkeypatch.setattr(m, "MAX_FILE_BYTES", 10)
    with pytest.raises(ContractError, match="larger"):
        load_contract(spec(tmp_path, {"type": "string"}), OP)


def test_bare_nullable_is_read_as_null_and_noted(tmp_path):
    c = load_contract(spec(tmp_path, {"type": "object", "properties": {
        "m": {"anyOf": [{"type": "string", "enum": ["auto"]}, {"nullable": True}]}}}, "3.0.3"), OP)
    v = c.validator()
    assert v.is_valid({"m": None}) and v.is_valid({"m": "auto"}) and not v.is_valid({"m": "anything"})
    assert any("nullable" in n for n in c.notes)
