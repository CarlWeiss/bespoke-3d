"""Imported STL and 3MF files: kept in imports/ (a 3MF as the STL of its model), listed in the viewer like a
design, edited as meshes.

An STL is only triangles, so there are no walls or holes to change by name. What can be changed: size,
rotation, mirroring, growing a side, cutting or splitting, drilling holes, text and arrows, and the separate
parts of a file (cuts, holes and markings use the manifold3d library)."""
import io
import json
import re
import shutil
import time
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .paths import inside

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
IMPORTS_DIR = ROOT / "packs" / "personal" / "imports"     # what you import (a pack can ship its own: see packs.py)
REMOVED_DIR = ROOT / "archive" / "imports"
MAX_BYTES, MAX_TRIS = 100 * 1024 * 1024, 1_500_000
MAX_PARTS = 500                 # more separate bodies than this are left unmerged
VERSION = 5                     # raise when the editing code changes what it makes (it's part of the cache key)
UNITS = {"mm": 1.0, "cm": 10.0, "inches": 25.4}
PERCENT, FIT, STRETCH = RESIZE = ["By percent", "One side, keep shape", "X, Y and Z separately"]
NONE, BELOW, ABOVE, SPLIT = CUTS = ["None", "Keep the low side", "Keep the high side", "Split into two pieces"]
AXES = ["X", "Y", "Z"]
MAX_LISTED = 30                 # a file with more separate parts than this doesn't get a part list
KEEP, FIXED, HIDE = PART_USES = ["Keep", "Don't grow", "Hide"]
FACES = ["top", "bottom", "front", "back", "left", "right"]


@dataclass
class Mesh:
    v: np.ndarray               # n x 3 points, mm
    f: np.ndarray               # m x 3 triangles

    @property
    def lo(self):
        return self.v.min(axis=0)

    @property
    def hi(self):
        return self.v.max(axis=0)

    @property
    def size(self):
        return self.hi - self.lo

    @property
    def volume(self):
        a, b, c = (self.v[self.f[:, i]] for i in range(3))
        return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)

    @property
    def area(self):
        a, b, c = (self.v[self.f[:, i]] for i in range(3))
        return float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)

    def moved(self, d):
        return Mesh(self.v + np.asarray(d, float), self.f)

    def on_bed(self):
        """Centred, standing on z = 0."""
        mid = (self.lo + self.hi) / 2
        return self.moved((-mid[0], -mid[1], -self.lo[2]))

    def stl(self) -> bytes:
        rec = np.zeros(len(self.f), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        rec["v"] = self.v[self.f]
        return b"Bespoke 3D".ljust(80, b"\0") + np.uint32(len(self.f)).tobytes() + rec.tobytes()


def read_stl(data: bytes) -> Mesh:
    """Binary or text STL -> a mesh with its corner points joined up."""
    n = int.from_bytes(data[80:84], "little") if len(data) >= 84 else 0
    if n and len(data) == 84 + 50 * n:
        tri = np.frombuffer(data, dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")], offset=84, count=n)["v"]
    elif data[:200].lstrip().lower().startswith(b"solid") or b"facet" in data[:2000].lower():
        nums = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data, re.I)
        try:
            tri = np.array(nums, dtype="S32").astype(np.float64).astype(np.float32)
        except ValueError:
            raise ValueError("This text STL has numbers that can't be read")
        if not len(tri) or len(tri) % 3:
            raise ValueError("This text STL is incomplete")
        tri = tri.reshape(-1, 3, 3)
    else:
        raise ValueError("This isn't a complete STL file")
    return _from_triangles(tri, "STL")


def _from_triangles(tri: np.ndarray, kind: str) -> Mesh:
    """Loose triangles (n x 3 x 3) -> a mesh with its corner points joined up, checked."""
    if len(tri) > MAX_TRIS:
        raise ValueError(f"This {kind} has {len(tri):,} triangles; the most that can be imported is {MAX_TRIS:,}. Simplify it first")
    if not np.isfinite(tri).all():
        raise ValueError(f"This {kind} contains invalid coordinates")
    v, inv = np.unique((tri.reshape(-1, 3) + 0.0), axis=0, return_inverse=True)
    f = inv.reshape(-1, 3)
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]       # drop slivers with no area
    if not len(f):
        raise ValueError(f"This {kind} has no triangles in it")
    m = Mesh(v.astype(float), f)
    if (m.size <= 0).any():
        raise ValueError(f"This {kind} is flat: it has no thickness")
    if m.volume < 0:                                                                # inside out
        m.f = m.f[:, ::-1]
    return m


# 3MF: a zip holding XML models. Objects are meshes, or components (other objects, moved), and the build lists
# what's on the plate. A Bambu Studio or PrusaSlicer project keeps each object's mesh in its own file
# (3D/Objects/...), reached with the production extension's p:path.
NS_CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
NS_PROD = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"
UNITS_3MF = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}


def _transform(text: str | None) -> np.ndarray:
    """A 3MF transform ("m00 m01 m02 m10 ... m32": rows of a 4 x 3 matrix, points as rows) as a 4 x 4 matrix."""
    m = np.eye(4)
    if text:
        vals = [float(x) for x in text.split()]
        if len(vals) != 12:
            raise ValueError("This 3MF has a transform that can't be read")
        m[:, :3] = np.array(vals).reshape(4, 3)
    return m


def read_3mf(data: bytes) -> Mesh:
    """Everything on a 3MF's plate (all its build items, placed as they are), as one mesh in mm."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("This isn't a complete 3MF file")
    names = set(z.namelist())
    root = "3D/3dmodel.model"
    if "_rels/.rels" in names:        # the package says where its main model is
        for rel in ET.fromstring(z.read("_rels/.rels")):
            if rel.get("Type", "").endswith("/3dmodel"):
                root = rel.get("Target", root).lstrip("/")
    models, budget = {}, [0]

    def model(path: str):
        path = path.lstrip("/")
        if path not in models:
            if path not in names:
                raise ValueError(f"This 3MF is missing a part of it ({path})")
            info = z.getinfo(path)
            budget[0] += info.file_size
            if budget[0] > 40 * MAX_BYTES:              # a zip bomb, or a model far too big to edit here
                raise ValueError("This 3MF is too big to import")
            x = ET.fromstring(z.read(path))
            scale = UNITS_3MF.get(x.get("unit", "millimeter"), 1.0)
            models[path] = (scale, {o.get("id"): o for o in x.iter(f"{NS_CORE}object")}, x)
        return models[path]

    tris, count = [], [0]

    def place(path: str, oid: str, m: np.ndarray, depth: int = 0):
        if depth > 16:
            raise ValueError("This 3MF's parts refer to each other in a loop")
        scale, objects, _ = model(path)
        o = objects.get(oid)
        if o is None:
            raise ValueError(f"This 3MF refers to a part it doesn't have (object {oid})")
        if o.get("type", "model") not in ("model", "solidsupport"):
            return                                       # support blockers and other helpers aren't the model
        mesh = o.find(f"{NS_CORE}mesh")
        if mesh is not None:
            v = np.array([(float(p.get("x")), float(p.get("y")), float(p.get("z")))
                          for p in mesh.iter(f"{NS_CORE}vertex")], dtype=float).reshape(-1, 3) * scale
            f = np.array([(int(t.get("v1")), int(t.get("v2")), int(t.get("v3")))
                          for t in mesh.iter(f"{NS_CORE}triangle")], dtype=np.int64).reshape(-1, 3)
            count[0] += len(f)
            if count[0] > MAX_TRIS:
                raise ValueError(f"This 3MF has more than {MAX_TRIS:,} triangles, the most that can be imported. Simplify it first")
            if len(f) and (f.min() < 0 or f.max() >= len(v)):
                raise ValueError("This 3MF has a triangle with a corner it doesn't have")
            w = np.c_[v, np.ones(len(v))] @ m
            tris.append(w[:, :3][f])
        comps = o.find(f"{NS_CORE}components")
        for c in comps if comps is not None else []:
            sub = c.get(f"{NS_PROD}path") or path
            place(sub, c.get("objectid"), _transform(c.get("transform")) @ m, depth + 1)

    _, _, top = model(root)
    build = top.find(f"{NS_CORE}build")
    for item in build if build is not None else []:
        place(item.get(f"{NS_PROD}path") or root, item.get("objectid"), _transform(item.get("transform")))
    if not tris:
        raise ValueError("This 3MF has no model on its plate")
    return _from_triangles(np.concatenate(tris).astype(np.float32), "3MF")


def read_model(filename: str, data: bytes) -> Mesh:
    """An STL or a 3MF (a 3MF is a zip, so it starts "PK")."""
    if data[:2] == b"PK" or filename.lower().endswith(".3mf"):
        return read_3mf(data)
    return read_stl(data)


def to_manifold(m: Mesh):
    import manifold3d as mf
    raw = mf.Mesh64(vert_properties=np.ascontiguousarray(m.v), tri_verts=np.ascontiguousarray(m.f, dtype=np.uint64))
    raw.merge()
    out = mf.Manifold(raw)
    if out.status() != mf.Error.NoError or out.is_empty():
        return None
    parts = out.decompose()
    if 1 < len(parts) <= MAX_PARTS:
        # Overlapping bodies are common in STLs: merge them, or the overlaps count twice and spoil cuts and holes.
        # Largest first, so cavities (inside-out bodies) are taken out before anything inside them is added.
        parts.sort(key=lambda q: -abs(q.volume()))
        out = mf.Manifold()
        for q in parts:
            if q.volume() >= 0:
                out += q
            else:
                out -= _flipped(q)
    return out if not out.is_empty() else None


def _flipped(s):
    import manifold3d as mf
    r = s.to_mesh64()
    return mf.Manifold(mf.Mesh64(vert_properties=np.array(r.vert_properties, dtype=np.float64),
                                 tri_verts=np.array(np.asarray(r.tri_verts)[:, ::-1], dtype=np.uint64, order="C")))


def from_manifold(s) -> Mesh:
    r = s.to_mesh64()
    return Mesh(np.asarray(r.vert_properties)[:, :3].astype(float), np.asarray(r.tri_verts).astype(np.int64))


# --- storage ----------------------------------------------------------------

def add(filename: str, data: bytes) -> str:
    """Save an uploaded STL or 3MF (a 3MF is kept as the STL of its model). Returns its design id."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"This file is too big: the limit is {MAX_BYTES // 1024 // 1024} MB")
    m = read_model(filename, data)
    is_3mf = data[:2] == b"PK"
    if is_3mf:                                    # what's kept is the STL of its model
        data = m.stl()
    title = re.sub(r"\.(stl|3mf)$", "", re.split(r"[\\/]", filename)[-1], flags=re.I).strip()[:60] or "Imported model"
    base = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40] or "model"
    IMPORTS_DIR.mkdir(exist_ok=True)
    slug, i = base, 2
    while inside(IMPORTS_DIR, f"{slug}.stl").exists():
        slug, i = f"{base}_{i}", i + 1
    solid = to_manifold(m) is not None
    info = {"title": title if slug == base else f"{title} ({i - 1})", "size": [round(float(x), 3) for x in m.size],
            "triangles": int(len(m.f)), "solid": solid, "parts": part_list(m) if solid else [],
            "imported": time.strftime("%Y-%m-%d %H:%M"), "source": "3MF" if is_3mf else "STL"}
    inside(IMPORTS_DIR, f"{slug}.stl").write_bytes(data)
    inside(IMPORTS_DIR, f"{slug}.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    return f"import_{slug}"


def remove(design_id: str) -> None:
    """Take an import out of the list (its files move to archive/imports)."""
    slug = design_id.removeprefix("import_")
    if not re.fullmatch(r"[a-z0-9_]+", slug) or not (IMPORTS_DIR / f"{slug}.stl").exists():
        raise ValueError("no such import")
    REMOVED_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for ext in ("stl", "json"):
        f = IMPORTS_DIR / f"{slug}.{ext}"
        if f.exists():
            shutil.move(str(f), str(REMOVED_DIR / f"{slug}-{stamp}.{ext}"))


def load(sources: list) -> list:
    """(design id, stl path, info, pack) of every model in sources, [(pack name, its imports folder)]. Yours are
    import_<name>; a pack's are import_<pack>_<name>."""
    out = []
    for pack, folder in sources:
        out += _load(pack, folder, "import_" if folder == IMPORTS_DIR else f"import_{pack}_")
    return out


def _load(pack: str, folder: Path, prefix: str) -> list:
    out = []
    for f in sorted(folder.glob("*.stl")) if folder.exists() else []:
        try:
            info = json.loads(f.with_suffix(".json").read_text(encoding="utf-8"))
            if "parts" not in info:               # imported before part lists
                info["parts"] = part_list(read_stl(f.read_bytes())) if info["solid"] else []
                f.with_suffix(".json").write_text(json.dumps(info, indent=2), encoding="utf-8")
            out.append((f"{prefix}{f.stem}", f, info, pack))
        except (OSError, ValueError):
            continue
    return out


# --- editing ----------------------------------------------------------------

def rotation(ax, ay, az):
    a, b, c = np.radians([ax, ay, az])
    rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return rz @ ry @ rx


def oriented(m: Mesh, p) -> Mesh:
    """Units, rotation, mirror and size; standing on the bed. Keeps the order of the triangles."""
    m = Mesh(m.v * UNITS[getattr(p, "units", "mm")] @ rotation(p.rx, p.ry, p.rz).T, m.f)     # (a 3MF has none: it's in mm)
    if p.mirror in AXES:
        s = np.ones(3)
        s[AXES.index(p.mirror)] = -1
        m = Mesh(m.v * s, m.f[:, ::-1])
    if p.resize == PERCENT:
        s = np.full(3, p.percent / 100)
    elif p.resize == FIT:
        s = np.full(3, p.fit_mm / m.size[AXES.index(p.fit_axis)])
    else:
        s = np.array([p.size_x, p.size_y, p.size_z]) / m.size
    return Mesh(m.v * s, m.f).on_bed()


def _number(text, name, row, what="Hole"):
    t = str(text).strip()
    if not t:
        return 0.0
    try:
        x = float(t)
    except ValueError:
        x = float("nan")
    if not np.isfinite(x):
        raise ValueError(f"{what} {row}: {name} should be a number, not '{t}'")
    return x


# --- parts and growing ------------------------------------------------------

def components(m: Mesh) -> list:
    """The separate bodies of a mesh: one array of triangle numbers each, biggest first. A cavity goes with its body."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    e = np.concatenate([m.f[:, :2], m.f[:, 1:]])
    n = len(m.v)
    links = coo_matrix((np.ones(len(e), bool), (e[:, 0], e[:, 1])), shape=(n, n))
    label = connected_components(links, directed=False)[1][m.f[:, 0]]
    order = np.argsort(label, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(label[order])) + 1)
    if len(groups) == 1 or len(groups) > MAX_PARTS:
        return [np.arange(len(m.f))]
    sized = sorted(((Mesh(m.v, m.f[g]).volume, g) for g in groups), key=lambda t: -abs(t[0]))

    def box(g):
        pts = m.v[m.f[g]].reshape(-1, 3)
        return pts.min(axis=0), pts.max(axis=0)
    bodies = [(g, box(g)) for vol, g in sized if vol >= 0]
    out = [[g] for g, _ in bodies]
    for vol, g in sized:
        if vol < 0:
            lo, hi = box(g)
            around = [i for i, (_, (a, b)) in enumerate(bodies) if (a <= lo).all() and (hi <= b).all()]
            if around:
                out[around[-1]].append(g)        # the smallest body around it
            else:
                out.append([g])
    return [np.concatenate(o) for o in out]


def part_list(m: Mesh) -> list:
    """A short name for each separate part, for the settings ([] when there's nothing to choose)."""
    groups = components(m)
    if not 1 < len(groups) <= MAX_LISTED:
        return []
    sizes = [np.ptp(m.v[m.f[g]].reshape(-1, 3), axis=0) for g in groups]
    return [f"{i}: " + " x ".join(f"{s:.3g}" for s in size) for i, size in enumerate(sizes, 1)]


def split_at(m: Mesh, k: int, at: float) -> Mesh:
    """The same shape, with extra corners where its triangles cross the plane."""
    d = m.v[:, k] - at
    d[np.abs(d) < 1e-7 * max(1.0, float(m.size.max()))] = 0
    s = np.sign(d)
    fs = s[m.f]
    cross = (fs.min(axis=1) < 0) & (fs.max(axis=1) > 0)
    if not cross.any():
        return m
    f, fs = m.f[cross], fs[cross]
    edges = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    edges = np.unique(edges[s[edges[:, 0]] * s[edges[:, 1]] < 0], axis=0)
    a, b = edges[:, 0], edges[:, 1]
    new = m.v[a] + (m.v[b] - m.v[a]) * (d[a] / (d[a] - d[b]))[:, None]
    new[:, k] = at
    n = len(m.v)
    code = a * n + b

    def on(i, j):                                # the new corner on edge i-j
        return n + np.searchsorted(code, np.minimum(i, j) * n + np.maximum(i, j))

    def from_corner(g, q):                       # corners of each triangle, starting at corner number q
        r = np.arange(len(g))
        return g[r, q], g[r, (q + 1) % 3], g[r, (q + 2) % 3]
    out = [m.f[~cross]]
    touch = (fs == 0).any(axis=1)                # a corner right on the plane: two triangles
    if touch.any():
        o, x, y = from_corner(f[touch], np.argmax(fs[touch] == 0, axis=1))
        w = on(x, y)
        out += [np.c_[o, x, w], np.c_[o, w, y]]
    g, gs = f[~touch], fs[~touch]                # otherwise one corner is alone on its side: three triangles
    if len(g):
        o, x, y = from_corner(g, np.argmax(gs == -np.sign(gs.sum(axis=1))[:, None], axis=1))
        w, u = on(o, x), on(o, y)
        out += [np.c_[o, w, u], np.c_[w, x, y], np.c_[w, y, u]]
    return Mesh(np.concatenate([m.v, new]), np.concatenate(out))


def grow(parts: list, can_grow: list, rows) -> list:
    """Rows: side, mm to add, and the slice (from %, to %) that stretches. What's beyond the slice moves unchanged."""
    for i, row in enumerate(rows, 1):
        side, add, a, b = (list(row) + [""] * 4)[:4]
        add = _number(add, "Add", i, "Grow")
        if not add:
            continue                              # a row still being filled in
        k, high = {"right": (0, 1), "left": (0, 0), "back": (1, 1), "front": (1, 0),
                   "top": (2, 1), "bottom": (2, 0)}[side if side in FACES else FACES[0]]
        start = _number(a, "From %", i, "Grow")
        end = _number(b, "To %", i, "Grow") if str(b).strip() else 100.0
        if not 0 <= start < end <= 100:
            raise ValueError(f"Grow {i}: From % should be less than To %, both between 0 and 100")
        if abs(add) > 1000:
            raise ValueError(f"Grow {i}: the most that can be added is 1000 mm")
        use = [q for q, ok in zip(parts, can_grow) if ok]
        if not use:
            raise ValueError("No part is left to grow: set at least one to Keep")
        lo, hi = min(q.lo[k] for q in use), max(q.hi[k] for q in use)
        s0, s1 = lo + (hi - lo) * start / 100, lo + (hi - lo) * end / 100
        if add <= -0.95 * (s1 - s0):
            raise ValueError(f"Grow {i}: the part that stretches is only {s1 - s0:.1f} mm, too short to take off {-add:g} mm")

        def stretched(q):
            q = split_at(split_at(q, k, s0), k, s1)
            v = q.v.copy()
            t = np.clip((v[:, k] - s0) / (s1 - s0), 0, 1)
            v[:, k] += add * t if high else -add * (1 - t)
            return Mesh(v, q.f)
        parts = [stretched(q) if ok else q for q, ok in zip(parts, can_grow)]
    return parts


def shaped(path: Path, p) -> list:
    """The file's parts after resizing, moving, hiding and growing (None for a hidden part), standing on the bed.
    Left-right and front-back positions are kept, so holes and markings stay on their features."""
    raw = read_stl(path.read_bytes())
    m = oriented(raw, p)
    rows = [list(r) for r in getattr(p, "parts", [])]
    groups = components(raw) if rows else [np.arange(len(m.f))]
    rows += [["", KEEP, "", "", ""]] * (len(groups) - len(rows))
    parts, can, shown = [], [], []
    for i, (g, (_, use, x, y, z)) in enumerate(zip(groups, rows), 1):
        ids, f = np.unique(m.f[g], return_inverse=True)
        move = [_number(t, n, i, "Part") for t, n in ((x, "Move X"), (y, "Move Y"), (z, "Move Z"))]
        parts.append(Mesh(m.v[ids], f.reshape(-1, 3)).moved(move))
        can.append(use not in (FIXED, HIDE))
        shown.append(use != HIDE)
    if not any(shown):
        raise ValueError("Every part is hidden")
    parts = grow(parts, can, p.grow)
    low = min(q.lo[2] for q, s in zip(parts, shown) if s)
    return [q.moved((0, 0, -low)) if s else None for q, s in zip(parts, shown)]


def joined(parts) -> Mesh:
    parts = [q for q in parts if q is not None]
    starts = np.cumsum([0] + [len(q.v) for q in parts])
    return Mesh(np.concatenate([q.v for q in parts]), np.concatenate([q.f + s for q, s in zip(parts, starts)]))


def part_boxes(path: Path, p) -> list:
    """Where each listed part is, so the viewer can point it out."""
    if not getattr(p, "parts", []) or p.cut != NONE:
        return []
    return [None if q is None else [q.lo.tolist(), q.hi.tolist()] for q in shaped(path, p)]


# --- markings ---------------------------------------------------------------

NORMALS = {"top": (0, 0, 1), "bottom": (0, 0, -1), "front": (0, -1, 0), "back": (0, 1, 0), "left": (-1, 0, 0), "right": (1, 0, 0)}


def surface(m: Mesh, face: str, x: float, y: float):
    """(point, outward direction) of the first surface met coming straight at that side, or None."""
    k = {"top": 2, "bottom": 2, "front": 1, "back": 1, "left": 0, "right": 0}[face]
    u, w = [q for q in range(3) if q != k]
    t = m.v[m.f]
    t = t[(t[:, :, u].min(axis=1) <= x) & (t[:, :, u].max(axis=1) >= x)
          & (t[:, :, w].min(axis=1) <= y) & (t[:, :, w].max(axis=1) >= y)]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    out = np.array(NORMALS[face], float)
    ok = n[:, k] * out[k] > 1e-9 * size          # only surfaces facing this way
    t, n, size = t[ok], n[ok], size[ok]
    if not len(t):
        return None
    sign = -1 if k == 1 else 1

    def share(i, j):
        p0, p1 = t[:, i], t[:, j]
        return sign * ((p1[:, u] - p0[:, u]) * (y - p0[:, w]) - (p1[:, w] - p0[:, w]) * (x - p0[:, u])) / n[:, k]
    inside = np.minimum(np.minimum(share(0, 1), share(1, 2)), share(2, 0)) >= -1e-6
    if not inside.any():
        return None
    a, n = t[inside, 0], n[inside] / size[inside][:, None]
    h = a[:, k] - (n[:, u] * (x - a[:, u]) + n[:, w] * (y - a[:, w])) / n[:, k]
    i = int(np.argmax(h * out[k]))
    at = np.zeros(3)
    at[u], at[w], at[k] = x, y, h[i]
    return at, n[i]


def _letters(text, size, half):
    import cadquery as cq
    from .pieces import mesh
    tall = cq.Workplane("XY").text("H", 10, 1, kind="bold").val().BoundingBox().ylen
    s = None
    try:
        w = cq.Workplane("XY").text(text, 10, 2 * half, kind="bold")
        b = w.val().BoundingBox()
        v, f = mesh(w)
        v = (np.array(v) - [(b.xmin + b.xmax) / 2, (b.ymin + b.ymax) / 2, (b.zmin + b.zmax) / 2]) * [size / tall, size / tall, 1]
        s = to_manifold(Mesh(v, np.array(f)))
    except Exception:
        pass
    if s is None:
        raise ValueError("That text can't be drawn: try other characters")
    return s


def marks(m: Mesh, rows, solid=None):
    """One (row number, shape, its sunk half, raised?) per marking.
    Rows: kind, text, face, X, Y, size, depth, style, turn."""
    import manifold3d as mf
    out = []
    for i, row in enumerate(rows, 1):
        kind, text, face, x, y, size, depth, style, turn = (list(row) + [""] * 9)[:9]
        x, y, size, depth, turn = (_number(t, n, i, "Marking") for t, n in
                                   ((x, "X"), (y, "Y"), (size, "Size"), (depth, "Depth"), (turn, "Turn")))
        text = text.strip()
        if not str(row[3]).strip() and not str(row[4]).strip():
            continue                              # not placed yet
        if not size or (kind != "Arrow" and not text):
            continue                              # a row still being filled in
        depth = depth or 0.5
        if not 0.5 <= size <= 500 or not 0 < depth <= 50:
            raise ValueError(f"Marking {i}: the size should be 0.5 to 500 mm and the depth up to 50 mm")
        if solid is None:
            out.append(i)
            continue
        face = face if face in FACES else FACES[0]
        spot = surface(m, face, x, y)
        if spot is None:
            raise ValueError(f"Marking {i} misses the model: check its face, X and Y")
        at, n = spot
        if kind == "Arrow":
            w, h, stem = size * 0.35, size / 2, size * 0.13
            neck = h - w * 1.1
            s = mf.CrossSection([[(0, h), (-w, neck), (-stem, neck), (-stem, -h), (stem, -h), (stem, neck), (w, neck)]])
            s = s.extrude(2 * depth).translate([0, 0, -depth])
        else:
            s = _letters(text, size, depth)
        up = np.array([0, 1.0, 0] if face in ("top", "bottom") else [0, 0, 1.0])
        up -= n * (up @ n)
        up /= np.linalg.norm(up)
        frame = np.column_stack([np.cross(up, n), up, n, at])
        sunk = s.trim_by_plane([0, 0, -1], 0)
        out.append((i, s.rotate([0, 0, turn]).transform(frame), sunk.rotate([0, 0, turn]).transform(frame), style == "Raised"))
    return out


def add_marks(solid, m: Mesh, rows):
    for i, shape, sunk, raised in marks(m, rows, solid):
        if (sunk ^ solid).volume() < 0.85 * sunk.volume():
            raise ValueError(f"Marking {i} runs off the surface: make it smaller, move it or turn it, or use a flatter spot")
        after = solid + shape if raised else solid - shape
        if after.is_empty() or len(after.decompose()) > len(solid.decompose()):
            raise ValueError(f"Marking {i} would leave loose pieces: make it smaller or shallower, or use a flatter spot")
        solid = after
    return solid


def hole_tools(m: Mesh, rows, solid=None) -> list:
    """One cutter per hole. Rows: face, X, Y, diameter, depth (blank = right through), countersink diameter.
    Depth and countersink start where the drill first meets `solid`. X is measured from the middle; Y from the middle on the top and bottom, and up from the bed on the sides."""
    import manifold3d as mf
    tools = []
    for i, row in enumerate(rows, 1):
        face, x, y, d, depth, sink = (list(row) + [""] * 6)[:6]
        d = _number(d, "diameter", i)
        if d == 0:
            continue                              # a row still being filled in
        face = (face.strip().lower() or "top")
        match = [f for f in FACES if f.startswith(face)]
        if len(match) != 1:
            raise ValueError(f"Hole {i}: face should be one of {', '.join(FACES)}")
        face = match[0]
        x, y, depth, sink = (_number(t, n, i) for t, n in ((x, "X"), (y, "Y"), (depth, "depth"), (sink, "countersink")))
        if d < 0 or depth < 0 or sink < 0:
            raise ValueError(f"Hole {i}: sizes can't be negative")
        if sink and sink <= d:
            raise ValueError(f"Hole {i}: the countersink must be wider than the hole")
        axis = {"top": 2, "bottom": 2, "front": 1, "back": 1, "left": 0, "right": 0}[face]
        through = float(m.size[axis]) + 2
        length = depth if depth else through
        n = int(min(128, max(32, d * 6)))
        rot, at = {"top": ([0, 0, 0], [x, y, m.hi[2]]), "bottom": ([180, 0, 0], [x, y, 0]),
                   "front": ([90, 0, 0], [x, m.lo[1], y]), "back": ([-90, 0, 0], [x, m.hi[1], y]),
                   "left": ([0, -90, 0], [m.lo[0], x, y]), "right": ([0, 90, 0], [m.hi[0], x, y])}[face]
        at, out = [float(t) for t in at], 1 if face in ("top", "back", "right") else -1
        if solid is not None:                     # move the start down to the surface
            hit = solid ^ mf.Manifold.cylinder(through + 1, d / 2, d / 2, n).translate([0, 0, -through]).rotate(rot).translate(at)
            if hit.is_empty() or hit.volume() < 1e-9:
                raise ValueError(f"Hole {i} misses the model: check its face, X and Y")
            box = hit.bounding_box()
            at[axis] = box[axis + 3] if out > 0 else box[axis]
        # drill pointing down -Z from z = 0, starting just above the surface
        tool = mf.Manifold.cylinder(length + 0.05, d / 2, d / 2, n).translate([0, 0, -length])
        if sink:                                  # 90-degree countersink for a flat-head screw
            h = (sink - d) / 2
            tool = tool + mf.Manifold.cylinder(h, d / 2, sink / 2, n).translate([0, 0, -h])
            tool = tool + mf.Manifold.cylinder(0.05, sink / 2, sink / 2, n)
        tools.append((i, tool.rotate(rot).translate(at)))
    return tools


def edited(path: Path, p) -> list:
    """[(name, mesh as shown, move when taken apart, mesh as printed)] after all the edits."""
    import manifold3d as mf
    m = joined(shaped(path, p))
    if not hole_tools(m, p.holes) and not marks(m, p.marks) and p.cut == NONE:
        solid = to_manifold(m)
        if solid is not None and abs(solid.volume() - m.volume) > 1e-4 * abs(m.volume):     # it had overlapping bodies
            m = from_manifold(solid)
        return [("Model", m, (0, 0, 0), m)]
    solid = to_manifold(m)
    if solid is None:
        raise ValueError("This STL isn't a closed solid, so it can't be cut, drilled or marked. Repair it first (in Bambu Studio: "
                         "right-click it, Fix model, then export it as STL) and import that. Resizing, turning and growing still work")
    for i, t in hole_tools(m, p.holes, solid):
        after = solid - t
        if after.is_empty():
            raise ValueError(f"Hole {i} would remove the whole model")
        solid = after
    solid = add_marks(solid, m, p.marks)
    if p.cut == NONE:
        out = from_manifold(solid)
        return [("Model", out, (0, 0, 0), out)]
    k = AXES.index(p.cut_axis)
    at = float(m.lo[k] + m.size[k] * p.cut_at / 100)
    normal = [0.0, 0.0, 0.0]
    normal[k] = 1.0
    high, low = solid.split_by_plane(normal, at)
    if high.is_empty() or low.is_empty():
        raise ValueError("The cut misses the model: move it")
    low, high = from_manifold(low), from_manifold(high)
    if p.cut == BELOW:
        low = low.on_bed()
        return [("Model", low, (0, 0, 0), low)]
    if p.cut == ABOVE:
        high = high.on_bed()
        return [("Model", high, (0, 0, 0), high)]
    # both pieces: side by side for printing, cut faces down when the cut is level
    move = [0.0, 0.0, 0.0]
    move[k] = float(max(15, m.size[k] * 0.4))
    a = low.on_bed()
    b = (Mesh(high.v @ rotation(180, 0, 0).T, high.f) if p.cut_axis == "Z" and p.turn_high else high).on_bed()
    b = b.moved((a.size[0] / 2 + b.size[0] / 2 + 10, 0, 0))
    return [("Low piece", low, (0, 0, 0), a), ("High piece", high, tuple(move), b)]


def params(info):
    """The settings of an imported model (defaults come from its own size)."""
    from . import Param
    x, y, z = (max(0.1, round(s, 2)) for s in info["size"])
    big = max(400.0, 2 * max(x, y, z))
    # an STL doesn't say its units; a 3MF does, and it's kept in mm
    units = [] if info.get("source") == "3MF" else [
        Param("units", "STL units", "mm", kind="choice", options=list(UNITS),
              help="STL files don't say their units. If the size looks wrong, try inches or cm.")]
    return [
        *units,
        Param("resize", "Resize", PERCENT, kind="choice", options=RESIZE,
              help="By percent, to an exact size on one side, or each direction separately (which stretches it)."),
        Param("percent", "Size", 100, 1, 1000, 1, "%", needs=f"resize={PERCENT}", help="100 is the size in the file."),
        Param("fit_axis", "Side to set", "X", kind="choice", options=AXES, needs=f"resize={FIT}",
              help="X is left to right, Y front to back, Z up, after turning."),
        Param("fit_mm", "Length of that side", x, 1, big, 0.1, needs=f"resize={FIT}", help="The other sides follow."),
        Param("size_x", "X size", x, 0.5, big, 0.1, needs=f"resize={STRETCH}", help="Left to right, after turning."),
        Param("size_y", "Y size", y, 0.5, big, 0.1, needs=f"resize={STRETCH}", help="Front to back, after turning."),
        Param("size_z", "Z size", z, 0.5, big, 0.1, needs=f"resize={STRETCH}", help="Height, after turning."),
        Param("rx", "Turn around X", 0, -180, 180, 1, "°", help="Tips it forward or back."),
        Param("ry", "Turn around Y", 0, -180, 180, 1, "°", help="Tips it left or right."),
        Param("rz", "Turn around Z", 0, -180, 180, 1, "°", help="Spins it on the bed."),
        Param("mirror", "Mirror", NONE, kind="choice", options=[NONE, *AXES], help="Flips it to its mirror image."),
        *([Param("parts", "Parts", [[n, KEEP, "", "", ""] for n in info["parts"]], len(info["parts"]), len(info["parts"]), 1,
                 unit="part", kind="text_list", options=["Part!", "Use=" + "|".join(PART_USES), "Move X", "Move Y", "Move Z"],
                 help="The separate solids in this file, with their sizes in the file's units. Click one to see where it is. "
                      "Don't grow keeps a part as it is when a side grows.")] if info.get("parts") else []),
        Param("grow", "Grow a side", [], 0, 12, 1, unit="side", kind="text_list",
              options=["Side=" + "|".join(FACES), "Add", "From %", "To %"],
              help="Adds mm to one side (negative takes off); the opposite side stays put. From and To choose the slice that "
                   "stretches, as a % across the model from the left, front or bottom: what's beyond it moves unchanged. Pick a slice "
                   "with nothing special in it. Blank stretches the whole model. Grow before you place holes and markings."),
        Param("cut", "Cut", NONE, kind="choice", options=CUTS,
              help="Cuts straight across. Split makes two pieces that open as separate objects in the slicer."),
        Param("cut_axis", "Cut across", "Z", kind="choice", options=AXES, needs=f"cut={BELOW} | cut={ABOVE} | cut={SPLIT}",
              help="Z is a level cut; X cuts left from right; Y cuts front from back."),
        Param("cut_at", "Cut position", 50, 1, 99, 0.5, "%", needs=f"cut={BELOW} | cut={ABOVE} | cut={SPLIT}",
              help="Along that direction, from the low side (left, front or bottom)."),
        Param("turn_high", "Print the top piece cut face down", 1, kind="toggle", unit="", needs=f"cut={SPLIT} & cut_axis=Z",
              help="Turns the upper piece over for the slicer, so its flat cut face is on the bed."),
        Param("holes", "Holes", [], 0, 30, 1, unit="hole", kind="text_list",
              options=["Face=" + "|".join(FACES), "X", "Y", "Diameter", "Depth", "Countersink"],
              help="One row per hole, in mm. Face: top, bottom, front, back, left or right. X is from the middle. Y is from the "
                   "middle on the top and bottom, and up from the bed on the sides. Depth is from the surface; blank goes right through. Countersink is "
                   "its diameter, for a flat-head screw (blank for none). A hole appears once it has a diameter."),
        Param("marks", "Text and arrows", [], 0, 20, 1, unit="marking", kind="text_list",
              options=["Kind=Text|Arrow", "Text", "Face=" + "|".join(FACES), "X", "Y", "Size", "Depth", "Style=Recessed|Raised", "Turn"],
              help="Follows the slope of the surface it's placed on. Size is the height of the capitals, or the arrow's length. "
                   "Depth is 0.5 mm if blank. Arrows point up (to the back, on the top and bottom); Turn is in degrees, "
                   "counterclockwise. X and Y are as for holes. A marking appears once it has a size and a place."),
    ]


def describe(info) -> str:
    s = " x ".join(f"{v:g}" for v in (round(x, 1) for x in info["size"]))
    what = "3MF: {} mm".format(s) if info.get("source") == "3MF" else f"STL: {s} in the file's units"
    return (f"Imported {what}, {info['triangles']:,} triangles. "
            + ("" if info["solid"] else "It isn't a closed solid, so it can be resized and turned but not cut or drilled. "))

