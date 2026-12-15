"""codevow-bench-sdk 1.0.0: decoders written against each scenario's BASELINE contract.

Each defect here is seeded on purpose and listed in benchmarks/manifest.yaml. Standard library only.
"""
__version__ = "1.0.0"

STATUS = {"active": 1, "paused": 2}


def _s01(b):  # string vs integer id
    if not isinstance(b["id"], str):
        raise TypeError("id must be a string")
    return {"id": b["id"]}


def _s02(b):  # unexpected null
    return {"name": b["name"].upper()}


def _s03(b):  # newly allowed enum value
    return {"status": STATUS[b["status"]]}


def _s04(b):  # nested structure mismatch
    return {"city": b["address"]["city"]}


def _s05(b):  # numeric precision: silently truncates
    return {"amount": int(b["amount"])}


def _s06(b):  # default value for a missing optional field
    return {"currency": b.get("currency", "usd")}


def _s08(b):  # stable in 1.0.0
    return {"id": b["id"]}


def _s10(b):  # passing control
    return {"id": b["id"]}


def _s11(b):  # only breaks on input the contract forbids
    if b["quantity"] < 0:
        raise ValueError("negative quantity")
    return {"quantity": b["quantity"]}


def _s12(b):  # field no longer required
    return {"email": b["email"]}


def _s13(b):  # pre-existing bug, present before the contract change
    return {"initial": b["name"][0]}


DECODERS = {"s07": _s10, "s01": _s01, "s02": _s02, "s03": _s03, "s04": _s04, "s05": _s05, "s06": _s06, "s08": _s08,
            "s09": _s06, "s10": _s10, "s11": _s11, "s12": _s12, "s13": _s13}


def decode(scenario, body):
    return DECODERS[scenario](body)
