"""Phase 2 tests: Two-Way Stage 04 2D Floorplan Sync (Y-flip invariance) & Stage 05 BIM Sliders."""
import json
import os
import struct
import tempfile
import unittest

from ai_architect_backend.arch import aa_intake, bim_params, engine, floorplan_sync


def _parse_glb_json(glb_path: str) -> dict:
    with open(glb_path, "rb") as f:
        data = f.read()
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF" and version == 2
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    assert chunk_type == b"JSON"
    return json.loads(data[20 : 20 + chunk_len].decode("utf-8"))


class TestAiArchitectPhase2(unittest.TestCase):
    def test_floorplan_2d_yflip_roundtrip_and_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "Floorplan YFlip Test", "landWidth": 5.0, "landLength": 18.0, "floors": 2}
            )
            pdir = created["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")
            site_l = spec["site"]["depth_mm"] / 1000.0
            f1_spaces = [sp for sp in spec["spaces"] if sp.get("storey_id") == "F1"]
            self.assertTrue(f1_spaces)
            target_sp = f1_spaces[0]

            # Convert spec -> frontend Y (y=0 rear -> y=siteL front), widen width by +0.2m
            rx, ry, rw, rh = [v / 1000.0 for v in target_sp["rect_mm"]]
            fp_x = round(rx, 3)
            fp_y = round(site_l - ry - rh, 3)
            new_w = round(rw + 0.2, 3)

            fp_rooms = []
            for sp in f1_spaces:
                sx, sy, sw, sh = [v / 1000.0 for v in sp["rect_mm"]]
                fp_rooms.append({
                    "id": sp["id"],
                    "name": sp["name"],
                    "kind": "living",
                    "x": round(sx, 3),
                    "y": round(site_l - sy - sh, 3),
                    "w": new_w if sp["id"] == target_sp["id"] else round(sw, 3),
                    "h": round(sh, 3),
                })

            payload = {
                "buildingWidth": 5.0,
                "buildingLength": 18.0,
                "floors": [{"floorNumber": 1, "rooms": fp_rooms, "walls": [], "openings": []}],
            }
            res = floorplan_sync.sync_floorplan_2d_to_spec(pdir, "rev1", payload, freeze_architecture=True)
            self.assertTrue(res["ok"])
            self.assertGreater(res["svgCount"], 0)
            self.assertGreater(res["dxfCount"], 0)

            spec_after, _ = engine.load_spec(pdir, "rev1")
            synced_sp = next(sp for sp in spec_after["spaces"] if sp["id"] == target_sp["id"])
            # Expect < 2mm drift on Y round-trip and exact new width
            self.assertLessEqual(abs(synced_sp["rect_mm"][1] - target_sp["rect_mm"][1]), 2)
            self.assertLessEqual(abs(synced_sp["rect_mm"][2] - int(round(new_w * 1000))), 2)
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "build", "design.ifc")))

    def test_bim_sliders_cumulative_elevation_and_wall_heights(self):
        with tempfile.TemporaryDirectory() as tmp:
            created = aa_intake.create_project_intake(
                tmp, {"name": "BIM Sliders Test", "landWidth": 5.0, "landLength": 16.0, "floors": 3}
            )
            pdir = created["projectDir"]
            res = bim_params.apply_bim_parametric_sliders(
                pdir,
                "rev1",
                {
                    "groundFloorHeight": 4.2,
                    "floorHeight": 3.6,
                    "slabThickness": 150,
                    "extWallThickness": 220,
                    "intWallThickness": 120,
                    "parapetHeight": 1100,
                    "stairWidth": 1000,
                },
                rebuild_ifc=True,
            )
            self.assertTrue(res["ok"])
            spec, _ = engine.load_spec(pdir, "rev1")
            st_map = {s["id"]: s for s in spec["storeys"]}
            self.assertEqual(st_map["F1"]["elevation_mm"], 0)
            self.assertEqual(st_map["F1"]["height_mm"], 4200)
            self.assertEqual(st_map["F2"]["elevation_mm"], 4200)
            self.assertEqual(st_map["F2"]["height_mm"], 3600)
            self.assertEqual(st_map["F3"]["elevation_mm"], 7800)
            self.assertEqual(st_map["F3"]["height_mm"], 3600)
            if "ROOF" in st_map:
                self.assertEqual(st_map["ROOF"]["elevation_mm"], 11400)
                self.assertEqual(st_map["ROOF"]["height_mm"], 1100)

            glb_path = os.path.join(pdir, "revisions", "rev1", "ai_architect", "building_standalone.glb")
            gltf = _parse_glb_json(glb_path)
            f2_walls = [n for n in gltf["nodes"] if n.get("name", "").startswith("CF_STOREY_F2__CF_PART_walls")]
            self.assertTrue(f2_walls)
            acc = gltf["accessors"][gltf["meshes"][f2_walls[0]["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
            # F2 bucket includes F2 floor slab (min = elevation - slabThickness = 4.2 - 0.15 = 4.05) and walls (max = 7.8)
            self.assertAlmostEqual(acc["min"][1], 4.05, places=2)
            self.assertAlmostEqual(acc["max"][1], 7.8, places=2)


if __name__ == "__main__":
    unittest.main()
