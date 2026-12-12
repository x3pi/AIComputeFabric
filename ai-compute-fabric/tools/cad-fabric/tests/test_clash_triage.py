import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cadfabric.arch import clash_triage as T  # noqa: E402


def C(a, b, sev="hard", ga="g1", gb="g2"):
    return {"a_class": a, "b_class": b, "severity": sev, "a_guid": ga, "b_guid": gb, "a_name": "A", "b_name": "B", "depth_mm": 20, "point_mm": [0, 0, 0]}


class TestTriage(unittest.TestCase):
    def setUp(self):
        self.R = T.load_rules()

    def cat(self, c):
        return T.classify(c, self.R)["id"]

    def test_physical_meaning_of_pairs(self):
        self.assertEqual(self.cat(C("IfcPipeSegment", "IfcSlab")), "xuyen_vach_san")
        self.assertEqual(self.cat(C("IfcWall", "IfcCableCarrierSegment")), "xuyen_vach_san")            # order of a/b does not matter
        self.assertEqual(self.cat(C("IfcCableCarrierSegment", "IfcBeam")), "xuyen_dam_cot")
        self.assertEqual(self.cat(C("IfcLightFixture", "IfcBeam")), "thiet_bi_trung_dam_cot")
        self.assertEqual(self.cat(C("IfcBeam", "IfcWindow")), "kien_truc_trung_ket_cau")
        self.assertEqual(self.cat(C("IfcPipeSegment", "IfcFooting")), "xuyen_mong")
        self.assertEqual(self.cat(C("IfcDuctSegment", "IfcSlab", "unverified")), "chua_chung_minh")
        self.assertEqual(self.cat(C("IfcSpace", "IfcZone")), "khac")

    def test_structural_pairs_outrank_sleeves(self):
        t = T.triage([C("IfcPipeSegment", "IfcSlab"), C("IfcCableCarrierSegment", "IfcBeam")])
        self.assertEqual(t["categories"][0]["id"], "xuyen_dam_cot")

    def test_every_clash_counted_once_and_soft_is_tolerated(self):
        cl = [C("IfcPipeSegment", "IfcSlab", ga="s1"), C("IfcPipeSegment", "IfcSlab", ga="s1", gb="p2"), C("IfcLightFixture", "IfcSlab", "soft"), C("IfcSpace", "IfcZone")]
        t = T.triage(cl)
        self.assertEqual(t["total"], len(cl))
        self.assertEqual(sum(t["by_verdict"].values()), len(cl))
        self.assertEqual(t["by_verdict"]["bo_qua_co_chu_y"], 1)
        sl = [c for c in t["categories"] if c["id"] == "xuyen_vach_san"][0]
        self.assertEqual((sl["count"], sl["hosts"]), (2, 2))

    def test_pipe_lying_inside_a_slab_is_not_called_a_sleeve(self):
        crossing = dict(C("IfcPipeSegment", "IfcSlab"), a_inside_frac=0.05)
        inside = dict(C("IfcPipeSegment", "IfcSlab"), a_inside_frac=0.97)
        unknown = C("IfcPipeSegment", "IfcSlab")                        # no exact fraction: keep the weaker, sleeve reading
        self.assertEqual(self.cat(crossing), "xuyen_vach_san")
        self.assertEqual(self.cat(inside), "nam_trong_vach_san")
        self.assertEqual(self.cat(unknown), "xuyen_vach_san")
        flipped = dict(C("IfcSlab", "IfcPipeSegment"), b_inside_frac=0.97)   # the linear element may be either side
        self.assertEqual(self.cat(flipped), "nam_trong_vach_san")

    def test_rules_are_data(self):
        R = T.load_rules()
        R["rules"].insert(0, {"id": "x", "a": "linear_mep", "b": "plate", "verdict": "bo_qua", "priority": 9, "action": "x"})
        self.assertEqual(T.classify(C("IfcPipeSegment", "IfcSlab"), R)["id"], "x")


if __name__ == "__main__":
    unittest.main()
