"""Every file a step reads and writes, ready to show on the web: folders are opened up, each file gets the way the page can view it.

The flow contract names paths (`renders`, `archviz/renders/final`, `@studio_round`); the page needs the files behind them, so that an
output such as the renders can be looked at in place instead of being a folder name.
"""
import glob
import os

from . import engine as E
from . import flow_contract as FC
from ..workspace import IMAGE_EXT, TEXT_EXT, kind_of

MAX_FILES = 80            # per path: a render folder can hold hundreds of frames
MAX_DEPTH = 2


def view_of(name: str) -> str:
    """image | video | pdf | text | model (downloadable CAD/BIM) | table (xlsx) | zip | none."""
    ext = os.path.splitext(name)[1].lower()
    if ext in IMAGE_EXT and ext != ".svg":
        return "image"
    k = kind_of(name)
    if k == "video":
        return "video"
    if k == "pdf":
        return "pdf"
    if ext in TEXT_EXT and k in ("text", None) or ext in (".json", ".md", ".txt", ".csv"):
        return "text"
    return {"xlsx": "table", "zip": "zip", "ifc": "model", "glb": "model", "step": "model", "stl": "model", "3mf": "model", "blend": "model"}.get(k or "", "none")


def _walk(base: str, depth: int = 0):
    for name in sorted(os.listdir(base)):
        full = os.path.join(base, name)
        if os.path.isfile(full):
            yield full
        elif os.path.isdir(full) and depth < MAX_DEPTH and not name.startswith("."):
            yield from _walk(full, depth + 1)


def _files_for(project_dir: str, rev: str, rel: str) -> list:
    rdir = os.path.abspath(E.rev_dir(project_dir, rev))
    if rel == "@studio_round":
        rounds = sorted(glob.glob(os.path.join(project_dir, "studio", rev, "round_*")))
        found = [os.path.join(rounds[-1], n) for n in sorted(os.listdir(rounds[-1]))] if rounds else []
        return [f for f in found if os.path.isfile(f)]
    if rel == "@package_zip":
        z = os.path.join(project_dir, f"Ho_So_Ban_Giao_{rev}_Full.zip")
        return [z] if os.path.isfile(z) else []
    if rel == "inputs" or rel.startswith("inputs/"):
        p = os.path.join(project_dir, rel)
    else:
        p = os.path.join(rdir, rel)
    if os.path.isdir(p):
        return list(_walk(p))
    return [p] if os.path.isfile(p) else []


def _group(project_dir: str, rev: str, kind: str, rel: str, label: str = "") -> dict:
    files = _files_for(project_dir, rev, rel)
    total = len(files)
    out = []
    for f in files[:MAX_FILES]:
        try:
            st = os.stat(f)
        except OSError:
            continue
        name = os.path.basename(f)
        out.append({"rel": os.path.relpath(f, project_dir).replace(os.sep, "/"), "name": name, "size": st.st_size, "mtime": st.st_mtime, "view": view_of(name)})
    return {"kind": kind, "path": rel, "label": label, "present": total > 0, "total": total, "files": out}


def step_files(project_dir: str, rev: str, step_id: str) -> dict:
    """{"inputs": [group], "outputs": [group]} for one step; a group = {kind, path, present, total, files:[{rel,name,size,mtime,view}]}."""
    from ..pipelines import registry as PR
    prof = PR.for_project(project_dir)
    contract = FC.load(prof.contract).get(step_id) or {}
    from . import dashboard as D
    flow, _ = D.load_flow(project_dir, prof)
    flow_outs = []
    for s in flow["steps"]:
        if s["id"] == step_id:
            flow_outs = list(s.get("outputs") or [])
    first = flow["steps"][0]["id"] if flow["steps"] else ""
    inputs, seen = [], set()
    if step_id == first or (prof.id == "arch" and step_id == "requirements") or (prof.id == "ai_architect" and step_id == "aa_01_intake"):
        for rel in prof.inputs:
            inputs.append(_group(project_dir, rev, "requires", rel, "Đề bài & ảnh mẫu của bạn" if rel == "inputs" else "Yêu cầu của bạn"))
            seen.add(rel)
    for k in ("requires", "uses"):
        for rel in contract.get(k) or []:
            if rel not in seen:
                seen.add(rel)
                inputs.append(_group(project_dir, rev, k, rel))
    outputs, seen = [], set()
    for rel in list(contract.get("produces") or []) + flow_outs:
        if rel not in seen:
            seen.add(rel)
            outputs.append(_group(project_dir, rev, "produces", rel))
    return {"step": step_id, "rev": rev, "inputs": inputs, "outputs": outputs}


def renders(project_dir: str, rev: str) -> dict:
    """Every picture and video the pipeline has made so far, grouped by the step that made it: {"groups": [{step, name, path, total, files}]}.

    Looked up in each step's declared outputs (so the plain render step, ArchViz finals, a mechanical render or animation all show without
    knowing their folder names here). Newest group files first inside a folder is not assumed: the order is the file name."""
    from ..pipelines import registry as PR
    from . import dashboard as D
    prof = PR.for_project(project_dir)
    flow, _ = D.load_flow(project_dir, prof)
    contract = FC.load(prof.contract)
    groups = []
    for s in flow["steps"]:
        if s.get("enabled", True) is False and not s.get("outputs"):
            continue
        paths = list(dict.fromkeys(list((contract.get(s["id"]) or {}).get("produces") or []) + list(s.get("outputs") or [])))
        for rel in paths:
            g = _group(project_dir, rev, "produces", rel)
            media = [f for f in g["files"] if f["view"] in ("image", "video")]
            if media:
                groups.append({"step": s["id"], "name": s.get("short_vi") or s["id"], "path": rel, "total": len(media), "files": media})
    return {"rev": rev, "groups": groups, "count": sum(g["total"] for g in groups)}
