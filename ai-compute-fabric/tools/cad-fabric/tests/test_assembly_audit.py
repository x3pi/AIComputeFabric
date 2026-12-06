"""Unit & B-Rep integration tests for cadfabric v0.18.0 assembly_audit & cadlib joinery helpers."""
import json
import os
import tempfile
import unittest

try:
    import build123d as bd
    from OCP.BRepTools import BRepTools
    from cadfabric.mech import assembly_audit, cadlib
    HAS_BD = True
except ImportError:
    HAS_BD = False


def _dump_brep_dir(tmpdir, parts_dict, meta=None):
    for name, shp in parts_dict.items():
        BRepTools.Write_s(cadlib.clean_solid(shp).wrapped, os.path.join(tmpdir, f"{name}.brep"))
    if meta is not None:
        with open(os.path.join(tmpdir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)


def _check_map(res):
    return {r["check"]: r for r in res["results"]}


@unittest.skipUnless(HAS_BD, "build123d/OCP required for B-Rep assembly audit tests")
class TestAssemblyAudit(unittest.TestCase):
    def test_valid_engineered_gripper_passes_all_six_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Integral C-frame body with left/right clamp ears holding twin rails
            core = cadlib.box(34.0, 76.0, 40.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=True)
            ear_l = cadlib.box(16.0, 8.0, 34.0, at=(25.0, -36.0, 0.0), center_xy=True, center_z=True)
            ear_r = cadlib.box(16.0, 8.0, 34.0, at=(25.0, +36.0, 0.0), center_xy=True, center_z=True)
            body = cadlib.union(core, ear_l, ear_r)
            body, rail_t, rail_b = cadlib.guide_rail_stage(
                body, rail_d=6.0, rail_span=80.0, rail_spacing_z=20.0,
                axis="y", ear_x=25.0, z_center=0.0, radial_clear=0.15,
            )

            # Sliding carriage wrapping BOTH rails with 360-deg thru-bores
            jaw_raw = cadlib.box(16.0, 12.0, 34.0, at=(25.0, -20.0, 0.0), center_xy=True, center_z=True)
            jaw = cadlib.cut(
                jaw_raw,
                cadlib.cyl(6.3, 18.0, at=(25.0, -29.0, +10.0), axis="y"),
                cadlib.cyl(6.3, 18.0, at=(25.0, -29.0, -10.0), axis="y"),
            )

            # Flush finger bolted onto carriage (+X front face X=33.0) with keyed pad pocket
            finger_raw = cadlib.box(26.0, 10.0, 26.0, at=(46.0, -20.0, 0.0), center_xy=True, center_z=True)
            # Drill bolts from finger flange side (+X = 39 -> -x) into jaw (X=17..33)
            flange = cadlib.box(6.0, 12.0, 30.0, at=(36.0, -20.0, 0.0), center_xy=True, center_z=True)
            finger_raw = cadlib.union(finger_raw, flange)
            finger, jaw, bolts = cadlib.bolted_joint_pair(
                finger_raw, jaw,
                bolt_pts=[(39.0, -20.0, +11.0), (39.0, -20.0, -11.0)],
                axis="-x", bolt_size="M3", length=11.0, cbore_depth=2.8,
            )
            finger, pad = cadlib.keyed_pad_pair(
                finger, pad_size=(14.0, 4.0, 20.0), pocket_depth=1.5,
                at=(52.0, -15.0, 0.0), inward_axis="+y",
            )

            parts = {
                "GRIP_BODY": body,
                "GRIP_RAIL_TOP": rail_t,
                "GRIP_RAIL_BOT": rail_b,
                "GRIP_JAW_L": jaw,
                "GRIP_FINGER_L": finger,
                "GRIP_PAD_L": pad,
                "GRIP_BOLT_L1": bolts[0],
                "GRIP_BOLT_L2": bolts[1],
            }
            meta = {
                "GROUND": ["GRIP_BODY"],
                "LOAD_ENDPOINTS": ["GRIP_PAD_L"],
                "MATES": [
                    {"a": "GRIP_BODY", "b": "GRIP_RAIL_TOP", "kind": "captive_rod", "axis": "y", "min_engage_mm": 6.0},
                    {"a": "GRIP_BODY", "b": "GRIP_RAIL_BOT", "kind": "captive_rod", "axis": "y", "min_engage_mm": 6.0},
                    {"a": "GRIP_RAIL_TOP", "b": "GRIP_JAW_L", "kind": "cylindrical_slide", "axis": "y", "stroke": [-4.0, +4.0], "min_engage_mm": 8.0},
                    {"a": "GRIP_RAIL_BOT", "b": "GRIP_JAW_L", "kind": "cylindrical_slide", "axis": "y", "stroke": [-4.0, +4.0], "min_engage_mm": 8.0},
                    {"a": "GRIP_JAW_L", "b": "GRIP_FINGER_L", "kind": "rigid_bolted", "bolts": ["GRIP_BOLT_L1", "GRIP_BOLT_L2"]},
                    {"a": "GRIP_FINGER_L", "b": "GRIP_PAD_L", "kind": "rigid_flush"},
                ],
            }
            _dump_brep_dir(tmp, parts, meta)
            res = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
            cm = _check_map(res)
            self.assertEqual(len(cm), 6)
            for k, item in cm.items():
                self.assertTrue(item["ok"], f"{k} failed: {item['detail']}")

    def test_catches_floating_rail_and_non_wrapping_jaw(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = cadlib.box(38.0, 76.0, 40.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=True)  # X=-19..+19
            # Floating rail 2 mm in front of body with NO clamp ears!
            rail = cadlib.cyl(6.0, 72.0, at=(24.0, -36.0, 10.0), axis="y")  # X=21..27
            # Jaw floating 0.5 mm IN FRONT of rail (not wrapping it)
            jaw = cadlib.box(10.0, 12.0, 30.0, at=(32.5, -20.0, 0.0), center_xy=True, center_z=True)  # X=27.5..37.5
            parts = {"BODY": body, "RAIL": rail, "JAW": jaw}
            meta = {
                "GROUND": ["BODY"],
                "MATES": [
                    {"a": "BODY", "b": "RAIL", "kind": "captive_rod", "axis": "y"},
                    {"a": "RAIL", "b": "JAW", "kind": "cylindrical_slide", "axis": "y"},
                ],
            }
            _dump_brep_dir(tmp, parts, meta)
            res = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
            cm = _check_map(res)
            self.assertFalse(cm["assembly_connected_to_ground"]["ok"])
            self.assertIn("FLOATING:JAW", cm["assembly_connected_to_ground"]["detail"])
            self.assertFalse(cm["mechanical_engagement"]["ok"])

    def test_a_tilted_valve_in_its_guide_is_wrapped_and_an_offset_one_is_not(self):
        import math
        t = 16.0
        ax = (math.sin(math.radians(t)), 0.0, math.cos(math.radians(t)))
        def tilted(shape):
            return cadlib.place(shape, rot=(0, t, 0))
        valve = tilted(cadlib.union(cadlib.cyl(26.0, 2.0, at=(0, 0, 0)), cadlib.cyl(5.0, 90.0, at=(0, 0, 0))))
        for shift, wrapped in ((0.0, True), (8.0, False)):
            with self.subTest(shift=shift), tempfile.TemporaryDirectory() as tmp:
                guide = tilted(cadlib.tube(10.0, 5.03, 30.0, at=(shift, 0, 40.0)))
                parts = {"HEAD": cadlib.box(80.0, 80.0, 10.0, at=(0, 0, 100.0)), "GUIDE": guide, "VALVE": valve}
                meta = {"GROUND": ["HEAD"], "MATES": [{"a": "VALVE", "b": "GUIDE", "kind": "cylindrical_slide", "axis": list(ax)}]}
                _dump_brep_dir(tmp, parts, meta)
                cm = _check_map(assembly_audit.audit_brep_dir(tmp))
                detail = cm["mechanical_engagement"]["detail"]
                self.assertEqual("not_wrapped" not in detail, wrapped, detail)

    def test_a_roller_on_the_axle_of_a_fork_is_wrapped_and_one_off_the_axle_is_not(self):
        roller = cadlib.tube(12.0, 5.02, 8.0, at=(0, -4.0, 0), axis="y")          # turns on the fork's axle, the fork is beside it
        for name, axle_x, has_axle, wrapped in (("on its axle", 0.0, True, True), ("axle off centre", 3.0, True, False), ("no axle", 0.0, False, False),
                                                ("a thin web through the axis, no pin", 0.0, "web", False)):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                plates = [cadlib.box(20.0, 3.0, 20.0, at=(0, y, 0), center_xy=True, center_z=True) for y in (-6.0, 6.0)]
                arm = cadlib.box(20.0, 15.0, 6.0, at=(-18.0, 0, 0), center_xy=True, center_z=True)
                pin = (cadlib.box(20.0, 15.0, 0.3, at=(0, 0, 0), center_xy=True, center_z=True) if has_axle == "web"
                       else cadlib.cyl(5.0, 15.0, at=(axle_x, -7.5, 0), axis="y"))
                fork = cadlib.union(*plates, arm, *([pin] if has_axle else []))
                parts = {"FORK": fork, "ROLLER": roller}
                meta = {"GROUND": ["FORK"], "MATES": [{"a": "ROLLER", "b": "FORK", "kind": "revolute_bearing", "axis": [0, 1, 0]}]}
                _dump_brep_dir(tmp, parts, meta)
                detail = _check_map(assembly_audit.audit_brep_dir(tmp))["mechanical_engagement"]["detail"]
                self.assertEqual("not_wrapped" not in detail, wrapped, detail)

    def test_catches_slide_crash_into_clamp_ear(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = cadlib.box(34.0, 76.0, 40.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=True)
            ear_l = cadlib.box(16.0, 8.0, 34.0, at=(25.0, -36.0, 0.0), center_xy=True, center_z=True)  # Y=-40..-32
            ear_r = cadlib.box(16.0, 8.0, 34.0, at=(25.0, +36.0, 0.0), center_xy=True, center_z=True)
            body, rail_t, rail_b = cadlib.guide_rail_stage(cadlib.union(core, ear_l, ear_r), ear_x=25.0)
            jaw = cadlib.cut(
                cadlib.box(16.0, 12.0, 34.0, at=(25.0, -24.0, 0.0), center_xy=True, center_z=True),  # Y=-30..-18
                cadlib.cyl(6.3, 18.0, at=(25.0, -32.0, +10.0), axis="y"),
                cadlib.cyl(6.3, 18.0, at=(25.0, -32.0, -10.0), axis="y"),
            )
            parts = {"BODY": body, "RT": rail_t, "RB": rail_b, "JAW": jaw}
            meta = {
                "GROUND": ["BODY"],
                "MATES": [
                    {"a": "BODY", "b": "RT", "kind": "captive_rod", "axis": "y"},
                    {"a": "BODY", "b": "RB", "kind": "captive_rod", "axis": "y"},
                    # Stroke -10mm drives JAW into clamp ear at Y=-32!
                    {"a": "RT", "b": "JAW", "kind": "cylindrical_slide", "axis": "y", "stroke": [-10.0, 4.0]},
                ],
            }
            _dump_brep_dir(tmp, parts, meta)
            res = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
            cm = _check_map(res)
            self.assertFalse(cm["kinematic_sweep_clearance"]["ok"])
            self.assertIn("slide_crash", cm["kinematic_sweep_clearance"]["detail"])

    def test_catches_non_structural_glass_load_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = cadlib.box(40.0, 40.0, 10.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=False)
            led_glass = cadlib.box(30.0, 30.0, 5.0, at=(0.0, 0.0, 10.0), center_xy=True, center_z=False)
            pad = cadlib.box(20.0, 20.0, 5.0, at=(0.0, 0.0, 15.0), center_xy=True, center_z=False)
            parts = {"BASE": base, "ACCENT_GLASS": led_glass, "GRIP_PAD_L": pad}
            meta = {
                "GROUND": ["BASE"],
                "LOAD_ENDPOINTS": ["GRIP_PAD_L"],
                "MATERIALS": {"ACCENT_GLASS": {"name": "glass", "density": 2.5}},
                "MATES": [
                    {"a": "BASE", "b": "ACCENT_GLASS", "kind": "rigid_flush"},
                    {"a": "ACCENT_GLASS", "b": "GRIP_PAD_L", "kind": "rigid_flush"},
                ],
            }
            _dump_brep_dir(tmp, parts, meta)
            res = assembly_audit.audit_brep_dir(tmp, strict_unannotated=True)
            cm = _check_map(res)
            self.assertFalse(cm["load_path_integrity"]["ok"])

    def test_connect_ports_aligns_zero_gap_flush(self):
        a = cadlib.box(20.0, 20.0, 10.0, at=(0.0, 0.0, 0.0), center_xy=True, center_z=False)  # Z=0..10
        b = cadlib.box(10.0, 10.0, 15.0, at=(50.0, 20.0, 5.0), center_xy=True, center_z=False)
        p_fixed = cadlib.Port((0.0, 0.0, 10.0), normal=(0.0, 0.0, 1.0))
        p_moving = cadlib.Port((50.0, 20.0, 5.0), normal=(0.0, 0.0, -1.0))
        b_aligned = cadlib.connect_ports(b, p_moving, p_fixed, offset=0.0)
        bb = cadlib.bbox_info(b_aligned)
        self.assertAlmostEqual(bb.zmin, 10.0, places=3)
        self.assertAlmostEqual(assembly_audit._common_vol(a, b_aligned), 0.0, places=3)
        self.assertAlmostEqual(assembly_audit._min_dist(a, b_aligned), 0.0, places=3)


if __name__ == "__main__":
    unittest.main()
