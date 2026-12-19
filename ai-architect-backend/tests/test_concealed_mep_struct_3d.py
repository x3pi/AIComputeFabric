"""Verification tests for Realistic Concealed ('Đi Ngầm') 3D MEP, Electrical & Structural Coordination."""
from __future__ import annotations

import json
import math
import os
import tempfile
import unittest

import ifcopenshell
import ifcopenshell.util.element as ifc_el

from ai_architect_backend.arch import (
    aa_house_types,
    elec_router,
    engine as E,
    ifc_builder,
    mep_clash_fix,
    mep_port_graph,
    mep_router,
)


VALID_PIPE_MODES = {
    "UNDERGROUND",
    "CONCEALED_IN_SHAFT",
    "CONCEALED_IN_WALL",
    "CONCEALED_IN_SLAB",
    "CONCEALED_ABOVE_CEILING",
    "EXPOSED_TECHNICAL_ROOF",
}
VALID_ELEC_MODES = {
    "CONCEALED_IN_SHAFT",
    "CONCEALED_IN_WALL",
    "CONCEALED_IN_FLOOR",
    "CONCEALED_ABOVE_CEILING",
}


class TestConcealedMepStruct3D(unittest.TestCase):
    def test_concealed_wall_floor_ceiling_routing_and_zero_midair_drops(self) -> None:
        with tempfile.TemporaryDirectory(prefix="aa_concealed_3d_") as tmp:
            payload = {
                "projectCode": "CONCEALED-3D-01",
                "houseTypeId": "nha-pho",
                "specs": {
                    "houseTypeId": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 18.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                    "targetBudgetM": 2200,
                },
            }
            created = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=False)
            self.assertTrue(created["ok"])
            pdir = created["projectDir"]
            rev = created["rev"]

            spec, spath = E.load_spec(pdir, rev)
            mep_router.route_building_mep(spec)
            elec_router.route_building_electrical(spec)
            with open(spath, "w", encoding="utf-8") as sf:
                json.dump(spec, sf, ensure_ascii=False, indent=2)

            # 1. Every plumbing & electrical run carries an explicit realistic install_mode
            self.assertGreater(len(spec["mep_runs"]), 30)
            self.assertGreater(len(spec["elec_runs"]), 55)
            pipe_modes = {r.get("install_mode") for r in spec["mep_runs"]}
            elec_modes = {r.get("install_mode") for r in spec["elec_runs"]}
            self.assertTrue(pipe_modes.issubset(VALID_PIPE_MODES), f"Invalid pipe install_modes: {pipe_modes}")
            self.assertTrue(elec_modes.issubset(VALID_ELEC_MODES), f"Invalid elec install_modes: {elec_modes}")
            self.assertIn("UNDERGROUND", pipe_modes)
            self.assertIn("CONCEALED_IN_WALL", pipe_modes)
            self.assertIn("CONCEALED_IN_FLOOR", elec_modes)
            self.assertIn("CONCEALED_IN_WALL", elec_modes)

            # 2. 0mm port-to-port hydraulic continuity (including +450mm concealed wall P-traps on Lavabo)
            cont = mep_port_graph.verify_mep_network_continuity(spec, tol_mm=30.0)
            self.assertTrue(cont["continuous"], f"Plumbing continuity broken: {cont}")
            self.assertEqual(cont["disconnected_fixtures"], [])
            self.assertEqual(cont["sky_pipes"], [])

            # 3. Electrical panels (MSB/DB) must NEVER sit inside wet WC/bathroom spaces
            wc_spaces = [
                sp for sp in (spec.get("spaces") or [])
                if str(sp.get("kind") or "").lower() in ("wc", "bathroom") and sp.get("rect_mm")
            ]
            for pnl in spec.get("elec_panels") or []:
                px, py, _ = pnl["pos_mm"]
                sid = pnl["storey_id"]
                self.assertIsInstance(pnl.get("wall_normal"), list)
                for wc in wc_spaces:
                    if wc.get("storey_id") != sid:
                        continue
                    rx, ry, rw, rd = [float(v) for v in wc["rect_mm"]]
                    inside_wc = (rx + 10.0 < px < rx + rw - 10.0) and (ry + 10.0 < py < ry + rd - 10.0)
                    self.assertFalse(inside_wc, f"Panel {pnl['id']} placed inside wet WC {wc['id']} at ({px}, {py})")

            # 4. Wall switches, outlets & vertical wall-chase electrical drops must hug room walls (never float in mid-room air!)
            spaces_by_sid: dict[str, list[dict]] = {}
            for sp in spec.get("spaces") or []:
                if sp.get("rect_mm"):
                    spaces_by_sid.setdefault(sp["storey_id"], []).append(sp)

            def _min_dist_to_any_wall_face(sid_q: str, x_q: float, y_q: float) -> float:
                best = 1e9
                for sp_q in spaces_by_sid.get(sid_q, []):
                    rx, ry, rw, rd = [float(v) for v in sp_q["rect_mm"]]
                    if rx - 120.0 <= x_q <= rx + rw + 120.0 and ry - 120.0 <= y_q <= ry + rd + 120.0:
                        d_edge = min(abs(x_q - rx), abs((rx + rw) - x_q), abs(y_q - ry), abs((ry + rd) - y_q))
                        best = min(best, d_edge)
                for w_q in spec.get("walls") or []:
                    if w_q.get("storey_id") != sid_q:
                        continue
                    wx1, wy1 = float(w_q["start_mm"][0]), float(w_q["start_mm"][1])
                    wx2, wy2 = float(w_q["end_mm"][0]), float(w_q["end_mm"][1])
                    L = math.hypot(wx2 - wx1, wy2 - wy1)
                    if L < 1.0:
                        continue
                    t = max(0.0, min(1.0, ((x_q - wx1) * (wx2 - wx1) + (y_q - wy1) * (wy2 - wy1)) / (L * L)))
                    proj_x, proj_y = wx1 + t * (wx2 - wx1), wy1 + t * (wy2 - wy1)
                    d_center = math.hypot(x_q - proj_x, y_q - proj_y)
                    best = min(best, max(0.0, d_center - float(w_q.get("thickness_mm") or 100.0) * 0.5))
                return best

            for dev in spec.get("elec_devices") or []:
                if dev["kind"] in ("SWITCH", "OUTLET_16A", "OUTLET_IP44", "WATER_HEATER_WC", "OUTLET_COUNTER_20A"):
                    d_wall = _min_dist_to_any_wall_face(dev["storey_id"], float(dev["pos_mm"][0]), float(dev["pos_mm"][1]))
                    self.assertLessEqual(
                        d_wall, 45.0,
                        f"Wall device {dev['id']} ({dev['kind']}) floats {d_wall:.1f}mm away from wall!",
                    )
                    self.assertIsInstance(dev.get("wall_normal"), list)

            for erun in spec.get("elec_runs") or []:
                if erun.get("install_mode") == "CONCEALED_IN_WALL":
                    p1, p2 = erun["start_mm"], erun["end_mm"]
                    if abs(float(p2[2]) - float(p1[2])) >= 250.0:
                        d_wall = _min_dist_to_any_wall_face(erun["storey_id"], float(p1[0]), float(p1[1]))
                        self.assertLessEqual(
                            d_wall, 55.0,
                            f"Vertical wall-chase conduit {erun['id']} floats {d_wall:.1f}mm in mid-room air!",
                        )

            # 5. IFC4 compiles InstallMode property & clash resolution reaches 0 clashes
            ifc_path = os.path.join(os.path.dirname(spath), "build", "design.ifc")
            os.makedirs(os.path.dirname(ifc_path), exist_ok=True)
            ifc_builder.compile_ifc4(spec, ifc_path)
            ifc_f = ifcopenshell.open(ifc_path)
            conduits = ifc_f.by_type("IfcCableCarrierSegment")
            self.assertGreater(len(conduits), 50)
            psets_c0 = ifc_el.get_psets(conduits[0])
            self.assertIn("InstallMode", psets_c0.get("Pset_CadFabricArch", {}))

            resolved = mep_clash_fix.resolve_mep_clashes(pdir, rev)
            self.assertTrue(resolved["ok"])
            self.assertEqual(resolved["hard_count"], 0, f"Hard clashes remain: {resolved}")


if __name__ == "__main__":
    unittest.main()
