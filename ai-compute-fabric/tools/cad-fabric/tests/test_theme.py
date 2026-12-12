"""One look for the chat page and the studio page: the same colour tokens, light by default, and no dark surface left
behind that would put dark text on a dark box (the brief box was unreadable once)."""
import os
import re
import unittest

HERE = os.path.join(os.path.dirname(__file__), "..", "src", "cadfabric")


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _lum(h):
    h = h.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731 - WCAG relative luminance
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


class TestTheme(unittest.TestCase):
    def test_same_tokens_in_chat_and_studio(self):
        t = [re.search(r"/\*cf-theme\*/(.*?)/\*/cf-theme\*/", _read(n)).group(1) for n in ("web_page.html", "studio_page.html")]
        self.assertEqual(t[0], t[1])
        self.assertIn("--accent:#c2410c", t[0])

    def test_chat_follows_no_system_dark_mode_unless_chosen(self):
        s = _read("web_page.html")
        self.assertNotIn("prefers-color-scheme:dark){:root:not(", s)
        self.assertNotIn("hljs-dark.css", s)

    def test_studio_has_no_dark_surface(self):
        s = _read("studio_page.html")
        bad = []
        for m in re.finditer(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6})\b", s):
            if _lum(m.group(1)) < 0.1:
                bad.append(m.group(1))
        self.assertEqual(bad, [], "dark backgrounds with dark ink")

    def test_text_tokens_readable_on_page_background(self):
        def ratio(a, b):
            la, lb = sorted((_lum(a), _lum(b)), reverse=True)
            return (la + .05) / (lb + .05)
        self.assertGreaterEqual(ratio("#5f6b7a", "#fffaf3"), 4.5)      # muted text, AA
        self.assertGreaterEqual(ratio("#1f2328", "#ffffff"), 7)
        tok = dict(re.findall(r"--([a-z0-9-]+):(#[0-9a-fA-F]{6})", re.search(r"/\*cf-theme\*/(.*?)/\*/cf-theme\*/", _read("studio_page.html")).group(1)))
        for name in ("accent", "accent-2", "ok", "bad", "warn", "mute", "ink"):       # every colour that carries text must read on cream, white and the soft tint
            for bg in (tok["bg"], tok["panel"], tok["soft"]):
                self.assertGreaterEqual(ratio(tok[name], bg), 4.5, f"--{name} on {bg}")
        self.assertGreaterEqual(ratio(tok["accent-ink"], tok["accent"]), 4.5, "white text on the accent button")
        self.assertGreaterEqual(ratio(tok["accent-ink"], tok["accent-2"]), 4.5)


if __name__ == "__main__":
    unittest.main()
