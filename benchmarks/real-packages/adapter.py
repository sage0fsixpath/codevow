"""Adapter for real public libraries that Python SDKs are commonly built on (pydantic, marshmallow).

The "SDK" here is the library plus a model definition, the way generated and hand-written SDKs use them.
Works with pydantic 1 and 2 and marshmallow 3 and 4: the adapter branches on the installed version.
The round-trip check encodes a maintainer expectation: numbers must not change while being decoded.
"""
import importlib.metadata

FIELDS = {"r1": ["id"], "r2": ["amount"], "r3": ["id", "name"], "r4": ["id", "name"]}


class SilentChange(Exception):
    pass


class Adapter:
    def initialize(self, config):
        self.scenario = config["scenario"]
        self.lib = config["library"]
        if self.lib == "pydantic":
            import pydantic
            self.v2 = pydantic.VERSION.startswith("2")
            if self.scenario == "r1" or self.scenario == "r4":
                class Model(pydantic.BaseModel):
                    id: str
                    name: str = ""
            else:
                class Model(pydantic.BaseModel):
                    amount: int
            self.model = Model
        else:
            from marshmallow import Schema, fields

            class S(Schema):
                id = fields.String(required=True)
                name = fields.String(required=True)
            self.schema = S()

    def decode_response(self, response):
        body = response["body"]
        if self.lib == "pydantic":
            obj = self.model.model_validate(body) if self.v2 else self.model.parse_obj(body)
            data = obj.model_dump() if self.v2 else obj.dict()
        else:
            data = self.schema.load(body)
        for k in FIELDS[self.scenario]:  # expectation: numbers survive decoding unchanged
            if isinstance(body.get(k), float) and data.get(k) != body[k]:
                raise SilentChange(f"{k} changed from {body[k]!r} to {data.get(k)!r} while decoding")
        return data

    def normalize_result(self, result):
        return dict(result)

    def extract_observations(self, result):
        return {k: {"value": v, "type": type(v).__name__} for k, v in sorted(result.items())}

    def failure_signature(self, exc):
        if isinstance(exc, SilentChange):
            return f"SilentChange[{str(exc).split(' ')[0]}]"
        errors = getattr(exc, "errors", None)
        if callable(errors):  # pydantic 1 and 2
            parts = sorted(".".join(map(str, e["loc"])) + ":" + e["type"] for e in errors())
            return f"{type(exc).__name__}[{';'.join(parts)}]"
        messages = getattr(exc, "messages", None)
        if isinstance(messages, dict):  # marshmallow
            parts = sorted(f"{k}:{'|'.join(v) if isinstance(v, list) else v}" for k, v in messages.items())
            return f"{type(exc).__name__}[{';'.join(parts)}]"
        return None
