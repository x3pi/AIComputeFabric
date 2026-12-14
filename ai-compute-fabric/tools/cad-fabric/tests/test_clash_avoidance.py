"""Regression checks for electrical opening-span avoidance and beam-soffit clearance on openings/pendants."""
import os
import tempfile
import unittest

from cadfabric.arch import arch_checks, clash3d, clash_triage, elec_router, ifc_builder, lib_store, nl_planner


class ClashAvoidanceTests(unittest.TestCase):
    def test_electrical_devices_and_conduits_avoid_windows_and_doors(self):
        for kw in (
            {"building_type": "mini_hotel", "name": "h", "width_mm": 9000, "depth_mm": 26000, "floors": 4},
            {"building_type": "villa", "name": "v", "width_mm": 12000, "depth_mm": 20000, "floors": 3},
            {"building_type": "office", "name": "o", "width_mm": 8000, "depth_mm": 20000, "floors": 3},
        ):
            spec = nl_planner.compile_building_program_to_spec(kw, project_id="T")
            elec_router.route_building_electrical(spec)
            for sp in spec.get("spaces") or []:
                if sp.get("kind") in ("void", "courtyard"):
                    continue
                blocked = elec_router._wall_opening_spans_for_room(spec, sp["id"], sp["rect_mm"], margin_mm=50.0)
                rx, ry, rw, rd = [float(v) for v in sp["rect_mm"]]
                per = 2.0 * (rw + rd)
                if sum(b - a for a, b in blocked) >= per - 100.0:
                    continue
                for dev in spec.get("elec_devices") or []:
                    if dev.get("space_id") != sp["id"] or dev.get("kind") not in ("OUTLET_16A", "OUTLET_IP44"):
                        continue
                    dx, dy, _dz = dev["pos_mm"]
                    # Map perimeter-placed outlet back to perimeter coordinate if near wall
                    t = None
                    if abs(dy - (ry + 120.0)) < 15.0:
                        t = dx - rx
                    elif abs(dx - (rx + rw - 120.0)) < 15.0:
                        t = rw + (dy - ry)
                    elif abs(dy - (ry + rd - 120.0)) < 15.0:
                        t = rw + rd + (rx + rw - dx)
                    elif abs(dx - (rx + 120.0)) < 15.0:
                        t = 2.0 * rw + rd + (ry + rd - dy)
                    if t is not None:
                        self.assertFalse(
                            any(a <= t <= b for a, b in blocked),
                            f"{kw['building_type']} {sp['id']} {dev['id']} at t={t:.1f} inside opening span {blocked}",
                        )

    def test_openings_and_pendants_clear_structural_beams_in_clash3d(self):
        cases = (
            {"building_type": "mini_hotel", "name": "h", "width_mm": 9000, "depth_mm": 26000, "floors": 4},
            {"building_type": "villa", "name": "v", "width_mm": 12000, "depth_mm": 20000, "floors": 3},
            {"building_type": "office", "name": "o", "width_mm": 8000, "depth_mm": 20000, "floors": 4},
            {"building_type": "fnb_shophouse", "name": "f", "width_mm": 5000, "depth_mm": 17000, "floors": 4},
        )
        for kw in cases:
            spec = nl_planner.compile_building_program_to_spec(kw, project_id="T")
            chk = arch_checks.run_all_arch_checks(spec)
            self.assertTrue(chk["all_ok"], f"{kw['building_type']} failed arch_checks")
            with tempfile.TemporaryDirectory() as td:
                ifc_path = os.path.join(td, "design.ifc")
                ifc_builder.compile_ifc4(spec, ifc_path)
                rules = lib_store.load_clash_rules(spec=spec)
                rules["max_reported"] = 5000
                rep = clash3d.detect(ifc_path, rules=rules, exact=False)
                tri = clash_triage.triage(rep.get("clashes") or [])
                cats = {c["id"]: c for c in tri["categories"]}
                self.assertNotIn("day_xuyen_cua", cats, kw["building_type"])
                # Zero opening-vs-beam/column clashes (railings ignored)
                for c in rep.get("clashes") or []:
                    pair = {c["a_class"], c["b_class"]}
                    if pair & {"IfcWindow", "IfcDoor"} and pair & {"IfcBeam", "IfcColumn"}:
                        self.fail(f"Opening/structure clash in {kw['building_type']}: {c}")
                    if "PENDANTS" in c.get("a_name", "") or "PENDANTS" in c.get("b_name", ""):
                        if pair & {"IfcBeam", "IfcColumn"}:
                            self.fail(f"Pendant/structure clash in {kw['building_type']}: {c}")

    def test_zero_layout_bugs_and_all_ok_across_typologies(self):
        cases = (
            {"building_type": "townhouse", "name": "t", "width_mm": 5000, "depth_mm": 18000, "floors": 3},
            {"building_type": "villa", "name": "v", "width_mm": 12000, "depth_mm": 20000, "floors": 3},
            {"building_type": "mini_hotel", "name": "m", "width_mm": 9000, "depth_mm": 26000, "floors": 4},
            {"building_type": "office", "name": "o", "width_mm": 8000, "depth_mm": 20000, "floors": 4},
            {"building_type": "kindergarten", "name": "k", "width_mm": 12000, "depth_mm": 20000, "floors": 3},
            {"building_type": "light_industrial", "name": "l", "width_mm": 12000, "depth_mm": 24000, "floors": 2},
        )
        for kw in cases:
            spec = nl_planner.compile_building_program_to_spec(kw, project_id="T")
            chk = arch_checks.run_all_arch_checks(spec)
            self.assertTrue(
                chk["all_ok"],
                f"{kw['building_type']} failed gates: {[g['gate'] for g in chk['results'] if not g['ok']]}",
            )
            with tempfile.TemporaryDirectory() as td:
                ifc_path = os.path.join(td, "design.ifc")
                ifc_builder.compile_ifc4(spec, ifc_path)
                rules = lib_store.load_clash_rules(spec=spec)
                rules["max_reported"] = 5000
                rep = clash3d.detect(ifc_path, rules=rules, exact=False)
                tri = clash_triage.triage(rep.get("clashes") or [])
                bugs = [c for c in tri["categories"] if c["verdict"] == "loi_bo_tri_kha_nang_cao"]
                self.assertEqual([], bugs, f"Layout bugs in {kw['building_type']}: {bugs}")


if __name__ == "__main__":
    unittest.main()
