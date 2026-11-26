#!/usr/bin/env python3
"""Pilot: one model, text-to-cad's `cad` toolkit, one assembly spec. Same prompt, tools and round limit for every model.
Model code runs only inside a --network none container; the grader runs in a second container and its output is never shown to the model.
Usage: pilot.py --model qwen|claude [--rep 1] [--rounds 8]"""
import argparse, json, os, re, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGE = "cadfabric-mech-pilot"
TASK = {"dir": HERE}                                                          # --task: folder holding spec.md, check.py, export.py
HEADER = '# /// script\n# dependencies = ["bd_warehouse==0.4.0"]\n# ///\n'
FOOTER = '\n\nfrom cad import model as _cad_model\n\n\n@_cad_model\ndef assembly():\n    return build()\n\n\nif __name__ == "__main__":\n    assembly()\n'


def read(name):
    base = TASK["dir"] if name in ("spec.md", "check.py", "export.py") else HERE
    with open(os.path.join(base, name), encoding="utf-8") as f:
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
        rc, out, _ = sh(["docker", "run", "-d", "--name", name, "--network", "none", "--memory", "6g", "--cpus", "4", "--pids-limit", "512", "-e", "UV_OFFLINE=1", IMAGE, "sleep", "28800"])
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
    rc, out, _ = work.run("sh -c 'rm -rf out && python export.py model.py out'", 900)
    if rc:
        return {"error": "export failed: " + out[-600:]}
    rc, out, tar = sh(["docker", "exec", work.name, "tar", "-C", "/home/cad/work", "-cf", "-", "out"])
    judge.run("rm -rf out")
    sh(["docker", "exec", "-i", judge.name, "tar", "-C", "/home/cad/work", "-xf", "-"], tar)
    rc, out, _ = judge.run("python check.py out", 1200)
    line = next((x for x in reversed(out.splitlines()) if x.startswith("GRADE ")), None)
    return json.loads(line[6:]) if line else {"error": "grader failed: " + out[-600:]}


def ask_qwen(user, system=None, max_tokens=20000):
    cfg = json.load(open(os.path.expanduser("~/.config/cadfabric/config.json")))
    key = open(os.path.expanduser(cfg["key_file"])).read().strip()
    body = {"messages": [{"role": "system", "content": system or SYSTEM}, {"role": "user", "content": user}], "max_tokens": max_tokens, "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}}
    if cfg.get("model"):
        body["model"] = cfg["model"]
    body.update(stream=True, stream_options={"include_usage": True})       # a non-streamed answer longer than the gateway's 120 s header timeout ends in 502
    req = urllib.request.Request(cfg["url"], json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    for attempt in range(30):
        try:
            text, usage, model, finish = [], None, None, None
            with urllib.request.urlopen(req, timeout=900) as r:
                for raw in r:
                    if not raw.startswith(b"data:") or raw[5:].strip() == b"[DONE]":
                        continue
                    d = json.loads(raw[5:]); model = d.get("model") or model; usage = d.get("usage") or usage
                    for c in d.get("choices") or []:
                        text.append((c.get("delta") or {}).get("content") or ""); finish = c.get("finish_reason") or finish
            if not finish:
                raise RuntimeError("the stream ended without a finish reason")
            return "".join(text), {"usage": usage, "model": model, "finish": finish}
        except urllib.error.HTTPError as e:                               # 429/503: the shared engine is busy, wait politely
            if e.code not in (429, 502, 503) or attempt == 29:
                raise
            time.sleep(60)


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
    r = subprocess.run(args, input=inp, capture_output=True, timeout=1800, cwd=cwd)
    return r.returncode, r.stderr.decode("utf-8", "replace"), r.stdout


ADVISOR_SYSTEM = """You are a senior mechanical CAD engineer (build123d 0.13) advising a small local model that writes the file. It is stuck.
You see the specification, its current file and the tool results. Reply in at most 200 words: the root cause(s) of what fails now and the exact changes to make
(name the line or function, give the corrected expression or values). Do not rewrite the file. Be certain about what you state."""


def box_name(kind, key, rep):
    return "cfm_%s_%s_%d" % (kind, re.sub(r"[^A-Za-z0-9_.-]", "_", key), rep)


def spent(rec):
    return (rec["meta"].get("usd") or 0) + ((rec.get("advisor_meta") or {}).get("usd") or 0)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--model", choices=("qwen", "claude"), required=True); ap.add_argument("--rep", type=int, default=1); ap.add_argument("--rounds", type=int, default=8)
    ap.add_argument("--claude-model", default="opus"); ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    ap.add_argument("--task", help="folder under tasks/ (default: the first task in this folder)")
    ap.add_argument("--check-feedback", action="store_true", help="show the model the failed requirement checks each round and stop when all pass (assumes a correct checker exists)")
    ap.add_argument("--usd-cap", type=float, default=3.0, help="no further round once the run has cost this much")
    ap.add_argument("--advisor", help="Claude model that gives short advice to Qwen after --stall rounds without progress"); ap.add_argument("--stall", type=int, default=2); ap.add_argument("--max-advice", type=int, default=3)
    ap.add_argument("--seed", help="a passing model file for ANOTHER duty, given to the model as the starting point")
    ap.add_argument("--escalate", help="Claude model that takes over after --after rounds without passing"); ap.add_argument("--after", type=int, default=5)
    a = ap.parse_args(); CLAUDE.update(model=a.claude_model, effort=a.effort)
    if a.task:
        TASK["dir"] = os.path.join(HERE, "tasks", a.task)
    arm = a.model if a.model == "qwen" or (a.claude_model == "opus" and not a.effort) else "-".join(filter(None, ("claude", a.claude_model, a.effort)))
    arm += ("+advisor-" + a.advisor if a.advisor else "")
    arm += ("+seed" if a.seed else "") + ("+check" if a.check_feedback else "") + (">" + a.escalate if a.escalate else "")
    key = "%s-%s" % (a.task, arm) if a.task else arm
    out_dir = os.path.join(HERE, "runs", "%s-r%d" % (key, a.rep)); os.makedirs(out_dir, exist_ok=True)
    work, judge = Box(box_name("work", key, a.rep)), Box(box_name("judge", key, a.rep))
    spec, log, t0 = read("spec.md"), [], time.time()
    try:
        work.put("/home/cad/work/export.py", read("export.py")); judge.put("/home/cad/work/check.py", read("check.py"))
        work.run("cad server start", 120)
        code, feedback, advice, best, stall, advised = "", "", "", -1, 0, 0
        for n in range(1, a.rounds + 1):
            if a.escalate and n == a.after + 1:
                CLAUDE.update(model=a.escalate, effort=None)
            seed = "" if not a.seed else "\n\nSTARTING POINT: below is a solution that passes every requirement for ANOTHER duty of this task family (P = 0.75 kW, n1 = 1400 rpm, i = 10). Adapt it to the duty in the specification above. Change as little as possible, but update every number and assert that depends on the duty, and re-check sizes, positions and the housing. Reply with the complete file.\n```python\n%s\n```" % open(a.seed, encoding="utf-8").read()
            user = spec + seed if not code else "%s\n\nYOUR CURRENT FILE:\n```python\n%s\n```\n\nTOOL RESULTS:\n%s\n\nRounds left including this one: %d." % (spec, code, feedback, a.rounds - n + 1)
            if sum(spent(r) for r in log) >= a.usd_cap:
                print("stopped: cost cap", flush=True); break
            if advice:
                user += "\n\nADVICE FROM A SENIOR ENGINEER (given after an earlier attempt):\n" + advice
            t = time.time(); reply, meta = (ask_qwen if a.model == "qwen" and not (a.escalate and n > a.after) else ask_claude)(user); rec = {"round": n, "llm_s": round(time.time() - t, 1), "meta": meta}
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
            rc, o, _ = work.run("cad run run.py", 600)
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
                if a.check_feedback:
                    bad = [x for x in g.get("results", []) if not x["ok"]]
                    feedback += "\n\n$ requirement check\n" + (g.get("error") or ("%d of %d requirements pass. Failing:\n" % (g["passed"], g["total"]) + "\n".join("- %s: %s" % (x["check"], x["detail"]) for x in bad[:40])))
            score = rec.get("grade", {}).get("passed", -1)
            stall, best = (0, score) if score > best else (stall + 1, best)
            complete = rec.get("grade", {}).get("total") and rec["grade"]["passed"] == rec["grade"]["total"]
            if a.advisor and not complete and stall >= a.stall and advised < a.max_advice and n < a.rounds:
                CLAUDE.update(model=a.advisor, effort=a.effort or "low")
                advice, rec["advisor_meta"] = ask_claude("%s\n\nCURRENT FILE:\n```python\n%s\n```\n\nTOOL RESULTS:\n%s" % (spec, code, feedback), system=ADVISOR_SYSTEM)
                advised, stall = advised + 1, 0
                open(os.path.join(out_dir, "round-%d.advice.md" % n), "w").write(advice)
                print("  advice %d: $%.3f, %d chars" % (advised, rec["advisor_meta"].get("usd") or 0, len(advice)), flush=True)
            log.append(rec)
            print("round %d: llm %.0fs built=%s grade=%s" % (n, rec["llm_s"], rec["built"], ("%d/%d" % (rec["grade"]["passed"], rec["grade"]["total"])) if rec.get("grade", {}).get("total") else rec.get("grade", {}).get("error", "-")[:200]), flush=True)
            json.dump(log, open(os.path.join(out_dir, "log.json"), "w"), indent=1)
            if a.check_feedback and rec.get("grade", {}).get("total") and rec["grade"]["passed"] == rec["grade"]["total"]:
                break
        graded = [r for r in log if r.get("grade", {}).get("total")]
        last = graded[-1] if graded else None
        first = next((r["round"] for r in graded if r["grade"]["passed"] == r["grade"]["total"]), None)
        summary = {"task": a.task, "first_all_pass_round": first, "usd_to_first_pass": first and round(sum(spent(r) for r in log if r["round"] < first) + (next(r for r in log if r["round"] == first)["meta"].get("usd") or 0), 4), "model": a.model, "arm": arm, "rep": a.rep, "rounds": len(log), "said_done": any(r.get("done") for r in log), "seconds": round(time.time() - t0),
                   "final_round": last and last["round"], "final": last and "%d/%d" % (last["grade"]["passed"], last["grade"]["total"]),
                   "failed": last and [x for x in last["grade"]["results"] if not x["ok"]], "usd": round(sum(spent(r) for r in log), 4), "advice_calls": sum("advisor_meta" in r for r in log),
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
