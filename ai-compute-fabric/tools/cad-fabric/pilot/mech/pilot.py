#!/usr/bin/env python3
"""Pilot: one model, text-to-cad's `cad` toolkit, one assembly spec. Same prompt, tools and round limit for every model.
Model code runs only inside a --network none container; the grader runs in a second container and its output is never shown to the model.
Usage: pilot.py --model qwen|claude [--rep 1] [--rounds 8]"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = "cadfabric-mech-pilot"
HEADER = '# /// script\n# dependencies = ["bd_warehouse==0.4.0"]\n# ///\n'
FOOTER = '\n\nfrom cad import model as _cad_model\n\n\n@_cad_model\ndef assembly():\n    return build()\n\n\nif __name__ == "__main__":\n    assembly()\n'


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


SYSTEM = """You are a mechanical CAD engineer. You write one complete Python file using build123d 0.13 (`import build123d as bd`), units millimetres.
The file must define `build()` returning `bd.Compound(label=..., children=[...])`; each child is one solid with its `.label` set to the part name the task asks for.
Do not add the `@model` decorator or a __main__ block: the harness adds them, runs the file with `cad run`, then shows you the output of the run (including anything you print),
`cad model inspect` and `cad model interference`. Use asserts and prints inside build() to measure what the tools do not show: a number comes from the geometry, never from a guess.
Installed library for standard parts: bd_warehouse 0.4.0, e.g. `from bd_warehouse.gear import SpurGear`;
`SpurGear(module, tooth_count, pressure_angle, thickness)` is centred on the origin, axis +Z; take `.solids()[0]` and place it with `bd.Pos(...) * (bd.Rot(0, 0, angle) * solid)`.
No file or network access is available to your code.
Each answer is either the complete corrected file in ONE ```python block, or the single word DONE (no code) when you have verified every requirement.

REFERENCE (from the text-to-cad CAD skill, MIT):
""" + read("skill/build123d-modeling.md") + "\n" + read("skill/positioning.md")


def sh(args, inp=None, timeout=300):
    try:
        r = subprocess.run(args, input=inp, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace"), r.stdout
    except subprocess.TimeoutExpired:
        return 124, "timed out after %ds" % timeout, b""


class Box:
    def __init__(self, name):
        self.name = name
        sh(["docker", "rm", "-f", name])
        rc, out, _ = sh(["docker", "run", "-d", "--name", name, "--network", "none", "--memory", "6g", "--cpus", "4", "--pids-limit", "512", "-e", "UV_OFFLINE=1", IMAGE, "sleep", "7200"])
        if rc:
            raise RuntimeError(out)

    def put(self, path, text):
        rc, out, _ = sh(["docker", "exec", "-i", self.name, "sh", "-c", "cat > " + path], text.encode())
        if rc:
            raise RuntimeError(out)

    def run(self, cmd, timeout=300):
        return sh(["docker", "exec", self.name, "sh", "-c", "cd /home/cad/work && timeout -k 5 %d %s" % (timeout, cmd)], timeout=timeout + 30)

    def close(self):
        sh(["docker", "rm", "-f", self.name])


def grade(work, judge, code):
    """-> grader result dict, or {'error': ...}. The BREPs travel between containers; the grader never runs the model's code."""
    work.put("/home/cad/work/model.py", code)
    rc, out, _ = work.run("sh -c 'rm -rf out && python export.py model.py out'", 400)
    if rc:
        return {"error": "export failed: " + out[-600:]}
    rc, out, tar = sh(["docker", "exec", work.name, "tar", "-C", "/home/cad/work", "-cf", "-", "out"])
    judge.run("rm -rf out")
    sh(["docker", "exec", "-i", judge.name, "tar", "-C", "/home/cad/work", "-xf", "-"], tar)
    rc, out, _ = judge.run("python check.py out", 900)
    line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
    return json.loads(line[6:]) if line else {"error": "grader failed: " + out[-600:]}


def ask_qwen(user, system=None, max_tokens=8000):
    cfg = json.load(open(os.path.expanduser("~/.config/cadfabric/config.json")))
    key = open(os.path.expanduser(cfg["key_file"])).read().strip()
    body = {"messages": [{"role": "system", "content": system or SYSTEM}, {"role": "user", "content": user}], "max_tokens": max_tokens, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}}
    if cfg.get("model"):
        body["model"] = cfg["model"]
    req = urllib.request.Request(cfg["url"], json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                d = json.loads(r.read())
            return d["choices"][0]["message"].get("content") or "", {"usage": d.get("usage"), "model": d.get("model"), "finish": d["choices"][0].get("finish_reason")}
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503) or attempt == 5:
                raise
            time.sleep(10 + 10 * attempt)


CLAUDE = {"model": "opus", "effort": None}


def ask_claude(user, system=None):
    with tempfile.TemporaryDirectory(prefix="cfm-claude-") as wd:                       # empty folder, no tools: text in, text out
        rc, out, raw = sh_in(["claude", "-p", "--model", CLAUDE["model"], *(["--effort", CLAUDE["effort"]] if CLAUDE["effort"] else []), "--tools", "", "--no-session-persistence", "--disable-slash-commands", "--strict-mcp-config",
                              "--setting-sources", "", "--output-format", "json", "--system-prompt", system or SYSTEM], user.encode(), wd)
    d = json.loads(raw)
    if rc or d.get("is_error"):
        raise RuntimeError("claude: " + str(d.get("result"))[:300])
    return d.get("result") or "", {"usd": d.get("total_cost_usd"), "usage": d.get("usage"), "model": list((d.get("modelUsage") or {}).keys())}


def sh_in(args, inp, cwd):
    r = subprocess.run(args, input=inp, capture_output=True, timeout=900, cwd=cwd)
    return r.returncode, r.stderr.decode("utf-8", "replace"), r.stdout


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", choices=("qwen", "claude"), required=True); ap.add_argument("--rep", type=int, default=1); ap.add_argument("--rounds", type=int, default=8)
    ap.add_argument("--claude-model", default="opus"); ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    a = ap.parse_args(); CLAUDE.update(model=a.claude_model, effort=a.effort)
    arm = a.model if a.model == "qwen" or (a.claude_model == "opus" and not a.effort) else "-".join(filter(None, ("claude", a.claude_model, a.effort)))
    out_dir = os.path.join(HERE, "runs", "%s-r%d" % (arm, a.rep)); os.makedirs(out_dir, exist_ok=True)
    work, judge = Box("cfm_work_%s_%d" % (arm, a.rep)), Box("cfm_judge_%s_%d" % (arm, a.rep))
    spec, log, t0 = read("spec.md"), [], time.time()
    try:
        work.put("/home/cad/work/export.py", read("export.py")); judge.put("/home/cad/work/check.py", read("check.py"))
        work.run("cad server start", 120)
        code, feedback = "", ""
        for n in range(1, a.rounds + 1):
            user = spec if not code else "%s\n\nYOUR CURRENT FILE:\n```python\n%s\n```\n\nTOOL RESULTS:\n%s\n\nRounds left including this one: %d." % (spec, code, feedback, a.rounds - n + 1)
            t = time.time(); reply, meta = (ask_qwen if a.model == "qwen" else ask_claude)(user); rec = {"round": n, "llm_s": round(time.time() - t, 1), "meta": meta}
            blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", reply, re.S)
            if not blocks:
                rec["done"] = reply.strip().upper().startswith("DONE") or reply.strip().upper().endswith("DONE"); rec["reply"] = reply[:600]; log.append(rec)
                if rec["done"]:
                    break
                feedback += "\n\nYour last answer had no complete ```python block (it may have been cut off). Send the whole file, shorter if necessary, or DONE."
                code = code or "# (no file yet)"
                continue
            code = re.sub(r"(?s)\A\s*# /// script.*?# ///\n", "", max(blocks, key=len))
            open(os.path.join(out_dir, "round-%d.py" % n), "w").write(code)
            work.put("/home/cad/work/run.py", HEADER + code + FOOTER)
            rc, o, _ = work.run("cad run run.py", 300)
            parts = ["$ cad run (exit %d)\n%s" % (rc, o[-5000:])]
            m = re.search(r"^\s*id: (\S+)", o, re.M)
            if rc == 0 and m and re.fullmatch(r"[0-9a-f-]{36}", m.group(1)):
                for cmd in ("inspect", "interference"):
                    r2, o2, _ = work.run("cad model %s %s" % (cmd, m.group(1)), 300)
                    parts.append("$ cad model %s (exit %d)\n%s" % (cmd, r2, o2.split("\nclosure\n")[0][:3000]))
            feedback = "\n\n".join(parts); rec["built"] = rc == 0
            open(os.path.join(out_dir, "round-%d.tools.txt" % n), "w").write(feedback)
            if rc == 0:
                g = grade(work, judge, code); rec["grade"] = g
            log.append(rec)
            print("round %d: llm %.0fs built=%s grade=%s" % (n, rec["llm_s"], rec["built"], ("%d/%d" % (rec["grade"]["passed"], rec["grade"]["total"])) if rec.get("grade", {}).get("total") else rec.get("grade", {}).get("error", "-")[:200]), flush=True)
            json.dump(log, open(os.path.join(out_dir, "log.json"), "w"), indent=1)
        graded = [r for r in log if r.get("grade", {}).get("total")]
        last = graded[-1] if graded else None
        summary = {"model": a.model, "arm": arm, "rep": a.rep, "rounds": len(log), "said_done": any(r.get("done") for r in log), "seconds": round(time.time() - t0),
                   "final_round": last and last["round"], "final": last and "%d/%d" % (last["grade"]["passed"], last["grade"]["total"]),
                   "failed": last and [x for x in last["grade"]["results"] if not x["ok"]], "usd": round(sum((r["meta"].get("usd") or 0) for r in log), 4),
                   "llm_models": sorted({str(r["meta"].get("model")) for r in log})}
        if last:
            work.put("/home/cad/work/model.py", open(os.path.join(out_dir, "round-%d.py" % last["round"])).read())
            rc, o, _ = work.run("python -c 'import runpy, build123d as bd; bd.export_step(runpy.run_path(\"model.py\", run_name=\"c\")[\"build\"](), \"final.step\")'", 400)
            rc2, _o, data = sh(["docker", "exec", work.name, "cat", "/home/cad/work/final.step"])
            if not rc and not rc2:
                open(os.path.join(out_dir, "final.step"), "wb").write(data)
        json.dump(log, open(os.path.join(out_dir, "log.json"), "w"), indent=1)
        json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=1)
        print("SUMMARY " + json.dumps(summary))
    finally:
        work.close(); judge.close()


if __name__ == "__main__":
    main()
