"""Control dashboard: asset search & choices (find a real asset before drawing), the flow as runnable/pausable steps,
element locks enforced on every patch path, and AI role settings. Measured behaviour, no network."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from cadfabric import web_arch
from cadfabric.arch import dashboard as D, engine as E
from cadfabric.arch.archviz import asset_search as A, director
from cadfabric.arch.studio import runner

from tests.test_archviz_engine import _reg, _villa_spec


def _rj(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _jl(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f]


def _proj(root, spec=None):
    pd = os.path.join(root, "proj")
    os.makedirs(os.path.join(pd, "revisions", "rev1", "build"), exist_ok=True)
    with open(os.path.join(pd, "revisions", "rev1", "design_spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec or {"name": "T", "project_id": "T", "storeys": [{"id": "F1"}],
                           "fixtures": [{"id": "FX-A", "sku": "FURN-DINING-TABLE-4SEAT", "storey_id": "F1"}]}, f)
    return pd


def _write_declared_outputs(pd, rev, sid):
    """What a real step leaves behind, per the flow contract (fake steps in tests must keep the same contract)."""
    from cadfabric.arch import flow_contract as FC
    rdir = os.path.join(pd, "revisions", rev)
    for rel in FC.load()[sid]["produces"]:
        if rel == "@studio_round":
            p = os.path.join(pd, "studio", rev, "round_1", "markups.json")
        elif rel == "@package_zip":
            p = os.path.join(pd, f"Ho_So_Ban_Giao_{rev}_Full.zip")
        elif rel == "design_spec.json":
            continue
        else:
            p = os.path.join(rdir, rel)
            if rel in ("renders", "archviz/renders/final"):
                p = os.path.join(p, "x.png")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write("{}")


class _Tmp(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self._env = {k: os.environ.get(k) for k in ("CADFABRIC_OFFICE_DIR", "CADFABRIC_CONFIG")}
        os.environ["CADFABRIC_OFFICE_DIR"] = os.path.join(self.td.name, "office")
        os.environ["CADFABRIC_CONFIG"] = os.path.join(self.td.name, "cfg.json")

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.td.cleanup()


class TestSearchRules(unittest.TestCase):
    def test_vietnamese_query_expands_longest_phrase_first(self):
        t = A.expand_query("bàn ăn gỗ", "furniture.dining_table")
        self.assertEqual(t[0], "dining table")
        self.assertIn("wood", t)
        self.assertNotIn("bàn", t)

    def test_size_fit_uses_g13_caps_and_category_minimums(self):
        self.assertTrue(A.size_fit([1134, 706, 800], [1200, 750, 750], category="furniture.dining_table")["fits"])
        self.assertFalse(A.size_fit([1202, 600, 390], [1200, 750, 750], category="furniture.dining_table")["fits"])   # coffee table: too low
        self.assertFalse(A.size_fit([2256, 1390, 877], [1200, 750, 750], category="furniture.dining_table")["fits"])  # too big (> G13 1.10)
        self.assertTrue(A.size_fit([780, 785, 1041], [800, 800, 2100], category="lighting.chandelier")["fits"])     # drop length varies: min 0.4
        self.assertIsNone(A.size_fit(None, [1, 1, 1]))
        fc = A.load_rules()["fixture_choice"]
        g13 = director.load_archviz_rules({})["gates"]["design_furniture_fidelity"]
        self.assertLessEqual(fc["max_footprint_ratio"], g13["footprint_ratio_max"])
        self.assertLessEqual(fc["max_height_ratio"], g13["height_ratio_max"])

    def test_sku_category_is_data(self):
        self.assertEqual(A.category_for_sku("FURN-VIP-ROUND-10SEAT"), "furniture.round_table")
        self.assertEqual(A.category_for_sku("SAN-TOILET-1PC-305"), "sanitary.toilet")
        self.assertEqual(A.category_for_sku("XYZ"), "")

    def test_local_search_with_category_returns_only_that_category(self):
        reg = {"mod_tbl": _reg("mod_tbl", "furniture.dining_table", [1134, 706, 800]), "mod_bowl": _reg("mod_bowl", "prop.tableware", [300, 300, 90])}
        reg["mod_bowl"]["tags"] = ["wooden", "table"]
        with mock.patch.object(A.registry, "load_approved_registry", return_value=reg):
            res = A.search("bàn gỗ", category="furniture.dining_table", online=False, target_mm=[1200, 750, 750])
        self.assertEqual([r["asset_id"] for r in res["results"]], ["mod_tbl"])
        self.assertTrue(res["results"][0]["fit"]["fits"])

    def test_thumbnail_proxy_only_allowlisted_hosts_and_cache_files(self):
        for bad in ("https://evil.example.com/x.png", "http://cdn.polyhaven.com/x.png", "file:/etc/passwd", "javascript:alert(1)"):
            with self.assertRaises(ValueError, msg=bad):
                A.thumbnail(bad)


class TestChoices(_Tmp):
    def _reg(self):
        return {"mod_tbl": _reg("mod_tbl", "furniture.dining_table", [1134, 706, 800]),
                "mod_tea_set_01": _reg("mod_tea_set_01", "prop.tableware_tea", [918, 484, 165]),
                "mod_plate": _reg("mod_plate", "prop.tableware", [272, 269, 38])}

    def test_set_choice_validates_and_element_beats_sku(self):
        pd = _proj(self.td.name)
        with mock.patch.object(A.registry, "load_approved_registry", return_value=self._reg()):
            A.set_choice(pd, "sku:FURN-DINING-TABLE-4SEAT", "An", asset_id="mod_tbl")
            A.set_choice(pd, "el:FX-A", "Bình", keep_procedural=True)
            with self.assertRaises(ValueError):
                A.set_choice(pd, "sku:X", "An", asset_id="mod_not_approved")
            with self.assertRaises(ValueError):
                A.set_choice(pd, "el:FX-A", "An", remove=True)            # a design element cannot be removed from a picture
            with self.assertRaises(ValueError):
                A.set_choice(pd, "../../etc", "An", keep_procedural=True)
            with self.assertRaises(ValueError):
                A.set_choice(pd, "sku:X", "", keep_procedural=True)       # nobody named
        ch = A.load_choices(pd)
        self.assertEqual(A.choice_for(ch, element_id="FX-A", sku="FURN-DINING-TABLE-4SEAT")[0], "el:FX-A")
        self.assertEqual(A.choice_for(ch, element_id="FX-B", sku="FURN-DINING-TABLE-4SEAT")[1]["asset_id"], "mod_tbl")
        self.assertEqual(len(ch["history"]), 2)
        A.set_choice(pd, "el:FX-A", "Bình", clear=True)
        self.assertNotIn("el:FX-A", A.load_choices(pd)["choices"])

    def test_compose_stand_in_keep_and_dressing_choices(self):
        spec = _villa_spec()
        sp = spec["spaces"][0]
        spec["fixtures"] = [{"id": "FX-T1", "storey_id": sp["storey_id"], "space_id": sp["id"], "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [2000, 2000, 0], "rot_deg": 90},
                            {"id": "FX-T2", "storey_id": sp["storey_id"], "space_id": sp["id"], "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [5000, 2000, 0], "rot_deg": 0}]
        reg = self._reg()
        base = director.compose_archviz_scene_manifest(spec, reg, seed=1)
        props = [p["object_id"] for p in base["placements"] if p["parent_element_id"] == "FX-T1"]
        self.assertTrue(props, "dining table dressing rule should place props")
        choices = {"choices": {"sku:FURN-DINING-TABLE-4SEAT": {"asset_id": "mod_tbl", "yaw_deg": 180, "by": "An"},
                               "el:FX-T2": {"keep_procedural": True, "by": "An"},
                               f"obj:{props[0]}": {"remove": True, "by": "An"}}}
        man = director.compose_archviz_scene_manifest(spec, reg, seed=1, choices=choices)
        uc = [g for g in man["group_replacements"] if g["rule_id"] == "user_choice"]
        self.assertEqual([g["parent_element_id"] for g in uc], ["FX-T1"])           # FX-T2 kept procedural (element beats SKU)
        g = uc[0]
        self.assertEqual(g["face"], "fixture")
        self.assertAlmostEqual(g["fixture_rot_deg"], 270.0)
        self.assertEqual(g["candidate_assets"][0]["asset_id"], "mod_tbl")
        self.assertLessEqual(g["max_footprint_ratio"], 1.10)
        self.assertGreater(g["min_height_ratio"], 0)
        import re
        rx = re.compile(g["part_regex"])
        self.assertTrue(rx.match("FX-T1_Top") and rx.match("FX-T1"))
        self.assertFalse(rx.match("FX-T1_ChSeat_1") or rx.match("FX-T10_Top") or rx.match("FX-T1_VipChBack_2"))
        self.assertFalse([x for x in man["group_replacements"] if x["parent_element_id"] == "FX-T2"])   # no chair swap either
        self.assertNotIn(props[0], [p["object_id"] for p in man["placements"]])
        acts = {(c["key"], c["action"]) for c in man["applied_choices"]}
        self.assertIn((f"obj:{props[0]}", "removed"), acts)
        self.assertIn(("el:FX-T2", "keep_procedural"), acts)

    def test_unapproved_choice_is_ignored_and_reported(self):
        spec = _villa_spec()
        sp = spec["spaces"][0]
        spec["fixtures"] = [{"id": "FX-T1", "storey_id": sp["storey_id"], "space_id": sp["id"], "sku": "FURN-DINING-TABLE-4SEAT", "pos_mm": [2000, 2000, 0]}]
        man = director.compose_archviz_scene_manifest(spec, self._reg(), seed=1,
                                                      choices={"choices": {"el:FX-T1": {"asset_id": "mod_gone", "by": "An"}}})
        self.assertFalse([g for g in man["group_replacements"] if g["rule_id"] == "user_choice"])
        self.assertEqual(man["applied_choices"][0]["action"], "ignored")


class TestFlow(_Tmp):
    def test_base_flow_valid_and_validation_rejects_bad(self):
        flow, src = D.load_flow(None)
        self.assertEqual(src, "base")
        self.assertEqual(D.validate_flow(flow), [])
        self.assertTrue(D.validate_flow({"steps": [{"id": "build"}, {"id": "interior"}]}))          # order
        self.assertTrue(D.validate_flow({"steps": [{"id": "os.system"}]}))
        self.assertTrue(D.validate_flow({"steps": [{"id": "archviz", "params": {"samples": "9"}}]}))
        self.assertTrue(D.validate_flow({"steps": [{"id": "archviz", "params": {"samples": True}}]}))
        self.assertTrue(D.validate_flow({"steps": [{"id": "archviz", "params": {"shots": ["../x"]}}]}))
        self.assertTrue(D.validate_flow({"steps": [{"id": "archviz", "params": {"cmd": "x"}}]}))

    def _fake_steps(self, calls, fail=None):
        def mk(sid):
            def fn(pd, rev, p, log):
                calls.append((sid, dict(p)))
                if sid == fail:
                    raise RuntimeError("boom")
                _write_declared_outputs(pd, rev, sid)             # a real step leaves what its contract says
                return {"ok": sid}
            return fn
        return {k: mk(k) for k in D.STEP_FUNCS}

    def test_run_pauses_before_breakpoint_resumes_and_records_state(self):
        pd = _proj(self.td.name)
        calls = []
        flow, _ = D.load_flow(pd)
        for s in flow["steps"]:
            s["pause_before"] = s["id"] == "package"                           # a person's breakpoint (none by default)
        D.save_flow(flow, "project", pd)
        with mock.patch.dict(D.STEP_FUNCS, self._fake_steps(calls)):
            r = D.run_flow(pd, "rev1", params={"archviz": {"samples": 8}})
            self.assertEqual(r["outcome"], "paused")
            self.assertEqual(r["paused_before"], "package")
            self.assertEqual([c[0] for c in calls], ["interior", "site", "build", "edit", "codecheck", "coordination", "sun", "structure", "archviz", "scorecard", "documents", "permit", "studio", "requirements", "decisions"])
            self.assertEqual(dict(calls)["archviz"]["samples"], 8)                       # run-only override
            r2 = D.run_flow(pd, "rev1", start="package")                       # the step a run starts at is not paused
            self.assertEqual(r2["ran"], ["package"])
        st = _rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))
        self.assertEqual(st["steps"]["archviz"]["status"], "ok")
        self.assertEqual(st["run"]["status"], "done")

    def test_error_stops_run_stop_flag_and_only(self):
        pd = _proj(self.td.name)
        calls = []
        with mock.patch.dict(D.STEP_FUNCS, self._fake_steps(calls, fail="archviz")):
            r = D.run_flow(pd, "rev1")
            self.assertEqual((r["outcome"], r["ran"]), ("error", ["interior", "site", "build", "edit", "codecheck", "coordination", "sun", "structure"]))
            calls.clear()
            r = D.run_flow(pd, "rev1", only=["scorecard"])
            self.assertEqual([c[0] for c in calls], ["scorecard"])
            calls.clear()
            r = D.run_flow(pd, "rev1", should_stop=lambda: True)
            self.assertEqual((r["outcome"], calls), ("stopped", []))
        st = _rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))
        self.assertIn("boom", st["steps"]["archviz"]["error"])
        self.assertEqual({x["id"]: x["status"] for x in D.flow_status(pd, "rev1")["steps"]}["archviz"], "LỖI")

    def test_status_from_disk_marks_stale_steps(self):
        pd = _proj(self.td.name)
        rd = os.path.join(pd, "revisions", "rev1")
        for rel in ("build/design.ifc", "build/check_report.json", "cost/estimate.json", "build/element_map.json",
                    "archviz/scene/scene_manifest.json", "archviz/reports/qa_report.json", "archviz/renders/final/01.png"):
            os.makedirs(os.path.dirname(os.path.join(rd, rel)), exist_ok=True)
            open(os.path.join(rd, rel), "w").close()
        old = time.time() - 100
        for rel in ("archviz/scene/scene_manifest.json", "archviz/reports/qa_report.json", "archviz/renders/final/01.png"):
            os.utime(os.path.join(rd, rel), (old, old))                             # renders older than the build
        st = {s["id"]: s["status"] for s in D.flow_status(pd, "rev1")["steps"]}
        self.assertEqual(st["build"], "XONG")
        self.assertEqual(st["archviz"], "CŨ")
        self.assertEqual(st["interior"], "CHƯA_CHẠY")

    def test_a_person_changing_a_step_input_makes_its_output_old(self):
        pd = _proj(self.td.name)
        rd = os.path.join(pd, "revisions", "rev1")
        os.makedirs(os.path.join(rd, "site"), exist_ok=True)
        open(os.path.join(rd, "site", "site_intake.json"), "w").write("{}")
        old = time.time() - 100
        os.utime(os.path.join(rd, "site", "site_intake.json"), (old, old))
        os.utime(os.path.join(rd, "design_spec.json"), (old - 100, old - 100))          # the design is older than the output: not the reason
        st = lambda: {s["id"]: s for s in D.flow_status(pd, "rev1")["steps"]}["site"]   # noqa: E731
        self.assertEqual(st()["status"], "XONG")
        os.makedirs(os.path.join(pd, "inputs", "data", "planning_cert"), exist_ok=True)
        open(os.path.join(pd, "inputs", "data", "planning_cert", "planning.json"), "w").write("{}")      # typed now, after the output
        self.assertEqual((st()["status"], st()["stale_because"]), ("CŨ", os.path.join("inputs", "data", "planning_cert", "planning.json")))
        os.makedirs(os.path.join(pd, "inputs", "data", "unit_prices"), exist_ok=True)                    # a folder no step reads
        self.assertEqual({s["id"]: s["status"] for s in D.flow_status(pd, "rev1")["steps"]}["codecheck"], "CHƯA_CHẠY")

    def test_saved_layer_wins(self):
        pd = _proj(self.td.name)
        flow, _ = D.load_flow(pd)
        flow["steps"][0]["enabled"] = False
        D.save_flow(flow, "project", pd)
        f2, src = D.load_flow(pd)
        self.assertEqual((src, f2["steps"][0]["enabled"]), ("project", False))
        with self.assertRaises(ValueError):
            D.save_flow({"steps": [{"id": "nope"}]}, "project", pd)
        self.assertTrue(D.reset_flow("project", pd))
        self.assertEqual(D.load_flow(pd)[1], "base")


class TestLocks(_Tmp):
    def test_locked_element_blocks_patch_and_auto_fix_drops_only_that_op(self):
        pd = _proj(self.td.name)
        D.set_lock(pd, "FX-A", "An", "chủ đầu tư chốt")
        ops = [{"op": "replace_fixture_sku", "target_id": "FX-A", "new_sku": "X"}, {"op": "set_storey_height", "storey_id": "F2", "height_mm": 3600}]
        self.assertEqual([b["index"] for b in D.locked_ops(pd, {"operations": ops})], [0])
        with self.assertRaises(ValueError):
            E.patch_and_diff(pd, "rev1", "rev2", {"operations": ops})
        self.assertFalse(os.path.isdir(os.path.join(pd, "revisions", "rev2")))
        self.assertEqual(D.drop_locked_ops(pd, ops), ops[1:])
        D.set_lock(pd, "F2", "An")                                            # a locked storey covers ops naming it
        self.assertEqual(len(D.locked_ops(pd, {"operations": ops})), 2)
        D.set_lock(pd, "FX-A", "An", unlock=True)
        self.assertEqual([b["ids"] for b in D.locked_ops(pd, {"operations": ops})], [["F2"]])
        with self.assertRaises(ValueError):
            D.set_lock(pd, "x/../y", "An")
        with self.assertRaises(ValueError):
            D.set_lock(pd, "FX-A", " ")

    def test_studio_apply_skips_locked_ops_and_records_them(self):
        pd = _proj(self.td.name)
        D.set_lock(pd, "FX-A", "An")
        os.makedirs(runner._round_dir(pd, "rev1", 1), exist_ok=True)
        ms = [{"id": "M1", "title_vi": "t", "role": "KS_PCCC"}]
        ops = [{"op": "replace_fixture_sku", "target_id": "FX-A"}, {"op": "set_storey_height", "storey_id": "F1", "height_mm": 3500}]
        with mock.patch.object(E, "patch_and_diff") as pdiff:
            rec = runner._apply(pd, "rev1", 1, ms, ops, "An", build=False)
        self.assertEqual(pdiff.call_args[0][3]["operations"], ops[1:])
        self.assertEqual(rec["skipped_locked"], [{"op": "replace_fixture_sku", "ids": ["FX-A"]}])
        with self.assertRaises(ValueError):
            runner._apply(pd, "rev1", 1, ms, ops[:1], "An", build=False)


class TestRolesAndWeb(_Tmp):
    def test_roles_save_whitelist_and_validation(self):
        cfg = {"advisors": [{"id": "claude"}]}
        with self.assertRaises(ValueError):
            D.save_ai_roles({"key_file": "/tmp/x"}, cfg)
        with self.assertRaises(ValueError):
            D.save_ai_roles({"planner": "evil;rm"}, cfg)
        with self.assertRaises(ValueError):
            D.save_ai_roles({"mech_budget_usd": 1e9}, cfg)
        out = D.save_ai_roles({"planner": "claude", "planner_effort": "high", "mech_agent_edit": False, "mech_budget_usd": "12"}, cfg)
        self.assertEqual(out["mech_budget_usd"], 12.0)
        saved = _rj(os.environ["CADFABRIC_CONFIG"])
        self.assertEqual((saved["planner"], saved["mech_agent_edit"]), ("claude", False))

    def test_web_handlers_local_only_and_job_runner(self):
        remote = mock.Mock(local=False)
        for fn in (web_arch.flow_state, web_arch.assets_state, web_arch.locks_state, web_arch.roles_state, web_arch.job_state):
            self.assertEqual(fn(remote, "", {})[0], 403)
        self.assertEqual(web_arch.flow_run(remote, "", {})[0], 403)
        sess = mock.Mock(local=True, cfg={})
        self.assertEqual(web_arch.flow_run(sess, self.td.name, {})[0], 400)     # not an arch project
        pd = _proj(self.td.name)
        code, body = web_arch.flow_run(sess, pd, {"params": {"archviz": {"samples": "x"}}})
        self.assertEqual(code, 400)
        with mock.patch.object(D, "run_flow", side_effect=lambda *a, **k: (k["log"]("hi"), {"outcome": "done"})[1]):
            code, body = web_arch.flow_run(sess, pd, {"only": ["build"]})
            self.assertEqual(code, 200)
            for _ in range(50):
                if web_arch.job_state(sess, pd, {})[1]["status"] != "running":
                    break
                time.sleep(0.05)
        j = web_arch.job_state(sess, pd, {})[1]
        self.assertEqual(j["status"], "done")
        self.assertTrue(any("hi" in x for x in j["log"]))
        self.assertEqual(web_arch.shot_image(sess, pd, {"rev": ["rev1"], "name": ["../design_spec.json"]})[0], 400)


class TestTraceAndHistory(_Tmp):
    """ADK-style events, before/after-model callbacks (budget guard), artifact fingerprints and rewind."""

    def _fake_model(self, who="Qwen", kind="model", usage=None, fail=False):
        from cadfabric import activity
        with activity.track(who, kind, 10) as act:
            act.add_usage("m-test", usage if usage is not None else {"prompt_tokens": 100, "completion_tokens": 20})
            if fail:
                raise RuntimeError("model down")

    def test_calls_recorded_only_inside_active_run_and_threads_via_in_context(self):
        import threading
        from cadfabric import trace as T
        tr = T.Trace(os.path.join(self.td.name, "ev.jsonl"))
        self._fake_model()                                                     # no run active: not recorded
        with T.active(tr):
            self._fake_model(usage={"input": 10, "output": 5, "usd": 0.25})
            th = threading.Thread(target=self._fake_model)                     # plain thread: outside the run (another window's chat)
            th.start(); th.join()
            th = threading.Thread(target=T.in_context(self._fake_model))
            th.start(); th.join()
            with self.assertRaises(RuntimeError):
                self._fake_model(fail=True)
        evs = _jl(tr.path)
        calls = [e for e in evs if e["type"] == "model_call"]
        self.assertEqual(len(calls), 3)
        self.assertEqual((calls[0]["input"], calls[0]["output"], calls[0]["usd"], calls[0]["model"]), (10, 5, 0.25, "m-test"))
        self.assertIn("model down", calls[2]["error"])
        self.assertEqual(tr.totals["calls"], 3)

    def test_qwen_client_reports_model_and_tokens(self):
        from cadfabric import llm, trace as T

        class R:
            headers = {"Content-Type": "application/json"}

            def read(self):
                return json.dumps({"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 321, "completion_tokens": 12}}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        tr = T.Trace(os.path.join(self.td.name, "ev.jsonl"))
        with T.active(tr), mock.patch.object(llm.urllib.request, "urlopen", return_value=R()), mock.patch.object(llm, "tcp_probe"):
            out = llm.LLM({"url": "http://127.0.0.1:1/v1/chat/completions", "model": "qwen-x"}).chat([{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
        self.assertEqual(out["content"], "ok")
        c = [e for e in _jl(tr.path) if e["type"] == "model_call"][0]
        self.assertEqual((c["who"], c["model"], c["input"], c["output"], c["usage_known"]), ("Qwen", "qwen-x", 321, 12, True))

    def test_budget_refuses_next_call(self):
        from cadfabric import trace as T
        tr = T.Trace(os.path.join(self.td.name, "ev.jsonl"), budget={"max_usd": 0.5, "max_model_calls": None})
        with T.active(tr):
            self._fake_model(kind="cli", usage={"input": 1, "output": 1, "usd": 0.6})
            with self.assertRaises(T.BudgetExceeded):
                self._fake_model(kind="cli")
        tr2 = T.Trace(os.path.join(self.td.name, "ev2.jsonl"), budget={"max_model_calls": 2})
        with T.active(tr2):
            self._fake_model(); self._fake_model()
            with self.assertRaises(T.BudgetExceeded):
                self._fake_model()
        self.assertEqual(tr2.totals["refused"], 1)
        self.assertTrue(any(e["type"] == "budget_stop" for e in _jl(tr2.path)))

    def test_flow_budget_is_validated(self):
        self.assertEqual(D.validate_flow({"steps": [], "budget": {"max_usd": 2, "max_model_calls": None, "keep_runs": 10}}), [])
        self.assertTrue(D.validate_flow({"steps": [], "budget": {"max_usd": -1}}))
        self.assertTrue(D.validate_flow({"steps": [], "budget": {"max_usd": "5"}}))
        self.assertTrue(D.validate_flow({"steps": [], "budget": {"shell": 1}}))

    def _steps(self, content):
        def build(pd, rev, p, log):
            log("dựng")
            self._fake_model(usage={"input": 7, "output": 3, "usd": 0})
            _write_declared_outputs(pd, rev, "build")
            f = os.path.join(pd, "revisions", rev, "build", "design.ifc")
            with open(f, "w") as fh:
                fh.write(content["ifc"])
            return {"ok": True}

        def other(pd, rev, p, log):
            return {}
        fs = {k: other for k in D.STEP_FUNCS}
        fs["build"] = build
        return fs

    def test_run_history_events_output_diff_rerun_and_prune(self):
        pd = _proj(self.td.name)
        content = {"ifc": "A"}
        with mock.patch.dict(D.STEP_FUNCS, self._steps(content)):
            r1 = D.run_flow(pd, "rev1", only=["build"], params={"archviz": {"samples": 4}}, by="An")
            r2 = D.run_flow(pd, "rev1", only=["build"], by="An")                 # same output -> 0 changed
            content["ifc"] = "B"
            r3 = D.run_flow(pd, "rev1", only=["build"], by="Bình")               # changed design.ifc
        self.assertEqual(r1["totals"]["calls"], 1)
        runs = D.list_runs(pd, "rev1")["runs"]
        self.assertEqual([x["run_id"] for x in runs], [r3["run_id"], r2["run_id"], r1["run_id"]])
        by_id = {x["run_id"]: x for x in runs}
        self.assertEqual(by_id[r1["run_id"]]["steps"][0]["changed"], 4)        # first run: the 4 files the flow tracks for build are new
        self.assertEqual(by_id[r2["run_id"]]["steps"][0]["changed"], 0)
        self.assertEqual(by_id[r3["run_id"]]["steps"][0]["changed"], 1)
        self.assertEqual((by_id[r1["run_id"]]["tokens_in"], by_id[r1["run_id"]]["model_calls"], by_id[r1["run_id"]]["by"]), (7, 1, "An"))
        det = D.run_detail(pd, "rev1", r3["run_id"])
        end = next(e for e in det["events"] if e["type"] == "step_end")
        self.assertEqual(end["outputs_diff"]["changed"], [os.path.join("revisions", "rev1", "build", "design.ifc")])
        self.assertTrue(any(e["type"] == "log" and e["text"] == "dựng" and e["step"] == "build" for e in det["events"]))
        self.assertEqual(D.rerun_request(pd, "rev1", r1["run_id"]),
                         {"start": None, "stop_after": None, "only": ["build"], "params": {"archviz": {"samples": 4}}})
        evil = os.path.join(pd, "revisions", "rev1", "flow", "evil")             # a readable events file outside runs/
        os.makedirs(evil)
        with open(os.path.join(evil, "events.jsonl"), "w") as f:
            f.write('{"type": "run_start"}\n')
        for bad in ("../evil", "20261209T000000Z/../../evil", ""):
            with self.assertRaises(ValueError):
                D.run_detail(pd, "rev1", bad)
        D._prune_runs(os.path.join(pd, "revisions", "rev1"), 2)
        self.assertEqual(len(D.list_runs(pd, "rev1")["runs"]), 2)

    def test_web_rerun_replays_request(self):
        pd = _proj(self.td.name)
        with mock.patch.dict(D.STEP_FUNCS, self._steps({"ifc": "A"})):
            r1 = D.run_flow(pd, "rev1", only=["build"], params={"archviz": {"samples": 4}}, by="An")
        sess = mock.Mock(local=True, cfg={})
        seen = {}
        with mock.patch.object(web_arch, "_start_job", side_effect=lambda kind, fn, meta: (seen.update(meta), (200, {"ok": True}))[1]):
            code, _ = web_arch.flow_rerun(sess, pd, {"rev": "rev1", "id": r1["run_id"], "by": "Bình"})
        self.assertEqual((code, seen["only"]), (200, ["build"]))
        self.assertEqual(web_arch.flow_rerun(sess, pd, {"rev": "rev1", "id": "../x"})[0], 400)
        self.assertEqual(web_arch.run_detail(sess, pd, {"rev": ["../rev1"], "id": [r1["run_id"]]})[0], 400)
        self.assertEqual(web_arch.runs_list(mock.Mock(local=False), pd, {})[0], 403)


class TestHeavyJobSafety(_Tmp):
    """2026-12-09: a render ran the machine out of RAM; the OOM killer took the user's Chrome and the run."""

    def test_disk_guard_refuses_when_nearly_full(self):
        logs = []
        with self.assertRaises(RuntimeError) as cm:
            D._disk_guard(self.td.name, logs.append, "diễn họa", free_gb=0.8)
        self.assertIn("0.8 GB trống < 2 GB", str(cm.exception))
        D._disk_guard(self.td.name, logs.append, "diễn họa", free_gb=50)
        self.assertTrue(any("đĩa trống 50" in x for x in logs))
        with mock.patch.dict(os.environ, {"CADFABRIC_TUNE_ARCH__ARCHVIZ__MIN_FREE_DISK_GB": "0"}):
            D._disk_guard(self.td.name, logs.append, "diễn họa", free_gb=0.1)       # 0 = off

    def test_ram_guard_refuses_before_blender_and_records_it(self):
        from cadfabric import trace as T
        logs = []
        tr = T.Trace(os.path.join(self.td.name, "ev.jsonl"))
        with T.active(tr), mock.patch.object(D, "mem_available_gb", return_value=3.5):
            with self.assertRaises(RuntimeError) as cm:
                D._ram_guard({"min_free_ram_gb": 6}, logs.append, "diễn họa")
            self.assertIn("3.5 GB < 6 GB", str(cm.exception))
            D._ram_guard({"min_free_ram_gb": 0}, logs.append, "diễn họa")            # 0 = off
        with mock.patch.object(D, "mem_available_gb", return_value=None):
            D._ram_guard({"min_free_ram_gb": 6}, logs.append, "diễn họa")            # cannot read (Windows): warn, go on
        self.assertTrue(any("không đọc được RAM" in x for x in logs))
        chk = [e for e in _jl(tr.path) if e["type"] == "ram_check"][0]
        self.assertEqual((chk["need_gb"], chk["available_gb"], chk["ok"]), (6, 3.5, False))
        with mock.patch.object(D, "mem_available_gb", return_value=1.0):
            with self.assertRaises(RuntimeError):
                D._step_archviz(_proj(self.td.name), "rev1", {"min_free_ram_gb": 6}, logs.append)
        base, _ = D.load_flow(None)
        self.assertTrue(all((s.get("params") or {}).get("min_free_ram_gb") for s in base["steps"] if s["id"] in ("archviz",)))

    def test_dead_run_shows_interrupted_not_running(self):
        pd = _proj(self.td.name)
        rdir = os.path.join(pd, "revisions", "rev1")
        rid = "20261209T120722Z"
        os.makedirs(os.path.join(rdir, "flow", "runs", rid))
        dead = 2 ** 22 + 12345                                                   # above pid_max: never alive
        with open(os.path.join(rdir, "flow", "runs", rid, "events.jsonl"), "w") as f:
            f.write(json.dumps({"type": "run_start", "run_id": rid, "pid": dead, "t": D._now(), "ts": time.time()}) + "\n")
            f.write(json.dumps({"type": "step_start", "step": "archviz", "ts": time.time()}) + "\n")
        D._write_json(os.path.join(rdir, "flow", "state.json"),
                      {"run": {"id": rid, "pid": dead, "status": "running"}, "steps": {"archviz": {"status": "running", "started": D._now()}}})
        self.assertEqual(D.list_runs(pd, "rev1")["runs"][0]["outcome"], "interrupted")
        st = {s["id"]: s for s in D.flow_status(pd, "rev1")["steps"]}["archviz"]
        self.assertEqual(st["status"], "LỖI")
        self.assertIn("tiến trình", st["last_run"]["error"])
        D._write_json(os.path.join(rdir, "flow", "state.json"),                 # a later live run must not revive the dead run's step
                      {"run": {"id": "20261209T130000Z", "pid": os.getpid(), "status": "done"},
                       "steps": {"archviz": {"status": "running", "started": D._now(), "run_id": rid}}})
        self.assertEqual({s["id"]: s for s in D.flow_status(pd, "rev1")["steps"]}["archviz"]["status"], "LỖI")
        D._write_json(os.path.join(rdir, "flow", "state.json"),                 # this process: still running
                      {"run": {"id": rid, "pid": os.getpid(), "status": "running"}, "steps": {"archviz": {"status": "running", "started": D._now()}}})
        self.assertEqual({s["id"]: s for s in D.flow_status(pd, "rev1")["steps"]}["archviz"]["status"], "ĐANG_CHẠY")

    @unittest.skipUnless(os.path.exists("/proc/self/oom_score_adj"), "Linux only")
    def test_heavy_programs_are_killed_first_when_ram_runs_out(self):
        import subprocess
        from cadfabric.proc import oom_first
        p = subprocess.Popen(oom_first(["sleep", "3"]))
        try:
            for _ in range(50):
                with open(f"/proc/{p.pid}/comm") as f:
                    if f.read().strip() == "sleep":
                        break
                time.sleep(0.02)
            with open(f"/proc/{p.pid}/oom_score_adj") as f:
                self.assertEqual(f.read().strip(), "1000")
        finally:
            p.kill(); p.wait()
        self.assertEqual(subprocess.run(oom_first(["sh", "-c", "exit 7"])).returncode, 7)
        self.assertEqual(subprocess.run(oom_first(["printf", "%s|", "a b", "$HOME"]), capture_output=True, text=True).stdout, "a b|$HOME|")


class TestUxDefaults(_Tmp):
    """Jobs-style review 2026-12-09: propose only what is right, never ask what the machine knows, keep saved flows current."""

    def _r(self, name, match, head, fits=True, source="polyhaven", importable=True):
        return {"name": name, "source": source, "match": match, "head": head, "fit": {"fits": fits}, "importable": importable}

    def test_suggestion_needs_fit_relevance_and_head_term(self):
        rules = A.load_rules()
        aircon = self._r("Exterior Aircon Unit", 0, False)                # same size, only a broad provider category
        console = self._r("Chinese Console Table", 3.0, False)           # 'table' but not 'round table'
        big = self._r("Round Table XL", 6, True, fits=False)
        nolic = self._r("Round Table Pro", 6, True, importable=False)
        good = self._r("Round Wooden Table", 5.5, True)
        weak = self._r("Round Table Decal", 1.0, True)                       # words present only in a description-like hit
        self.assertIsNone(A.suggestion([aircon, console, big, nolic, weak], rules))
        self.assertIs(A.suggestion([aircon, console, big, nolic, good], rules), good)
        local = self._r("mod_x", 3, True, source="local", importable=False)
        self.assertIs(A.suggestion([local], rules), local)

    def test_polyhaven_rows_carry_match_and_head(self):
        idx = {"aircon": {"name": "Exterior Aircon Unit", "tags": ["aircon"], "categories": ["appliances"], "dimensions": [800, 300, 600]},
               "rt": {"name": "Round Wooden Table", "tags": ["table", "wooden"], "categories": ["furniture", "table"], "dimensions": [1800, 1800, 760]}}
        rules = A.load_rules()
        rules["category_terms"]["appliance.kitchen"]["polyhaven_categories"] = ["appliances"]
        with mock.patch.object(A, "polyhaven_index", return_value=idx):
            rows = {r["provider_id"]: r for r in A._search_polyhaven(["stove", "fridge", "kitchen"], "model_3d", "appliance.kitchen", rules, {}, True, 10)}
            self.assertEqual(rows["aircon"]["match"], 0)
            rows = {r["provider_id"]: r for r in A._search_polyhaven(["round table", "table"], "model_3d", "furniture.round_table", rules, {}, True, 10)}
            self.assertTrue(rows["rt"]["head"])
        self.assertFalse(A._head_hit(["round table", "table"], "Chinese Console Table", ["wooden"], ["furniture", "table"]))
        self.assertTrue(A._head_hit(["coffee table"], "Gothic Coffee Table", [], []))
        self.assertTrue(A._head_hit(["chandelier"], "x", ["Chandeliers"], []))

    def test_saved_flow_inherits_new_labels_and_params_but_keeps_choices(self):
        pd = _proj(self.td.name)
        base, _ = D.load_flow(None)
        old = json.loads(json.dumps(base))
        for st in old["steps"]:                                                # a flow saved before short_vi / min_free_ram_gb existed
            st.pop("short_vi", None)
            (st.get("params") or {}).pop("min_free_ram_gb", None)
        ai = [x["id"] for x in old["steps"]].index("archviz")
        old["steps"][ai]["pause_before"] = True
        old["steps"][ai]["params"]["samples"] = 12
        with open(os.path.join(pd, "flow_steps.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        f2, src = D.load_flow(pd)
        av = f2["steps"][ai]
        self.assertEqual((src, av["short_vi"], av["pause_before"], av["params"]["samples"], av["params"]["min_free_ram_gb"]),
                         ("project", "Diễn họa & Render", True, 12, 6))
        D.save_flow(f2, "project", pd)
        saved = _rj(os.path.join(pd, "flow_steps.json"))
        self.assertNotIn("short_vi", saved["steps"][ai])                        # labels equal to base are not frozen into the copy
        self.assertTrue(saved["steps"][ai]["pause_before"])
        custom = json.loads(json.dumps(f2))
        custom["steps"][0]["short_vi"] = "Nội thất riêng"
        D.save_flow(custom, "project", pd)
        self.assertEqual(D.load_flow(pd)[0]["steps"][0]["short_vi"], "Nội thất riêng")

    def test_revisions_sorted_by_number_and_user_named_without_asking(self):
        self.assertEqual(sorted(["rev1", "rev10", "rev2", "rev15", "rev9"], key=web_arch._rev_key), ["rev1", "rev2", "rev9", "rev10", "rev15"])
        pd = _proj(self.td.name)
        for r in ("rev2", "rev10"):
            os.makedirs(os.path.join(pd, "revisions", r))
        code, out = web_arch.studio_state(mock.Mock(local=True, cfg={}), pd, {})
        self.assertEqual(code, 200)
        self.assertEqual(out["revisions"], ["rev1", "rev2", "rev10"])
        self.assertIsInstance(out["default_who"], str)
        with mock.patch("getpass.getuser", return_value="kts_an"), mock.patch.dict("sys.modules", {"pwd": None}):
            self.assertEqual(web_arch.default_who(), "kts_an")


if __name__ == "__main__":
    unittest.main()


class TestOutsideRunsShow(_Tmp):
    """Work started in the chat / CLI calls the engine directly: it must show in the dashboard like a dashboard run."""

    def setUp(self):
        super().setUp()
        from cadfabric.arch import flow_record
        self.FR = flow_record
        flow_record.set_origin("")
        self.addCleanup(flow_record.set_origin, "")

    def test_direct_call_is_a_one_step_run_and_lights_the_node(self):
        pd = _proj(self.td.name)
        seen = {}

        @self.FR.recorded("scorecard", "rev1")
        def fake_scorecard(project_dir, rev="rev1"):
            seen["during"] = {s["id"]: s["status"] for s in D.flow_status(project_dir, "rev1")["steps"]}["scorecard"]
            os.makedirs(os.path.join(project_dir, "revisions", rev, "qa"), exist_ok=True)
            return {"ok": True}

        self.FR.set_origin("khung chat")
        self.assertEqual(fake_scorecard(pd, rev="rev1"), {"ok": True})
        self.assertEqual(seen["during"], "ĐANG_CHẠY")
        st = _rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))
        self.assertEqual(st["steps"]["scorecard"]["status"], "ok")
        self.assertEqual(st["steps"]["scorecard"]["origin"], "khung chat")
        runs = D.list_runs(pd, "rev1")["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["by"], "khung chat")
        self.assertEqual(runs[0]["outcome"], "done")

    def test_error_is_recorded_and_still_raised(self):
        pd = _proj(self.td.name)

        @self.FR.recorded("archviz", "rev1")
        def boom(project_dir, rev="rev1"):
            raise RuntimeError("Blender chết")

        with self.assertRaises(RuntimeError):
            boom(pd, "rev1")
        step = {s["id"]: s for s in D.flow_status(pd, "rev1")["steps"]}["archviz"]
        self.assertEqual(step["status"], "LỖI")
        self.assertIn("Blender chết", step["last_run"]["error"])
        self.assertEqual(D.list_runs(pd, "rev1")["runs"][0]["outcome"], "error")

    def test_inside_a_dashboard_run_no_second_run(self):
        pd = _proj(self.td.name)

        @self.FR.recorded("build", "rev1")
        def inner(project_dir, rev="rev1"):
            return {"x": 1}

        def step_fn(p, rev, params, log):
            inner(p, rev=rev)
            return {}
        with mock.patch.dict(D.STEP_FUNCS, {k: (lambda *a, **k2: {}) for k in D.STEP_FUNCS}):
            with mock.patch.dict(D.STEP_FUNCS, {"build": step_fn}):
                D.run_flow(pd, "rev1", only=["build"], by="tester")
        runs = D.list_runs(pd, "rev1")["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["by"], "tester")
        evs = D._read_events(os.path.abspath(os.path.join(pd, "revisions", "rev1")), runs[0]["run_id"])
        self.assertEqual([e["type"] for e in evs].count("step_start"), 1)

    def test_no_revision_or_unknown_step_does_nothing(self):
        empty = os.path.join(self.td.name, "empty")
        os.makedirs(empty)

        @self.FR.recorded("build", "rev1")
        def f(project_dir, rev="rev1"):
            return 7
        self.assertEqual(f(empty), 7)
        self.assertFalse(os.path.exists(os.path.join(empty, "revisions")))

    def test_rev_default_follows_the_decorated_function(self):
        pd = _proj(self.td.name)

        @self.FR.recorded("package", "rev1")
        def f(project_dir, rev="rev1"):
            return 1
        f(pd)
        self.assertEqual(_rj(os.path.join(pd, "revisions", "rev1", "flow", "state.json"))["steps"]["package"]["status"], "ok")

    def test_engine_functions_are_recorded(self):
        from cadfabric.arch.archviz import pipeline
        for fn in (E.build_full_bim_package, E.render_architectural_views, E.generate_project_scorecard, E.package_handover_zip,
                   pipeline.run_archviz_studio, runner.run_studio):
            self.assertTrue(hasattr(fn, "__wrapped__"), fn.__name__)

    def test_chat_state_and_empty_project_flow(self):
        empty = os.path.join(self.td.name, "new_project")
        os.makedirs(empty)
        code, out = web_arch.flow_state(mock.Mock(local=True, cfg={}), empty, {})
        self.assertEqual(code, 200)
        self.assertTrue(out["empty"])
        self.assertEqual({s["status"] for s in out["steps"]}, {"CHƯA_CHẠY"})
        self.assertIn("arch-research", out["flow"]["chat_phases"])
        sess = mock.Mock(local=True, cfg={"design_mode": "arch"}, busy=True, phase={"what": "arch-build", "step": 3, "total": 5}, busy_since=1.0)
        code, j = web_arch.job_state(sess, "", {})
        self.assertEqual(j["chat"]["phase"]["what"], "arch-build")
        self.assertTrue(j["chat"]["busy"])
        sess.busy = False
        self.assertIsNone(web_arch.job_state(sess, "", {})[1]["chat"]["phase"])
        code, st = web_arch.studio_state(mock.Mock(local=True, cfg={}), empty, {})
        self.assertEqual(st["workspace"], empty)

    def test_dashboard_window_may_show_its_page_only(self):
        from cadfabric import navguard
        home = "http://127.0.0.1:8765/studio?t=x"
        self.assertTrue(navguard.is_app_page("http://127.0.0.1:8765/studio?t=x", home, ("/studio",)))
        self.assertFalse(navguard.is_app_page("http://127.0.0.1:8765/", home, ("/studio",)))
        self.assertFalse(navguard.is_app_page("http://127.0.0.1:8765/studio", "http://127.0.0.1:8765/"))

    def test_second_window_opens_once_with_the_login_token(self):
        from cadfabric import cli
        made = []

        class W:
            def __init__(self, url):
                self.url, self.restored = url, 0
                self.events = mock.Mock()
                self.events.closed = mock.MagicMock()
                self.events.loaded = mock.MagicMock()

            def restore(self):
                self.restored += 1

            def show(self):
                pass
        wv = mock.Mock(create_window=lambda title, url, **k: made.append(W(url)) or made[-1])
        cli._WINDOWS.clear()
        with mock.patch.object(cli.navguard, "watch"):
            cli._second_window(wv, "http://127.0.0.1:8765/?t=abc", "/studio", "T")
            cli._second_window(wv, "http://127.0.0.1:8765/?t=abc", "/studio", "T")
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0].url, "http://127.0.0.1:8765/studio?t=abc")
        self.assertEqual(made[0].restored, 1)
        cli._WINDOWS.clear()


class TestDownloadBeforeDrawing(_Tmp):
    """A type of furniture nobody chose for gets the best fitting real model; a person's choice is never overridden."""

    def _slots(self, *skus):
        return {"fixtures": [{"id": f"FX-{i}", "sku": s, "search_category": "furniture.dining_table", "bbox_mm": [1200, 800, 750], "name": s}
                             for i, s in enumerate(skus)]}

    def test_picks_downloads_and_records_and_keeps_person_choice(self):
        pd = _proj(self.td.name)
        os.makedirs(os.path.join(pd, "inputs"), exist_ok=True)
        with open(os.path.join(pd, "inputs", "asset_choices.json"), "w", encoding="utf-8") as f:
            json.dump({"choices": {"sku:MINE": {"by": "KTS An", "keep_procedural": True}}}, f)
        online = {"source": "polyhaven", "provider": "polyhaven", "provider_id": "t1", "name": "Table 1", "importable": True}
        imported, chosen = [], []
        with mock.patch.object(D, "asset_slots", return_value=self._slots("NEW", "MINE", "NONE")), \
             mock.patch.object(A, "search", side_effect=lambda q, **k: {"suggestion": None if k["category"] == "x" else online}), \
             mock.patch.object(A, "import_online", side_effect=lambda *a, **k: imported.append(a) or {"asset_id": "mod_t1"}), \
             mock.patch.object(A, "set_choice", side_effect=lambda pd_, key, by, **k: chosen.append((key, by, k.get("asset_id")))):
            out = A.auto_choose(pd, "rev1")
        self.assertEqual(chosen, [("sku:NEW", A.AUTO_BY, "mod_t1"), ("sku:NONE", A.AUTO_BY, "mod_t1")])
        self.assertEqual(len(imported), 2)
        self.assertEqual([k["sku"] for k in out["kept"]], ["MINE"])

    def test_no_suggestion_keeps_block_and_local_needs_no_download(self):
        pd = _proj(self.td.name)
        local = {"source": "local", "asset_id": "mod_local"}
        calls = iter([{"suggestion": local}, {"suggestion": None}])
        chosen = []
        with mock.patch.object(D, "asset_slots", return_value=self._slots("A1", "B1")), \
             mock.patch.object(A, "search", side_effect=lambda q, **k: next(calls)), \
             mock.patch.object(A, "import_online", side_effect=AssertionError("no download for a local model")), \
             mock.patch.object(A, "set_choice", side_effect=lambda pd_, key, by, **k: chosen.append((key, k.get("asset_id")))):
            out = A.auto_choose(pd, "rev1")
        self.assertEqual(chosen, [("sku:A1", "mod_local")])
        self.assertEqual([x["sku"] for x in out["none"]], ["B1"])

    def test_a_failed_download_is_reported_not_raised(self):
        pd = _proj(self.td.name)
        with mock.patch.object(D, "asset_slots", return_value=self._slots("A1")), \
             mock.patch.object(A, "search", return_value={"suggestion": {"source": "polyhaven", "provider": "polyhaven", "provider_id": "x"}}), \
             mock.patch.object(A, "import_online", side_effect=OSError("mạng đứt")):
            out = A.auto_choose(pd, "rev1")
        self.assertIn("mạng đứt", out["errors"][0]["error"])

    def test_switch_off_in_rules(self):
        rules = A.load_rules()
        rules["fixture_choice"]["auto_choose"] = False
        with mock.patch.object(A, "load_rules", return_value=rules), mock.patch.object(D, "asset_slots", side_effect=AssertionError):
            self.assertEqual(A.auto_choose(self.td.name, "rev1")["chosen"], [])
        self.assertTrue(A.load_rules()["fixture_choice"]["auto_choose"])


class TestDashboardPageInAppWindow(unittest.TestCase):
    def test_no_bare_localstorage(self):
        """The app window is WebKit in private mode: a bare localStorage call throws and the dashboard page stays empty (12-09)."""
        import re
        from cadfabric import web_arch as _w
        page = open(os.path.join(os.path.dirname(_w.__file__), "studio_page.html"), encoding="utf-8").read()
        bare = [m.start() for m in re.finditer(r"localStorage\.", page) if "try{" not in page[max(0, m.start() - 12):m.start()]]
        self.assertEqual(bare, [])


class TestChatGoesOnToRenders(_Tmp):
    """A brief that asks for renders must not end with the drawn quick preview (12-09: rev2 was all drawn blocks)."""

    def _run(self, pd, text):
        started = []
        with mock.patch.object(web_arch, "flow_run", side_effect=lambda s, p, body: started.append(body) or (200, {"ok": True})):
            out = web_arch.chat_auto_finish(mock.Mock(local=True, cfg={}), pd, "rev1", text)
        return out, started

    def test_render_brief_starts_flow_and_marks_project(self):
        pd = _proj(self.td.name)
        out, started = self._run(pd, "Làm đầy đủ: phương án, BIM/IFC, bản vẽ, dự toán, render nội ngoại thất.")
        self.assertTrue(out["started"])
        self.assertEqual((started[0]["start"], started[0]["stop_after"], started[0]["rev"]), ("interior", "package", "rev1"))
        self.assertTrue(os.path.isfile(os.path.join(pd, web_arch.AUTO_FINISH_REL)))
        out2, started2 = self._run(pd, "Bổ sung hệ thống kỹ thuật: elv_network_cctv")     # a later edit turn goes on too
        self.assertTrue(out2["started"])

    def test_no_render_asked_nothing_started(self):
        pd = _proj(self.td.name)
        out, started = self._run(pd, "Thiết kế nhà hàng 4 tầng, làm bản vẽ và dự toán.")
        self.assertFalse(out["started"])
        self.assertEqual(started, [])

    def test_switch_off_in_flow(self):
        pd = _proj(self.td.name)
        flow, _ = D.load_flow(pd)
        flow["chat_auto_finish"] = dict(flow["chat_auto_finish"], enabled=False)
        with mock.patch.object(D, "load_flow", return_value=(flow, "project")):
            out, started = self._run(pd, "render nội thất")
        self.assertFalse(out["started"])

    def test_photoreal_worker_gets_only_the_cadfabric_package(self):
        from cadfabric import warm_kernel
        from cadfabric.arch.archviz import photoreal
        src = open(photoreal.__file__, encoding="utf-8").read()
        self.assertIn("host_package_path(pkg_root)", src)
        self.assertNotIn('env["PYTHONPATH"] = pkg_root +', src)
        sp = os.path.join(self.td.name, "venv", "lib", "site-packages")
        os.makedirs(os.path.join(sp, "cadfabric"))
        os.makedirs(os.path.join(sp, "numpy"))
        with mock.patch.dict(os.environ, {"HOME": self.td.name}):
            shim = warm_kernel.host_package_path(sp)
            self.assertEqual(sorted(os.listdir(shim)), ["cadfabric"])                # no numpy next to it
            self.assertEqual(warm_kernel.host_package_path(sp), shim)
        self.assertRegex(os.path.basename(shim), r"-[0-9a-f]{8}$")


class TestInteriorStepKeepsStairFixes(_Tmp):
    def test_interior_goes_through_the_geometry_path(self):
        """The app has no shapely: the interior step must use apply_patch_with_geometry (sandbox), like the chat."""
        pd = _proj(self.td.name)
        seen = []
        ld = mock.patch.object(E, "load_spec", return_value=({"name": "T", "interior_studio": {}}, os.path.join(pd, "revisions", "rev1", "design_spec.json")))
        ld.start()
        self.addCleanup(ld.stop)

        def fake(spec, patch, backend="auto"):
            seen.append(patch)
            return dict(spec, interior_studio={"enabled": True, "style_id": patch["operations"][0]["style_id"]})
        with mock.patch.object(E, "apply_patch_with_geometry", side_effect=fake), \
             mock.patch("cadfabric.arch.interior_studio.synthesize_interior_studio", side_effect=AssertionError("in-process")):
            out = D._step_interior(pd, "rev1", {"style": "tropical_heritage_fnb"}, print)
        self.assertTrue(out["changed"])
        self.assertEqual(seen[0]["operations"][0]["op"], "enable_interior_studio")
        self.assertTrue(_rj(os.path.join(pd, "revisions", "rev1", "design_spec.json"))["interior_studio"]["enabled"])


class TestCleanPackage(_Tmp):
    def _f(self, rdir, rel, data=b"x"):
        p = os.path.join(rdir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)

    def test_only_final_renders_and_true_gate_counts(self):
        import zipfile
        pd = _proj(self.td.name)
        rdir = os.path.join(pd, "revisions", "rev1")
        self._f(rdir, "drawings/Ho_So_Ban_Ve_Kien_Truc_A3.pdf")
        self._f(rdir, "drawings/A01_Mat_Bang.dxf")
        self._f(rdir, "renders/01_facade_shift_lens.png")                     # old quick render: must stay out
        self._f(rdir, "archviz/renders/cycles_truth/01_facade_shift_lens.png")  # intermediate: out
        self._f(rdir, "archviz/renders/final/01_facade_shift_lens.png", b"final")
        self._f(rdir, "archviz/scene/architecture_studio_archviz.blend")       # working file: out
        self._f(rdir, "build/check_report.json", json.dumps({"passed": 17, "total": 18, "results": [
            {"gate": "A3_stair_and_headroom", "ok": False}, {"gate": "A1", "ok": True}]}).encode())
        out = D.clean_package(pd, "rev1")
        z = zipfile.ZipFile(out["zip"])
        names = z.namelist()
        self.assertIn("04_Anh_Phoi_Canh/01_facade_shift_lens.png", names)
        self.assertEqual(z.read("04_Anh_Phoi_Canh/01_facade_shift_lens.png"), b"final")
        self.assertFalse([n for n in names if "cycles_truth" in n or n.endswith(".blend") or n.startswith("renders/")])
        self.assertEqual(sum(1 for n in names if n.endswith(".png")), 1)
        readme = z.read("00_DOC_TRUOC.txt").decode("utf-8")
        self.assertIn("17/18 cổng đạt — KHÔNG ĐẠT: A3_stair_and_headroom", readme)
        self.assertIn("Ảnh diễn họa: chưa chạy", readme)

    def test_package_step_writes_both(self):
        pd = _proj(self.td.name)
        with mock.patch.object(E, "package_handover_zip", return_value={"zip_path": "full.zip", "files_count": 3}):
            res = D._step_package(pd, "rev1", {}, lambda *_: None)
        self.assertTrue(os.path.isfile(res["clean_zip"]))
        self.assertEqual(res["zip"], "full.zip")


class TestBestDefaults(unittest.TestCase):
    def test_archviz_defaults_are_the_best_mode(self):
        """User 12-09: best render quality and the full process are the default."""
        flow, _ = D.load_flow(None)
        av = next(s for s in flow["steps"] if s["id"] == "archviz")["params"]
        self.assertGreaterEqual(av["samples"], 256)
        self.assertEqual(av["mode"], "full")
        self.assertTrue(av["run_critic"])
        self.assertEqual(flow["chat_auto_finish"]["stop_after"], "package")
        self.assertEqual([x["id"] for x in flow["steps"] if x.get("pause_before")], [])   # the full process runs through
        self.assertTrue(A.load_rules()["fixture_choice"]["auto_choose"])


class TestPhotorealPerShot(unittest.TestCase):
    def test_strength_by_shot_prefix_from_data(self):
        from cadfabric.arch.archviz import photoreal as PR
        cfg = {"strength": 0.34, "strength_by_shot": {"_note": "x", "05_": 0.5, "05_interior_x": 0.42}}
        self.assertEqual(PR.shot_strength(cfg, "/a/05_interior_restaurant_hall.png"), 0.5)
        self.assertEqual(PR.shot_strength(cfg, "05_interior_x.png"), 0.42)          # longest prefix wins
        self.assertEqual(PR.shot_strength(cfg, "01_facade_shift_lens.png"), 0.34)   # no entry -> base
        self.assertEqual(PR.shot_strength({}, "05_a.png"), 0.34)

    def test_shipped_rules_interiors_stronger_facade_unchanged(self):
        from cadfabric.arch.archviz import photoreal as PR
        import json as _j
        p = os.path.join(os.path.dirname(PR.__file__), "..", "..", "arch_libraries", "norms_materials", "archviz_rules.json")
        cfg = _j.load(open(p, encoding="utf-8"))["photoreal"]
        self.assertGreater(PR.shot_strength(cfg, "05_interior_restaurant_hall.png"), cfg["strength"])
        self.assertEqual(PR.shot_strength(cfg, "01_facade_shift_lens.png"), cfg["strength"])
        self.assertTrue(all(any(s.startswith(k) for s in cfg["shots"]) for k in ("05_", "06_", "08_", "09_")))


class TestAssumptionPage(_Tmp):
    def test_page_reads_registry_counts_and_marks_layout_unreviewed(self):
        import zipfile
        pd = _proj(self.td.name)
        rdir = os.path.join(pd, "revisions", "rev1")
        spec = _rj(os.path.join(rdir, "design_spec.json"))
        spec["epistemic_registry"] = [{"item": "site", "status": "USER_CONFIRMED", "note": "Khu đất 5x18"},
                                      {"item": "struct", "status": "ASSUMED", "note": "Tiết diện sơ bộ"},
                                      {"item": "geo", "status": "MISSING", "note": "Chưa khảo sát địa chất"}]
        spec["columns"] = [{"id": "C1", "status": "ASSUMED"}, {"id": "C2", "status": "ASSUMED"}]
        spec["spaces"] = [{"id": "S1", "status": "USER_CONFIRMED"}]
        with open(os.path.join(rdir, "design_spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
        os.makedirs(os.path.join(rdir, "archviz", "reports"), exist_ok=True)
        with open(os.path.join(rdir, "archviz", "reports", "qa_report.json"), "w", encoding="utf-8") as f:
            json.dump({"gates": {"gates": [{"gate": "G1", "status": "FAIL", "summary": "x"}]}, "paint_fidelity": [], "scene_g12": {"frame": []},
                       "photoreal": {"skipped": True, "reason": "disabled"}, "asset_gaps": [],
                       "visual_critic_100pt": {"panel": {"median": 70, "totals": [68, 70, 74]}}}, f)
        with mock.patch.object(D, "asset_slots", return_value={"fixtures": []}):
            page = D.assumption_register(pd, "rev1")
            out = D.clean_package(pd, "rev1")
        self.assertIn("Khu đất 5x18", page.split("B. ")[0])
        self.assertIn("cột 2", page)
        self.assertNotIn("epistemic_registry", page)
        self.assertIn("chưa ai duyệt", page)
        self.assertIn("Chưa khảo sát địa chất", page.split("D. ")[1])
        self.assertIn("90/100", page)                                   # 100 - 10 (gate FAIL), fixed formula
        self.assertIn("lượt photoreal (disabled)", page.split("G. ")[1])  # not checked is listed, not passed
        z = zipfile.ZipFile(out["zip"])
        self.assertIn("00_GIA_DINH_VA_CHUA_KIEM.txt", z.namelist())
        self.assertIn("Điểm đo ảnh (công thức cố định): 90/100", z.read("00_DOC_TRUOC.txt").decode("utf-8"))
