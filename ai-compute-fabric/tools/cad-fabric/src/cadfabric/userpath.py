"""A program started from the desktop menu gets only the system PATH, so tools the user installed for themselves (claude and codex in
~/.local/bin, npm global commands, blender) look "not installed". Their usual folders are added AFTER the system ones, once, at start."""
import glob, os, re, sys

FOLDERS = ("~/.local/bin", "~/bin", "~/.claude/local", "~/.npm-global/bin", "~/.bun/bin", "~/.volta/bin")
MAC_FOLDERS = ("/opt/homebrew/bin", "/usr/local/bin")


def _version(path):
    return [int(n) for n in re.findall(r"\d+", path)]


def extend(environ=None, home=None, platform=None):
    """-> the folders appended to PATH. Windows is left alone: its installers put programs on the user's PATH, and find_exe knows the exceptions."""
    environ = os.environ if environ is None else environ
    platform = platform or sys.platform
    if platform == "win32":
        return []
    home = home or os.path.expanduser("~")
    wanted = [home + f[1:] for f in FOLDERS]
    wanted += sorted(glob.glob(os.path.join(glob.escape(home), ".nvm", "versions", "node", "*", "bin")), key=_version, reverse=True)
    if platform == "darwin":
        wanted += MAC_FOLDERS
    have = [p for p in environ.get("PATH", "").split(os.pathsep) if p]
    added = []
    for folder in wanted:
        if folder not in have and folder not in added and os.path.isdir(folder):
            added.append(folder)
    if added:
        environ["PATH"] = os.pathsep.join(have + added)
    return added
