"""The architecture pipeline: brief -> BIM -> pictures -> scorecard -> studio meeting -> handover package (see arch/dashboard.py)."""
import os
import re

from .base import Profile


def _funcs():
    from ..arch import dashboard
    return dashboard.STEP_FUNCS


def _versions(pd):
    root = os.path.join(pd, "revisions")
    if not os.path.isdir(root):
        return []
    names = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and re.match(r"^rev\d+$", d)]
    return sorted(names, key=lambda x: int(re.sub(r"\D", "", x) or 0))


def _base():
    from ..arch.lib_store import _base_dir
    return os.path.join(_base_dir(), "studio", "flow_steps.json")


def _contract():
    from ..arch.lib_store import _base_dir
    return os.path.join(_base_dir(), "studio", "flow_contract.json")


def make() -> Profile:
    return Profile(
        id="arch", name_vi="Kiến trúc & BIM", domain="arch",
        desc_vi="Từ đề bài và ảnh mẫu: phương án, mô hình BIM (IFC), ảnh render, chấm điểm, họp bộ môn, gói hồ sơ bàn giao.",
        flow_file="flow_steps.json", base_steps=_base(), contract=_contract(), funcs=_funcs,
        detect=lambda pd: os.path.isdir(os.path.join(pd, "revisions")),
        versions=_versions, valid_version=lambda v: bool(re.match(r"^rev\d{1,4}$", str(v or ""))),
        anchor="design_spec.json", unchained=("studio", "package"),
        caps=("locks", "assets", "requirements", "rounds", "options", "brief", "graph", "needs"),
        inputs=("inputs",))
