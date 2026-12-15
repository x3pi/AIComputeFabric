"""Process environment helpers for isolated worker subprocesses (no mechanical/CadQuery deps)."""
import os

WORKER_ENV_KEEP = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "CADFABRIC_MEM_GB",
    "AI_ARCHITECT_MEM_GB",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "NUMBER_OF_PROCESSORS",
)


def worker_env(environ=None):
    return {
        k: v
        for k, v in (environ if environ is not None else os.environ).items()
        if k.upper() in WORKER_ENV_KEEP
    }


NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}
