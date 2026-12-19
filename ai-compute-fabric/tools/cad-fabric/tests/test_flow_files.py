"""The files behind a step's inputs/outputs, so /studio can show them: folders opened, each file tagged with how it can be viewed."""
import os
import tempfile
import unittest

from cadfabric.arch import flow_files


def _touch(root, rel, data=b"x"):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)


class TestFlowFiles(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.pd = self.td.name
        _touch(self.pd, "revisions/rev1/design_spec.json", b"{}")
        for n in ("a.png", "b.jpg"):
            _touch(self.pd, "revisions/rev1/archviz/renders/final/" + n)
        _touch(self.pd, "revisions/rev1/archviz/renders/final/stamp.json", b"{}")
        _touch(self.pd, "revisions/rev1/build/design.ifc")
        _touch(self.pd, "inputs/brief.txt", b"de bai")

    def tearDown(self):
        self.td.cleanup()

    def test_view_kinds(self):
        self.assertEqual([flow_files.view_of(n) for n in ("a.png", "x.pdf", "s.json", "m.ifc", "t.xlsx", "p.zip", "q.bin")],
                         ["image", "pdf", "text", "model", "table", "zip", "none"])

    def test_render_folder_is_opened_into_images(self):
        d = flow_files.step_files(self.pd, "rev1", "archviz")
        out = {g["path"]: g for g in d["outputs"]}["archviz/renders/final"]
        self.assertEqual(sorted(f["name"] for f in out["files"]), ["a.png", "b.jpg", "stamp.json"])
        self.assertEqual(sum(f["view"] == "image" for f in out["files"]), 2)
        self.assertEqual(out["files"][0]["rel"].split("/")[:2], ["revisions", "rev1"])        # relative to the project: what /api/raw expects

    def test_missing_outputs_are_reported_not_hidden(self):
        d = flow_files.step_files(self.pd, "rev1", "archviz")
        outs = {g["path"]: g for g in d["outputs"]}
        self.assertFalse(outs["archviz/reports/qa_report.json"]["present"])
        self.assertTrue(outs["archviz/renders/final"]["present"])
        self.assertTrue(any(g["path"] == "build/design.ifc" and g["present"] for g in d["inputs"]))

    def test_brief_is_shown_as_input_of_the_first_step(self):
        d = flow_files.step_files(self.pd, "rev1", "interior")
        g = [x for x in d["inputs"] if x["path"] == "inputs"][0]
        self.assertEqual([f["name"] for f in g["files"]], ["brief.txt"])

    def test_cap_on_huge_folders(self):
        for i in range(flow_files.MAX_FILES + 20):
            _touch(self.pd, "revisions/rev1/archviz/renders/final/f%03d.png" % i)
        g = [x for x in flow_files.step_files(self.pd, "rev1", "archviz")["outputs"] if x["path"] == "archviz/renders/final"][0]
        self.assertEqual(len(g["files"]), flow_files.MAX_FILES)
        self.assertGreater(g["total"], flow_files.MAX_FILES)


if __name__ == "__main__":
    unittest.main()


class TestRenders(unittest.TestCase):
    def test_every_picture_and_video_of_the_pipeline_is_listed_by_step(self):
        with tempfile.TemporaryDirectory() as pd:
            _touch(pd, "revisions/rev1/design_spec.json", b"{}")
            _touch(pd, "revisions/rev1/archviz/renders/final/note.json", b"{}")
            _touch(pd, "revisions/rev1/archviz/renders/final/hero.jpg")
            _touch(pd, "revisions/rev1/archviz/renders/final/tour.mp4")
            d = flow_files.renders(pd, "rev1")
            by = {g["step"]: g for g in d["groups"]}
            self.assertEqual(sorted(f["view"] for f in by["archviz"]["files"]), ["image", "video"])  # the .json is not media
            self.assertEqual(d["count"], 2)

    def test_mechanical_renders_and_animation_show_too(self):
        from cadfabric.pipelines import registry as PR
        with tempfile.TemporaryDirectory() as pd:
            PR.select(pd, "mech")
            _touch(pd, "out/renders/Render_hero.png")
            _touch(pd, "out/animation.mp4")
            d = flow_files.renders(pd, "main")
            self.assertEqual(sorted(g["step"] for g in d["groups"]), ["mech_animate", "mech_render"])

    def test_nothing_made_yet(self):
        with tempfile.TemporaryDirectory() as pd:
            _touch(pd, "revisions/rev1/design_spec.json", b"{}")
            self.assertEqual(flow_files.renders(pd, "rev1")["groups"], [])
