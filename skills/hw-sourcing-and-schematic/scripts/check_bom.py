#!/usr/bin/env python3
"""
Deterministic BOM verification script (Gate 2 & Gate 5) for sourcing-lock.csv.
Zero third-party dependencies (Python 3 standard library only).

Expected CSV columns (case-insensitive, extra columns allowed):
  Designator, Value, MPN, Package, LCSC, LibraryType, Qty,
  MaxWorkVoltageV, RatedVoltageV, DNP, Notes
"""

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple


LCSC_PATTERN = re.compile(r"^C\d+$", re.IGNORECASE)
CAP_HINT_PATTERN = re.compile(r"(pf|nf|uf|µf|μf|mlcc|cap|电容)", re.IGNORECASE)
PASSIVE_PREFIXES = ("R", "C", "L")


def split_designators(raw: str) -> List[str]:
    if not raw:
        return []
    parts = re.split(r"[\s,;]+", raw.strip())
    return [p.strip() for p in parts if p.strip()]


def parse_bool(raw: str) -> bool:
    if not raw:
        return False
    return raw.strip().lower() in {"1", "true", "yes", "y", "dnp", "是", "不贴"}


def parse_float(raw: str):
    if raw is None:
        return None
    s = raw.strip().rstrip("Vv")
    if not s or s in {"-", "N/A", "NA", "null"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_int(raw: str):
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def is_capacitor(designators: List[str], value: str, mpn: str, notes: str) -> bool:
    if any(re.match(r"^C\d+$", d, re.IGNORECASE) for d in designators):
        return True
    combined = f"{value} {mpn} {notes}"
    return bool(CAP_HINT_PATTERN.search(combined))


def normalize_row(row: Dict[str, str]) -> Dict[str, str]:
    return {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}


def check_bom(csv_path: Path) -> Tuple[List[str], List[str], Dict[str, object]]:
    errors: List[str] = []
    warnings: List[str] = []

    if not csv_path.exists():
        errors.append(f"BOM file not found: {csv_path}")
        return errors, warnings, {}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            errors.append("CSV file has no header row.")
            return errors, warnings, {}
        rows = [normalize_row(r) for r in reader]

    if not rows:
        errors.append("CSV file contains 0 component rows.")
        return errors, warnings, {}

    seen_designators: Dict[str, int] = {}
    passive_part_map: Dict[Tuple[str, str], set] = defaultdict(set)
    extended_lcsc = set()
    basic_lcsc = set()
    dnp_count = 0
    total_qty = 0

    for idx, r in enumerate(rows, start=2):
        raw_des = r.get("designator", "")
        designators = split_designators(raw_des)
        value = r.get("value", "")
        mpn = r.get("mpn", "")
        pkg = r.get("package", "")
        lcsc = r.get("lcsc", "")
        lib_type = r.get("librarytype", "")
        qty_raw = r.get("qty", "")
        max_v = parse_float(r.get("maxworkvoltagev", ""))
        rated_v = parse_float(r.get("ratedvoltagev", ""))
        dnp = parse_bool(r.get("dnp", ""))
        notes = r.get("notes", "")

        if not designators:
            errors.append(f"Line {idx}: Missing Designator.")
            continue

        for d in designators:
            d_up = d.upper()
            if d_up in seen_designators:
                errors.append(
                    f"Line {idx}: Duplicate designator '{d}' (previously seen on line {seen_designators[d_up]})."
                )
            else:
                seen_designators[d_up] = idx

        if not value and not mpn:
            errors.append(f"Line {idx} ({raw_des}): Both Value and MPN are empty.")

        if not pkg:
            errors.append(f"Line {idx} ({raw_des}): Missing PCB Package/Footprint.")

        qty = parse_int(qty_raw)
        if qty is None or qty <= 0:
            errors.append(f"Line {idx} ({raw_des}): Invalid Qty '{qty_raw}' (must be >= 1).")
        else:
            if qty != len(designators):
                warnings.append(
                    f"Line {idx} ({raw_des}): Qty={qty} does not match designator count ({len(designators)})."
                )
            if not dnp:
                total_qty += qty

        if dnp:
            dnp_count += 1
        else:
            if not lcsc:
                errors.append(f"Line {idx} ({raw_des}): Missing LCSC part number (e.g. C14663) for non-DNP part.")
            elif not LCSC_PATTERN.match(lcsc):
                errors.append(
                    f"Line {idx} ({raw_des}): Invalid LCSC part number '{lcsc}' (must match ^C\\d+$)."
                )
            else:
                lcsc_up = lcsc.upper()
                lt = lib_type.lower()
                if "ext" in lt or "扩展" in lt:
                    extended_lcsc.add(lcsc_up)
                elif "bas" in lt or "基础" in lt:
                    basic_lcsc.add(lcsc_up)

                # Track same passive value/package using multiple LCSC parts (wasted SMT feeder fees)
                first_prefix = designators[0][0].upper()
                if first_prefix in PASSIVE_PREFIXES and value and pkg:
                    passive_part_map[(first_prefix, value.lower(), pkg.lower())].add(lcsc_up)

        # Capacitor voltage derating check
        if is_capacitor(designators, value, mpn, notes):
            if max_v is not None and rated_v is not None:
                if rated_v < 1.5 * max_v:
                    errors.append(
                        f"Line {idx} ({raw_des}): Capacitor voltage derating failed: RatedVoltageV={rated_v}V < 1.5 * MaxWorkVoltageV={max_v}V."
                    )
                if max_v >= 4.5 and rated_v <= 6.3:
                    errors.append(
                        f"Line {idx} ({raw_des}): 6.3V (or lower) MLCC forbidden on >=4.5V rail (MaxWorkVoltageV={max_v}V)."
                    )
            elif not dnp and (max_v is None or rated_v is None):
                warnings.append(
                    f"Line {idx} ({raw_des}): Capacitor missing MaxWorkVoltageV or RatedVoltageV; derating cannot be auto-verified."
                )

    for (prefix, val, pkg), lcscs in sorted(passive_part_map.items()):
        if len(lcscs) > 1:
            warnings.append(
                f"Passive consolidation: {prefix} value='{val}' package='{pkg}' uses multiple LCSC parts {sorted(lcscs)} (extra SMT feeder cost)."
            )

    if len(extended_lcsc) > 8:
        warnings.append(
            f"SMT cost warning: {len(extended_lcsc)} distinct Extended library parts used ({sorted(extended_lcsc)}). Consider consolidating to Basic parts."
        )

    summary = {
        "rows": len(rows),
        "unique_designators": len(seen_designators),
        "non_dnp_qty": total_qty,
        "dnp_rows": dnp_count,
        "basic_unique_parts": len(basic_lcsc),
        "extended_unique_parts": len(extended_lcsc),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "passed": len(errors) == 0,
    }
    return errors, warnings, summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify sourcing-lock.csv for Gate 2 / Gate 5 (zero dependencies)."
    )
    parser.add_argument("bom_csv", help="Path to sourcing-lock.csv")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    errors, warnings, summary = check_bom(Path(args.bom_csv))

    if args.json:
        print(json.dumps({"summary": summary, "errors": errors, "warnings": warnings}, ensure_ascii=False, indent=2))
    else:
        print("=== BOM Check Summary (check_bom.py) ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        if errors:
            print("\n[ERRORS]")
            for e in errors:
                print(f"  - {e}")
        if warnings:
            print("\n[WARNINGS]")
            for w in warnings:
                print(f"  - {w}")
        print("\nRESULT:", "PASS" if summary.get("passed") else "FAIL")

    return 0 if summary.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
