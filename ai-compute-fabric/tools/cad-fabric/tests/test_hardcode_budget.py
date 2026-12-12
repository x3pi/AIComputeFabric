"""Ratchet against new hard-coded operational values.

Counts, per source file, the patterns that must live in data/tunables instead of code:
  timeout   `timeout=<number>`                       -> tunables.get("....")
  sleep     `time.sleep(<number>`                    -> tunables.get("....")
  retry     `for attempt in range(<number>`          -> tunables.get("....")
  keywords  `any(x in txt for x in ("a", "b", ...))` -> JSON taxonomy (arch_libraries/...)
  machine   absolute paths / LAN addresses in strings -> config / project settings
A file may never have MORE hits than tests/data/hardcode_baseline.json (the debt on 2026-12-12). Fix some and the test tells you to lower
the baseline (run:  python tests/test_hardcode_budget.py --write).  New code must use tunables.get() / data files.
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "cadfabric")
BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "hardcode_baseline.json")
PATTERNS = {
    "timeout": re.compile(r"timeout\s*=\s*\d+"),
    "sleep": re.compile(r"time\.sleep\(\s*\d"),
    "retry": re.compile(r"for attempt in range\(\s*\d+"),
    "keywords": re.compile(r"any\(\s*\w+ in \w+ for \w+ in \(\s*[\"']"),
    "machine": re.compile(r"[\"'](?:/mnt/|/home/\w+/)|192\.168\.\d+\.\d+"),
}


def scan() -> dict:
    out = {}
    for d, _dirs, files in os.walk(ROOT):
        for f in files:
            if not f.endswith(".py"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
            with open(p, encoding="utf-8", errors="replace") as fh:
                txt = fh.read()
            c = {k: len(rx.findall(txt)) for k, rx in PATTERNS.items()}
            c = {k: v for k, v in c.items() if v}
            if c:
                out[rel] = c
    return out


class TestHardcodeBudget(unittest.TestCase):
    def test_no_file_gets_worse(self):
        base = json.load(open(BASE, encoding="utf-8"))
        now = scan()
        worse = []
        for rel, c in now.items():
            for k, v in c.items():
                if v > base.get(rel, {}).get(k, 0):
                    worse.append("%s: %s %d > mốc %d" % (rel, k, v, base.get(rel, {}).get(k, 0)))
        self.assertEqual(worse, [], "Thêm hardcode mới. Dùng tunables.get('...') hoặc tệp dữ liệu JSON thay vì số/từ khóa trong mã:\n  " + "\n  ".join(worse))

    def test_baseline_is_not_stale(self):
        base = json.load(open(BASE, encoding="utf-8"))
        now = scan()
        better = ["%s: %s %d < mốc %d" % (rel, k, now.get(rel, {}).get(k, 0), v) for rel, c in base.items() for k, v in c.items() if now.get(rel, {}).get(k, 0) < v]
        self.assertEqual(better, [], "Đã giảm hardcode: hạ mốc bằng `python tests/test_hardcode_budget.py --write`\n  " + "\n  ".join(better))


if __name__ == "__main__":
    if "--write" in sys.argv:
        json.dump(scan(), open(BASE, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
        print("đã ghi", BASE)
    else:
        unittest.main()
