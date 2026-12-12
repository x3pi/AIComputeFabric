"""W2 compare mode: blind packaging, rubric lock, named scorers, unseal table, backlog. Uses synthetic packs (trial=True) only."""
import csv
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cadfabric.arch import compare_mode as C  # noqa: E402


class TestCompare(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        r = self.td.name
        for d, files in (("m", {"cadfabric_plan.pdf": b"%PDF Producer: cadfabric 0.36", "ban_ve.dxf": b"0\nSECTION"}), ("p", {"MatBang.pdf": b"%PDF Producer: ArchiCAD", "ThuyetMinh.docx": b"PK"})):
            os.makedirs(os.path.join(r, d))
            for n, b in files.items():
                open(os.path.join(r, d, n), "wb").write(b)
        self.out = os.path.join(r, "pack")

    def _pack(self, **kw):
        return C.blind_pack(os.path.join(self.td.name, "m"), os.path.join(self.td.name, "p"), self.out, trial=True, seed=7, **kw)

    def test_names_neutral_key_outside_and_label(self):
        res = self._pack()
        self.assertEqual(len(res["codes"]), 2)
        for c in res["codes"]:
            for f in os.listdir(os.path.join(self.out, c)):
                self.assertRegex(f, r"^\d\d(\.\w+)?$|^00_NHAN\.txt$")
            self.assertIn("THỬ LUỒNG", open(os.path.join(self.out, c, "00_NHAN.txt"), encoding="utf-8").read())
        self.assertFalse(os.path.exists(os.path.join(self.out, "KEY.json")))                  # key is not inside the pack
        self.assertEqual(sorted(json.load(open(res["key_file"]))["key"].values()), ["machine", "person"])
        for c in res["codes"]:
            for f in os.listdir(os.path.join(self.out, c)):
                if f != "00_NHAN.txt":
                    self.assertEqual(int(os.stat(os.path.join(self.out, c, f)).st_mtime), 1767225600)   # file times tell nothing

    def test_scan_finds_tool_name_in_pdf_bytes(self):
        self._pack()
        s = C.scan_blind(self.out)
        self.assertFalse(s["clean"])
        self.assertTrue(any("cadfabric" in x["why"] for x in s["leaks"]))

    def test_scores_need_named_scorer_and_locked_rubric(self):
        res = self._pack()
        sc = os.path.join(self.td.name, "scores.csv")
        code = res["codes"][0]
        with self.assertRaises(ValueError):
            C.record_scores(self.out, sc, "", "CC1", code, {"tai_lieu_du": 3})
        with self.assertRaises(ValueError):
            C.record_scores(self.out, sc, "A", "CC1", code, {"khong_co": 3})
        with self.assertRaises(ValueError):
            C.record_scores(self.out, sc, "A", "CC1", code, {"tai_lieu_du": "x"})
        C.record_scores(self.out, sc, "Người A", "CC1", code, {"tai_lieu_du": 4, "thoi_gian_sua_lai_gio": 6})
        rb = json.load(open(os.path.join(self.out, "rubric.json")))
        rb["criteria"][0]["label"] = "sửa sau khi khóa"
        json.dump(rb, open(os.path.join(self.out, "rubric.json"), "w"))
        with self.assertRaises(ValueError):
            C.record_scores(self.out, sc, "Người B", "CC2", code, {"tai_lieu_du": 5})

    def test_table_unseals_and_never_fills_blanks(self):
        res = self._pack()
        sc = os.path.join(self.td.name, "scores.csv")
        key = json.load(open(res["key_file"]))["key"]
        mcode = [c for c, w in key.items() if w == "machine"][0]
        C.record_scores(self.out, sc, "Người A", "CC1", mcode, {"tai_lieu_du": 4})
        C.record_scores(self.out, sc, "Người B", "CC2", mcode, {"tai_lieu_du": 2})
        t = C.results_table(self.out, res["key_file"], sc, {"thoi_gian_chay_phut": 48})
        self.assertTrue(t["trial"])
        m = [r for r in t["rows"] if r["nguon"] == "machine"][0]
        p = [r for r in t["rows"] if r["nguon"] == "person"][0]
        self.assertEqual((m["tai_lieu_du"], m["so_nguoi_cham"], m["thoi_gian_chay_phut"]), (3.0, 2, 48))
        self.assertEqual(m["dung_quy_chuan"], C.CHUA_KIEM)
        self.assertEqual((p["tai_lieu_du"], p["so_nguoi_cham"], p["chi_phi_mo_hinh_usd"]), (C.CHUA_KIEM, 0, "—"))

    def test_backlog_sorted_by_severity(self):
        p = os.path.join(self.td.name, "b.csv")
        n = C.backlog_csv([{"muc": 3, "mo_ta": "c"}, {"muc": 1, "mo_ta": "a"}, {"muc": 2, "mo_ta": "b"}], p)
        rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
        self.assertEqual((n, [r["mo_ta"] for r in rows]), (3, ["a", "b", "c"]))


if __name__ == "__main__":
    unittest.main()
