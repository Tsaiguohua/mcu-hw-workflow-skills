#!/usr/bin/env python3
"""
Deterministic BOM verification script (Gate 2 & Gate 5) for sourcing-lock.csv.
Zero third-party dependencies (Python 3 standard library only).

Checks:
  - ERROR (exit 1): empty/missing BOM, 0 active non-DNP rows, missing/duplicate
    designator, missing footprint, missing/invalid LCSC code (^C\\d+$), Qty <= 0 or
    Qty != expanded designator count, capacitor derating violation.
  - CRITICAL_WARN (exit 1 under --strict, or --require-verified for unverified LCSC):
    capacitor missing voltage columns, missing LibraryType, LCSC part not marked
    SourceVerified=Yes (real JLCEDA library check still required).
  - WARN: duplicate passive values using multiple LCSC parts, >8 Extended parts, DNP notice.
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
    return raw.strip().lower() in {"1", "true", "yes", "y", "dnp", "是", "不贴", "已核实"}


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


def check_bom(
    csv_path: Path, strict: bool = False, require_verified: bool = False
) -> Tuple[List[str], List[str], List[str], Dict[str, object]]:
    errors: List[str] = []
    critical_warnings: List[str] = []
    warnings: List[str] = []

    if not csv_path.exists():
        errors.append(f"BOM file not found: {csv_path}")
        return errors, critical_warnings, warnings, {"passed": False}

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            errors.append("CSV file has no header row.")
            return errors, critical_warnings, warnings, {"passed": False}
        header_lower = {(h or "").strip().lower() for h in reader.fieldnames}
        rows = [normalize_row(r) for r in reader if any((v or "").strip() for v in r.values())]

    if not rows:
        errors.append("Non-empty check failed: CSV file contains 0 component rows.")
        return errors, critical_warnings, warnings, {"passed": False}

    has_verified_col = "sourceverified" in header_lower
    if not has_verified_col:
        msg = (
            "BOM has no 'SourceVerified' column: static check cannot confirm LCSC parts "
            "exist with real stock/footprint in JLCEDA Pro library."
        )
        if require_verified:
            errors.append(msg)
        else:
            critical_warnings.append(msg)

    seen_designators: Dict[str, int] = {}
    passive_part_map: Dict[Tuple[str, str, str], set] = defaultdict(set)
    extended_lcsc = set()
    basic_lcsc = set()
    dnp_rows = 0
    non_dnp_rows = 0
    verified_non_dnp_rows = 0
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
        verified = parse_bool(r.get("sourceverified", "")) if has_verified_col else False
        verify_src = r.get("verifysource", "")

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
                errors.append(
                    f"Line {idx} ({raw_des}): Qty={qty} does not match expanded designator count ({len(designators)})."
                )
            if not dnp:
                total_qty += qty

        if dnp:
            dnp_rows += 1
        else:
            non_dnp_rows += 1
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
                elif not lib_type:
                    critical_warnings.append(
                        f"Line {idx} ({raw_des}, {lcsc_up}): Missing LibraryType (Basic/Extended) — SMT cost & availability unverified."
                    )

                if has_verified_col:
                    if verified:
                        verified_non_dnp_rows += 1
                    else:
                        msg = (
                            f"Line {idx} ({raw_des}, {lcsc_up}): SourceVerified != Yes"
                            + (f" (VerifySource={verify_src})" if verify_src else "")
                            + " — must verify real footprint & live stock in JLCEDA library."
                        )
                        if require_verified:
                            errors.append(msg)
                        else:
                            critical_warnings.append(msg)

                first_prefix = designators[0][0].upper()
                if first_prefix in PASSIVE_PREFIXES and value and pkg:
                    passive_part_map[(first_prefix, value.lower(), pkg.lower())].add(lcsc_up)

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
                critical_warnings.append(
                    f"Line {idx} ({raw_des}): Capacitor missing MaxWorkVoltageV or RatedVoltageV; voltage derating not verified."
                )

    if non_dnp_rows == 0:
        errors.append("Non-empty check failed: 0 active (non-DNP) component rows in BOM.")

    for (prefix, val, pkg), lcscs in sorted(passive_part_map.items()):
        if len(lcscs) > 1:
            warnings.append(
                f"Passive consolidation: {prefix} value='{val}' package='{pkg}' uses multiple LCSC parts {sorted(lcscs)} (extra SMT feeder cost)."
            )

    if len(extended_lcsc) > 8:
        warnings.append(
            f"SMT cost warning: {len(extended_lcsc)} distinct Extended library parts used ({sorted(extended_lcsc)}). Consider consolidating to Basic parts."
        )

    if dnp_rows > 0:
        warnings.append(f"BOM contains {dnp_rows} DNP row(s); confirm DNP markings match EasyEDA properties before SMT.")

    passed = len(errors) == 0 and (not strict or len(critical_warnings) == 0)

    summary = {
        "rows": len(rows),
        "non_dnp_rows": non_dnp_rows,
        "verified_non_dnp_rows": verified_non_dnp_rows,
        "unique_designators": len(seen_designators),
        "non_dnp_qty": total_qty,
        "dnp_rows": dnp_rows,
        "basic_unique_parts": len(basic_lcsc),
        "extended_unique_parts": len(extended_lcsc),
        "error_count": len(errors),
        "critical_warning_count": len(critical_warnings),
        "warning_count": len(warnings),
        "strict_mode": strict,
        "require_verified_mode": require_verified,
        "passed": passed,
    }
    return errors, critical_warnings, warnings, summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify sourcing-lock.csv for Gate 2 / Gate 5 (zero dependencies)."
    )
    parser.add_argument("bom_csv", help="Path to sourcing-lock.csv")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat CRITICAL_WARN items as blocking failures (exit 1).",
    )
    parser.add_argument(
        "--require-verified",
        action="store_true",
        help="Fail unless SourceVerified=Yes for every non-DNP component row.",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    errors, critical_warnings, warnings, summary = check_bom(
        Path(args.bom_csv), strict=args.strict, require_verified=args.require_verified
    )

    if args.json:
        print(
            json.dumps(
                {
                    "summary": summary,
                    "errors": errors,
                    "critical_warnings": critical_warnings,
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("=== BOM Check Summary (check_bom.py) ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        if errors:
            print("\n[ERRORS - Blocking]")
            for e in errors:
                print(f"  - {e}")
        if critical_warnings:
            print("\n[CRITICAL_WARN - Must document waiver & engineer sign-off before release]")
            for cw in critical_warnings:
                print(f"  - {cw}")
        if warnings:
            print("\n[WARNINGS - Advisory]")
            for w in warnings:
                print(f"  - {w}")
        print("\nNOTE: Script checks format/derating/consistency only; LCSC existence & stock MUST be verified in JLCEDA library.")
        print("RESULT:", "PASS" if summary.get("passed") else "FAIL")

    return 0 if summary.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
