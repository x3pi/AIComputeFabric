"""Tests for 0mm-gap continuous port-to-port MEP plumbing, sanitary trios, IFC4 ports, Hunter hydraulics & MEP Expert Skill."""
from __future__ import annotations

import os
import re
import tempfile
import unittest

import ifcopenshell
import ifcopenshell.util.element as ifc_el

from ai_architect_backend import mcp_tools
from ai_architect_backend.arch import (
    aa_house_types,
    engine as E,
    ifc_builder,
    mep_clash_fix,
    mep_port_graph,
    mep_router,
    mep_skill,
    spatial_solver,
)


class TestMepContinuityAndExpertSkill(unittest.TestCase):
    def test_mcp_46_tools_and_mep_skill_citations(self):
        tools = mcp_tools.list_tools()
        self.assertGreaterEqual(len(tools), 46)
        tool_names = {t["name"] for t in tools}
        for req in (
            "bim_design_mep_plumbing_network",
            "bim_verify_mep_continuity_and_hydraulics",
            "bim_design_mep_electrical_elv",
            "bim_check_mep_clashes",
            "bim_fix_mep_clashes",
        ):
            self.assertIn(req, tool_names)

        # Verify SKILL.md exists and cites only real registered MCP tool names
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        skill_path = os.path.join(repo_root, ".agents", "skills", "mep-bim-engineering", "SKILL.md")
        self.assertTrue(os.path.isfile(skill_path), f"Missing {skill_path}")
        with open(skill_path, "r", encoding="utf-8") as sf:
            txt = sf.read()
        cited = set(re.findall(r"`(bim_[a-z0-9_]+)`", txt))
        self.assertGreaterEqual(len(cited), 6)
        missing = sorted(cited - tool_names)
        self.assertEqual(missing, [], f"SKILL.md cites unknown MCP tools: {missing}")
        self.assertIn("WSFU", mep_skill.MEP_BIM_ENGINEERING_SKILL_PROMPT)

    def test_continuous_port_to_port_plumbing_sanitary_trio_and_ifc4_ports(self):
        with tempfile.TemporaryDirectory(prefix="aa_mep_cont_") as tmp:
            payload = {
                "projectCode": "MEP-CONT-01",
                "houseTypeId": "nha-pho",
                "specs": {
                    "houseTypeId": "nha-pho",
                    "landWidth": 5.0,
                    "landLength": 18.0,
                    "floors": 3,
                    "bedrooms": 3,
                    "style": "Hiện đại",
                    "targetBudgetM": 2200,
                },
            }
            created = aa_house_types.upsert_ui_design_project(tmp, payload, build_3d=True)
            self.assertTrue(created["ok"])
            pdir = created["projectDir"]
            res = mcp_tools.call_tool(
                "bim_design_mep_plumbing_network",
                {"project_dir": pdir, "rev": "rev1", "rebuild_ifc": True},
            )
            self.assertTrue(res["ok"])
            cont = res["continuity"]

            # 1. Zero-gap 100% network continuity & zero sky pipes
            self.assertTrue(cont["continuous"], f"Expected continuous network, got: {cont}")
            self.assertEqual(cont["disconnected_equipment"], [])
            self.assertEqual(cont["disconnected_fixtures"], [])
            self.assertEqual(cont["sky_pipes"], [])
            self.assertLessEqual(cont["max_gap_mm"], 25.0)
            for cname, ok in cont["chains"].items():
                self.assertTrue(ok, f"Broken hydraulic chain: {cname}")

            # 2. Complete sanitary trio (Toilet + Basin + Shower) & 0 spatial overlap errors
            fc = cont["fixture_counts"]
            self.assertGreaterEqual(fc["TOILET"], 3)
            self.assertGreaterEqual(fc["BASIN"], 3)
            self.assertGreaterEqual(fc["SHOWER"], 3)

            spec, _ = E.load_spec(pdir, "rev1")
            sp_val = spatial_solver.validate_spatial_layout(spec)
            self.assertTrue(sp_val["ok"], f"Spatial layout errors after shower placement: {sp_val['issues']}")

            # 3. Hunter WSFU/DFU hydraulics compliance
            hyd = cont["hydraulics"]
            self.assertGreater(hyd["total_wsfu"], 15.0)
            self.assertGreater(hyd["total_dfu"], 15.0)
            self.assertGreater(hyd["peak_flow_ls"], 0.5)
            self.assertTrue(hyd["velocity_ok"])
            self.assertTrue(hyd["slope_ok"])

            # 4. Read-only verification MCP tool matches
            v_res = mcp_tools.call_tool(
                "bim_verify_mep_continuity_and_hydraulics",
                {"project_dir": pdir, "rev": "rev1"},
            )
            self.assertTrue(v_res["ok"])
            self.assertTrue(v_res["continuous"])

            # 5. Continuity preserved even AFTER clash resolution!
            clash_res = mep_clash_fix.resolve_mep_clashes(pdir, "rev1")
            self.assertTrue(clash_res["resolved"], f"Clashes remaining: {clash_res}")
            v_after = mcp_tools.call_tool(
                "bim_verify_mep_continuity_and_hydraulics",
                {"project_dir": pdir, "rev": "rev1"},
            )
            self.assertTrue(v_after["continuous"], f"Continuity broken after clash fix: {v_after}")
            self.assertEqual(v_after["sky_pipes"], [])

            # 6. Native OpenBIM IFC4 verification: IfcDistributionPort, IfcRelConnectsPorts, Pset_CustomPlumbingDesign
            ifc_path = os.path.join(pdir, "revisions", "rev1", "build", "design.ifc")
            self.assertTrue(os.path.isfile(ifc_path))
            ifc = ifcopenshell.open(ifc_path)
            ports = ifc.by_type("IfcDistributionPort")
            rel_ports = ifc.by_type("IfcRelConnectsPorts")
            self.assertGreaterEqual(len(ports), 30)
            self.assertGreaterEqual(len(rel_ports), 20)

            # Verify Pset_CustomPlumbingDesign on sanitary terminals and equipment
            has_hyd_pset = False
            for ent in list(ifc.by_type("IfcSanitaryTerminal")) + list(ifc.by_type("IfcTank")):
                psets = ifc_el.get_psets(ent)
                if "Pset_CustomPlumbingDesign" in psets:
                    has_hyd_pset = True
                    break
            self.assertTrue(has_hyd_pset, "Expected Pset_CustomPlumbingDesign on sanitary terminals / tanks")

            # 7. Electrical & ELV MCP tool works cleanly
            e_res = mcp_tools.call_tool(
                "bim_design_mep_electrical_elv",
                {"project_dir": pdir, "rev": "rev1", "rebuild_ifc": False},
            )
            self.assertTrue(e_res["ok"])
            self.assertGreaterEqual(e_res["panels_count"], 3)
            self.assertLessEqual(e_res["elec_schedule"]["phase_balance"]["imbalance_pct"], 15.0)


if __name__ == "__main__":
    unittest.main()
