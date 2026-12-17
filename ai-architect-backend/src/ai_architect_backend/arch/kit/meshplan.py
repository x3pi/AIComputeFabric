"""MeshPlan: vertices + oriented faces + a material group per face, pure Python.

Vertices are shared inside one *shell* (a closed solid) by rounding their coordinates, so faces built
from a common grid share edges exactly and the shell is manifold. Different shells never share
vertices (a frame touching a wall stays a separate closed solid).
"""
from __future__ import annotations

from typing import Iterable, Sequence

Vec = tuple[float, float, float]

_ROUND = 6  # 1 micrometre: grid points closer than this are the same vertex


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def newell_normal(pts: Sequence[Vec]) -> Vec:
    """Area-weighted normal of a planar polygon (Newell); its length is twice the area."""
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0, z0 = pts[i]
        x1, y1, z1 = pts[(i + 1) % n]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return (nx, ny, nz)


class MeshPlan:
    def __init__(self) -> None:
        self.verts: list[Vec] = []
        self.faces: list[tuple[int, ...]] = []
        self.groups: list[str] = []
        self.shells: list[str] = []          # shell name per face (for reports)
        self._index: dict[tuple, int] = {}
        self._shell = "shell0"

    # -- shells -------------------------------------------------------------------------------
    def begin_shell(self, name: str) -> None:
        """Start a new closed solid: later vertices never merge with earlier shells."""
        self._shell = name
        self._index = {}

    # -- primitives ---------------------------------------------------------------------------
    def vert(self, p: Iterable[float]) -> int:
        p = tuple(float(c) for c in p)
        key = tuple(round(c, _ROUND) for c in p)
        idx = self._index.get(key)
        if idx is None:
            idx = len(self.verts)
            self.verts.append(p)  # type: ignore[arg-type]
            self._index[key] = idx
        return idx

    def face(self, pts: Sequence[Vec], group: str, outward: Vec | None = None) -> int:
        """Add a polygon; when `outward` is given the winding is flipped so the normal points along it."""
        if outward is not None and _dot(newell_normal(pts), outward) < 0.0:
            pts = list(reversed(pts))
        idx = tuple(self.vert(p) for p in pts)
        self.faces.append(idx)
        self.groups.append(group)
        self.shells.append(self._shell)
        return len(self.faces) - 1

    def signed_volume(self, start: int = 0, end: int | None = None) -> float:
        """Signed volume of faces[start:end] (positive when the closed shell's normals point outward)."""
        vol = 0.0
        for f in self.faces[start:end]:
            p0 = self.verts[f[0]]
            for i in range(1, len(f) - 1):
                p1, p2 = self.verts[f[i]], self.verts[f[i + 1]]
                vol += _dot(p0, _cross(p1, p2)) / 6.0
        return vol

    def orient_outward(self, start: int) -> bool:
        """Flip every face added since `start` when the shell they form is inside-out. Faces must already
        be wound consistently with each other. Returns True when a flip happened."""
        if self.signed_volume(start) < 0.0:
            self.faces[start:] = [tuple(reversed(f)) for f in self.faces[start:]]
            return True
        return False

    def box(self, lo: Vec, hi: Vec, group: str, shell: str) -> None:
        """Axis-aligned closed box (6 quads, outward normals) as its own shell."""
        self.begin_shell(shell)
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        c = ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        quads = [
            [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
            [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)],
            [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)],
            [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        ]
        for q in quads:
            qc = tuple(sum(p[i] for p in q) / 4 for i in range(3))
            self.face(q, group, outward=_sub(qc, c))

    def extend(self, other: "MeshPlan") -> None:
        off = len(self.verts)
        self.verts.extend(other.verts)
        self.faces.extend(tuple(i + off for i in f) for f in other.faces)
        self.groups.extend(other.groups)
        self.shells.extend(other.shells)
        self._index = {}

    def transformed(self, fn) -> "MeshPlan":
        """Copy with every vertex mapped by `fn(Vec) -> Vec` (rigid transforms keep orientation)."""
        out = MeshPlan()
        out.verts = [tuple(fn(v)) for v in self.verts]
        out.faces = list(self.faces)
        out.groups = list(self.groups)
        out.shells = list(self.shells)
        return out

    def group_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for g in self.groups:
            out[g] = out.get(g, 0) + 1
        return out
