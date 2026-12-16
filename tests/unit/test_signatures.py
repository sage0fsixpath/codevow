from typing import Literal, Union

import pydantic
import pytest

from codevow.worker import pydantic_signature


class VP(pydantic.BaseModel, extra="forbid"):
    size: int
    distance: str


class Scalar(pydantic.BaseModel, extra="forbid"):
    scalar: dict


class Binary(pydantic.BaseModel, extra="forbid"):
    binary: dict


class Root(pydantic.BaseModel):
    vectors: Union[VP, dict[str, VP]]
    quantization: Union[Scalar, Binary, None] = None
    status: Literal["green", "red"] = "green"


def sig(data):
    with pytest.raises(pydantic.ValidationError) as e:
        Root.model_validate(data)
    return pydantic_signature(e.value)


def test_union_branches_are_pruned_to_the_intended_one():
    assert sig({"vectors": {"size": 1, "distance": "Cosine", "memory": "x"}}) == "ValidationError[vectors.memory:extra_forbidden]"


def test_nested_unions_and_plain_errors():
    s = sig({"vectors": {"size": 1, "distance": "Cosine"}, "quantization": {"scalar": {}, "extra": 1}, "status": "blue"})
    assert s == "ValidationError[quantization.extra:extra_forbidden;status:literal_error]"


def test_signature_has_no_input_values_and_is_capped():
    s = sig({"vectors": {f"f{i}": {"size": "secret-value"} for i in range(10)}})
    assert "secret-value" not in s
    assert s.count(";") <= 6 and s.endswith("more]")
