"""Minimal entry point until the Typer CLI (Phase 2). Exit codes are already the stable ones:
0 ok / review, 1 policy violation, 2 invalid configuration, 3 insufficient evidence (infrastructure)."""
import argparse
import json
import sys

from .engine import EXIT_CONFIG, ConfigError, run


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="codevow")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run a compatibility check from a codevow.yaml")
    r.add_argument("config")
    r.add_argument("--out", help="output directory (default: <config dir>/.codevow/runs/<run-id>)")
    r.add_argument("--json", action="store_true", help="print a machine-readable summary on stdout")
    a = p.parse_args(argv)
    log = (lambda *x: print(*x, file=sys.stderr)) if a.json else print
    try:
        results, code = run(a.config, a.out, log=log)
    except ConfigError as e:
        print(f"codevow: invalid configuration: {e}", file=sys.stderr)
        return EXIT_CONFIG
    if a.json:
        print(json.dumps({k: results[k] for k in ("run_id", "recommendation", "summary", "artifacts")}
                         | {"findings": [{k: f[k] for k in ("id", "classification", "severity", "sdk_version",
                                                            "signature", "reproducible", "reduced", "regression_test")}
                                         for f in results["findings"]]}, indent=2))
    else:
        for f in results["findings"]:
            print(f"  [{f['severity']}] {f['id']} {f['classification']} {results['package']}=={f['sdk_version']}: "
                  f"{f['signature']}")
    return code


if __name__ == "__main__":
    sys.exit(main())
