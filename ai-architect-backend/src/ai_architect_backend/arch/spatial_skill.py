"""LLM Spatial Design Skill loader & compact prompt injection for AI Architect orchestrator."""
from __future__ import annotations

import os
from functools import lru_cache

ARCHITECTURAL_SPATIAL_SKILL_PROMPT = (
    "[ARCHITECTURAL SPATIAL SKILL - NEURO-SYMBOLIC BIM]\n"
    "- Never output raw pixel/mm coordinates for rooms or furniture.\n"
    "- Rooms must stay ergonomically valid: bedrooms >= 2.6x2.8m, WCs 1.2..2.8m wide and 1.5..2.7m deep.\n"
    "- Strict single-object parity across 2D, 3D Iso, Main 3D, and IFC4: use distinct subtypes "
    "(toilet, basin, shower, bed, bed_single, wardrobe, sofa, dining, kitchen, desk, tv_console, altar).\n"
    "- Max 1 toilet and 1 basin per WC; beds/wardrobes must stay 100% inside host room without clipping walls or blocking door swings.\n"
    "- Verify-Before-Present (3-Gate Protocol): always pass (1) `bim_validate_spatial_layout` (0 errors), (2) `bim_audit_3d_scene` (0 slab-piercing doors, 0 orphan floating frames, 100% 2D<->3D parity), and (3) `bim_visual_qa_critic` + `bim_run_qa_gates`.\n"
    "- For spatial checks, auto-repairs, or furniture updates, emit `space_ops` or `spatial_repair` triggers processed by the deterministic Shapely/CP-SAT solver."
)


@lru_cache(maxsize=1)
def load_spatial_skill_markdown() -> str:
    """Locate and return `.agents/skills/architectural-spatial-design/SKILL.md` if present."""
    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(7):
        cand = os.path.join(cur, ".agents", "skills", "architectural-spatial-design", "SKILL.md")
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as f:
                return f.read()
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ARCHITECTURAL_SPATIAL_SKILL_PROMPT
