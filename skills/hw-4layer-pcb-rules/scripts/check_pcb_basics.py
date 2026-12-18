#!/usr/bin/env python3
"""
High-ROI deterministic PCB quantitative check script (Gate 4).
Zero third-party dependencies (Python 3 standard library only).

Checks ONLY the two metrics that yield accurate, low-noise results from coordinates:
  1. Decoupling / VCAP capacitor distance to target MCU power pin (<= 3.0mm; VCAP <= 2.5mm)
  2. Power rail via parallel current-carrying capacity (catches single-via bottlenecks)
"""

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple


SCHEMA_EXAMPLE = {
    "decoupling_checks": [
        {
            "cap_ref": "C1",
            "cap_value": "100nF",
            "cap_x_mm": 42.0,
            "cap_y_mm": 30.5,
            "target_ref": "U1",
            "target_pin": "VDD_1",
            "target_x_mm": 43.2,
            "target_y_mm": 31.8,
            "max_distance_mm": 3.0,
            "notes": "MCU VDD decoupling",
        },
        {
            "cap_ref": "C2",
            "cap_value": "2.2uF",
            "cap_x_mm": 51.0,
            "cap_y_mm": 30.2,
            "target_ref": "U1",
            "target_pin": "VCAP_1",
            "target_x_mm": 52.0,
            "target_y_mm": 31.5,
            "notes": "F407 VCAP_1",
        },
    ],
    "power_rails": [
        {
            "net": "+3V3",
            "peak_current_a": 1.2,
            "vias": [
                {"drill_mm": 0.3, "count": 3}
            ],
        },
        {
            "net": "+5V",
            "peak_current_a": 1.8,
            "vias": [
                {"x_mm": 12.0, "y_mm": 15.0, "drill_mm": 0.3},
                {"x_mm": 13.0, "y_mm": 15.0, "drill_mm": 0.3},
                {"x_mm": 14.0, "y_mm": 15.0, "drill_mm": 0.3},
            ],
        },
    ],
}


def conservative_via_amp(drill_mm: float) -> float:
    """Conservative DC ampacity per plated through-hole via (1oz outer copper)."""
    if drill_mm < 0.20:
        return 0.35
    if drill_mm < 0.30:
        return 0.50
    if drill_mm < 0.40:
        return 0.70
    if drill_mm < 0.50:
        return 0.90
    return 1.20


def check_pcb_basics(
    data: Dict[str, object], strict: bool = False
) -> Tuple[List[str], List[str], List[str], Dict[str, object]]:
    errors: List[str] = []
    critical_warnings: List[str] = []
    warnings: List[str] = []

    decoupling = data.get("decoupling_checks") or []
    rails = data.get("power_rails") or []

    if not isinstance(decoupling, list) or not isinstance(rails, list):
        errors.append("Invalid JSON schema: 'decoupling_checks' and 'power_rails' must be lists.")
        return errors, critical_warnings, warnings, {"passed": False}

    if len(decoupling) == 0 and len(rails) == 0:
        errors.append("Non-empty check failed: both 'decoupling_checks' and 'power_rails' are empty.")
        return errors, critical_warnings, warnings, {"passed": False}

    decoupling_results = []
    for idx, item in enumerate(decoupling, start=1):
        if not isinstance(item, dict):
            errors.append(f"decoupling_checks[{idx}]: item must be an object.")
            continue
        cap_ref = str(item.get("cap_ref") or f"CAP#{idx}").strip()
        cap_val = str(item.get("cap_value") or "").strip()
        target_ref = str(item.get("target_ref") or "MCU").strip()
        target_pin = str(item.get("target_pin") or "").strip()
        notes = str(item.get("notes") or "").strip()

        try:
            dx = float(item["cap_x_mm"]) - float(item["target_x_mm"])
            dy = float(item["cap_y_mm"]) - float(item["target_y_mm"])
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"decoupling_checks[{idx}] ({cap_ref}): invalid/missing coordinates ({exc}).")
            continue

        dist = round(math.hypot(dx, dy), 3)
        is_vcap = "VCAP" in target_pin.upper() or "VCAP" in notes.upper()
        default_limit = 2.5 if is_vcap else 3.0
        max_dist = float(item.get("max_distance_mm") or default_limit)

        status = "PASS"
        if dist > max_dist:
            status = "ERROR"
            errors.append(
                f"Decoupling distance exceeded: {cap_ref} ({cap_val}) -> {target_ref}.{target_pin} = {dist} mm > limit {max_dist} mm."
            )
        elif dist > 0.85 * max_dist:
            status = "WARN"
            warnings.append(
                f"Decoupling distance near limit: {cap_ref} ({cap_val}) -> {target_ref}.{target_pin} = {dist} mm (limit {max_dist} mm)."
            )

        decoupling_results.append(
            {
                "cap_ref": cap_ref,
                "target": f"{target_ref}.{target_pin}",
                "distance_mm": dist,
                "limit_mm": max_dist,
                "status": status,
            }
        )

    rail_results = []
    for idx, rail in enumerate(rails, start=1):
        if not isinstance(rail, dict):
            errors.append(f"power_rails[{idx}]: item must be an object.")
            continue
        net = str(rail.get("net") or f"RAIL#{idx}").strip()
        try:
            peak_a = float(rail["peak_current_a"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"power_rails[{idx}] ({net}): invalid or missing 'peak_current_a'.")
            continue

        vias = rail.get("vias") or []
        if not isinstance(vias, list):
            errors.append(f"power_rails[{idx}] ({net}): 'vias' must be a list.")
            continue

        total_vias = 0
        total_cap_a = 0.0
        for v in vias:
            if not isinstance(v, dict):
                continue
            try:
                drill = float(v.get("drill_mm", 0.3))
                cnt = int(v.get("count", 1))
            except (TypeError, ValueError):
                errors.append(f"power_rails[{idx}] ({net}): invalid via drill_mm or count.")
                continue
            if cnt <= 0:
                continue
            total_vias += cnt
            total_cap_a += cnt * conservative_via_amp(drill)

        total_cap_a = round(total_cap_a, 3)
        status = "PASS"

        if total_vias == 0 and peak_a > 0:
            status = "CRITICAL_WARN"
            critical_warnings.append(
                f"Power rail '{net}' ({peak_a} A) has 0 vias recorded: verify that this rail stays 100% on a single layer without layer transitions."
            )
        elif peak_a >= 0.5 and total_vias == 1:
            status = "ERROR"
            errors.append(
                f"Single-via bottleneck: power rail '{net}' ({peak_a} A) has only 1 via (capacity {total_cap_a} A). Parallel >= 2-3 vias."
            )
        elif total_cap_a < peak_a:
            status = "ERROR"
            errors.append(
                f"Insufficient via ampacity: power rail '{net}' peak {peak_a} A > total via capacity {total_cap_a} A ({total_vias} via(s))."
            )
        elif total_cap_a < 1.3 * peak_a:
            status = "WARN"
            warnings.append(
                f"Tight via margin: power rail '{net}' peak {peak_a} A vs capacity {total_cap_a} A (< 1.3x margin)."
            )

        rail_results.append(
            {
                "net": net,
                "peak_current_a": peak_a,
                "via_count": total_vias,
                "via_capacity_a": total_cap_a,
                "status": status,
            }
        )

    passed = len(errors) == 0 and (not strict or len(critical_warnings) == 0)

    summary = {
        "decoupling_checked": len(decoupling_results),
        "power_rails_checked": len(rail_results),
        "error_count": len(errors),
        "critical_warning_count": len(critical_warnings),
        "warning_count": len(warnings),
        "strict_mode": strict,
        "passed": passed,
    }
    return errors, critical_warnings, warnings, {
        "summary": summary,
        "decoupling_results": decoupling_results,
        "rail_results": rail_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check decoupling capacitor distance and power via ampacity (Gate 4)."
    )
    parser.add_argument("metrics_json", nargs="?", help="Path to pcb-metrics.json")
    parser.add_argument("--print-schema", action="store_true", help="Print sample input JSON schema and exit")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat CRITICAL_WARN items as blocking failures (exit 1).",
    )
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args()

    if args.print_schema:
        print(json.dumps(SCHEMA_EXAMPLE, ensure_ascii=False, indent=2))
        return 0

    if not args.metrics_json:
        parser.error("metrics_json path is required unless --print-schema is specified.")

    p = Path(args.metrics_json)
    if not p.exists():
        print(f"ERROR: file not found: {p}", file=sys.stderr)
        return 1

    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print(f"ERROR: failed to parse JSON '{p}': {exc}", file=sys.stderr)
        return 1

    errors, critical_warnings, warnings, details = check_pcb_basics(data, strict=args.strict)
    summary = details.get("summary", {"passed": False})

    if args.json:
        print(
            json.dumps(
                {
                    "summary": summary,
                    "decoupling_results": details.get("decoupling_results", []),
                    "rail_results": details.get("rail_results", []),
                    "errors": errors,
                    "critical_warnings": critical_warnings,
                    "warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("=== PCB Basics Check Summary (check_pcb_basics.py) ===")
        for k, v in summary.items():
            print(f"  {k}: {v}")
        if errors:
            print("\n[ERRORS - Blocking]")
            for e in errors:
                print(f"  - {e}")
        if critical_warnings:
            print("\n[CRITICAL_WARN - Must verify & sign off]")
            for cw in critical_warnings:
                print(f"  - {cw}")
        if warnings:
            print("\n[WARNINGS - Advisory]")
            for w in warnings:
                print(f"  - {w}")
        print("\nNOTE: 2D collisions use JLCEDA native DRC; 3D interference & ground-plane continuity use screenshot review.")
        print("RESULT:", "PASS" if summary.get("passed") else "FAIL")

    return 0 if summary.get("passed") else 1


if __name__ == "__main__":
    sys.exit(main())
