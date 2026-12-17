"""Resume of an interrupted Sovereign run: Blender, model and critic are replaced by fakes.

Scenario: a 4-round run is cut during round 2 (agent already half-edited the code),
then started again with resume=True. Round 0 and round 1 must not run again, the code
must be restored to snapshots/pre_r02, and only rounds 2..4 must run.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from ai_architect_backend.arch import sovereign_agent_studio as sas


class _Interrupt(Exception):
    pass


class _FinalReached(Exception):
    pass


class SovereignResumeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.project = os.path.join(self.tmp.name, "proj")
        self.sdir = os.path.join(self.project, "revisions", "rev1", "sovereign_studio")
        os.makedirs(os.path.join(self.sdir, "renders"), exist_ok=True)
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py"), "w") as f:
            f.write("VERSION = 'r0'\n")
        self.calls: dict[str, list] = {"agent": [], "critic": [], "render": []}
        self.cut_in_round: int | None = None
        self.scores = {0: 20, 1: 55, 2: 40, 3: 60, 4: 50}

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # -- fakes ---------------------------------------------------------------
    def _render_scene(self, sdir, cams="", samples=16, light="", **kw):
        if cams == "all":
            raise _FinalReached()
        self.calls["render"].append(cams)
        for fn in ("01_hero_front.png", "02_angle_34_hero.png"):
            with open(os.path.join(sdir, "renders", fn), "w") as f:
                f.write("png")
        return {"render_s": 1.0, "mesh_qa": {"errors": 0}}

    def _isolated_render(self, sdir, pre_snap, **kw):
        return self._render_scene(sdir, cams="round")

    def _agent_round(self, zones, *, r_idx, sdir, **kw):
        self.calls["agent"].append(r_idx)
        with open(os.path.join(sdir, "mod_01_structure_envelope.py"), "w") as f:
            f.write(f"VERSION = 'r{r_idx}-half'\n" if r_idx == self.cut_in_round else f"VERSION = 'r{r_idx}'\n")
        if r_idx == self.cut_in_round:
            raise _Interrupt("server restarted")
        return True, "ok", 1.0, {}

    def _critic(self, front, angle, ref_f, ref_a, r_idx, **kw):
        self.calls["critic"].append(r_idx)
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py")) as f:
            self.calls.setdefault("code_seen", []).append(f.read().strip())
        return {
            "critic_s": 1.0,
            "visual_score_100": self.scores[int(r_idx)],
            "critical_defects": ["x"],
            "major_defects": [],
            "summary": "",
        }

    def _patches(self):
        ws = {
            "sovereign_dir": self.sdir,
            "manifest": {"blender_exe": "blender", "user_photo_paths": []},
            "brief": {"lighting_mode": "daylight"},
            "brief_path": os.path.join(self.sdir, "brief.json"),
        }
        spec_path = os.path.join(self.project, "revisions", "rev1", "design_spec.json")
        return [
            mock.patch("ai_architect_backend.model_registry.resolve_sovereign_model", return_value=("fake", "m")),
            mock.patch.object(sas.E, "load_spec", return_value=({}, spec_path)),
            mock.patch.object(sas.gauntlet_pipeline, "build_4panel_cad_blueprint", return_value={}),
            mock.patch.object(sas, "prepare_sovereign_workspace", return_value=ws),
            mock.patch.object(sas, "render_sovereign_scene", side_effect=self._render_scene),
            mock.patch.object(sas, "_render_with_per_module_isolation", side_effect=self._isolated_render),
            mock.patch.object(sas, "_run_parallel_4zone_sovereign_round", side_effect=self._agent_round),
            mock.patch.object(sas.gauntlet_visual_pilot, "vlm_multi_angle_critique", side_effect=self._critic),
            mock.patch.object(sas, "_write_compact_zone_brief", return_value=os.path.join(self.sdir, "zone_brief.json")),
            mock.patch.object(sas, "_select_zones_for_round", return_value=["zone_01"]),
            mock.patch.object(sas, "_active_zone_ids_for_workspace", side_effect=lambda s, z: z),
        ]

    def _run(self, **kw):
        ps = self._patches()
        for p in ps:
            p.start()
        try:
            return sas.run_sovereign_studio(self.project, "rev1", max_rounds=kw.pop("max_rounds", 4), **kw)
        finally:
            for p in ps:
                p.stop()

    def _read(self, name):
        with open(os.path.join(self.sdir, name)) as f:
            return json.load(f)

    # -- tests ---------------------------------------------------------------
    def test_interrupted_run_resumes_from_next_round(self) -> None:
        self.cut_in_round = 2
        with self.assertRaises(_Interrupt):
            self._run()
        self.assertEqual(self.calls["agent"], [1, 2])
        self.assertEqual(self._read("sovereign_live_status.json")["phase"], "failed")
        self.assertFalse(os.path.exists(os.path.join(self.sdir, sas.RUN_LOCK_FILE)))
        info = sas.sovereign_resume_info(self.project, "rev1")
        self.assertTrue(info["resumable"], info)
        self.assertEqual(info["round"], 1)

        # resume: round 2 again, then 3 and 4; R0/R1 not re-run
        self.calls = {"agent": [], "critic": [], "render": []}
        self.cut_in_round = None
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=None, resume=True)
        self.assertEqual(self.calls["agent"], [2, 3, 4])
        self.assertEqual(self.calls["critic"], [2, 3, 4])
        # half-edited code from the cut round was rolled back before resuming
        with open(os.path.join(self.sdir, "snapshots", "pre_r02", "mod_01_structure_envelope.py")) as f:
            self.assertEqual(f.read().strip(), "VERSION = 'r1'")
        state = self._read(sas.RESUME_STATE_FILE)
        self.assertEqual([r["round"] for r in state["rounds"]], [0, 1, 2, 3, 4])
        best = state["rounds"][state["best_index"]]
        self.assertEqual((best["round"], best["visual_score_100"]), (3, 60))
        # final pass restored the best round's code
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py")) as f:
            self.assertEqual(f.read().strip(), "VERSION = 'r3'")

    def test_resume_keeps_better_prior_best(self) -> None:
        # R1 (55) is best; resume rounds 2..3 all score lower -> best stays R1
        self.scores = {0: 20, 1: 55, 2: 30, 3: 35, 4: 10}
        self.cut_in_round = 2
        with self.assertRaises(_Interrupt):
            self._run(max_rounds=3)
        self.cut_in_round = None
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=None, resume=True)
        state = self._read(sas.RESUME_STATE_FILE)
        self.assertEqual(state["max_rounds"], 3)
        self.assertEqual(state["rounds"][state["best_index"]]["round"], 1)
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py")) as f:
            self.assertEqual(f.read().strip(), "VERSION = 'r1'")

    def test_legacy_run_without_state_remeasures_then_continues(self) -> None:
        # Run started by old code: only live status + snapshots exist, no resume_state.json.
        sas._snapshot_sovereign_code(self.sdir, os.path.join(self.sdir, "snapshots", "best"))
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py"), "w") as f:
            f.write("VERSION = 'r1'\n")
        with open(os.path.join(self.sdir, "sovereign_live_status.json"), "w") as f:
            json.dump({"phase": "main_round", "round": 1, "max_rounds": 3, "best_score_100": 70,
                       "best_round": 0, "updated_at": "2020-01-01T00:00:00Z"}, f)
        info = sas.sovereign_resume_info(self.project, "rev1")
        self.assertTrue(info["resumable"], info)
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=None, resume=True)
        # one re-measure (critic for index 1), then rounds 2 and 3
        self.assertEqual(self.calls["critic"], [1, 2, 3])
        self.assertEqual(self.calls["agent"], [2, 3])
        state = self._read(sas.RESUME_STATE_FILE)
        # prior best (70, R0) beats every new score -> its snapshot is kept
        self.assertEqual(state["rounds"][state["best_index"]]["visual_score_100"], 70)
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py")) as f:
            self.assertEqual(f.read().strip(), "VERSION = 'r0'")

    def test_cut_after_last_round_only_runs_final_pass(self) -> None:
        # every round finished, the cut happened during the final deliverable render
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=2)
        self.calls = {"agent": [], "critic": [], "render": []}
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=None, resume=True)
        self.assertEqual(self.calls["agent"], [])
        self.assertEqual(self.calls["critic"], [])

    def test_critic_quota_stops_run_resumably_and_keeps_best(self) -> None:
        from ai_architect_backend.arch import llm_guard

        real = self._critic
        hit = {"n": 0}

        def critic(front, angle, ref_f, ref_a, r_idx, **kw):
            if int(r_idx) == 2 and hit["n"] == 0:
                hit["n"] += 1
                return {"scored": False, "quota_exhausted": True, "critic_s": 1.0, "visual_score_100": 55,
                        "critical_defects": [], "major_defects": [], "summary": "429"}
            return real(front, angle, ref_f, ref_a, r_idx, **kw)

        self._critic = critic
        with self.assertRaises(llm_guard.LLMQuotaExhausted):
            self._run()
        live = self._read("sovereign_live_status.json")
        self.assertEqual(live["phase"], "failed")
        self.assertTrue(live.get("quota_exhausted"))
        info = sas.sovereign_resume_info(self.project, "rev1")
        self.assertTrue(info["resumable"] and info["quotaExhausted"], info)
        # the fake 55 never entered the round list; best is still R1 (55 real) from before
        state = self._read(sas.RESUME_STATE_FILE)
        self.assertEqual([r["round"] for r in state["rounds"]], [0, 1])
        # quota back: resume re-runs R2 from its pre-round code
        self.calls = {"agent": [], "critic": [], "render": []}
        with self.assertRaises(_FinalReached):
            self._run(max_rounds=None, resume=True)
        self.assertEqual(self.calls["agent"], [2, 3, 4])

    def test_unscored_round_never_becomes_best(self) -> None:
        real = self._critic

        def critic(front, angle, ref_f, ref_a, r_idx, **kw):
            res = real(front, angle, ref_f, ref_a, r_idx, **kw)
            if int(r_idx) == 3:  # non-JSON answer: fallback numbers, not a real score
                res.update({"scored": False, "visual_score_100": 99})
            return res

        self._critic = critic
        with self.assertRaises(_FinalReached):
            self._run()
        state = self._read(sas.RESUME_STATE_FILE)
        best = state["rounds"][state["best_index"]]
        self.assertEqual((best["round"], best["visual_score_100"]), (1, 55))
        self.assertFalse(state["rounds"][3]["scored"])
        with open(os.path.join(self.sdir, "mod_01_structure_envelope.py")) as f:
            self.assertEqual(f.read().strip(), "VERSION = 'r1'")

    def test_running_and_completed_are_not_resumable(self) -> None:
        live = os.path.join(self.sdir, "sovereign_live_status.json")
        with open(live, "w") as f:
            json.dump({"phase": "main_round", "round": 1, "updated_at": "2020-01-01T00:00:00Z"}, f)
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            with open(os.path.join(self.sdir, sas.RUN_LOCK_FILE), "w") as f:
                json.dump({"pid": child.pid}, f)
            info = sas.sovereign_resume_info(self.project, "rev1")
            self.assertTrue(info["running"])
            self.assertFalse(info["resumable"])
            with self.assertRaises(RuntimeError):
                self._run(resume=True)
        finally:
            child.kill()
            child.wait()
        # lock left by a dead process -> resumable
        self.assertTrue(sas.sovereign_resume_info(self.project, "rev1")["resumable"])
        os.remove(os.path.join(self.sdir, sas.RUN_LOCK_FILE))
        with open(live, "w") as f:
            json.dump({"phase": "completed", "round": 4}, f)
        self.assertFalse(sas.sovereign_resume_info(self.project, "rev1")["resumable"])
        # legacy run with a fresh update is treated as still running
        import time as _t
        with open(live, "w") as f:
            json.dump({"phase": "main_round", "round": 1,
                       "updated_at": _t.strftime("%Y-%m-%dT%H:%M:%SZ", _t.gmtime())}, f)
        info = sas.sovereign_resume_info(self.project, "rev1")
        self.assertFalse(info["resumable"])


if __name__ == "__main__":
    unittest.main()
