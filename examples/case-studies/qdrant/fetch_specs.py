"""Download the two Qdrant server OpenAPI specs this case study uses, pinned by commit and sha256.

The specs are Apache-2.0 licensed by Qdrant; they are downloaded, not redistributed here.
Run: python examples/case-studies/qdrant/fetch_specs.py
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

SPECS = {
    "qdrant-v1.12.0.json": ("a0d2eccac0c179116214e7cb3583359c80d41998",
                            "99894c3ded0cc8c47409a9dbcba921b2c7632f810426d4104d64ec967b3479ea"),
    "qdrant-v1.20.0.json": ("222b2e44ab1c3f17e8246396ead6558e45041df7",
                            "a8dab6917779c13ef6babcf4834a968fb65b95d34979a7479d1f607bffe84ed8"),
}
URL = "https://raw.githubusercontent.com/qdrant/qdrant/{commit}/docs/redoc/master/openapi.json"


def main() -> int:
    out = Path(__file__).with_name("specs")
    out.mkdir(exist_ok=True)
    for name, (commit, sha) in SPECS.items():
        target = out / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            print(f"ok {name} (cached)")
            continue
        with urllib.request.urlopen(URL.format(commit=commit), timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            print(f"checksum mismatch for {name}; refusing to use it", file=sys.stderr)
            return 1
        target.write_bytes(data)
        print(f"ok {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
