"""A pipeline profile: one kind of work cadfabric can run as ordered, controllable steps (architecture BIM, mechanical CAD, ...).

A profile is data plus a few small answers about where things live. The flow engine (`arch/dashboard.py`: layered step files, run
history, contract checks, budget) is the same for every profile; a profile says which steps exist, which function runs each, which
file is the project's own copy of the step list, and what the project must have before a run makes sense.

Step ids are unique across profiles (`mech_plan`, not `plan`), so a step id alone names its function, its contract and its model roles.
"""
import os
from dataclasses import dataclass, field
from typing import Callable

# What the page may offer for a profile. Anything not listed is hidden for it (an element lock means nothing to a gear box).
CAPS = ("locks", "assets", "requirements", "rounds", "options", "brief", "graph")


@dataclass(frozen=True)
class Profile:
    id: str
    name_vi: str
    domain: str                                   # arch | mech: what the work is
    desc_vi: str
    flow_file: str                                # the project's / office's own copy of the step list, next to the project files
    base_steps: str                               # the shipped step list (absolute path)
    contract: str                                 # the shipped input/output contract (absolute path)
    funcs: Callable[[], dict]                     # step id -> function(project_dir, rev, params, log) -> dict; called late, so tests can patch it
    detect: Callable[[str], bool]                 # does this folder look like this kind of project
    versions: Callable[[str], list]               # the project's versions, oldest first ("rev1", "rev2"... / ["main"])
    valid_version: Callable[[str], bool]
    anchor: str = ""                              # file everything downstream derives from; a step is "old" when it is older than this
    unchained: tuple = ()                         # steps whose output does not make the later steps old
    caps: tuple = field(default_factory=tuple)    # subset of CAPS
    inputs: tuple = ()                            # files a person supplies: shown first in the step's input list
    resume: bool = False                          # "run the pipeline" continues from the first unfinished step (steps cost money / are not repeatable)

    def latest(self, project_dir: str) -> str:
        v = self.versions(project_dir)
        return v[-1] if v else ""

    def has(self, cap: str) -> bool:
        return cap in self.caps

    def brief(self) -> dict:
        return {"id": self.id, "name_vi": self.name_vi, "domain": self.domain, "desc_vi": self.desc_vi, "caps": list(self.caps),
                "flow_file": self.flow_file, "resume": self.resume}


def data_path(*parts: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", *parts)
