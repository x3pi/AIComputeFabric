"""LLM quota guard: detection, retry/backoff, critic fallbacks marked unscored, zone stop, Admin stats."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

from ai_architect_backend import admin_telemetry
from ai_architect_backend.arch import gauntlet_visual_pilot as gvp
from ai_architect_backend.arch import llm_guard
from ai_architect_backend.arch import sovereign_agent_studio as sas

# Real line from ~/.gemini/antigravity-cli/log (2026-12-17 11:30:58)
AGY_429 = (
    "E1217 11:30:58.868329    3087 errorreport.go:271] agent executor error: generating and executing: "
    "transport error (ResourceExhausted, HTTP 429): Resource has been exhausted (e.g. check quota).: "
    'RESOURCE_EXHAUSTED (code 429): {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}'
)


class _Env(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "llm_errors.jsonl")
        self.sleeps: list[float] = []
        self.p = [
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_ERROR_LOG": self.log, "AI_ARCHITECT_LLM_QUOTA_RETRY_S": "30,90"}),
            mock.patch.object(llm_guard, "_sleep", side_effect=self.sleeps.append),
        ]
        for p in self.p:
            p.start()

    def tearDown(self) -> None:
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def events(self) -> list[dict]:
        if not os.path.isfile(self.log):
            return []
        with open(self.log) as f:
            return [json.loads(x) for x in f if x.strip()]


class QuotaDetectTest(unittest.TestCase):
    def test_detects_provider_quota_errors_only(self) -> None:
        for txt in (
            AGY_429,
            "Error 429 Too Many Requests",
            "openai: insufficient_quota",
            "HTTP 429",
            "You've hit your 5-hour limit · resets 4:30pm (Asia/Vientiane)",
            "session limit reached",
        ):
            self.assertTrue(llm_guard.is_quota_error(txt), txt)
        for txt in (
            "E1217 11:20:20.797429 repo.go:539] failed to create patch",  # 429 inside a timestamp
            "The facade quota of windows is 4 per wall.",
            '{"visual_score_100": 42, "summary": "429 mm overhang"}',
            "",
        ):
            self.assertFalse(llm_guard.is_quota_error(txt), txt)


class RetryTest(_Env):
    def test_retries_then_succeeds(self) -> None:
        outs = iter([(False, AGY_429, 2.0), (False, AGY_429, 2.0), (True, '{"visual_score_100": 70}', 5.0)])
        ok, out, dt, quota = llm_guard.call_with_quota_retry(lambda: next(outs), role="critic R1", model="m")
        self.assertTrue(ok)
        self.assertFalse(quota)
        self.assertEqual(dt, 9.0)
        self.assertEqual(self.sleeps, [30.0, 90.0])
        ev = self.events()
        self.assertEqual([e["willRetry"] for e in ev], [True, True])
        self.assertIn("RESOURCE_EXHAUSTED", ev[0]["detail"])

    def test_gives_up_after_retries(self) -> None:
        ok, out, dt, quota = llm_guard.call_with_quota_retry(lambda: (True, AGY_429, 1.0), role="zone", model="m")
        self.assertFalse(ok)
        self.assertTrue(quota)
        self.assertEqual(len(self.events()), 3)
        self.assertFalse(self.events()[-1]["willRetry"])

    def test_critic_429_with_json_payload_is_unscored(self) -> None:
        # The old code parsed the error JSON and reported a fake 55/100 with zero defects.
        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "0"}),
            mock.patch.object(gvp, "_run_vlm_cli_once", return_value=(True, AGY_429, 2.0)) as once,
        ):
            res = gvp.vlm_multi_angle_critique("f.png", "a.png", "", "", 3, provider="agy", model="m")
        self.assertFalse(res["scored"])
        self.assertTrue(res["quota_exhausted"])
        self.assertEqual(once.call_count, 3)  # 1 + 2 retries
        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "0"}),
            mock.patch.object(gvp, "_run_vlm_cli_once", return_value=(True, AGY_429, 2.0)),
        ):
            aud = gvp.vlm_interior_cutaway_audit("i.png", "c.png", "o.png", [], None, 0, provider="agy", model="m")
        self.assertFalse(aud["scored"])
        self.assertTrue(aud["quota_exhausted"])

    def test_critic_real_answer_is_scored(self) -> None:
        ans = '{"visual_score_100": 71, "exterior_score_100": 71, "summary": "ok", "critical_defects": [], "major_defects": []}'
        with mock.patch.object(gvp, "_run_vlm_cli_once", return_value=(True, ans, 9.0)):
            res = gvp.vlm_multi_angle_critique("f.png", "a.png", "", "", 1, provider="agy", model="m")
        self.assertTrue(res["scored"])
        self.assertEqual(res["visual_score_100"], 71)
        self.assertEqual(self.sleeps, [])


class ZoneQuotaTest(_Env):
    def _zones(self, outputs: dict[str, str]):
        sdir = os.path.join(self.tmp.name, "s")
        snap = os.path.join(sdir, "snapshots", "pre_r02")
        os.makedirs(snap, exist_ok=True)
        for zid in outputs:
            fn = sas._ZONE_SPECS[zid]["file"]
            for d in (sdir, snap):
                with open(os.path.join(d, fn), "w") as f:
                    f.write("X = 1\n")
        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "0"}),
            mock.patch.object(sas, "_run_sovereign_agent_turn", side_effect=lambda p, **kw: (True, outputs[p], 1.0)),
        ):
            return sas._execute_parallel_zone_turns(
                {z: z for z in outputs}, r_idx=2, sdir=sdir, pre_snap=snap, prov="agy", mid="m", add_dirs=[]
            )

    def test_all_zones_out_of_quota_stops(self) -> None:
        with self.assertRaises(llm_guard.LLMQuotaExhausted):
            self._zones({"zone_01": AGY_429, "zone_02": AGY_429})

    def test_some_zones_out_of_quota_continue(self) -> None:
        any_ok, _note, _wall, res = self._zones({"zone_01": AGY_429, "zone_02": "edited"})
        self.assertTrue(any_ok)
        self.assertTrue(res["zone_01"]["quota_exhausted"])
        self.assertFalse(res["zone_02"]["quota_exhausted"])


class AdminStatsTest(_Env):
    def test_llm_error_stats(self) -> None:
        llm_guard.call_with_quota_retry(lambda: (False, AGY_429, 1.0), role="critic R2", model="gemini-x")
        with open(self.log, "a") as f:  # an old event outside the 24 h window
            f.write(json.dumps({"at": "2020-01-01T00:00:00Z", "kind": "quota", "model": "old"}) + "\n")
        st = admin_telemetry.get_llm_errors()
        self.assertEqual((st["quotaEvents"], st["quotaExhausted"]), (3, 1))
        self.assertEqual(st["byModel"], [{"model": "gemini-x", "count": 3}])
        self.assertEqual(st["lastRole"], "critic R2")


class CrossProviderFailoverTest(_Env):
    def test_vlm_and_zone_failover_agy_to_codex_after_claude_limit(self) -> None:
        claude_limit = "You've hit your 5-hour limit · resets 4:30pm"
        ans = '{"visual_score_100": 78, "exterior_score_100": 78, "summary": "codex ok", "critical_defects": [], "major_defects": []}'

        def _fake_vlm(_prompt: str, *, provider: str, model: str, add_dirs, timeout_s: int = 180):
            if provider == "agy":
                return False, AGY_429, 1.0
            if provider == "claude":
                return False, claude_limit, 1.0
            return True, ans, 3.0

        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_QUOTA_RETRY_S": "0", "AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "1"}),
            mock.patch("ai_architect_backend.advisors.find_exe", side_effect=lambda name: f"/usr/bin/{name}"),
            mock.patch("ai_architect_backend.model_registry.load_model_config", return_value={"fallbackOrder": ["agy", "claude", "codex", "nlp_rules"]}),
            mock.patch.object(gvp, "_run_vlm_cli_once", side_effect=_fake_vlm),
        ):
            res = gvp.vlm_multi_angle_critique("f.png", "a.png", "", "", 1, provider="agy", model="gemini-4-hydrogen-medium")
        self.assertTrue(res["scored"])
        self.assertEqual(res["visual_score_100"], 78)

        sdir = os.path.join(self.tmp.name, "sz")
        snap = os.path.join(sdir, "snapshots", "pre_r02")
        os.makedirs(snap, exist_ok=True)
        fn = sas._ZONE_SPECS["zone_01"]["file"]
        for d in (sdir, snap):
            with open(os.path.join(d, fn), "w") as f:
                f.write("X = 1\n")

        def _fake_turn(_prompt: str, *, provider: str, model: str, add_dirs, timeout_s: int = 420):
            if provider == "agy":
                return False, AGY_429, 1.0
            if provider == "claude":
                return False, claude_limit, 1.0
            return True, "OK zone_01", 2.0

        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_QUOTA_RETRY_S": "0", "AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "1"}),
            mock.patch("ai_architect_backend.advisors.find_exe", side_effect=lambda name: f"/usr/bin/{name}"),
            mock.patch("ai_architect_backend.model_registry.load_model_config", return_value={"fallbackOrder": ["agy", "claude", "codex", "nlp_rules"]}),
            mock.patch.object(sas, "_run_sovereign_agent_turn", side_effect=_fake_turn),
        ):
            any_ok, _note, _wall, zres = sas._execute_parallel_zone_turns(
                {"zone_01": "fix col"}, r_idx=2, sdir=sdir, pre_snap=snap, prov="agy", mid="gemini-4-hydrogen-medium", add_dirs=[]
            )
        self.assertTrue(any_ok)
        self.assertEqual(zres["zone_01"]["used_provider"], "codex")
        self.assertFalse(zres["zone_01"]["quota_exhausted"])
        evs = self.events()
        self.assertTrue(any(e.get("kind") == "fallback" and e.get("provider") == "codex" for e in evs))

        # When ALL providers fail with quota errors, LLMQuotaExhausted must raise
        with (
            mock.patch.dict(os.environ, {"AI_ARCHITECT_LLM_QUOTA_RETRY_S": "0", "AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK": "1"}),
            mock.patch("ai_architect_backend.advisors.find_exe", side_effect=lambda name: f"/usr/bin/{name}"),
            mock.patch("ai_architect_backend.model_registry.load_model_config", return_value={"fallbackOrder": ["agy", "claude", "codex"]}),
            mock.patch.object(sas, "_run_sovereign_agent_turn", return_value=(False, AGY_429, 1.0)),
        ):
            with self.assertRaises(llm_guard.LLMQuotaExhausted):
                sas._execute_parallel_zone_turns(
                    {"zone_01": "fix col"}, r_idx=2, sdir=sdir, pre_snap=snap, prov="agy", mid="gemini-4-hydrogen-medium", add_dirs=[]
                )

    def test_admin_toggle_disables_and_enables_cross_provider_failover(self) -> None:
        env_no_override = {k: v for k, v in os.environ.items() if k != "AI_ARCHITECT_LLM_CROSS_PROVIDER_FALLBACK"}
        with (
            mock.patch.dict(os.environ, env_no_override, clear=True),
            mock.patch("ai_architect_backend.advisors.find_exe", side_effect=lambda name: f"/usr/bin/{name}"),
            mock.patch(
                "ai_architect_backend.model_registry.load_model_config",
                return_value={"roles": {"render": {"crossProviderFallback": False}}, "fallbackOrder": ["agy", "claude", "codex"]},
            ),
        ):
            self.assertEqual(llm_guard.resolve_fallback_providers("agy"), [])

        with (
            mock.patch.dict(os.environ, env_no_override, clear=True),
            mock.patch("ai_architect_backend.advisors.find_exe", side_effect=lambda name: f"/usr/bin/{name}"),
            mock.patch(
                "ai_architect_backend.model_registry.load_model_config",
                return_value={"roles": {"render": {"crossProviderFallback": True}}, "fallbackOrder": ["agy", "claude", "codex"]},
            ),
        ):
            fbs = llm_guard.resolve_fallback_providers("agy")
            self.assertEqual([p for p, _m in fbs], ["claude", "codex"])


if __name__ == "__main__":
    unittest.main()
