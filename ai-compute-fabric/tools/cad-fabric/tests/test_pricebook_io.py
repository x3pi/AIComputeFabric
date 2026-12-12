"""Easy price entry: tolerant parsing, row-named errors, template round trip, never copying demo prices, saved book closes the loop."""
import base64
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from cadfabric.arch import pricebook_io as P  # noqa: E402


class TestParse(unittest.TestCase):
    def test_price_formats(self):
        for raw in ("1.680.000", "1,680,000", "1680000", "1 680 000 đ", "1680000 VND", 1680000, 1680000.0):
            self.assertEqual(P.parse_price(raw), 1680000, raw)
        self.assertIsNone(P.parse_price(""))
        self.assertIsNone(P.parse_price(None))
        for bad in ("abc", "-5", "0", "12,5tr", True):
            with self.assertRaises(ValueError, msg=str(bad)):
                P.parse_price(bad)

    def test_dates(self):
        self.assertEqual(P.parse_date("01/10/2026"), "2026-10-01")
        self.assertEqual(P.parse_date("2026-10-1"), "2026-10-01")
        for bad in ("31/02/2026", "mai", "", "2026"):
            with self.assertRaises(ValueError, msg=bad):
                P.parse_date(bad)


class TestFlow(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.pd = self.td.name
        os.makedirs(os.path.join(self.pd, "revisions", "rev1", "cost"))
        lines = [{"work_code": "CONCRETE_C25_READYMIX_M3", "unit": "m3", "qty": 10.0}, {"work_code": "FORMWORK_TIMBER_FILM_M2", "unit": "m2", "qty": 50.0},
                 {"work_code": "PILE_UNSPECIFIED", "unit": "md", "qty": None}]
        json.dump({"boq_lines": lines}, open(os.path.join(self.pd, "revisions", "rev1", "cost", "estimate.json"), "w"))

    def test_table_lists_project_codes_and_engineer_items_apart(self):
        t = P.table(self.pd, "rev1")
        self.assertEqual([r["code"] for r in t["rows"]], ["CONCRETE_C25_READYMIX_M3", "FORMWORK_TIMBER_FILM_M2"])
        self.assertEqual(t["engineer_items"], ["PILE_UNSPECIFIED"])
        self.assertEqual((t["priced"], t["total"]), (0, 2))
        self.assertTrue(all(r["price_vnd"] is None for r in t["rows"]))                      # demo price is orientation only

    def test_errors_name_the_row_and_block_saving(self):
        with self.assertRaises(ValueError) as cm:
            P.save(self.pd, "rev1", {"source_id": "", "effective_from": "xx"}, {"CONCRETE_C25_READYMIX_M3": "abc", "NO_SUCH": "5"})
        errs = json.loads(str(cm.exception))
        self.assertTrue({"source_id", "effective_from"} <= {e.get("field") for e in errs})
        self.assertTrue({"CONCRETE_C25_READYMIX_M3", "NO_SUCH"} <= {e.get("row") for e in errs})
        self.assertFalse(os.path.exists(os.path.join(self.pd, "pricebook.json")))
        with self.assertRaises(ValueError):
            P.save(self.pd, "rev1", {"source_id": "DEMO báo giá", "effective_from": "01/10/2026"}, {"CONCRETE_C25_READYMIX_M3": "1.700.000"})

    def test_save_then_need_becomes_partial_then_full_and_warns_on_unit_slip(self):
        from cadfabric.arch import data_needs as DN
        r = P.save(self.pd, "rev1", {"source_id": "BG Công ty A số 12 ngày 01/10/2026", "effective_from": "01/10/2026"}, {"CONCRETE_C25_READYMIX_M3": "1.700.000", "FORMWORK_TIMBER_FILM_M2": "2.150"})
        self.assertTrue(any(w["row"] == "FORMWORK_TIMBER_FILM_M2" for w in r["warnings"]))     # 2,150 vs demo 215,000: looks like a unit slip
        n = {x["id"]: x for x in DN.needs(self.pd, "rev1")}["unit_prices"]
        self.assertEqual(n["status"], "du" if n["table"]["priced"] == n["table"]["total"] else "gia_dinh")
        self.assertEqual(n["table"]["priced"], 2)
        book = json.load(open(os.path.join(self.pd, "pricebook.json")))
        self.assertEqual(book["work_rates_vnd"]["CONCRETE_C25_READYMIX_M3"]["price_vnd"], 1700000)
        self.assertEqual(book["status"], "COMPANY_PRICES")
        P.save(self.pd, "rev1", {"source_id": "BG A", "effective_from": "2026-10-01"}, {"CONCRETE_C25_READYMIX_M3": "1.800.000"})     # edit one, keep the other
        book = json.load(open(os.path.join(self.pd, "pricebook.json")))
        self.assertEqual((book["work_rates_vnd"]["CONCRETE_C25_READYMIX_M3"]["price_vnd"], book["work_rates_vnd"]["FORMWORK_TIMBER_FILM_M2"]["price_vnd"]), (1800000, 2150))

    def test_template_round_trip_csv(self):
        csv_bytes = P.template_csv(self.pd, "rev1")
        self.assertTrue(csv_bytes.startswith("﻿".encode("utf-8")))
        filled = csv_bytes.decode("utf-8-sig").replace("\n", "\n").splitlines()
        filled[1] = filled[1].rstrip(",") + ",1.700.000" if filled[1].endswith(",") else filled[1] + ",1.700.000"
        up = P.read_upload("gia.csv", ("\n".join(filled)).encode("utf-8"))
        self.assertEqual(list(up["prices"].values()), ["1.700.000"])
        with self.assertRaises(ValueError):
            P.read_upload("x.csv", b"a,b\n1,2\n")
        with self.assertRaises(ValueError):
            P.read_upload("x.pdf", b"%PDF")

    def test_xlsx_upload(self):
        import io
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Mã công việc", "Đơn giá (VND)"])
        ws.append(["CONCRETE_C25_READYMIX_M3", 1700000])
        ws.append(["FORMWORK_TIMBER_FILM_M2", None])
        b = io.BytesIO()
        wb.save(b)
        up = P.read_upload("g.xlsx", b.getvalue())
        self.assertEqual(up["prices"], {"CONCRETE_C25_READYMIX_M3": 1700000})

    def test_office_book_is_inherited_and_project_overrides(self):
        from unittest import mock
        from cadfabric.arch import data_needs as DN
        with tempfile.TemporaryDirectory() as off, mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": off}):
            P.save(self.pd, "rev1", {"source_id": "BG văn phòng 2026-Q4", "effective_from": "01/10/2026"},
                   {"CONCRETE_C25_READYMIX_M3": "1.700.000", "FORMWORK_TIMBER_FILM_M2": "220.000"}, scope="office")
            self.assertTrue(os.path.isfile(os.path.join(off, "pricebook.json")))
            self.assertFalse(os.path.exists(os.path.join(self.pd, "pricebook.json")))              # nothing written into the project
            t = P.table(self.pd, "rev1")
            self.assertEqual((t["priced"], t["total"], t["office"]["priced"]), (2, 2, 2))
            self.assertEqual({r["origin"] for r in t["rows"]}, {"office"})
            n = {x["id"]: x for x in DN.needs(self.pd, "rev1")}["unit_prices"]
            self.assertEqual(n["status"], "du")
            self.assertIn("2 từ văn phòng", n["detail"])
            # a project-only deviation: one code overridden, source of BOTH is kept, date = the older one
            P.save(self.pd, "rev1", {"source_id": "BG riêng dự án A", "effective_from": "15/11/2026"}, {"CONCRETE_C25_READYMIX_M3": "1.800.000"})
            b = P.effective_book(self.pd)
            self.assertEqual(b["work_rates_vnd"]["CONCRETE_C25_READYMIX_M3"]["price_vnd"], 1800000)
            self.assertEqual(b["work_rates_vnd"]["FORMWORK_TIMBER_FILM_M2"]["price_vnd"], 220000)
            self.assertEqual(b["_origin"], {"CONCRETE_C25_READYMIX_M3": "project", "FORMWORK_TIMBER_FILM_M2": "office"})
            self.assertIn("BG văn phòng", b["source_id"])
            self.assertIn("BG riêng", b["source_id"])
            self.assertEqual(b["effective_from"], "2026-10-01")
            from cadfabric.arch import engine
            path = engine.project_pricebook(self.pd)
            self.assertTrue(path.endswith("pricebook.effective.json"))
            self.assertEqual(json.load(open(path))["work_rates_vnd"]["FORMWORK_TIMBER_FILM_M2"]["price_vnd"], 220000)
            self.assertEqual(engine.project_pricebook(self.pd, "/x/explicit.json"), "/x/explicit.json")     # explicit path still wins

    def test_without_office_nothing_changes(self):
        from unittest import mock
        from cadfabric.arch import engine
        with tempfile.TemporaryDirectory() as empty, mock.patch.dict(os.environ, {"CADFABRIC_OFFICE_DIR": empty}):
            self.assertIsNone(engine.project_pricebook(self.pd))
            P.save(self.pd, "rev1", {"source_id": "BG A", "effective_from": "01/10/2026"}, {"CONCRETE_C25_READYMIX_M3": "1.700.000"})
            self.assertEqual(engine.project_pricebook(self.pd), os.path.join(self.pd, "pricebook.json"))

    def test_web_upload_preview_and_save(self):
        from cadfabric import web_arch as W
        S = type("S", (), {"local": True})()
        csvb = "ma_cong_viec,don_gia_cua_ban_VND\nCONCRETE_C25_READYMIX_M3,1.700.000\nKHONG_CO,5\nFORMWORK_TIMBER_FILM_M2,abc\n".encode()
        code, d = W.data_needs_save(S, self.pd, {"rev": "rev1", "pricebook_upload": {"name": "g.csv", "b64": base64.b64encode(csvb).decode()}})
        self.assertEqual(code, 200)
        self.assertEqual(d["prices"], {"CONCRETE_C25_READYMIX_M3": "1.700.000"})
        self.assertEqual({p["row"] for p in d["problems"]}, {"KHONG_CO", "FORMWORK_TIMBER_FILM_M2"})
        code, d = W.data_needs_save(S, self.pd, {"rev": "rev1", "pricebook": {"meta": {"source_id": "BG A", "effective_from": "01/10/2026"}, "prices": {"CONCRETE_C25_READYMIX_M3": "1.700.000"}}})
        self.assertEqual(code, 200)
        code, d = W.data_needs_save(S, self.pd, {"rev": "rev1", "pricebook": {"meta": {"source_id": "", "effective_from": ""}, "prices": {}}})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
