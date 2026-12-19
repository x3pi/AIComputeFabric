#!/usr/bin/env python3
"""Deterministic CLI auditor for `S1..S8` Architectural Design Sanity on any `design_spec.json`.

Usage:
  python3 scripts/audit_project_sanity.py --spec path/to/design_spec.json [--fix] [--json]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys


def _ensure_backend_on_path() -> None:
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "ai-architect-backend" / "src"
        if cand.is_dir():
            s = str(cand)
            if s not in sys.path:
                sys.path.insert(0, s)
            return


def _max_door_fixture_overlap_mm2(spec: dict) -> float:
    from ai_architect_backend.arch import design_sanity_auditor as dsa

    cat = dsa.load_catalog().get("items") or {}
    max_ov = 0.0
    for st in spec.get("storeys") or []:
        sid = str(st.get("id") or "")
        if st.get("is_roof") or sid.upper() == "ROOF":
            continue
        doors = [o for o in dsa._openings_on_storey(spec, sid, cat) if o["is_door"] and o["sector"] is not None]
        fxs = [f for f in spec.get("fixtures") or [] if f.get("storey_id") == sid and not dsa._is_skipped_fixture(f, cat)]
        fx_polys = [dsa._fixture_footprint_poly(f, cat) for f in fxs]
        for op in doors:
            sec = op["sector"]
            for fp in fx_polys:
                ov = sec.intersection(fp).area
                if ov > max_ov:
                    max_ov = ov
    return round(float(max_ov), 2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit OpenBIM design_spec.json against S1..S8 sanity gates.")
    parser.add_argument("--spec", required=True, help="Path to design_spec.json")
    parser.add_argument("--fix", action="store_true", help="Attempt deterministic auto-repair and write back if changed")
    parser.add_argument("--json", action="store_true", help="Print structured JSON report")
    args = parser.parse_args()

    _ensure_backend_on_path()
    from ai_architect_backend.arch import design_sanity_auditor as dsa

    spec_path = pathlib.Path(args.spec).resolve()
    if not spec_path.is_file():
        print(f"ERROR: Spec file not found: {spec_path}", file=sys.stderr)
        return 2

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    report = dsa.audit_design_sanity(spec, auto_repair=bool(args.fix))
    if args.fix and report.get("repairedRooms"):
        spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    max_ov = _max_door_fixture_overlap_mm2(spec)
    report["maxDoorFixtureOverlapMm2"] = max_ov

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    status = "PASS" if report["ok"] else "FAIL"
    print(f"[{status}] {spec_path.name} — S1..S8 | errors={report['errorCount']} | warnings={report['warningCount']} | max_door_fx_overlap_mm2={max_ov:.1f}")
    for gname, items in (report.get("byGate") or {}).items():
        g_err = sum(1 for i in items if i.get("severity") == "error")
        g_warn = len(items) - g_err
        tag = "FAIL" if g_err else ("WARN" if g_warn else "PASS")
        print(f"  - {tag:4s} {gname:34s} (err={g_err}, warn={g_warn})")
        for it in items:
            print(f"      [{it.get('severity','error').upper()}] {it.get('code')}: {it.get('message_vi')}")
    if report.get("repairedRooms"):
        print(f"  Repaired rooms: {', '.join(report['repairedRooms'])}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
