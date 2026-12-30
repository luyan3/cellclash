"""Command line interface and standalone HTML generation."""

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from .compare import scan
from .sample import examples


def exports(report, out):
    payload = json.dumps(report, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    # Never interpolate filenames or labels into HTML or executable JavaScript.
    escaped = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    shell = files("cellclash").joinpath("report.html").read_text(encoding="utf-8")
    with (out / "report.json").open("x", encoding="utf-8") as f:
        f.write(payload + "\n")
    with (out / "index.html").open("x", encoding="utf-8", newline="\n") as f:
        f.write(shell.replace("__CELLCLASH_REPORT__", escaped))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check shared cell names before layout assembly.")
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("scan", help="compare GDSII or OASIS layouts")
    inspect.add_argument("inputs", nargs="+", type=Path)
    inspect.add_argument("-o", "--out", type=Path, help="new directory for HTML and JSON")
    inspect.add_argument("--limit", type=int, default=100_000, help="expanded records per cell")
    demo = sub.add_parser("demo", help="make and inspect synthetic files")
    demo.add_argument("-o", "--out", type=Path, required=True, help="new directory")
    args = parser.parse_args(argv)
    synthetic = args.command == "demo"

    try:
        if synthetic:
            args.out.mkdir(parents=True, exist_ok=False)
            report = scan(examples(args.out))
            report["synthetic"] = True
        else:
            report = scan(args.inputs, limit=args.limit)
            if args.out:
                args.out.mkdir(parents=True, exist_ok=False)
        if args.out:
            exports(report, args.out)
    except (ValueError, OSError, RuntimeError, OverflowError) as exc:
        print(f"cellclash: {exc}", file=sys.stderr)
        return 2

    for i, source in enumerate(report["files"], 1):
        print(f"[{i}] {source['file']!a}  DBU {source['dbu_um']:g} um")
    for pair in report["pairs"]:
        left, right = pair["files"]
        msg = pair.get("reason", "")
        if not msg:
            msg = " ".join(
                f"{row['layer']} XOR {row['xor_area2_dbu'] * report['files'][left]['dbu_um'] ** 2 / 2:g} um^2"
                for row in pair["layers"]
                if row["xor_nonempty"]
            )
        print(f"{left + 1} vs {right + 1}  {pair['name']!a}  {pair['state']}  {msg}".rstrip())
    print(f"{len(report['pairs'])} shared-name pairs. No substitution is certified.")
    if args.out:
        print(f"Report: {args.out / 'index.html'}")
    if synthetic:
        return 0
    states = {r["state"] for r in report["pairs"]}
    if "unresolved" in states:
        return 2
    return int(bool(states - {"same_records"}))
