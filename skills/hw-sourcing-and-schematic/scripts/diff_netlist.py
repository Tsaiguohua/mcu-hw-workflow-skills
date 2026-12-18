#!/usr/bin/env python3
"""
Deterministic pin-by-pin netlist verification script (Gate 3).
Zero third-party dependencies (Python 3 standard library only).

Supported actual netlist formats:
  1. CSV (`Ref,Pin,Net`)
  2. JSON (flat list, {"nets": {"NET": [...]}}, or EasyEDA nested JSON:
     {"ok": true, "value": {"nets": [{"net": "+3V3", "pins": [{"designator": "U1", "pinNumber": "1"}]}]}})
  3. Protel2 text netlist (`[ ... ]` component blocks + `( NET_NAME ... U1-1 ... )` net blocks)
  4. KiCad S-expression netlist (`(net (code ...) (name ...) (node (ref ...) (pin ...)))`)
  5. Simple `NET_NAME: U1.1 R1.2` or `NET_NAME: U1-1 R1-2` text
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


def norm_token(s: str) -> str:
    return (s or "").strip().upper()


def is_ignored_net(net: str, ignore_prefixes: Tuple[str, ...]) -> bool:
    if not net:
        return True
    n = norm_token(net)
    if n in {"", "NC", "N/C", "NO_CONNECT", "UNCONNECTED", "NONE"}:
        return True
    return any(n.startswith(p) for p in ignore_prefixes)


def split_designators(raw: str) -> List[str]:
    if not raw:
        return []
    return [p.strip().upper() for p in re.split(r"[\s,;]+", raw.strip()) if p.strip()]


def parse_bool(raw: str) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "y", "dnp", "是", "不贴"}


def split_endpoint_str(tok: str) -> Optional[Tuple[str, str]]:
    t = (tok or "").strip().strip('"').strip("'")
    if not t:
        return None
    if "." in t:
        ref, pin = t.split(".", 1)
        if ref and pin:
            return norm_token(ref), norm_token(pin)
    if "-" in t:
        # Split on the rightmost '-' so refs like CN_1-A5 or U1-PA9 parse cleanly
        ref, pin = t.rsplit("-", 1)
        if ref and pin:
            return norm_token(ref), norm_token(pin)
    return None


def load_bom_active_refs(bom_path: Path) -> Set[str]:
    refs: Set[str] = set()
    with bom_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in BOM {bom_path}")
        for raw_row in reader:
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
            if not any(row.values()):
                continue
            if parse_bool(row.get("dnp", "")):
                continue
            for ref in split_designators(row.get("designator", "")):
                refs.add(ref)
    return refs


def load_csv_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    pinmap: Dict[Tuple[str, str], str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {path}")
        for idx, raw_row in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
            if not any(row.values()):
                continue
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


def _extract_ref_pin_from_dict(obj: dict) -> Optional[Tuple[str, str]]:
    low = {str(k).strip().lower(): v for k, v in obj.items()}
    ref = norm_token(
        str(
            low.get("designator")
            or low.get("ref")
            or low.get("componentdesignator")
            or low.get("component")
            or ""
        )
    )
    pin = norm_token(
        str(
            low.get("pinnumber")
            or low.get("pin")
            or low.get("number")
            or low.get("pad")
            or ""
        )
    )
    if ref and pin:
        return ref, pin
    return None


def _unwrap_json_payload(data):
    cur = data
    for _ in range(5):
        if isinstance(cur, dict):
            if "nets" in cur:
                return cur["nets"]
            if "value" in cur and isinstance(cur["value"], (dict, list)):
                cur = cur["value"]
                continue
            if "data" in cur and isinstance(cur["data"], (dict, list)):
                cur = cur["data"]
                continue
            if "result" in cur and isinstance(cur["result"], (dict, list)):
                cur = cur["result"]
                continue
        break
    return cur


def load_json_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    payload = _unwrap_json_payload(raw)
    pinmap: Dict[Tuple[str, str], str] = {}

    if isinstance(payload, list):
        for item in payload:
            if not isinstance(item, dict):
                continue
            low = {str(k).strip().lower(): v for k, v in item.items()}
            # Case A: nested net object {"net": "+3V3", "pins": [...]}
            pins_list = (
                low.get("pins")
                if isinstance(low.get("pins"), list)
                else low.get("nodes")
                if isinstance(low.get("nodes"), list)
                else low.get("endpoints")
                if isinstance(low.get("endpoints"), list)
                else low.get("items")
                if isinstance(low.get("items"), list)
                else None
            )
            if pins_list is not None:
                net_name = norm_token(
                    str(
                        low.get("net")
                        or low.get("netname")
                        or low.get("name")
                        or low.get("signal")
                        or ""
                    )
                )
                for ep in pins_list:
                    if isinstance(ep, str):
                        parsed = split_endpoint_str(ep)
                        if parsed:
                            pinmap[parsed] = net_name
                    elif isinstance(ep, dict):
                        parsed = _extract_ref_pin_from_dict(ep)
                        if parsed:
                            pinmap[parsed] = net_name
                continue

            # Case B: flat pin row {"ref": "U1", "pin": "1", "net": "+3V3"}
            parsed = _extract_ref_pin_from_dict(item)
            net_name = norm_token(
                str(
                    low.get("net")
                    or low.get("netname")
                    or low.get("name")
                    or low.get("signal")
                    or ""
                )
            )
            if parsed:
                pinmap[parsed] = net_name
        return pinmap

    if isinstance(payload, dict):
        for net_name, endpoints in payload.items():
            net_up = norm_token(str(net_name))
            if isinstance(endpoints, list):
                for ep in endpoints:
                    if isinstance(ep, str):
                        parsed = split_endpoint_str(ep)
                        if parsed:
                            pinmap[parsed] = net_up
                    elif isinstance(ep, dict):
                        parsed = _extract_ref_pin_from_dict(ep)
                        if parsed:
                            pinmap[parsed] = net_up
        return pinmap

    raise ValueError(f"Unsupported JSON netlist format in {path}")


def _parse_protel2_pinmap(text: str) -> Dict[Tuple[str, str], str]:
    """
    Parse Protel2 / EasyEDA Pro Protel netlist:
      [ ... component block ... ]   <- ignored safely
      (
      NET_NAME
      U1-1
      R1-2
      )
    """
    pinmap: Dict[Tuple[str, str], str] = {}
    in_comp = False
    in_net = False
    current_net: Optional[str] = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if in_comp:
            if line == "]" or line.endswith("]"):
                in_comp = False
            continue

        if not in_net:
            if line.startswith("["):
                if not (len(line) > 1 and line.endswith("]")):
                    in_comp = True
                continue
            if line.startswith("("):
                in_net = True
                current_net = None
                rest = line[1:].strip()
                if rest:
                    if rest.endswith(")"):
                        rest = rest[:-1].strip()
                        tokens = rest.split()
                        if tokens:
                            current_net = norm_token(tokens[0])
                            for tok in tokens[1:]:
                                parsed = split_endpoint_str(tok)
                                if parsed:
                                    pinmap[parsed] = current_net
                        in_net = False
                        current_net = None
                    else:
                        tokens = rest.split()
                        if tokens:
                            current_net = norm_token(tokens[0])
                            for tok in tokens[1:]:
                                parsed = split_endpoint_str(tok)
                                if parsed:
                                    pinmap[parsed] = current_net
                continue
        else:
            closing = line.endswith(")")
            body = line[:-1].strip() if closing else line
            if body:
                if current_net is None:
                    tokens = body.split()
                    current_net = norm_token(tokens[0])
                    for tok in tokens[1:]:
                        parsed = split_endpoint_str(tok)
                        if parsed:
                            pinmap[parsed] = current_net
                else:
                    # First whitespace token in Protel2 net entry is Ref-Pin (remaining text if any is comment/pin name)
                    first_tok = body.split()[0]
                    parsed = split_endpoint_str(first_tok)
                    if parsed:
                        pinmap[parsed] = current_net
            if closing:
                in_net = False
                current_net = None

    return pinmap


def load_text_pinmap(path: Path) -> Dict[Tuple[str, str], str]:
    """Parse KiCad S-expression, Protel2 netlist, or `NET: REF.PIN` text."""
    text = path.read_text(encoding="utf-8-sig")
    pinmap: Dict[Tuple[str, str], str] = {}

    # 1. KiCad S-expression style
    if "(net " in text and "(node " in text:
        net_blocks = re.split(r"\(net\s+\(code\s+[^)]+\)\s+\(name\s+\"?([^\"\)]+)\"?", text)
        if len(net_blocks) > 1:
            for i in range(1, len(net_blocks), 2):
                net_name = norm_token(net_blocks[i])
                block = net_blocks[i + 1]
                for m in re.finditer(
                    r"\(node\s+\(ref\s+\"?([^\s\"\)]+)\"?\)\s+\(pin\s+\"?([^\s\"\)]+)\"?", block
                ):
                    pinmap[(norm_token(m.group(1)), norm_token(m.group(2)))] = net_name
            if pinmap:
                return pinmap

    # 2. Protel2 / EasyEDA Pro Protel netlist
    if re.search(r"(?m)^\s*[\[\(]", text):
        protel_map = _parse_protel2_pinmap(text)
        if protel_map:
            return protel_map

    # 3. Fallback: `NET: U1.1, R1.2` or `NET: U1-1, R1-2` per line
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        net_part, rhs = line.split(":", 1)
        net_name = norm_token(net_part)
        for tok in re.split(r"[\s,;]+", rhs.strip()):
            parsed = split_endpoint_str(tok)
            if parsed:
                pinmap[parsed] = net_name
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
    min_coverage: float,
    strict_warnings: bool,
    bom_refs: Optional[Set[str]] = None,
):
    errors = []
    critical_warnings = []
    missing = []
    mismatch = []
    extra = []
    matched = 0

    exp_active = {k: v for k, v in expected.items() if not is_ignored_net(v, ignore_prefixes)}
    act_active = {k: v for k, v in actual.items() if not is_ignored_net(v, ignore_prefixes)}

    if not exp_active:
        errors.append("Non-empty check failed: expected pinout-lock.csv contains 0 active connected pins.")
    if not act_active:
        errors.append("Non-empty check failed: actual netlist parsed to 0 active connected pins (check export format).")

    exp_refs = {k[0] for k in exp_active}
    act_refs = {k[0] for k in act_active}
    missing_refs = sorted(exp_refs - act_refs)
    if missing_refs:
        errors.append(f"Missing component(s) completely absent from actual netlist: {missing_refs}")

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

    actual_coverage_pct = round((matched / len(act_active)) * 100, 2) if act_active else 0.0
    if act_active and min_coverage > 0 and actual_coverage_pct < min_coverage:
        errors.append(
            f"Coverage check failed: expected pinout covers only {actual_coverage_pct}% of actual netlist pins (< min {min_coverage}%)."
        )
    elif act_active and actual_coverage_pct < 30.0:
        critical_warnings.append(
            f"Low pin coverage: expected pinout covers only {actual_coverage_pct}% ({matched}/{len(act_active)}) of actual netlist pins. Ensure unverified pins were intentionally left out."
        )

    if bom_refs is not None:
        if not bom_refs:
            errors.append("Non-empty check failed: BOM contains 0 active (non-DNP) designators.")
        else:
            bom_missing_in_netlist = sorted(bom_refs - act_refs)
            netlist_missing_in_bom = sorted(act_refs - bom_refs)
            if bom_missing_in_netlist:
                errors.append(
                    f"BOM vs Netlist coverage failed: active BOM part(s) missing from netlist: {bom_missing_in_netlist}"
                )
            if netlist_missing_in_bom:
                critical_warnings.append(
                    f"Netlist contains part(s) absent from active BOM: {netlist_missing_in_bom} (verify if DNP or omitted from sourcing-lock.csv)."
                )

    total_checked = len(exp_active)
    match_rate = round((matched / total_checked) * 100, 2) if total_checked else 0.0

    failed = bool(
        errors
        or missing
        or mismatch
        or (strict_extra and extra)
        or (strict_warnings and critical_warnings)
    )

    summary = {
        "expected_connected_pins": total_checked,
        "actual_connected_pins": len(act_active),
        "matched_pins": matched,
        "expected_match_rate_pct": match_rate,
        "actual_pin_coverage_pct": actual_coverage_pct,
        "missing_count": len(missing),
        "mismatch_count": len(mismatch),
        "extra_count": len(extra),
        "missing_refs_count": len(missing_refs),
        "bom_checked": bom_refs is not None,
        "error_count": len(errors),
        "critical_warning_count": len(critical_warnings),
        "passed": not failed,
    }
    return summary, errors, critical_warnings, missing, mismatch, extra


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Diff Gate 1 frozen pinout-lock.csv against exported netlist (Gate 3)."
    )
    parser.add_argument("--expected", required=True, help="Path to pinout-lock.csv (Ref,Pin,Net)")
    parser.add_argument(
        "--actual",
        required=True,
        help="Path to exported netlist (.csv/.json/Protel2 .net/.txt)",
    )
    parser.add_argument(
        "--bom",
        default="",
        help="Optional path to sourcing-lock.csv for component coverage cross-check",
    )
    parser.add_argument(
        "--min-coverage",
        type=float,
        default=0.0,
        help="Minimum required percentage of actual netlist pins covered by expected pinout (0-100).",
    )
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
    parser.add_argument(
        "--strict-warnings",
        action="store_true",
        help="Treat CRITICAL_WARN items as blocking failures (exit 1).",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    ignore_prefixes = tuple(norm_token(x) for x in args.ignore_nets.split(",") if x.strip())

    try:
        expected_map = load_csv_pinmap(Path(args.expected))
        actual_map = load_actual(Path(args.actual))
        bom_refs = load_bom_active_refs(Path(args.bom)) if args.bom else None
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    summary, errors, critical_warnings, missing, mismatch, extra = diff_pinmaps(
        expected_map,
        actual_map,
        ignore_prefixes,
        args.strict_extra,
        args.min_coverage,
        args.strict_warnings,
        bom_refs=bom_refs,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "summary": summary,
                    "errors": errors,
                    "critical_warnings": critical_warnings,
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
        if errors:
            print("\n[ERRORS - Blocking]")
            for e in errors:
                print(f"  - {e}")
        if critical_warnings:
            print("\n[CRITICAL_WARN - Must confirm coverage before release]")
            for cw in critical_warnings:
                print(f"  - {cw}")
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
