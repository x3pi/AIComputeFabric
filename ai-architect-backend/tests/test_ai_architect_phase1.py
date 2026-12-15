"""Phase 1 tests: Intake, Fast Standalone GLB, Exterior Ops + Locks, Budget Auto-Fit, and JSON-RPC Worker."""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest

from ai_architect_backend.arch import aa_glb_standalone, aa_intake, budget_autofit, chat_edit, engine, flow_locks
from ai_architect_backend.pipelines import registry as PR


def _parse_glb_json(glb_path: str) -> dict:
    with open(glb_path, "rb") as f:
        data = f.read()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF", f"Unexpected GLB magic: {magic!r}"
    assert version == 2
    assert length == len(data)
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    assert chunk_type == b"JSON"
    return json.loads(data[20 : 20 + chunk_len].decode("utf-8"))


class TestAiArchitectPhase1(unittest.TestCase):
    def test_intake_creates_project_and_standalone_glb(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = aa_intake.create_project_intake(
                tmp,
                {
                    "name": "Nha Pho Test Phase 1",
                    "landWidth": 5.0,
                    "landLength": 18.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                    "purpose": "Nhà ở gia đình",
                    "targetBudgetM": 1900,
                },
            )
            self.assertTrue(res["ok"])
            pdir = res["projectDir"]
            prof = PR.for_project(pdir)
            self.assertIsNotNone(prof)
            self.assertEqual(prof.id, "ai_architect")
            self.assertTrue(os.path.isfile(os.path.join(pdir, "ai_architect_steps.json")))
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "design_spec.json")))
            self.assertTrue(os.path.isfile(os.path.join(pdir, "revisions", "rev1", "cost", "estimate.json")))
            glb_path = os.path.join(pdir, "revisions", "rev1", "ai_architect", "building_standalone.glb")
            self.assertTrue(os.path.isfile(glb_path))

            gltf = _parse_glb_json(glb_path)
            node_names = [n.get("name", "") for n in gltf.get("nodes", [])]
            self.assertTrue(any(n.startswith("CF_STOREY_") and "__CF_PART_" in n for n in node_names))
            # Standalone mode: never emit neighboring context buildings or street asphalt
            self.assertFalse(any("CTX_" in n for n in node_names))

    def test_standalone_glb_inherits_storey_height_for_walls(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = aa_intake.create_project_intake(tmp, {"name": "Wall Height Check", "floors": 2})
            pdir = res["projectDir"]
            spec, _ = engine.load_spec(pdir, "rev1")
            # Remove explicit height_mm on walls and customize F1 height to 4100mm
            spec["storeys"][0]["height_mm"] = 4100
            for w in spec.get("walls") or []:
                w.pop("height_mm", None)
            out_glb = os.path.join(pdir, "revisions", "rev1", "ai_architect", "test_h.glb")
            info = aa_glb_standalone.export_fast_standalone_glb(spec, out_glb)
            self.assertGreater(info.get("nodes", 0), 0)
            gltf = _parse_glb_json(out_glb)
            f1_nodes = [n for n in gltf.get("nodes", []) if n.get("name", "").startswith("CF_STOREY_F1__CF_PART_walls")]
            self.assertTrue(f1_nodes)
            mesh_idx = f1_nodes[0]["mesh"]
            pos_acc_idx = gltf["meshes"][mesh_idx]["primitives"][0]["attributes"]["POSITION"]
            acc = gltf["accessors"][pos_acc_idx]
            # glTF Y is Z-up meters -> max Y for F1 walls must equal 4.1m (not hardcoded 3.4m)
            self.assertAlmostEqual(acc["max"][1], 4.1, places=2)

    def test_exterior_ops_and_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = aa_intake.create_project_intake(tmp, {"name": "Exterior Ops Test", "floors": 3})
            pdir = res["projectDir"]
            ops = [
                {"op": "set_part_material", "part_id": "facade", "materialId": "stone-marble-white", "hex": "#F1ECE1"},
                {"op": "update_opening_group", "group": "mainDoor", "style": "double-wood", "size": "large", "position": "center"},
                {"op": "update_opening_group", "group": "windows", "count": 4, "style": "casement", "size": "large"},
                {"op": "set_balcony_railing", "balcony_style": "glass", "balcony_depth_m": 1.5, "railing_type": "wood-slats"},
                {"op": "set_roof_type", "roof_type": "Mái Nhật", "roof_slope_deg": 28},
                {"op": "set_gate_style", "gate_style": "cnc-black"},
                {"op": "upsert_tree", "action": "add", "tree_id": "tree-test-1", "x_norm": -0.35, "z_norm": 0.72},
            ]
            mut = chat_edit.mutate_spec_for_ai_architect(pdir, "rev1", ops)
            self.assertTrue(mut["ok"])
            self.assertEqual(len(mut["diffSummary"]), len(ops))

            spec_after, _ = engine.load_spec(pdir, "rev1")
            ext = spec_after.get("exterior_config") or {}
            self.assertEqual(ext.get("roof_type"), "Mái Nhật")
            self.assertEqual(ext.get("gate_style"), "cnc-black")
            self.assertEqual(ext.get("railing_type"), "wood-slats")
            self.assertEqual(ext.get("part_materials", {}).get("facade", {}).get("colorHex"), "#F1ECE1")
            self.assertTrue(any(t.get("id") == "tree-test-1" for t in ext.get("trees", [])))

            # Lock facade and ensure mutation raises ValueError
            flow_locks.set_lock(pdir, "facade", by="KTS. Nguyen Van A", note="Chốt mặt tiền")
            with self.assertRaises(ValueError):
                chat_edit.mutate_spec_for_ai_architect(
                    pdir,
                    "rev1",
                    [{"op": "set_part_material", "part_id": "facade", "hex": "#111111"}],
                )

    def test_budget_autofit(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = aa_intake.create_project_intake(
                tmp,
                {"name": "Budget Test", "landWidth": 5.0, "landLength": 18.0, "floors": 4, "targetBudgetM": 1500},
            )
            pdir = res["projectDir"]
            std = budget_autofit.simulate_and_autofit_budget(pdir, "rev1", tier_id="standard", target_budget_m=1500, auto_fit=False)
            prem = budget_autofit.simulate_and_autofit_budget(pdir, "rev1", tier_id="premium", target_budget_m=1500, auto_fit=False)
            self.assertGreater(prem["quick_reference_m"], std["quick_reference_m"])
            self.assertEqual(len(std["tiersComparison"]), 3)

            fitted = budget_autofit.simulate_and_autofit_budget(
                pdir, "rev1", tier_id="premium", target_budget_m=1500, auto_fit=True, apply=True
            )
            self.assertIsNotNone(fitted["autoFitSuggestion"])
            self.assertEqual(fitted["tierId"], "saving")

    def test_aa_rpc_worker_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            pkg_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
            env = dict(os.environ, PYTHONPATH=pkg_root)
            proc = subprocess.Popen(
                [sys.executable, "-m", "ai_architect_backend.arch.aa_rpc_worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )
            try:
                def call_rpc(req_id, cmd, args):
                    proc.stdin.write(json.dumps({"id": req_id, "cmd": cmd, "args": args}) + "\n")
                    proc.stdin.flush()
                    line = proc.stdout.readline()
                    self.assertTrue(line, "Worker closed stdout unexpectedly")
                    resp = json.loads(line)
                    self.assertTrue(resp.get("ok"), f"RPC {cmd} failed: {resp.get('error')}")
                    return resp["result"]

                pong = call_rpc(1, "ping", {})
                self.assertTrue(pong["ok"])

                created = call_rpc(2, "create_project", {
                    "projects_root": tmp,
                    "payload": {"name": "RPC Test House", "landWidth": 5, "landLength": 16, "floors": 3, "targetBudgetM": 1700},
                })
                self.assertTrue(created["ok"])
                pdir = created["projectDir"]

                mut = call_rpc(3, "spec_mutate", {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "operations": [{"op": "set_roof_type", "roof_type": "Mái Thái"}],
                    "rebuildFastGlb": True,
                })
                self.assertTrue(mut["ok"])

                bud = call_rpc(4, "budget_simulate", {
                    "project_dir": pdir,
                    "rev": "rev1",
                    "tierId": "saving",
                    "targetBudgetM": 1600,
                    "autoFit": True,
                })
                self.assertTrue(bud["ok"])
                self.assertEqual(bud["tierId"], "saving")
            finally:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    try:
                        if stream:
                            stream.close()
                    except OSError:
                        pass
                proc.terminate()
                proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
