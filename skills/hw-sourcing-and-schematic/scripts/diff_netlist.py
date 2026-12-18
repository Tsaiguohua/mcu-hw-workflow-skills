#!/usr/bin/env python3
"""
Deterministic pin-by-pin netlist verification script (Gate 3).
Zero third-party dependencies (Python 3 standard library only).

Compares frozen Gate 1 pinout (`pinout-lock.csv`) against an exported netlist
(CSV `Ref,Pin,Net`, JSON list/map, or simple `NET: REF.PIN ...` text netlist).
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Dict, Set, Tuple


def norm_token(s: str) -> str:
    return (s or "").strip().upper()


def is_ignored_net(net: str, ignore_prefixes: Tuple[str, ...]) -> bool:
    if not net:
        return True
    n = norm_token(net)
    if n in {"", "NC", "N/C", "NO_CONNECT", "UNCONNECTED", "NONE"}:
        return True
    return any(n.startswith(p) for p in ignore_prefixes)


def load_csv_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    pinmap: Dict[Tuple[str, str], str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {path}")
        for idx, raw_row in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
            ref = norm_token(row.get("ref") or row.get("designator") or row.get("component") or "")
            pin = norm_token(row.get("pin") or row.get("pinnumber") or row.get("pad") or "")
            net = norm_token(row.get("net") or row.get("netname") or row.get("signal") or "")
            if not ref or not pin:
                raise ValueError(f"{path}:{idx}: Missing Ref or Pin column value.")
            key = (ref, pin)
            if key in pinmap and pinmap[key] != net:
                raise ValueError(
                    f"{path}:{idx}: Conflicting net for {ref}.{pin}: '{pinmap[key]}' vs '{net}'."
                )
            pinmap[key] = net
    return pinmap


def load_json_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    pinmap: Dict[Tuple[str, str], str] = {}

    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            low = {str(k).lower(): str(v) for k, v in item.items()}
            ref = norm_token(low.get("ref") or low.get("designator") or "")
            pin = norm_token(low.get("pin") or low.get("pad") or "")
            net = norm_token(low.get("net") or low.get("netname") or "")
            if ref and pin:
                pinmap[(ref, pin)] = net
        return pinmap

    if isinstance(data, dict):
        nets_obj = data.get("nets") if isinstance(data.get("nets"), dict) else data
        for net_name, endpoints in nets_obj.items():
            net_up = norm_token(str(net_name))
            if isinstance(endpoints, list):
                for ep in endpoints:
                    if isinstance(ep, str) and "." in ep:
                        ref, pin = ep.split(".", 1)
                        pinmap[(norm_token(ref), norm_token(pin))] = net_up
                    elif isinstance(ep, dict):
                        low = {str(k).lower(): str(v) for k, v in ep.items()}
                        ref = norm_token(low.get("ref") or low.get("designator") or "")
                        pin = norm_token(low.get("pin") or low.get("pad") or "")
                        if ref and pin:
                            pinmap[(ref, pin)] = net_up
        return pinmap

    raise ValueError(f"Unsupported JSON netlist format in {path}")


def load_text_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    """Parse simple `NET_NAME: U1.1 R1.2` or `(net (name X) (node (ref U1) (pin 1)))` text."""
    text = path.read_text(encoding="utf-8-sig")
    pinmap: Dict[Tuple[str, str], str] = {}

    # Try KiCad S-expression style snippets first if present
    if "(net " in text and "(node " in text:
        net_blocks = re.split(r"\(net\s+\(code\s+[^)]+\)\s+\(name\s+\"?([^\"\)]+)\"?", text)
        if len(net_blocks) > 1:
            for i in range(1, len(net_blocks), 2):
                net_name = norm_token(net_blocks[i])
                block = net_blocks[i + 1]
                for m in re.finditer(r"\(node\s+\(ref\s+\"?([^\s\"\)]+)\"?\)\s+\(pin\s+\"?([^\s\"\)]+)\"?", block):
                    pinmap[(norm_token(m.group(1)), norm_token(m.group(2)))] = net_name
            if pinmap:
                return pinmap

    # Fallback: `NET: U1.1, R1.2` per line
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        net_part, rhs = line.split(":", 1)
        net_name = norm_token(net_part)
        for tok in re.split(r"[\s,;]+", rhs.strip()):
            if "." in tok:
                ref, pin = tok.split(".", 1)
                if ref and pin:
                    pinmap[(norm_token(ref), norm_token(pin))] = net_name
    return pinmap


def load_actual(path: Path) -> Dict[Tuple[str, str], str]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return load_csv_pinmap(path)
    if suffix == ".json":
        return load_json_pinmap(path)
    return load_text_pinmap(path)


def diff_pinmaps(
    expected: Dict[Tuple[str, str], str],
    actual: Dict[Tuple[str, str], str],
    ignore_prefixes: Tuple[str, ...],
    strict_extra: bool,
):
    missing = []
    mismatch = []
    extra = []
    matched = 0

    exp_active = {k: v for k, v in expected.items() if not is_ignored_net(v, ignore_prefixes)}
    act_active = {k: v for k, v in actual.items() if not is_ignored_net(v, ignore_prefixes)}

    for key in sorted(exp_active):
        exp_net = exp_active[key]
        if key not in act_active:
            missing.append({"ref": key[0], "pin": key[1], "expected_net": exp_net})
        elif act_active[key] != exp_net:
            mismatch.append(
                {
                    "ref": key[0],
                    "pin": key[1],
                    "expected_net": exp_net,
                    "actual_net": act_active[key],
                }
            )
        else:
            matched += 1

    # Check if expected explicitly marked NC, but actual connected it
    exp_nc = {k for k, v in expected.items() if is_ignored_net(v, ignore_prefixes)}
    for key in sorted(act_active):
        if key in exp_nc:
            mismatch.append(
                {
                    "ref": key[0],
                    "pin": key[1],
                    "expected_net": "NC/UNCONNECTED",
                    "actual_net": act_active[key],
                }
            )
        elif key not in exp_active:
            extra.append({"ref": key[0], "pin": key[1], "actual_net": act_active[key]})

    failed = bool(missing or mismatch or (strict_extra and extra))
    total_checked = len(exp_active)
    match_rate = round((matched / total_checked) * 100, 2) if total_checked else 100.0

    summary = {
        "expected_connected_pins": total_checked,
        "actual_connected_pins": len(act_active),
        "matched_pins": matched,
        "match_rate_pct": match_rate,
        "missing_count": len(missing),
        "mismatch_count": len(mismatch),
        "extra_count": len(extra),
        "passed": not failed,
    }
    return summary, missing, mismatch, extra


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Diff Gate 1 frozen pinout-lock.csv against exported netlist (Gate 3)."
    )
    parser.add_argument("--expected", required=True, help="Path to pinout-lock.csv (Ref,Pin,Net)")
    parser.add_argument("--actual", required=True, help="Path to exported netlist (.csv/.json/.net/.txt)")
    parser.add_argument(
        "--ignore-nets",
        default="NC,UNCONNECTED",
        help="Comma-separated net prefixes treated as unconnected (default: NC,UNCONNECTED)",
    )
    parser.add_argument(
        "--strict-extra",
        action="store_true",
        help="Fail if actual netlist contains connected pins absent from pinout-lock.csv",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    ignore_prefixes = tuple(norm_token(x) for x in args.ignore_nets.split(",") if x.strip())

    try:
        expected_map = load_csv_pinmap(Path(args.expected))
        actual_map = load_actual(Path(args.actual))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    summary, missing, mismatch, extra = diff_pinmaps(
        expected_map, actual_map, ignore_prefixes, args.strict_extra
    )

    if args.json:
        print(
            json.dumps(
                {
                    "summary": summary,
                    "missing": missing,
                    "mismatch": mismatch,
                    "extra": extra,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("=== Netlist Diff Summary (diff_netlist.py) ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        if missing:
            print("\n[MISSING - In pinout-lock.csv but missing/unconnected in actual]")
            for m in missing:
                print(f"  - {m['ref']}.{m['pin']} expected '{m['expected_net']}'")
        if mismatch:
            print("\n[MISMATCH - Wrong net connected]")
            for m in mismatch:
                print(f"  - {m['ref']}.{m['pin']} expected '{m['expected_net']}' != actual '{m['actual_net']}'")
        if extra:
            print("\n[EXTRA - Connected in actual but not listed in pinout-lock.csv]")
            for e in extra:
                print(f"  - {e['ref']}.{e['pin']} actual '{e['actual_net']}'")
        print("\nRESULT:", "PASS" if summary["passed"] else "FAIL")

    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
