"""On Windows the app has no console: every outside program must be started with NOWIN, or a black window flashes for each call."""
import ast, pathlib, unittest

SRC = pathlib.Path(__file__).resolve().parent.parent / "src" / "cadfabric"
HIDES = ("NOWIN", "**kw")                    # viewers._spawn passes its own creationflags (detached program)
ALLOWED = {("mech/cli.py", "main"),          # `cadfabric mech setup` typed in a terminal: its output belongs there
           ("viewers.py", "reveal")}         # the call there is Linux only (dbus-send)


class NoConsoleWindows(unittest.TestCase):
    def test_every_outside_program_is_started_without_a_window(self):
        bad = []
        for path in SRC.rglob("*.py"):
            source = path.read_text(encoding="utf-8"); tree = ast.parse(source); rel = path.relative_to(SRC).as_posix()
            funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
            for n in ast.walk(tree):
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)):
                    continue
                if n.func.value.id not in ("subprocess", "os") or n.func.attr not in ("run", "Popen", "call", "check_call", "check_output", "system", "popen"):
                    continue
                inside = [f.name for f in funcs if f.lineno <= n.lineno <= f.end_lineno]
                extra = " ".join("**" + ast.unparse(k.value) for k in n.keywords if k.arg is None)
                if not any(h in extra for h in HIDES) and (rel, inside[-1] if inside else "") not in ALLOWED:
                    bad.append("%s:%d" % (rel, n.lineno))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
