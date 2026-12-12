"""End-to-end unit & kernel tests for `cadfabric v0.21.0` upgrades (`P0`, `P1`, `P2`, `P3`, `P5`)."""
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

from cadfabric import idioms, llm, warm_kernel
from cadfabric.mech import cadlib, engine as mech_engine
from tests.test_mech import FakeBox, GOOD, BAD, STEPS

HAS_ARCH_KERNEL = all(
    importlib.util.find_spec(m) is not None
    for m in ("ifcopenshell", "ifctester", "shapely", "ortools", "PIL", "build123d")
)


class P0WarmKernelAndBestOfNTests(unittest.TestCase):
    def test_warm_kernel_fork_isolation_and_parallelism(self):
        if not warm_kernel.is_supported():
            self.skipTest("POSIX fork required for warm_kernel")
        td = tempfile.mkdtemp(prefix="cf-test-warm-")
        try:
            script = os.path.join(td, "job.py")
            with open(script, "w", encoding="utf-8") as f:
                f.write("import os, sys\nprint('PID', os.getpid(), 'ARG', sys.argv[1])\n")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            r1 = warm_kernel.run_warm(sys.executable, ["job.py", "alpha"], cwd=td, env=env, preload=("json", "math"))
            r2 = warm_kernel.run_warm(sys.executable, ["job.py", "beta"], cwd=td, env=env, preload=("json", "math"))
            self.assertIsNotNone(r1)
            self.assertIsNotNone(r2)
            self.assertEqual(r1[0], 0)
            self.assertEqual(r2[0], 0)
            self.assertIn("ARG alpha", r1[1])
            self.assertIn("ARG beta", r2[1])
            # Different forked child PIDs -> 100% isolated memory space
            pid1 = r1[1].split()[1]
            pid2 = r2[1].split()[1]
            self.assertNotEqual(pid1, pid2)
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_llm_json_schema_fallback_and_chat_batch(self):
        calls = []

        class _FakeResp:
            def __init__(self, payload: dict):
                self._raw = json.dumps(payload).encode("utf-8")
                self.headers = {"Content-Type": "application/json"}

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=60):
            body = json.loads(req.data.decode("utf-8"))
            calls.append(body)
            rf = body.get("response_format")
            if isinstance(rf, dict) and rf.get("type") == "json_schema":
                err_fp = io.BytesIO(b'{"error":"json_schema unsupported by backend"}')
                raise urllib_err(400, err_fp)
            if body.get("n", 1) > 1:
                return _FakeResp({
                    "choices": [{"message": {"content": f"cand_{i}"}} for i in range(body["n"])],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 40},
                })
            return _FakeResp({"choices": [{"message": {"content": '{"ok":true}'}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})

        import urllib.error
        urllib_err = lambda code, fp: urllib.error.HTTPError("http://local/v1/chat/completions", code, "Bad Request", {}, fp)

        client = llm.LLM({"url": "http://local/v1/chat/completions", "model": "qwen-coder", "key_file": None})
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch("cadfabric.llm.tcp_probe"):
            res = client.chat(
                [{"role": "user", "content": "hi"}],
                tools=[{"type": "function"}],
                response_format={"type": "json_schema", "json_schema": {"name": "t", "schema": {"type": "object"}}},
            )
            self.assertEqual(res["content"], '{"ok":true}')
            # First call tried json_schema, second degraded gracefully to json_object!
            self.assertEqual(calls[0]["response_format"]["type"], "json_schema")
            self.assertEqual(calls[1]["response_format"]["type"], "json_object")

            batch = client.chat_batch([{"role": "user", "content": "task"}], n=4)
            self.assertEqual([b["content"] for b in batch], ["cand_0", "cand_1", "cand_2", "cand_3"])

    def test_mech_engine_parallel_best_of_n_picks_passing_candidate(self):
        td = tempfile.mkdtemp(prefix="cf-bon-")
        try:
            with open(os.path.join(td, "spec.md"), "w", encoding="utf-8") as f:
                f.write("a plate and a pin")
            batch_calls = []

            def fake_batch(system, user, k):
                task_name = user.split("TASK `", 1)[1].split("`", 1)[0]
                batch_calls.append((task_name, k))
                return [
                    ("no code block", {"input": 10, "output": 5}),
                    (BAD % task_name, {"input": 0, "output": 8}),
                    (GOOD % task_name, {"input": 0, "output": 12}),
                    (BAD % task_name, {"input": 0, "output": 8}),
                ][:k]

            strong_q = list(STEPS)
            p = mech_engine.Project(
                td,
                worker=lambda s, u: ("", {}),
                worker_batch=fake_batch,
                strong=lambda s, u, st=None: (strong_q.pop(0), {"usd": 0.1}),
                box=FakeBox,
                log=lambda m: None,
                worker_bon=4,
            )
            p.plan()
            p.approve()
            FakeBox.grades = [3]
            r = p.run()
            self.assertEqual(r["grade"]["passed"], 3)
            self.assertEqual(batch_calls, [("plate", 4), ("pin", 4)])
            self.assertEqual(p.state["tasks"]["plate"]["by"], "worker")
            self.assertEqual(p.state["tasks"]["plate"]["bon_k"], 4)
            self.assertEqual(p.state["tasks"]["plate"]["bon_passed"], 1)
        finally:
            shutil.rmtree(td, ignore_errors=True)


class P5IdiomsAndP1ConnectorTests(unittest.TestCase):
    def test_idioms_ast_guard_and_bm25_retrieval(self):
        # All builtin idioms must pass AST validation
        for it in idioms.BUILTIN_IDIOMS:
            clean, err = idioms.validate_idiom(it)
            self.assertEqual(err, "", it["id"])
            self.assertIsNotNone(clean)

        # Reject hardcoded concrete dimensions >= 50 in function body
        bad_hardcoded = {
            "id": "bad_box",
            "title": "Hardcoded part",
            "tags": ["box"],
            "code": "def idiom_bad(w, h):\n    return cadlib.box(125.0, w, h)\n",
        }
        clean, err = idioms.validate_idiom(bad_hardcoded)
        self.assertIsNone(clean)
        self.assertIn("hardcoded concrete dimension", err)

        # Reject forbidden imports
        bad_imp = {
            "id": "bad_os",
            "title": "Evil",
            "tags": ["os"],
            "code": "def idiom_evil(a, b):\n    import subprocess\n    return a + b\n",
        }
        clean2, err2 = idioms.validate_idiom(bad_imp)
        self.assertIsNone(clean2)
        self.assertIn("forbidden import", err2)

        # Retrieve Vietnamese & English mechanical queries
        matched = idioms.retrieve_idioms("gối đỡ ổ bi trục bậc có rãnh then", domain="mech", limit=2)
        ids = {m["id"] for m in matched}
        self.assertTrue("pillow_block_housing" in ids or "stepped_shaft_keyway" in ids)

    def test_connector_assembly_se3_tree_propagation_and_timeline(self):
        asm = cadlib.ConnectorAssembly()
        asm.add_root(
            "base",
            None,
            ports={"top_mount": cadlib.Port(origin=(0, 0, 20), normal=(0, 0, 1), x_dir=(1, 0, 0))},
        )
        asm.mate(
            "turret",
            None,
            "bottom_face",
            "base",
            "top_mount",
            ports={
                "bottom_face": cadlib.Port(origin=(0, 0, 0), normal=(0, 0, -1), x_dir=(1, 0, 0)),
                "hinge_pin": cadlib.Port(origin=(0, 30, 50), normal=(1, 0, 0), x_dir=(0, 1, 0)),
            },
            kind="revolute_bearing",
            offset=0.0,
        )
        asm.mate(
            "arm",
            None,
            "hub_in",
            "turret",
            "hinge_pin",
            ports={
                "hub_in": cadlib.Port(origin=(0, 0, 0), normal=(-1, 0, 0), x_dir=(0, 1, 0)),
                "tip": cadlib.Port(origin=(0, 100, 0), normal=(0, 1, 0), x_dir=(0, 0, 1)),
            },
            kind="revolute_bearing",
        )
        # Turret sits on base z=20 -> hinge_pin world origin must be (0, 30, 70), arm tip at (0, 130, 70)!
        hp_w = asm.world_port("turret", "hinge_pin")
        tip_w = asm.world_port("arm", "tip")
        for a, b in zip(hp_w.origin_xyz, (0.0, 30.0, 70.0)):
            self.assertAlmostEqual(a, b, places=5)
        for a, b in zip(tip_w.origin_xyz, (0.0, 130.0, 70.0)):
            self.assertAlmostEqual(a, b, places=5)

        track_turret = asm.to_timeline_track("turret", [(0, 0.0), (60, 90.0)], include_descendants=True)
        self.assertEqual(track_turret["parts"], ["turret", "arm"])
        self.assertEqual(track_turret["pivot"], [0.0, 0.0, 20.0])

        track_arm = asm.to_timeline_track("arm", [(0, 0.0), (60, 45.0)], include_descendants=True)
        self.assertEqual(track_arm["parts"], ["arm"])
        self.assertEqual(track_arm["pivot"], [0.0, 30.0, 70.0])
        self.assertEqual(len(asm.mates()), 2)


@unittest.skipUnless(HAS_ARCH_KERNEL, "Requires `.venv-arch` (`ifcopenshell`, `PIL`, `build123d`, `ortools`)")
class KernelP1P2P3IntegrationTests(unittest.TestCase):
    def test_connector_assembly_on_real_build123d_solids(self):
        base = cadlib.box(60, 60, 15, at=(0, 0, 0), center_xy=True, center_z=False)
        pillar = cadlib.cyl(20, 40, at=(0, 0, 0), axis="z")
        asm = cadlib.ConnectorAssembly()
        asm.add_root("base", base, ports={"top": cadlib.Port((0, 0, 15), (0, 0, 1))})
        asm.mate("pillar", pillar, "bot", "base", "top", ports={"bot": cadlib.Port((0, 0, 0), (0, 0, -1))}, kind="rigid_flush")
        placed = asm.parts()["pillar"]
        bb = cadlib.bbox_info(placed)
        self.assertAlmostEqual(bb.zmin, 15.0, places=4)
        self.assertAlmostEqual(bb.zmax, 55.0, places=4)

    def test_p4_dfm_audit_and_mid_stroke_kinematic_clash_sweep(self):
        from cadfabric.mech import dfm_audit
        # T-shaped cantilever with unsupported downward horizontal overhang at z=20
        stem = cadlib.box(10, 10, 25, at=(0, 0, 0), center_xy=True, center_z=False)
        roof = cadlib.box(40, 20, 5, at=(15, 0, 20), center_xy=True, center_z=False)
        t_part = cadlib.union(stem, roof)
        dfm_3dp = dfm_audit.audit_part_dfm(t_part, process="3dprint", min_wall_mm=1.2)
        self.assertFalse(dfm_3dp["ok"])
        self.assertGreater(dfm_3dp["metrics"]["overhang_area_mm2"], 100.0)

        # Mid-stroke kinematic clash: arm starts at +X (clash-free at t=0), sweeps 180 deg past post at +Y (clashes at t=30!), ends at -X (clash-free at t=60)
        arm = cadlib.box(50, 8, 8, at=(25, 0, 5), center_xy=True, center_z=False)
        post = cadlib.box(10, 10, 20, at=(0, 30, 0), center_xy=True, center_z=False)
        timeline = {
            "frames": 60,
            "tracks": [{"parts": ["arm"], "pivot": [0, 0, 0], "axis": [0, 0, 1], "keys": [[0, 0, 0, 0, 0], [60, 0, 0, 0, 180]]}],
        }
        sweep_res = dfm_audit.audit_kinematic_sweep({"arm": arm, "post": post}, timeline, sample_poses=7)
        self.assertFalse(sweep_res["ok"])
        self.assertGreaterEqual(len(sweep_res["clashes"]), 1)
        self.assertEqual(sweep_res["clashes"][0]["frame"], 30.0)

    def test_visual_judge_som_sheet_and_silent_failure_detector(self):
        from cadfabric import visual_judge
        td = tempfile.mkdtemp(prefix="cf-vj-")
        try:
            items = [
                {"marker": "M1", "name": "BasePlate", "color": "#E63946", "bbox": [0, 0, 0, 100, 100, 15], "tris": []},
                {"marker": "M2", "name": "FloatingPin", "color": "#1D3557", "bbox": [40, 40, 60, 50, 50, 90], "tris": []},
            ]
            out_png = os.path.join(td, "som.png")
            res = visual_judge.run_visual_judge(items, out_png, check_connectivity=True)
            self.assertTrue(os.path.isfile(out_png))
            self.assertFalse(res["ok"])
            self.assertTrue(any("Floating disconnected" in f["issue"] for f in res["deterministic_failures"]))
        finally:
            shutil.rmtree(td, ignore_errors=True)

    def test_p3_auto_structural_framing_3d_steiner_mep_and_proforma(self):
        from cadfabric.arch import cpsat_layout, ifc_builder, mep_router, nl_planner, qto_engine, struct_builder
        opts = cpsat_layout.solve_floorplan_options(
            5000,
            15000,
            [
                {"id": "R1", "name": "Shop", "kind": "shop", "min_w_mm": 4000, "max_w_mm": 5000, "min_d_mm": 5000, "max_d_mm": 8000, "touch_front": True},
                {"id": "R2", "name": "Kitchen", "kind": "kitchen", "min_w_mm": 3500, "max_w_mm": 5000, "min_d_mm": 4500, "max_d_mm": 7500, "touch_rear": True},
            ],
            adjacencies=[("R1", "R2")],
            max_options=2,
        )
        self.assertGreaterEqual(len(opts), 1)
        self.assertIn("proforma", opts[0])
        self.assertGreater(opts[0]["proforma"]["net_to_gross_efficiency_pct"], 50.0)

        spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
        # Clear pre-filled columns/beams to test auto-synthesis from grids + 3D MEP routing
        spec["columns"] = []
        spec["beams"] = []
        struct_builder.ensure_structural_framing(spec)
        mep_router.route_building_mep(spec)
        self.assertGreater(len(spec["columns"]), 6)
        self.assertGreater(len(spec["beams"]), 6)
        self.assertGreater(len(spec["footings"]), 2)
        self.assertGreater(len(spec["mep_runs"]), 6)
        self.assertGreater(len(spec["mep_fittings"]), 4)
        # Verify monotonic 2% gravity slope on horizontal drainage runs
        drain_sloped = [r for r in spec["mep_runs"] if r["system"] == "DRAIN" and r["slope_pct"] > 0]
        self.assertGreater(len(drain_sloped), 0)
        for r in drain_sloped:
            self.assertLess(r["end_mm"][2], r["start_mm"][2])

        td = tempfile.mkdtemp(prefix="cf-ifc-p3-")
        try:
            ifc_path = os.path.join(td, "p3.ifc")
            ifc_res = ifc_builder.compile_ifc4(spec, ifc_path)
            self.assertGreater(ifc_res["counts"]["footings"], 0)
            self.assertGreater(ifc_res["counts"]["pipe_segments"], 6)
            self.assertGreater(ifc_res["counts"]["pipe_fittings"], 4)
            qto = qto_engine.compute_project_qto(spec)
            codes = {r["work_code"] for r in qto["qto_records"]}
            self.assertIn("PPR_WATER_PIPE_M", codes)
            self.assertIn("PVC_DRAIN_D110_M", codes)
            self.assertIn("MEP_FITTING_PPR_PVC_PC", codes)

            # Test v0.22.0 3D Electrical Router + 8-Sheet Engineering Set (KT-01..04 + KC-01 + ME-01..03) + 5 DXFs
            from cadfabric.arch import arch_checks, cost_vn, drawings_2d, elec_router
            elec_router.route_building_electrical(spec)
            self.assertGreaterEqual(len(spec["elec_panels"]), 4)
            self.assertGreater(len(spec["elec_devices"]), 12)
            self.assertGreater(len(spec["elec_runs"]), 12)
            self.assertIn("MSB-MAIN", {p["id"] for p in spec["elec_panels"]})
            ifc_res2 = ifc_builder.compile_ifc4(spec, ifc_path)
            self.assertGreaterEqual(ifc_res2["counts"]["elec_panels"], 4)
            self.assertGreater(ifc_res2["counts"]["cable_segments"], 12)
            qto2 = qto_engine.compute_project_qto(spec)
            codes2 = {r["work_code"] for r in qto2["qto_records"]}
            self.assertIn("ELEC_PANEL_MSB_DB_SET", codes2)
            self.assertIn("ELEC_CONDUIT_WIRE_LIGHT_M", codes2)
            self.assertIn("ELEC_CONDUIT_WIRE_POWER_M", codes2)
            est2 = cost_vn.estimate_project_cost(spec, qto2)
            chk2 = arch_checks.run_all_arch_checks(spec, ifc_path=ifc_path)
            dxfs = drawings_2d.generate_dxf_drawings(spec, td)
            self.assertEqual(len(dxfs), 5)
            pdf_out = drawings_2d.generate_pdf_and_png_sheets(spec, qto2, est2, chk2, td)
            self.assertEqual(len(pdf_out["sheet_pngs"]), 8)
        finally:
            shutil.rmtree(td, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
