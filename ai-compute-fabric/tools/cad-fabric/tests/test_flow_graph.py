"""The flow as a graph: sub-step data, phase marks in a run trace, graph building, Mermaid and JSON export."""
import json
import os
import tempfile
import unittest

from cadfabric import trace as T
from cadfabric.arch import flow_graph as FG

STEPS = [
    {"id": "build", "name_vi": "Dựng BIM", "short_vi": "BIM", "status": "XONG", "last_run": {"seconds": 12.0}},
    {"id": "archviz", "name_vi": "Diễn họa", "short_vi": "Diễn họa", "status": "ĐANG_CHẠY", "last_run": {}, "pause_before": True},
    {"id": "package", "name_vi": "Đóng gói", "status": "CHƯA_CHẠY", "last_run": {}},
]
DEFS = {"archviz": [{"id": "compose_scene", "name_vi": "Dựng cảnh", "evidence": "scene/x.json"},
                    {"id": "blender_render", "name_vi": "Render", "evidence": "renders/final"},
                    {"id": "postfx", "name_vi": "Hậu kỳ", "evidence": "renders/post"}]}


class SubstepData(unittest.TestCase):
    def test_definitions_are_valid(self):
        d = FG.load_substeps()
        self.assertIn("archviz", d)
        ids = [x["id"] for x in d["archviz"]]
        self.assertEqual(len(ids), len(set(ids)), "duplicate sub-step id")
        for x in d["archviz"]:
            self.assertTrue(x.get("name_vi"))

    def test_every_mark_in_the_pipeline_is_a_defined_substep(self):
        import re
        src = open(os.path.join(os.path.dirname(FG.__file__), "archviz", "pipeline.py"), encoding="utf-8").read()
        marks = set(re.findall(r'_fg\.mark\("([a-z_]+)"\)', src))
        self.assertTrue(marks)
        self.assertLessEqual(marks, {x["id"] for x in FG.load_substeps()["archviz"]})


class Marking(unittest.TestCase):
    def test_mark_is_a_noop_without_a_run(self):
        FG.mark("compose_scene")            # must not raise

    def test_phases_are_recorded_in_the_trace_with_seconds(self):
        with tempfile.TemporaryDirectory() as d:
            tr = T.Trace(os.path.join(d, "events.jsonl"))
            tr.step = "archviz"
            with T.active(tr):
                FG.mark("compose_scene")
                FG.mark("blender_render")
                FG.mark(None)
            evs = [json.loads(x) for x in open(tr.path, encoding="utf-8")]
        self.assertEqual([e["type"] for e in evs], ["phase_start", "phase_end", "phase_start", "phase_end"])
        st = FG.phase_states(evs, "archviz")
        self.assertEqual(st["compose_scene"]["status"], FG.DONE)
        self.assertIsNotNone(st["blender_render"]["seconds"])

    def test_a_phase_that_never_ended_in_a_failed_step_is_an_error(self):
        evs = [{"type": "phase_start", "phase": "blender_render", "step": "archviz"}]
        self.assertEqual(FG.phase_states(evs, "archviz", step_failed=True)["blender_render"]["status"], FG.ERROR)
        self.assertEqual(FG.phase_states(evs, "archviz")["blender_render"]["status"], FG.RUNNING)


class Graph(unittest.TestCase):
    def test_nodes_edges_and_status_sources(self):
        evs = [{"type": "phase_start", "phase": "compose_scene", "step": "archviz"},
               {"type": "phase_end", "phase": "compose_scene", "step": "archviz", "seconds": 7.5, "status": "ok"}]
        g = FG.build_graph(STEPS, DEFS, evs, lambda sid, rel: 1.0 if rel == "renders/final" else None)
        by = {n["id"]: n for n in g["nodes"]}
        self.assertEqual(by["archviz.compose_scene"]["status"], FG.DONE)
        self.assertEqual(by["archviz.compose_scene"]["seconds"], 7.5)
        self.assertEqual(by["archviz.blender_render"]["status"], FG.HAS_OUTPUT)      # no log, but the output exists
        self.assertEqual(by["archviz.postfx"]["status"], FG.UNKNOWN)
        self.assertEqual(by["build"]["seconds"], 12.0)
        flow = [(e["from"], e["to"]) for e in g["edges"] if e["kind"] == "flow"]
        self.assertEqual(flow, [("build", "archviz"), ("archviz", "package")])
        self.assertIn(("archviz", "archviz.compose_scene"), [(e["from"], e["to"]) for e in g["edges"] if e["kind"] == "sub"])

    def test_mermaid_and_json_export(self):
        g = FG.build_graph(STEPS, DEFS, [], None)
        m = FG.to_mermaid(g)
        self.assertTrue(m.startswith("flowchart LR"))
        self.assertIn("subgraph", m)
        self.assertIn("n_build --> n_archviz", m)
        self.assertIn("classDef done", m)
        self.assertEqual(m.count('"') % 2, 0)
        doc = json.loads(FG.export_json(g))
        self.assertEqual(doc["schema"], "cadfabric.flow_graph.v1")
        self.assertEqual(len(doc["nodes"]), len(g["nodes"]))

    def test_seconds_formatting(self):
        self.assertEqual(FG.fmt_seconds(None), "")
        self.assertEqual(FG.fmt_seconds(42), "42 s")
        self.assertEqual(FG.fmt_seconds(300), "5.0 phút")


if __name__ == "__main__":
    unittest.main()
