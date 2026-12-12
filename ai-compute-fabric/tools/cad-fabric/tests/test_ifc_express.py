"""Full EXPRESS-rule validation (WHERE/derive rules) of IFC files with ifcopenshell.validate. Needs `pytest` importable (ifcopenshell imports it for this mode)."""
import logging
import os
import tempfile
import unittest

try:
    import ifcopenshell
    import ifcopenshell.validate as V
    import _pytest  # noqa: F401
    HAVE = True
except Exception:
    HAVE = False


class _H(logging.Handler):
    def __init__(self):
        super().__init__(); self.msgs = []

    def emit(self, r):
        self.msgs.append(r.getMessage())


def express_violations(f):
    lg = logging.getLogger("express-%d" % id(f)); h = _H(); lg.addHandler(h); lg.setLevel(logging.DEBUG)
    V.validate(f, lg, express_rules=True)
    return h.msgs


@unittest.skipUnless(HAVE, "needs ifcopenshell + pytest")
class TestExpress(unittest.TestCase):
    def test_validator_catches_a_known_violation(self):
        f = ifcopenshell.file(schema="IFC4")
        f.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=-5.0, YDim=3.0)
        m = express_violations(f)
        self.assertEqual(len(m), 1); self.assertIn("IfcPositiveLengthMeasure.WR1", m[0])

    def test_golden_model_has_no_violations(self):
        from tests.test_clash3d import build_golden
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "g.ifc"); build_golden(p)
            self.assertEqual(express_violations(ifcopenshell.open(p)), [])


if __name__ == "__main__":
    unittest.main()
