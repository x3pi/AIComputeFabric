"""The 3D editor's move/turn handles are three.js TransformControls, bundled with the app (no internet, same MIT licence as three.js)."""
import os
import re
import unittest

_STATIC = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric", "static")


def _read(*p):
    with open(os.path.join(_STATIC, *p), encoding="utf-8") as f:
        return f.read()


class TestGizmoBundled(unittest.TestCase):
    def test_vendored_file_imports_only_the_bundled_three_and_loads_nothing_remote(self):
        src = _read("vendor", "TransformControls.js")
        self.assertIn("from './three.module.js'", src)
        self.assertNotIn("from 'three'", src)
        self.assertIsNone(re.search(r"https?://(?!threejs\.org|github\.com)", src.replace("https://threejs.org", "")), "remote address in a bundled library")
        self.assertNotRegex(src, r"\bfetch\(|XMLHttpRequest|\beval\(")
        self.assertTrue(os.path.isfile(os.path.join(_STATIC, "licenses", "three.js.txt")))

    def test_viewer_uses_it_and_exposes_the_switch(self):
        v = _read("viewer3d.js")
        self.assertIn('from "./vendor/TransformControls.js"', v)
        for api in ("setGizmo(mode)", "getGizmo()", "onRotate"):
            self.assertIn(api, v)
        self.assertIn("gizBusy()", v)                                   # the floor-drag must not start while a handle is grabbed

    def test_editor_page_wires_rotation_and_the_toolbar_switch(self):
        h = _read("..", "choose_page.html")
        for needle in ("onRotate:rotateBy", 'data-a="gizmo"', "cycleGizmo"):
            self.assertIn(needle, h)


if __name__ == "__main__":
    unittest.main()
