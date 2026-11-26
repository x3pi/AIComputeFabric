"""Other duties of the same reducer family: same rules and checks, different power, speed and ratio."""
import os, shutil
here = os.path.dirname(os.path.abspath(__file__))
for name, p, n, i in (("v1", 0.55, 1400, 12.5), ("v2", 1.1, 1400, 8), ("v3", 0.37, 950, 16)):
    d = here + "_" + name; os.makedirs(d, exist_ok=True)
    def put(f, pairs):
        s = open(os.path.join(here, f), encoding="utf-8").read()
        for a, b in pairs:
            assert s.count(a) == 1, (f, a); s = s.replace(a, b)
        open(os.path.join(d, f), "w", encoding="utf-8").write(s)
    put("spec.md", [("P = 0.75 kW at n1 = 1400 rpm. Total reduction ratio i = n1/n3 = 10 ", "P = %s kW at n1 = %s rpm. Total reduction ratio i = n1/n3 = %s " % (p, n, i))])
    put("check.py", [("P_KW, N1 = 0.75, 1400.0", "P_KW, N1, RATIO = %s, %s.0, %s" % (p, n, i)), ("return abs(i - 10) / 10 <= 0.03", "return abs(i - RATIO) / RATIO <= 0.03")])
    shutil.copy(os.path.join(here, "export.py"), d)
    print(d)
