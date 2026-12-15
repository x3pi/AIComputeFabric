"""The AI Architect interactive 10-stage B2C pipeline profile (Phương án B).

Runs alongside `arch` and `mech` without modifying their behavior. Projects select it via
`<project>/pipeline.json` (`{"active": "ai_architect"}`) or by having `ai_architect_steps.json`.
"""
import os
import re

from .base import Profile, data_path


def _funcs():
    from ..arch import aa_steps
    return aa_steps.STEP_FUNCS


def _versions(pd: str) -> list:
    root = os.path.join(pd, "revisions")
    if not os.path.isdir(root):
        return []
    names = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and re.match(r"^rev\d+$", d)]
    return sorted(names, key=lambda x: int(re.sub(r"\D", "", x) or 0))


def make() -> Profile:
    return Profile(
        id="ai_architect",
        name_vi="AI Architect Studio (Phương án B)",
        domain="arch",
        desc_vi="Luồng 10 bước tương tác B2C: Yêu cầu → Concept Ngoại thất → Khái toán m² → Mặt bằng 2D → 3D/BIM → Nội thất → Kết cấu → MEP → Dự toán BOQ → Hồ sơ.",
        flow_file="ai_architect_steps.json",
        base_steps=data_path("ai_architect", "steps.json"),
        contract=data_path("ai_architect", "contract.json"),
        funcs=_funcs,
        detect=lambda pd: os.path.isfile(os.path.join(pd, "ai_architect_steps.json")),
        versions=_versions,
        valid_version=lambda v: bool(re.match(r"^rev\d{1,4}$", str(v or ""))),
        anchor="design_spec.json",
        unchained=("aa_09_boq_cost", "aa_10_handover"),
        caps=("locks", "assets", "requirements", "rounds", "options", "brief", "graph"),
        inputs=("inputs",),
    )
