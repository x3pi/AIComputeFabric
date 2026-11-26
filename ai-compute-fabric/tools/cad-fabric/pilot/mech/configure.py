#!/usr/bin/env python3
"""Pilot, arm B: a strong model wrote a parametric CAD file once; local Qwen only chooses the values in its EDIT block.
Usage: configure.py --task reducer2_v1 [--rep 1] [--rounds 10]"""
import argparse, ast, json, os, re, time
import pilot as P

START, END = "# === EDIT THESE ===", "# === END OF EDIT BLOCK"
ALLOWED = {"P_KW", "N1", "RATIO", "STAGE1", "STAGE2", "SHAFT_D", "BEARING_CHOICE"}
SYSTEM = """You configure a verified parametric CAD file for a two-stage spur gear reducer. Only the EDIT block is yours: everything else (keys, positions, spacers, housing) is computed from it.
The file stops with an assert that says which value to change when a choice breaks a rule, and a requirement checker lists what still fails.
Choose the values for the duty in the specification: work through ratio, tooth numbers, bending stress, shaft diameter and bearing life with numbers, briefly,
then reply with the complete EDIT block (the same variable names, plain literal values) in ONE ```python block. Do not send any other code."""


def literal_block(reply):
    found = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", reply, re.S)
    if not found:
        return None, "no ```python block"
    text = found[-1].strip()
    try:
        tree = ast.parse(text)
        seen = set()
        for node in tree.body:
            assert isinstance(node, ast.Assign), "only assignments are allowed"
            for t in node.targets:
                names = [e.id for e in (t.elts if isinstance(t, ast.Tuple) else [t])]
                assert set(names) <= ALLOWED, "unknown name %s" % names
                seen.update(names)
            ast.literal_eval(node.value)
        assert seen == ALLOWED, "missing %s" % sorted(ALLOWED - seen)
    except (SyntaxError, ValueError, AssertionError, AttributeError) as e:
        return None, "block rejected: %s" % e
    return text, ""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--task", required=True); ap.add_argument("--rep", type=int, default=1); ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--lib", default=os.path.join(P.HERE, "tasks", "reducer2", "lib_opus.py"))
    a = ap.parse_args(); P.TASK["dir"] = os.path.join(P.HERE, "tasks", a.task)
    key = a.task + "-qwen+params"
    out_dir = os.path.join(P.HERE, "runs", "%s-r%d" % (key, a.rep)); os.makedirs(out_dir, exist_ok=True)
    lib = open(a.lib, encoding="utf-8").read()
    head, rest = lib.split(START); block, tail = rest.split(END); block = block.strip()
    spec = P.read("spec.md")
    work, judge = P.Box(P.box_name("work", key, a.rep)), P.Box(P.box_name("judge", key, a.rep))
    log, tried, feedback, t0, final = [], [], "", time.time(), None
    try:
        work.put("/home/cad/work/export.py", P.read("export.py")); judge.put("/home/cad/work/check.py", P.read("check.py")); work.run("cad server start", 120)
        for n in range(1, a.rounds + 1):
            user = "%s\n\nCURRENT EDIT BLOCK (it was made for P = 0.75 kW, n1 = 1400 rpm, i = 10):\n```python\n%s\n```" % (spec, block) if not tried else \
                "%s\n\nCURRENT EDIT BLOCK:\n```python\n%s\n```\n\nRESULT:\n%s\n\nEARLIER ATTEMPTS (do not repeat one):\n%s\n\nRounds left including this one: %d." % (spec, block, feedback, "\n".join(tried[-6:]), a.rounds - n + 1)
            t = time.time(); reply, meta = P.ask_qwen(user, system=SYSTEM, max_tokens=5000); rec = {"round": n, "llm_s": round(time.time() - t, 1), "meta": meta}
            open(os.path.join(out_dir, "round-%d.reply.md" % n), "w").write(reply)
            new, why = literal_block(reply)
            if not new:
                feedback = why; rec["rejected"] = why; log.append(rec); tried.append("- round %d: %s" % (n, why)); print("round %d: %s" % (n, why), flush=True)
                continue
            block = new
            code = head + START + "\n" + block + "\n" + END + tail
            open(os.path.join(out_dir, "round-%d.py" % n), "w").write(code)
            work.put("/home/cad/work/run.py", P.HEADER + code + P.FOOTER)
            rc, o, _ = work.run("cad run run.py", 600)
            rec["built"] = rc == 0; feedback = "$ cad run (exit %d)\n%s" % (rc, o[-2500:]); summary = (re.findall(r"^\w*(?:Error|Exception).*", o, re.M) or ["build failed"])[-1][:300]
            if rc == 0:
                g = P.grade(work, judge, code); rec["grade"] = g
                bad = [x for x in g.get("results", []) if not x["ok"]]
                feedback += "\n\n$ requirement check\n" + (g.get("error") or ("%d of %d requirements pass. Failing:\n" % (g["passed"], g["total"]) + "\n".join("- %s: %s" % (x["check"], x["detail"]) for x in bad[:30])))
                summary = g.get("error") or "%d/%d, failing %s" % (g["passed"], g["total"], [x["check"] for x in bad[:8]])
                final = g if g.get("total") else final
            tried.append("- round %d: %s -> %s" % (n, " ".join(block.split())[:400], summary))
            log.append(rec); json.dump(log, open(os.path.join(out_dir, "log.json"), "w"), indent=1)
            print("round %d: llm %.0fs %s" % (n, rec["llm_s"], summary[:200]), flush=True)
            if rc == 0 and final and final["passed"] == final["total"]:
                break
        s = {"task": a.task, "arm": "qwen+params", "rep": a.rep, "rounds": len(log), "seconds": round(time.time() - t0), "usd": 0,
             "final": final and "%d/%d" % (final["passed"], final["total"]), "passed_all": bool(final and final["passed"] == final["total"]),
             "failed": final and [x for x in final["results"] if not x["ok"]]}
        json.dump(log, open(os.path.join(out_dir, "log.json"), "w"), indent=1); json.dump(s, open(os.path.join(out_dir, "summary.json"), "w"), indent=1)
        print("SUMMARY " + json.dumps({k: v for k, v in s.items() if k != "failed"}), flush=True)
    finally:
        work.close(); judge.close()


if __name__ == "__main__":
    main()
