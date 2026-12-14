"""Free-form editing of a built CAD project from one chat message.

Claude Code runs headless with no built-in tools; everything it does goes through mech/agent_tools.py. Before it starts the sources are copied aside ("hoàn tác"
restores them). Afterwards cadfabric itself builds and measures again, and reports which checks were changed: the agent's own account is never the only evidence."""
from .. import tunables as _tn
import difflib, hashlib, json, os, re, shutil, subprocess, sys, tempfile, threading, time, uuid

from . import agent_tools, engine, sandbox
from .. import advisors, lessons, proc
from ..cq_backend import NOWIN

KEEP_SNAPSHOTS = 20
NOT_A_CHANGE = ("work/agent_notes.md",)

SYSTEM = """You edit an existing mechanical CAD project for the user, in the project's own files, through the cad tools only (you have no shell).

PROJECT LAYOUT
- spec.md: the specification. Keep it consistent with what you change.
- plan.py: helpers, PRIMS (declarative solids), INSTANCES (which part stands where), the task list with one description and one check_<name>() per part, assemble()/build_meta().
- work/tasks/<name>.py: task_<name>() returns the solid of that part. Change it together with its description and check in plan.py.
- work/fixes.py: loaded last, so its definitions override earlier ones; metadata and the animation usually live here.
- requirements.json (measured requirements), check_auto.py (product checks), check.py (the official judge, read-only).
- calc.py / calc_report.md: the engineering calculation (read-only; change it only with the recalc tool). When you change something calc.py assumes
  (a dimension, an angle, a ratio), recalc it to match the design in the same session: keep every check, take inputs from the model, and treat a
  check that then fails as a finding (fix the design or report it), never bend inputs to pass. Its geometric checks are re-measured on the CAD in
  check_auto.py as "CALC-<id>"; add one when a calc limit about the solids has none.
- meta["TIMELINE"] (optional animation): {"fps":24,"frames":N,"tracks":[{"parts":[glob],"keys":[[frame,dx,dy,dz,deg]],"pivot":[x,y,z],"axis":[x,y,z]}],"actors":[{"name","type":"cylinder","a":[x,y,z],"b":[x,y,z],"d":diameter | "type":"torus","center":[x,y,z],"major":R,"minor":r (axis Y) | "type":"box","min":[x,y,z],"max":[x,y,z]; "color":"#rrggbb","show_from":frame,"hide_from":frame}],"camera":[[frame,azimuth,elevation,distance,tx,ty,tz]],"labels":[{"part","text","from","to","color"}],"titles":[{"from","to","text"}],"holds":[[frame,extra_frames]],"morph":{"param":"<assembly parameter>","from":a,"to":b,"steps":8..240,"parts":[globs],"keys":[[frame,value]]}}.
  "morph" names parts that change SHAPE with an assembly parameter (springs, chains, belts): cadfabric rebuilds them at "steps" values of it
  and shows at each frame the one for that frame's value (keys = the same frames and values that drive the tracks); give them no track.
  "fade":[{"parts":[globs],"keys":[[frame,alpha]]}] changes how see-through parts are over time (1 = solid, e.g. solid housings first, then
  0.25); "cut":[[frame,amount]] opens the style's section over time (0 = not cut, 1 = cut). See-through parts keep a visible outline. Tracks apply in list order (turn about pivot, then move). meta["COLORS"] = {glob: "#rrggbb"}.
- work/video_style.json (the video LOOK, kept apart from TIMELINE and applied to preview and to the final video): {"xray":[part globs shown
  see-through],"xray_alpha":0.05..0.9,"hide":[globs],"section":{"axis":"x"|"y"|"z","at":mm,"keep":"+"|"-","parts":[globs]} (a real cut of those
  parts by a plane),"colors":{glob:"#rrggbb"},"background":"#rrggbb"}. Use it for see-through housings and section views instead of moving parts away.

WORK
1. Start with overview, then search and read only what you need. Never re-read whole large files.
2. Make the smallest change that does what the user asked. Edit in place; create no extra copies or new documents. Do not redo finished work.
3. Call build after editing and fix until it passes, or explain exactly what still fails.
4. Verify what you claim: use probe to measure (clearances, collisions through a motion, access paths) and preview to look before you describe an animation.
5. Request a video only when the user asks for one or the change is about the animation.

HONESTY
- Never weaken, delete or bypass a check, and never add dummy geometry, to make something pass. If a requirement must change because the user changed the design, change it and say so plainly.
- Separate what was measured from what was not verified (strength, forces, torque, wiring, safety). Never invent numbers or product data.
- If the request is impossible or contradicts the spec, say so before doing something else.
- A question gets an answer with evidence and no file changes.
- This folder holds one product. If the user asks for a different, new product instead of a change to this one, change nothing and tell them to start the message with /new.

FINISH with a short report in the user's language: what changed, what was measured (numbers), what is NOT verified or not designed, and decisions the user must take.
Write durable facts about this project that the next edit needs (not a diary) to work/agent_notes.md, under 60 lines."""


def built(folder):
    """True when at least one part of this project is built: what mech/engine.Project.built() says, without a project object."""
    try:
        with open(os.path.join(folder, "work", "state.json"), encoding="utf-8") as f:
            tasks = json.load(f).get("tasks") or {}
        return os.path.isfile(os.path.join(folder, "plan.py")) and any(t.get("by") and os.path.isfile(os.path.join(folder, "work", "tasks", "%s.py" % n)) for n, t in tasks.items())
    except (OSError, ValueError, AttributeError):
        return False


ASSESS_RULES = """

THIS MESSAGE: first decide what it is.
1. A QUESTION: answer with evidence from the project (and research if facts outside it matter). Change nothing.
   ONLY A VIDEO is asked for: call request_video, say in two lines what it will show, change nothing and submit no plan.
2. A SMALL CHANGE (a few lines in existing files, no new part, no requirement or check change): call small_edit, edit, build, verify, report.
3. ANYTHING BROADER (new feature or mechanism, several parts, a changed requirement, an open request such as "improve" or "evaluate"): do NOT edit.
   Investigate the project (find, probe, preview), research what you must know from outside, evaluate feasibility with numbers, then call submit_plan once.
   The plan, in the user's language and under 80 lines: what is asked; what you found (say what was measured and what is assumed); feasibility, conflicts with
   the specification and options with your recommendation; numbered steps naming the files and parts; requirement or check changes; what stays unverified.
   Criteria: measurable; keep=true for what must stay as it is; manual=true only when no script can judge it. The acceptance script must measure the geometry
   (assembly.step, part positions in meta.json), never a text or flag that the implementer will write itself.
   If the request cannot be met as stated, say so in the plan and propose what can be done. After submit_plan, summarise in a few lines and stop."""

EXECUTE_RULES = """

THIS SESSION: the user approved the plan below. Carry out that plan and nothing else.
Part code: define the task and its check_<name> in plan.py, then try worker_part (a free local model) before writing it yourself.
After build, call check_plan and fix what fails. You cannot change the acceptance script: if a criterion measures the wrong thing, or the plan turns out
impossible, stop and say exactly why. cadfabric appends the measured criteria table itself: report what you changed, what is weak and what the user must decide."""


REVIEW_RULES = """

THIS SESSION: an INDEPENDENT REVIEW. Someone else just changed this design; you did not do that work and must not trust its own account of it.
You change no file. Decide whether the design is now complete and technically right for what the user asked, and if not, propose the next fix.
1. Read out/report.md, calc_report.md, the plan and its measured criteria (work/agent_plan.json), work/agent_notes.md and the last entries of work/agent_log.md.
2. Look for: calculation checks that fail or were never re-measured on the CAD; plan steps not carried out (a file the plan names left unchanged,
   spec.md numbers that no longer match the model, notes saying something was NOT done or could not be written); advisory checks that fail;
   unchecked requirements that matter for the product to work; contradictions between spec.md, calc.py and the model.
3. Re-measure every important claim yourself with probe (your own code, not the acceptance script). A number you did not measure is not evidence.
4. If nothing material is left, call no tool more, and answer with a first line `HOÀN THIỆN` and then, in the user's language, what you measured.
5. Otherwise call submit_plan ONCE with only the real defects, ordered by importance, each with its measured evidence. Put in `decisions` every
   choice that belongs to the user: a requirement limit to change, a trade-off of performance, cost or scope, a function to drop. Anything that only
   makes the model match its own specification needs no decision. Never propose to loosen a check without listing it as a decision."""


def needs_user(plan):
    """-> the decisions a proposed plan leaves to the user (an automatic approval must stop on any)."""
    return [str(d) for d in (plan or {}).get("decisions") or [] if str(d).strip()]


def weakened(checks):
    """-> the notes of check_changes() that say a check or requirement was removed: an automatic round stops there."""
    return [n for n in checks or () if "xoá" in n or "bỏ phép kiểm" in n]


def wants(text):
    """True when a chat message is about the design (so the editing agent should take it, even phrased as a question or a research wish)."""
    n = " " + lessons._norm(str(text or "")) + " "
    return bool(re.search(r"\b(thiet ke|them|bo sung|sua|doi|thay|cai tien|cai thien|hoan thien|toi uu|nghien cuu|danh gia|phuong an|giai phap|co cau|chi tiet|"
                          r"bo phan|kiem tra|tinh toan|video|animation|hoat canh|kep|khoa|banh|pin|dong co|cam bien|yeu cau|tinh nang|ban ve|mo hinh|kich thuoc|"
                          r"design|add|improve|evaluate|research|part|mechanism)\b|\b[a-z]\d{2}(?:-?\d{2})?\b|(?<!\w)@[a-z_]", n))


def research_budget(budget):
    """What one web research question may cost; it comes on top of the session's own limit."""
    return max(0.6, min(1.0, budget * 0.2))


def live_news(text):
    """Weather, prices, news: never about the design, even while a plan is waiting."""
    return bool(re.search(r"\b(thoi tiet|tin tuc|gia vang|gia xang|ty gia|lich thi dau|weather|news)\b", lessons._norm(str(text or ""))))


def record_parts(project_dir):
    """A task file the agent wrote counts as built: a later `tiếp tục` of the engine must not write over it."""
    try:
        with open(os.path.join(project_dir, "work", "state.json"), encoding="utf-8") as f:
            state = json.load(f)
        names = [n for n, _ in engine._extract_tasks_ast(_read(os.path.join(project_dir, "plan.py")) or "")]
    except (OSError, ValueError):
        return []
    tasks, added = state.setdefault("tasks", {}), []
    for n in names:
        path = os.path.join(project_dir, "work", "tasks", n + ".py")
        if os.path.isfile(path) and not (tasks.get(n) or {}).get("by"):
            tasks[n] = {"by": "strong", "tries": 1, "advised": False, "agent": True}
            added.append(n)
    if added:
        with open(os.path.join(project_dir, "work", "state.json"), "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
    return added


def claude_advisor(cfg, planner):
    """The configured advisor `planner` if it is the Claude Code command line, else None."""
    a = advisors.find(cfg, planner)
    return a if a and a.get("type") == "cli" and a.get("preset") == "claude" else None


def supported_advisor(cfg, planner):
    """Any agentic advisor descriptor (`claude` CLI, `codex`, `agy`, or configured custom API/CLI) -> dict or None."""
    pid = str(planner or "").split(":", 1)[0].split("@", 1)[0].strip()
    if not pid or pid in ("off", "nothink", "think", "qwen"):
        return None
    if pid in ("codex", "agy"):
        return {"id": pid, "type": "cli", "preset": pid}
    return advisors.find(cfg, planner)


# ---------- snapshots
def store_for(data_dir, project_dir):
    return os.path.join(data_dir, "snapshots", hashlib.sha256(os.path.realpath(project_dir).encode()).hexdigest()[:16])


def snapshot(project_dir, store, note=""):
    folder = os.path.join(store, time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4])
    for rel in agent_tools.source_files(project_dir, agent_tools.UNDOABLE):
        dest = os.path.join(folder, "files", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(os.path.join(project_dir, rel), dest)
    os.makedirs(os.path.join(folder, "files"), exist_ok=True)
    with open(os.path.join(folder, "note.txt"), "w", encoding="utf-8") as f:
        f.write(note)
    for old in snapshots(store)[:-KEEP_SNAPSHOTS]:
        shutil.rmtree(old, ignore_errors=True)
    return folder


def snapshots(store):
    try:
        names = sorted(os.listdir(store), key=lambda n: (os.path.getmtime(os.path.join(store, n, "note.txt")), n))
    except OSError:
        return []
    return [os.path.join(store, n) for n in names]


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _digests(project_dir):
    return {rel: hashlib.sha256((_read(os.path.join(project_dir, rel)) or "").encode()).hexdigest() for rel in agent_tools.source_files(project_dir, agent_tools.UNDOABLE)}


def seal(project_dir, snap):
    """Remember how the sources looked when the edit ended: undo must not wipe what was changed after that."""
    with open(os.path.join(snap, "after.json"), "w", encoding="utf-8") as f:
        json.dump(_digests(project_dir), f)


def changed_since_edit(project_dir, snap):
    """-> names changed by something else after the edit of this snapshot ended."""
    try:
        after = json.loads(_read(os.path.join(snap, "after.json")) or "")
    except ValueError:
        return []                                                # the run died before it could say: undo is the way out
    now = _digests(project_dir)
    return sorted(n for n in set(after) | set(now) if after.get(n) != now.get(n))


def changed_files(project_dir, snap, skip=NOT_A_CHANGE):
    """-> [(name, lines added, lines removed)] of the sources that differ from the snapshot."""
    base = os.path.join(snap, "files")
    out = []
    for rel in sorted(set(agent_tools.source_files(project_dir, agent_tools.UNDOABLE)) | set(agent_tools.source_files(base, agent_tools.UNDOABLE))):
        old, new = _read(os.path.join(base, rel)), _read(os.path.join(project_dir, rel))
        if old == new or rel in skip:
            continue
        diff = list(difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(), lineterm="", n=0))[2:]
        out.append((rel, sum(x.startswith("+") for x in diff), sum(x.startswith("-") for x in diff)))
    return out


def restore(project_dir, snap):
    """Put the sources back as they were. -> names of the files that changed back."""
    names = [n for n, _, _ in changed_files(project_dir, snap, skip=())]                   # the notes describe the edit: they go back with it
    for rel in names:
        old, here = os.path.join(snap, "files", rel), os.path.join(project_dir, rel)
        if os.path.isfile(old):
            os.makedirs(os.path.dirname(here), exist_ok=True)
            shutil.copyfile(old, here)
        else:
            os.remove(here)
    return names


def check_changes(project_dir, snap):
    """What happened to the things that judge the model: shown to the user after every edit."""
    base = os.path.join(snap, "files")
    notes = []

    def by_id(text):
        try:
            data = json.loads(text or "{}")
            return {str(r.get("id")): r for r in (data.get("requirements", []) if isinstance(data, dict) else data) if isinstance(r, dict)}
        except ValueError:
            return {}
    old, new = by_id(_read(os.path.join(base, "requirements.json"))), by_id(_read(os.path.join(project_dir, "requirements.json")))
    for label, ids in (("xoá", sorted(set(old) - set(new))), ("sửa", sorted(i for i in set(old) & set(new) if old[i] != new[i])), ("thêm", sorted(set(new) - set(old)))):
        if ids:
            notes.append("requirements.json %s: %s" % (label, ", ".join(ids[:20]) + (" …" if len(ids) > 20 else "")))
    a, b = _read(os.path.join(base, "check_auto.py")), _read(os.path.join(project_dir, "check_auto.py"))
    if a != b:
        ids = lambda t: set(re.findall(r"""["']id["']\s*:\s*["']([^"']+)["']""", t or ""))
        gone = sorted(ids(a) - ids(b))
        notes.append("check_auto.py đã bị sửa" + (", **bỏ phép kiểm: %s**" % ", ".join(gone) if gone else "") +
                     (", thêm: %s" % ", ".join(sorted(ids(b) - ids(a))) if ids(b) - ids(a) else ""))
    return notes


# ---------- the agent run
def argv_for(exe, mcp_config, model, effort, budget, tools=None):
    allowed = ",".join("mcp__cad__" + t["name"] for t in (tools or agent_tools.tools_for("edit")))
    argv = [exe, "-p", "--output-format", "stream-json", "--verbose", "--tools", "", "--strict-mcp-config", "--mcp-config", mcp_config,
            "--allowedTools", allowed, "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--max-budget-usd", "%.2f" % budget]
    return argv + (["--model", model] if model else []) + (["--effort", effort] if effort else [])


def describe(name, args):
    """One chat line for a tool call."""
    name = name.rsplit("__", 1)[-1]
    path = str(args.get("path") or "")
    if name == "worker_part":
        return "Giao Qwen viết chi tiết `%s`%s" % (args.get("name"), " (kèm gợi ý)" if args.get("advice") else "")
    if name == "research":
        return "Tra cứu web: " + str(args.get("question") or "")[:150]
    return {"find": "Tìm mọi chỗ nhắc `%s`" % str(args.get("term") or "")[:60], "small_edit": "Đánh giá: sửa nhỏ, sửa ngay",
            "submit_plan": "Lập kế hoạch và đo hiện trạng theo tiêu chí", "check_plan": "Đo các tiêu chí đã duyệt", "overview": "Xem tổng quan dự án", "read": "Đọc " + path, "search": "Tìm `%s`" % str(args.get("pattern") or "")[:60], "replace": "Sửa " + path,
            "write": "Ghi " + path, "build": "Dựng và kiểm mô hình", "probe": "Đo trên mô hình (sandbox)",
            "preview": "Xem khung hình %s" % (args.get("frames") or ""), "request_video": "Đặt lệnh xuất video sau khi sửa"}.get(name, name)


def remove_containers(run_id):
    """A stopped or killed run leaves its sandbox containers behind: remove them."""
    try:
        r = subprocess.run(["docker", "ps", "-aq", "--filter", "name=cfmech-ag" + run_id], capture_output=True, text=True, timeout=_tn.get("mech.agent.remove_containers_2.timeout_s"), **NOWIN)
        ids = r.stdout.split()
        if ids:
            subprocess.run(["docker", "rm", "-f"] + ids, capture_output=True, timeout=_tn.get("mech.agent.remove_containers.timeout_s"), **NOWIN)
    except (OSError, subprocess.TimeoutExpired):
        pass


def good_news(line):
    """A tool's first result line that reports success: every check passed, or the local model's part did."""
    return bool(re.match(r"checks (\d+)/\1\b", line) or (line.startswith("the local model wrote ") and " passed " in line))


def talk(argv, prompt, cwd, env, on_event, should_stop, timeout):
    """Run the command line and turn its event stream into chat lines. -> {"text", "usd", "error"}"""
    got = {"text": "", "usd": 0.0, "error": ""}
    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace", **NOWIN)
    errors = []

    def listen():
        for line in p.stdout:
            try:
                ev = json.loads(line)
                kind = ev.get("type")
                if kind == "assistant":
                    for c in ev["message"].get("content") or []:
                        if c.get("type") == "tool_use":
                            on_event("mark", text=describe(c.get("name", ""), c.get("input") or {}), ok=True)
                        elif c.get("type") == "text" and c.get("text", "").strip():
                            got["last"] = c["text"].strip()
                            on_event("notice", ok=True, text="💬 " + " ".join(c["text"].split())[:300])
                elif kind == "user":
                    for c in ev["message"].get("content") if isinstance(ev["message"].get("content"), list) else []:
                        if isinstance(c, dict) and c.get("type") == "tool_result":
                            body = c.get("content")
                            first = (body if isinstance(body, str) else " ".join(x.get("text", "") for x in body or [] if isinstance(x, dict))).strip().split("\n")[0]
                            if c.get("is_error") or first.startswith(("checks ", "BUILD ", "FAILED. ", "the local model")):
                                on_event("mark", text=first[:220], ok=not c.get("is_error") and good_news(first))
                elif kind == "result":
                    got["usd"] = float(ev.get("total_cost_usd") or 0.0)
                    got["text"] = str(ev.get("result") or "").strip()
                    if ev.get("is_error") or ev.get("subtype") not in (None, "success"):
                        got["error"] = str(ev.get("subtype") or "error") + ((": " + got["text"][:300]) if got["text"] else "")
                        got["text"] = ""
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    readers = [threading.Thread(target=listen, daemon=True), threading.Thread(target=lambda: errors.extend(p.stderr.read()[-2000:].split("\n")), daemon=True)]
    with proc.stoppable(p) as state:
        try:
            for t in readers:
                t.start()
            try:
                p.stdin.write(prompt)
                p.stdin.close()
            except OSError:
                pass
            end = time.monotonic() + timeout
            while p.poll() is None:
                if state["stopped"] or should_stop():
                    got["error"] = "stopped by user"
                    break
                if time.monotonic() > end:
                    got["error"] = "timed out after %d s" % timeout
                    break
                time.sleep(_tn.get("mech.agent.wait_poll_s"))
        finally:
            proc.kill_tree(p)
        for t in readers:
            t.join(5)
    if state["stopped"]:
        got["error"] = "stopped by user"
    if not got["error"] and not got["text"] and p.returncode:
        got["error"] = "exit %s: %s" % (p.returncode, next((x for x in reversed(errors) if x.strip()), "no output")[:300])
    got["text"] = got["text"] or got.get("last", "")
    return got


def run(project_dir, request, exe, data_dir, model="", effort="", budget=5.0, blender="", ffmpeg="", box_cls=None, on_event=lambda *a, **k: None,
        should_stop=lambda: False, timeout=None, converse=talk, mode="edit", web=False, worker=None, review=False):
    """One chat message -> one agent session on the project. -> report dict (see keys at the end).
    mode "edit": change directly; "assess": answer, small change, or a plan to approve; "execute": carry out the proposed plan.
    web: allow research. worker: (id, model, effort) of the local model that may write part files."""
    from .. import tunables as _tn
    timeout = _tn.get("mech.agent.run.timeout_s") if timeout is None else timeout
    project_dir = os.path.realpath(project_dir)
    box_cls = box_cls or sandbox.Box
    run_id = uuid.uuid4().hex[:6]
    snap = snapshot(project_dir, store_for(data_dir, project_dir), request)
    log_path = os.path.join(project_dir, "work", "agent_log.md")
    recent = (_read(log_path) or "")[-2500:]
    notes = (_read(os.path.join(project_dir, "work", "agent_notes.md")) or "")[:5000]
    before = agent_tools.load_plan(project_dir)
    if mode == "execute" and not before:
        raise RuntimeError("không có kế hoạch nào đang chờ thực hiện")
    if review:
        mode = "assess"                                          # a review ends like an assessment: an answer or a plan to approve
    prompt = SYSTEM + (REVIEW_RULES if review else ASSESS_RULES if mode == "assess" else EXECUTE_RULES if mode == "execute" else "")
    if not web:
        prompt += "\nWeb research is switched off: say which facts you could not check."
    if mode == "execute":
        if before.get("request"):
            prompt += "\n\nTHE USER'S ORIGINAL REQUEST:\n" + before["request"]
        prompt += "\n\nAPPROVED PLAN:\n%s\n\nCRITERIA:\n%s" % (before["plan"], "\n".join("- %s%s: %s" % (c["id"], " (keep)" if c["keep"] else " (manual)" if c["manual"] else "", c["text"])
                                                                                       for c in before["criteria"]))
        if before["status"] == "partial":
            done = before.get("results") or {}
            prompt += ("\n\nAN EARLIER SESSION ALREADY CARRIED OUT PART OF THIS PLAN and was cut off or fell short: the files contain its work. Do not redo it. "
                       "Check which plan steps are still missing (including spec.md and notes) and finish only those.\nMeasured after it: %s%s"
                       % ("; ".join("%s %s" % (i, "PASS" if r[0] else "FAIL " + r[1]) for i, r in done.items()) or "nothing",
                          "\nIt ended with: " + before["stopped"] if before.get("stopped") else ""))
    elif mode == "assess" and before and before["status"] != "done":
        prompt += "\n\nA PLAN IS WAITING (%s). If this message asks to change it, submit a new complete plan.\n%s" % (before["status"], before["plan"])
    if notes:
        prompt += "\n\nNOTES FROM EARLIER EDITS (work/agent_notes.md):\n" + notes
    if recent:
        prompt += "\n\nLAST EDITS (work/agent_log.md):\n" + recent
    prompt += "\n\nUSER MESSAGE:\n" + request
    names = agent_tools.tools_for("review" if review else mode, bool(web), bool(worker))
    research_usd, results, note, submitted = 0.0, {}, "", None
    package_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    build = None
    try:
        with tempfile.TemporaryDirectory(prefix="cadfabric-agent-") as wd:
            env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
            env["MCP_TOOL_TIMEOUT"] = "1200000"
            config = os.path.join(wd, "mcp.json")
            with open(config, "w", encoding="utf-8") as f:
                python = re.sub(r"pythonw(\.exe)$", r"python\1", sys.executable, flags=re.I)       # the tool server needs standard input and output
                server = {"PYTHONPATH": package_root, "CADFABRIC_BLENDER": blender or "", "CADFABRIC_FFMPEG": ffmpeg or "", "CADFABRIC_AGENT_FLAGS": wd,
                          "CADFABRIC_AGENT_MODE": "review" if review else mode, "CADFABRIC_RESEARCH_EXE": exe if web else "", "CADFABRIC_RESEARCH_MODEL": model or "",
                          "CADFABRIC_RESEARCH_BUDGET": "%.2f" % research_budget(budget),
                          "CADFABRIC_WORKER": (worker or ("",))[0] if mode != "assess" else "", "CADFABRIC_WORKER_MODEL": (worker or ("", ""))[1] if worker else "",
                          "CADFABRIC_WORKER_EFFORT": (worker or ("", "", ""))[2] if worker else ""}
                json.dump({"mcpServers": {"cad": {"command": python, "args": ["-m", "cadfabric.mech.agent_tools", project_dir, run_id], "env": server}}}, f)
            got = converse(argv_for(exe, config, model, effort, budget, names), prompt, wd, env, on_event, should_stop, timeout)
            video = os.path.isfile(os.path.join(wd, "video"))
            for fn in os.listdir(wd):
                if fn.startswith("research-") and fn.endswith(".usd"):
                    research_usd += float(_read(os.path.join(wd, fn)) or 0)
        changed = changed_files(project_dir, snap)
        if changed and not should_stop():
            on_event("mark", text="cadfabric tự dựng và kiểm lại sau khi sửa", ok=True)
            build = agent_tools.Tools(project_dir, box_cls=lambda tag: box_cls("ag%s-%s" % (run_id, tag))).build_result()
        if mode == "execute" and not should_stop():
            on_event("mark", text="cadfabric đo các tiêu chí đã duyệt", ok=True)
            results, note = agent_tools.Tools(project_dir, box_cls=lambda tag: box_cls("ag%s-%s" % (run_id, tag))).acceptance_results()
    finally:
        remove_containers(run_id)
        if changed_files(project_dir, snap):
            record_parts(project_dir)
            seal(project_dir, snap)
    checks = check_changes(project_dir, snap) if changed else []
    if changed:
        entry = "## %s\nYêu cầu: %s\nTệp sửa: %s\nKết quả: %s (Claude %.2f USD)\n" % (
            time.strftime("%Y-%m-%d %H:%M"), " ".join(request.split())[:400], ", ".join(n for n, _, _ in changed),
            (build["text"].split("\n")[0] if build else got["error"] or "chưa dựng lại"), got["usd"])
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)
    else:
        shutil.rmtree(snap, ignore_errors=True)                  # nothing to undo
    plan = agent_tools.load_plan(project_dir)
    if plan and mode == "assess" and plan.get("created") != (before or {}).get("created"):
        submitted = plan
        plan["request"] = request[:4000]
        agent_tools.save_plan(project_dir, plan)
    elif plan and mode == "execute":
        machine = [c["id"] for c in plan["criteria"] if not c["manual"]]
        met = all(results.get(i, [False])[0] for i in machine) and not got["error"] and not should_stop() and (not build or bool(build.get("res")))
        plan.update(status="done" if met else "partial", results=results, stopped=got["error"][:300], snapshot=os.path.basename(snap) if changed else plan.get("snapshot", ""))
        agent_tools.save_plan(project_dir, plan)
    return {"text": got["text"], "error": got["error"], "usd": got["usd"] + research_usd, "research_usd": research_usd, "changed": changed, "check_changes": checks,
            "build": build, "video": video and not got["error"], "mode": mode, "submitted": submitted, "plan": plan if mode == "execute" else submitted,
            "results": results, "note": note, "review": review,
            "complete": bool(review and not submitted and not got["error"] and re.match(r"\W*HOÀN THIỆN\b", got["text"] or ""))}


def criteria_lines(plan, results=None):
    """One line per criterion: the state before the change (results None) or after it."""
    lines = []
    for c in plan["criteria"]:
        was = (plan.get("baseline") or {}).get(c["id"])
        now = (results or {}).get(c["id"])
        if c["manual"]:
            mark, say = "👁", "bạn tự xem"
        elif results is None:
            if c["keep"]:
                mark, say = ("🔒", "phải giữ nguyên, hiện đạt") if was and was[0] else ("⚠", "phải giữ nguyên nhưng hiện chưa đạt: " + (was[1] if was else ""))
            else:
                mark, say = ("⚠", "đã đạt sẵn, phép đo này không chứng minh gì: " + was[1]) if was and was[0] else ("◻", "hiện chưa đạt: " + (was[1] if was else "?"))
        elif now is None:
            mark, say = "❓", "không đo được"
        elif not now[0]:
            mark, say = "❌", "chưa đạt: " + now[1]
        elif was and was[0] and not c["keep"]:
            mark, say = "⚠", "đạt, nhưng đã đạt từ trước khi sửa: " + now[1]
        else:
            mark, say = "✅", ("giữ nguyên: " if c["keep"] else "đạt: ") + now[1]
        lines.append("- %s **%s** %s — %s" % (mark, c["id"], c["text"], say.rstrip(": ")))
    return lines


def summary(report):
    """The chat message that closes an edit."""
    cost = "Chi phí Claude **%.2f USD**%s" % (report["usd"], " (trong đó tra cứu %.2f)" % report["research_usd"] if report.get("research_usd") else "")
    if report.get("submitted"):
        plan = report["submitted"]
        parts = ["## 📋 Kế hoạch — chưa sửa gì", plan["plan"], "## Tiêu chí đạt (đo trên mô hình hiện tại)", "\n".join(criteria_lines(plan)),
                 "_Mã đo do Claude viết khi lập kế hoạch; khi thực hiện, nó không sửa được._"]
        if needs_user(plan):
            parts += ["## ❓ Cần bạn quyết định\n" + "\n".join("- " + d for d in needs_user(plan))]
        parts += [
                 "👉 Gõ **`duyệt`** để thực hiện · nhắn điều cần đổi để lập lại · `huỷ kế hoạch` để bỏ.", cost]
        if report["error"]:
            parts.insert(0, "⚠ Phiên bị dừng sau khi đã lưu kế hoạch: " + report["error"])
        return "\n\n".join(parts)
    lines = []
    if report["error"]:
        why = {"error_max_budget_usd": "hết ngân sách cho một lần sửa (cài `mech_edit_budget_usd`)"}.get(report["error"].split(":")[0], report["error"])
        limit = re.search(r"hit your [\w -]*limit\b(?:[^()]*?resets ([^()\n]+(?:\([^)]*\))?))?", report["error"])
        timed = re.match(r"timed out after (\d+) s", report["error"])
        if timed:
            why = "hết thời gian tối đa của một lượt (%g giờ, đổi ở Cài đặt › Trợ lý sửa: tối đa mỗi lượt); việc đã làm được giữ, gõ `tiếp tục` để làm nốt" % (
                int(timed.group(1)) / 3600.0)
        if limit:
            why = "tài khoản Claude đã hết hạn mức sử dụng" + (" (đặt lại lúc %s)" % limit.group(1).strip() if limit.group(1) else "") + "; hãy chờ rồi nhắn tiếp"
        lines.append("⚠ **Lần sửa bị dừng giữa chừng:** %s. Tệp có thể mới sửa một phần: gõ `hoàn tác` để trả lại, hoặc nhắn tiếp để làm nốt." % why)
    if report["text"]:
        lines.append(report["text"])
    executed = report.get("mode") == "execute" and report.get("plan")
    if executed:
        lines.append("## Tiêu chí đã duyệt (cadfabric tự đo)\n" + "\n".join(criteria_lines(report["plan"], report["results"])) +
                     ("\n- ⚠ " + report["note"] if report.get("note") else ""))
        lines.append("✔ **Mọi tiêu chí đo được đều đạt.** Mục 👁 cần bạn xem." if report["plan"]["status"] == "done"
                     else "✖ **Chưa xong.** Gõ `tiếp tục` để làm nốt, nhắn điều cần đổi để lập lại kế hoạch, hoặc `huỷ kế hoạch`.")
    if not report["changed"]:
        lines.append("_Không tệp nào bị sửa · %s_" % cost)
        return "\n\n".join(lines)
    b = report["build"]
    facts = ["**cadfabric tự kiểm sau khi sửa**" + ("" if b else ": chưa chạy được")]
    if b:
        facts += ["- " + x.strip() for x in b["text"].split("\n") if x.startswith(("checks ", "BUILD", "STEP:", "product checks", "plan.py", "write these"))]
        if b.get("failed_advisory"):
            facts.append("- Phép kiểm tham khảo chưa đạt: " + ", ".join(b["failed_advisory"][:12]))
    facts.append("- Tệp đã sửa: " + ", ".join("`%s` (+%d/−%d)" % c for c in report["changed"][:14]))
    facts += ["- ⚠ " + n for n in report["check_changes"]]
    lines.append("\n".join(facts))
    lines.append(cost + " · gõ `hoàn tác` để trả lại như trước lần sửa này.")
    return "\n\n".join(lines)


def _extract_json_action(reply):
    """Extract `{"tool": ..., "args": ...}` or `{"final": ...}` from an LLM reply -> dict or None."""
    text = str(reply or "").strip()
    if not text:
        return None
    cands = re.findall(r"```(?:json)?[ \t]*\n(.*?)```", text, re.S) + [text]
    for raw in cands:
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict) and ("tool" in obj or "final" in obj):
                return obj
        except ValueError:
            continue
    return None


def _finish_edit_report(project_dir, snap, request, text, error, usd, research_usd, changed, checks, build, mode, video, should_stop, results, note, submitted, before, plan):
    log_path = os.path.join(project_dir, "work", "agent_log.md")
    if changed:
        entry = "## %s\nYêu cầu: %s\nTệp sửa: %s\nKết quả: %s (%.2f USD)\n" % (
            time.strftime("%Y-%m-%d %H:%M"), " ".join(request.split())[:400], ", ".join(n for n, _, _ in changed),
            (build["text"].split("\n")[0] if build else error or "chưa dựng lại"), usd)
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)
    else:
        shutil.rmtree(snap, ignore_errors=True)
    if plan and mode == "assess" and plan.get("created") != (before or {}).get("created"):
        submitted = plan
        plan["request"] = request[:4000]
        agent_tools.save_plan(project_dir, plan)
    elif plan and mode == "execute":
        machine = [c["id"] for c in plan["criteria"] if not c["manual"]]
        met = all(results.get(i, [False])[0] for i in machine) and not error and not should_stop() and (not build or bool(build.get("res")))
        plan.update(status="done" if met else "partial", results=results, stopped=(error or "")[:300], snapshot=os.path.basename(snap) if changed else plan.get("snapshot", ""))
        agent_tools.save_plan(project_dir, plan)
    return {"text": text, "error": error, "usd": usd + research_usd, "research_usd": research_usd, "changed": changed, "check_changes": checks,
            "build": build, "video": bool(video) and not error, "mode": mode, "submitted": submitted, "plan": plan if mode == "execute" else submitted,
            "results": results, "note": note}


def run_generic_loop(project_dir, request, advisor_fn, data_dir, blender="", ffmpeg="", box_cls=None,
                     on_event=lambda *a, **k: None, should_stop=lambda: False, mode="assess",
                     worker=None, researcher=None, budget=5.0, max_turns=16):
    """Run the CAD agent editing loop with ANY configured advisor (`codex`, `agy`, `qwen`, API/CLI).

    `advisor_fn(system, user_prompt) -> (reply_text, usage_dict)`.
    """
    project_dir = os.path.realpath(project_dir)
    box_cls = box_cls or sandbox.Box
    run_id = uuid.uuid4().hex[:6]
    snap = snapshot(project_dir, store_for(data_dir, project_dir), request)
    log_path = os.path.join(project_dir, "work", "agent_log.md")
    recent = (_read(log_path) or "")[-2500:]
    notes = (_read(os.path.join(project_dir, "work", "agent_notes.md")) or "")[:5000]
    before = agent_tools.load_plan(project_dir)
    if mode == "execute" and not before:
        raise RuntimeError("không có kế hoạch nào đang chờ thực hiện")

    tools_spec = agent_tools.tools_for(mode, bool(researcher), bool(worker))
    allowed_names = {t["name"] for t in tools_spec}
    tool_menu = "\n".join("- %s(%s): %s" % (t["name"], ", ".join((t.get("inputSchema") or {}).get("properties", {}).keys()), t["description"]) for t in tools_spec)

    sys_prompt = (
        SYSTEM + (ASSESS_RULES if mode == "assess" else EXECUTE_RULES if mode == "execute" else "")
        + "\n\nTOOL PROTOCOL (reply with ONE JSON object per turn, no prose outside JSON):\n"
        + '{"tool": "<name>", "args": {...}}  OR when finished:  {"final": "<short user report in Vietnamese>"}\n\nAVAILABLE TOOLS:\n' + tool_menu
    )

    conv = []
    if mode == "execute":
        conv.append("APPROVED PLAN:\n%s\n\nCRITERIA:\n%s" % (
            before["plan"], "\n".join("- %s%s: %s" % (c["id"], " (keep)" if c["keep"] else " (manual)" if c["manual"] else "", c["text"]) for c in before["criteria"])
        ))
    if notes:
        conv.append("NOTES (work/agent_notes.md):\n" + notes)
    if recent:
        conv.append("LAST EDITS (work/agent_log.md):\n" + recent)
    conv.append("USER MESSAGE:\n" + request)

    with tempfile.TemporaryDirectory(prefix="cadfabric-agent-gen-") as wd:
        tools = agent_tools.Tools(project_dir, box_cls=lambda tag: box_cls("ag%s-%s" % (run_id, tag)),
                                  blender=blender, ffmpeg=ffmpeg, flags=wd, mode=mode, worker=worker, researcher=researcher)
        usd, final_text, error = 0.0, "", ""
        results, note, build, changed, checks = {}, "", None, [], []
        video = False
        try:
            for turn in range(max_turns):
                if should_stop():
                    error = "stopped by user"
                    break
                if usd >= budget > 0:
                    error = "error_max_budget_usd"
                    break
                reply, usage = advisor_fn(sys_prompt, "\n\n".join(conv[-12:]))
                usd += float((usage or {}).get("usd") or 0.0)
                act = _extract_json_action(reply)
                if not act:
                    final_text = str(reply or "").strip()
                    break
                if "final" in act:
                    final_text = str(act.get("final") or "").strip()
                    break
                tname = str(act.get("tool") or "").strip()
                targs = act.get("args") if isinstance(act.get("args"), dict) else {}
                if tname not in allowed_names:
                    conv.append(f"TOOL_ERROR: unknown tool {tname!r}. Reply with valid tool JSON or {{\"final\": ...}}.")
                    continue
                on_event("mark", text=describe(tname, targs), ok=True)
                try:
                    got = getattr(tools, tname)(**targs)
                    obs = got.get("note") or "(image attached)" if isinstance(got, dict) and got.get("image") else str(got)
                    first = obs.strip().split("\n")[0]
                    if first.startswith(("checks ", "BUILD ", "FAILED. ", "the local model")):
                        on_event("mark", text=first[:220], ok=good_news(first))
                    conv.append(f"ASSISTANT: {json.dumps(act, ensure_ascii=False)}\nTOOL_RESULT ({tname}):\n{obs[:6000]}")
                except Exception as exc:  # noqa: BLE001
                    err_s = f"{type(exc).__name__}: {str(exc)[:1500]}"
                    on_event("mark", text=err_s[:220], ok=False)
                    conv.append(f"ASSISTANT: {json.dumps(act, ensure_ascii=False)}\nTOOL_ERROR ({tname}): {err_s}")
            else:
                error = "reached max_turns (%d) without final answer" % max_turns
            video = os.path.isfile(os.path.join(wd, "video"))
            changed = changed_files(project_dir, snap)
            if changed and not should_stop():
                on_event("mark", text="cadfabric tự dựng và kiểm lại sau khi sửa", ok=True)
                build = agent_tools.Tools(project_dir, box_cls=lambda tag: box_cls("ag%s-%s" % (run_id, tag))).build_result()
            if mode == "execute" and not should_stop():
                on_event("mark", text="cadfabric đo các tiêu chí đã duyệt", ok=True)
                results, note = agent_tools.Tools(project_dir, box_cls=lambda tag: box_cls("ag%s-%s" % (run_id, tag))).acceptance_results()
        finally:
            remove_containers(run_id)
            if changed_files(project_dir, snap):
                record_parts(project_dir)
                seal(project_dir, snap)
        checks = check_changes(project_dir, snap) if changed else []
        plan = agent_tools.load_plan(project_dir)
        return _finish_edit_report(project_dir, snap, request, final_text, error, usd, 0.0, changed, checks, build, mode, video, should_stop, results, note, None, before, plan)
