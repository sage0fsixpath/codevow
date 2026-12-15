"""codevow-bench-sdk 2.0.0: decoders written against each scenario's CANDIDATE contract."""
__version__ = "2.0.0"

STATUS = {"active": 1, "paused": 2}
_calls = 0


def _s01(b):
    return {"id": str(b["id"])}


def _s02(b):
    return {"name": b["name"].upper() if b["name"] is not None else None}


def _s03(b):
    return {"status": STATUS.get(b["status"], 0)}


def _s04(b):
    a = b["address"]
    return {"city": a if isinstance(a, str) else a["city"]}


def _s05(b):
    return {"amount": b["amount"]}


def _s06(b):  # default changed from "usd" to "eur"
    return {"currency": b.get("currency", "eur")}


def _s08(b):  # seeded nondeterminism: every second call fails
    global _calls
    _calls += 1
    if _calls % 2 == 0:
        raise RuntimeError("intermittent failure")
    return {"id": b["id"]}


def _s10(b):
    return {"id": b["id"]}


def _s11(b):
    if b["quantity"] < 0:
        raise ValueError("negative quantity")
    return {"quantity": b["quantity"]}


def _s12(b):
    return {"email": b.get("email")}


def _s13(b):
    return {"initial": b["name"][0]}


DECODERS = {"s07": _s10, "s01": _s01, "s02": _s02, "s03": _s03, "s04": _s04, "s05": _s05, "s06": _s06, "s08": _s08,
            "s09": _s06, "s10": _s10, "s11": _s11, "s12": _s12, "s13": _s13}


def decode(scenario, body):
    return DECODERS[scenario](body)
