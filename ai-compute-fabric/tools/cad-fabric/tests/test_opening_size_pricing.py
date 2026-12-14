"""Doors/windows built at a size other than their catalog model are priced by area (norms opening_size_pricing)."""
import json
import os
import tempfile
import unittest

from cadfabric.arch.lib_store import load_norms_and_prices
from cadfabric.arch.qto_engine import opening_size_price_factor

RULE = {"enabled": True, "categories": ["door", "window"], "fixed_share": 0.0, "tolerance": 0.02}
WIN = {"category": "window", "width_mm": 4200, "height_mm": 2100}


class FactorTest(unittest.TestCase):
    def test_taller_window_costs_more(self):
        self.assertEqual(opening_size_price_factor({"width_mm": 4200, "height_mm": 2600}, WIN, RULE), round(2600 / 2100, 4))

    def test_smaller_costs_less(self):
        self.assertEqual(opening_size_price_factor({"width_mm": 2100, "height_mm": 2100}, WIN, RULE), 0.5)

    def test_catalog_size_and_tolerance_keep_set_price(self):
        self.assertIsNone(opening_size_price_factor({"width_mm": 4200, "height_mm": 2100}, WIN, RULE))
        self.assertIsNone(opening_size_price_factor({"width_mm": 4200, "height_mm": 2130}, WIN, RULE))  # +1.4 %
        self.assertIsNotNone(opening_size_price_factor({"width_mm": 4200, "height_mm": 2160}, WIN, RULE))  # +2.9 %

    def test_fixed_share(self):
        r = dict(RULE, fixed_share=0.25)
        self.assertEqual(opening_size_price_factor({"width_mm": 2100, "height_mm": 2100}, WIN, r), 0.625)  # .25 + .75*.5

    def test_off_other_category_or_unknown_size(self):
        op = {"width_mm": 4200, "height_mm": 2600}
        self.assertIsNone(opening_size_price_factor(op, WIN, dict(RULE, enabled=False)))
        self.assertIsNone(opening_size_price_factor(op, dict(WIN, category="furniture_loose"), RULE))
        self.assertIsNone(opening_size_price_factor(op, {"category": "window"}, RULE))

    def test_library_rule_and_office_override(self):
        base = load_norms_and_prices()["opening_size_pricing"]
        self.assertTrue(base["enabled"])
        self.assertEqual(base["fixed_share"], 0.0)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pricebook.json")
            with open(p, "w") as fh:
                json.dump({"opening_size_pricing": {"fixed_share": 0.3}}, fh)
            got = load_norms_and_prices(p)["opening_size_pricing"]
        self.assertEqual(got["fixed_share"], 0.3)
        self.assertTrue(got["enabled"])  # other keys kept


class CostIntegrationTest(unittest.TestCase):
    def test_boq_line_and_bom_rows_are_consistent(self):
        from cadfabric.arch import cost_vn, nl_planner, qto_engine
        import copy

        def run(h):
            spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
            op = next(o for o in spec["openings"] if o["kind"] == "window" and o["sku"] == "WIN-SLIDE-3PANEL-4200x2100")
            op["height_mm"] = h
            est = cost_vn.estimate_project_cost(spec, qto_engine.compute_project_qto(copy.deepcopy(spec)))
            boq = (est.get("mode_2_detailed_boq_summary") or {}).get("boq_lines") or est.get("boq_lines")
            return est, next(x for x in boq if x["element_id"] == op["id"] and x["work_code"] == op["sku"])  # wall shares the id
        _, ln0 = run(2100)
        est, ln = run(2600)
        self.assertIsNone(ln0["price_factor"])
        self.assertEqual(ln["price_factor"], round(2600 / 2100, 4))
        self.assertAlmostEqual(ln["line_total_vnd"] / ln0["line_total_vnd"], 2600 / 2100, places=4)
        # width changes scale proportionally too, and fixed_share > 0 blends fixed + area-scaled share
        spec_w = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
        op_w = next(o for o in spec_w["openings"] if o["kind"] == "window" and o["sku"] == "WIN-SLIDE-3PANEL-4200x2100")
        op_w["width_mm"] = 2100
        op_w["height_mm"] = 2100
        est_w = cost_vn.estimate_project_cost(spec_w, qto_engine.compute_project_qto(copy.deepcopy(spec_w)))
        ln_w = next(x for x in est_w["boq_lines"] if x["element_id"] == op_w["id"] and x["work_code"] == op_w["sku"])
        self.assertEqual(ln_w["price_factor"], 0.5)
        self.assertEqual(ln_w["line_total_vnd"], round(ln0["line_total_vnd"] * 0.5))
        with tempfile.TemporaryDirectory() as d:
            pb = os.path.join(d, "pb.json")
            with open(pb, "w") as fh:
                json.dump({"opening_size_pricing": {"fixed_share": 0.25}}, fh)
            est_fs = cost_vn.estimate_project_cost(spec_w, qto_engine.compute_project_qto(copy.deepcopy(spec_w), pricebook_path=pb), pricebook_path=pb)
            ln_fs = next(x for x in est_fs["boq_lines"] if x["element_id"] == op_w["id"] and x["work_code"] == op_w["sku"])
        self.assertEqual(ln_fs["price_factor"], 0.625)
        self.assertEqual(ln_fs["line_total_vnd"], round(ln0["line_total_vnd"] * 0.625))
        for b in est["procurement_bom"]:
            if b.get("total_vnd"):
                self.assertEqual(b["total_vnd"], b["unit_price_vnd"] * b["total_qty"], b["sku"])


class QuotableTest(unittest.TestCase):
    """W3.3: a closed total needs sourced prices on every priced line; demo / catalog-demo / base rows never make a 'complete' estimate."""
    def _est(self, pricebook=None):
        from cadfabric.arch import cost_vn, nl_planner, qto_engine
        import copy
        spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
        return cost_vn.estimate_project_cost(spec, qto_engine.compute_project_qto(copy.deepcopy(spec)), pricebook_path=pricebook)

    def test_demo_book_has_no_closed_total(self):
        est = self._est()
        self.assertNotEqual(est["estimate_status"], "COMPLETE_PRICED_SCOPE")
        self.assertTrue(est["unsourced_price_codes"])
        self.assertIsNone(est["mode_2_detailed_boq_summary"]["final_closed_total_vnd"])

    def test_sourced_book_alone_does_not_close_catalog_demo_rows(self):
        base = load_norms_and_prices()
        rates = {k: dict(v, price_vnd=v["price_vnd"]) for k, v in base["work_rates_vnd"].items() if v.get("price_vnd") is not None}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pricebook.json")
            with open(p, "w") as fh:
                json.dump({"source_id": "SXD-2026-Q4", "status": "OFFICIAL", "effective_from": "2026-10-01", "effective_to": "2099-01-01", "work_rates_vnd": rates}, fh)
            est = self._est(p)
        self.assertEqual(est["pricebook_status"], "OFFICIAL")
        self.assertIsNone(est["mode_2_detailed_boq_summary"]["final_closed_total_vnd"])
        self.assertTrue(all(c not in rates for c in est["unsourced_price_codes"]))   # work-rate rows are sourced now; only catalog/base rows remain

    def test_fully_sourced_book_sets_exact_final_closed_total(self):
        from cadfabric.arch import cost_vn, lib_store, nl_planner, qto_engine
        import copy
        spec = nl_planner.synthesize_shophouse_spec({"width_mm": 5000, "depth_mm": 17000, "floors": 3})
        qto = qto_engine.compute_project_qto(copy.deepcopy(spec))
        for rec in qto["qto_records"]:
            if rec.get("qty") is None:
                rec["qty"] = 100.0
        est0 = cost_vn.estimate_project_cost(spec, qto)
        base = load_norms_and_prices()
        cat = lib_store.load_catalog()["items"]
        wall_asm = {k: dict(v, work_unit_price_vnd_m2=v.get("work_unit_price_vnd_m2") or 550000) for k, v in (base.get("wall_assemblies") or {}).items()}
        rates = {k: dict(v, price_vnd=v["price_vnd"]) for k, v in base["work_rates_vnd"].items() if v.get("price_vnd") is not None}
        qto_unit = {r["work_code"]: r["unit"] for r in qto["qto_records"] if r.get("work_code")}
        for code in est0["unsourced_price_codes"]:
            if code in wall_asm or code in rates:
                continue
            item = cat.get(code) or {}
            rates[code] = {"unit": qto_unit.get(code) or item.get("unit", "cái"), "price_vnd": int(item.get("price_vnd_demo") or 1000000), "scope": "supply_and_install"}
        for m in est0["mode_2_detailed_boq_summary"]["missing_or_unapproved_items"]:
            wc = m["work_code"]
            if wc not in rates and wc not in wall_asm:
                rates[wc] = {"unit": qto_unit.get(wc) or "kg", "price_vnd": 25000, "scope": "contractor_turnkey"}
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "pricebook_full.json")
            with open(p, "w") as fh:
                json.dump({"source_id": "SXD-2026-Q4", "status": "OFFICIAL", "effective_from": "2026-10-01", "effective_to": "2099-01-01",
                           "work_rates_vnd": rates, "wall_assemblies": wall_asm}, fh)
            est = cost_vn.estimate_project_cost(spec, qto, pricebook_path=p)
        m2 = est["mode_2_detailed_boq_summary"]
        self.assertEqual(est["estimate_status"], "COMPLETE_PRICED_SCOPE")
        self.assertEqual(est["unsourced_price_codes"], [])
        self.assertEqual(m2["missing_or_unapproved_items"], [])
        self.assertIsNotNone(m2["final_closed_total_vnd"])
        self.assertEqual(
            m2["final_closed_total_vnd"],
            m2["known_construction_and_mep_subtotal_vnd"] + m2["known_loose_furniture_subtotal_vnd"],
        )


if __name__ == "__main__":
    unittest.main()
