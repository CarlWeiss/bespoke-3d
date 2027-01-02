"""bespoke3d: Bespoke 3D's engine: parametric designs, imports, slicer output and stress studies.

A design is one file in designs/ that looks like this:

    from bespoke3d import design, Param, Study, Load, faces_in_box

    @design(
        title="Wall hook",
        params=[Param("width", "Arm width", 12, 6, 20, 1, "mm")],
        study=Study(
            fixed=["<Y"],                                  # faces held in place
            loads=[Load("Coat", faces_in_box((-50, 26, -9), (50, 36, 5)), (0, 0, -1))],
            default_kg=5,
        ),
    )
    def build(p):            # p.width etc.; return a cq.Workplane (units: mm, Z up)
        ...

Face selectors (for fixed and loads) can be a CadQuery selector string such
as "<Y" or ">Z", or any function(workplane) -> list of cq.Face. Because they
are evaluated on the finished shape, they keep working when params change.
"""
from __future__ import annotations

import hashlib
import inspect
import importlib.util
import json
import math
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Callable, Sequence, Union

import cadquery as cq

from . import imports, packs
from . import pieces as pieces_3mf

ROOT = Path(__file__).resolve().parent.parent
DESIGNS_DIR = ROOT / "designs"
# where designs load from: the core designs/, then each switched-on pack's designs/ (set by load_designs)
DESIGN_DIRS: list[Path] = [DESIGNS_DIR]
CACHE_DIR = ROOT / "viewer" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Default bed size for the "fits on the printer" check (the user's setup overrides it).
# Bambu H2D (single nozzle 350x320x325) / H2S (340x320x340): use the overlap.
BED_MM = (340, 320, 325)

# ---- settings (the viewer's "Settings" screen: the printer, mode, packs, assistant; saved in setup.json) ----
SETUP_FILE = ROOT / "setup.json"
DEFAULT_SETUP = {"printer": "Bambu H2D / H2S", "bed_mm": list(BED_MM), "nozzle": 0.4, "mode": "easy", "packs": {},
                 "assistant": False}     # off until switched on: it sends what you type to Anthropic (assist.py)
# "easy": start from examples and show only the everyday settings; "advanced": every setting, test and tool
MODES = ("easy", "advanced")
# Per nozzle: extrusion line width, standard layer height, and the bottom bevel that soaks up
# elephant's foot (a thicker first layer squishes out further).
NOZZLES = {
    0.2: {"line": 0.22, "layer": 0.10, "bevel": 0.3},
    0.4: {"line": 0.42, "layer": 0.20, "bevel": 0.5},
    0.6: {"line": 0.62, "layer": 0.30, "bevel": 0.65},
    0.8: {"line": 0.82, "layer": 0.40, "bevel": 0.8},
}


def get_setup() -> dict:
    try:
        s = {**DEFAULT_SETUP, **json.loads(SETUP_FILE.read_text(encoding="utf-8"))}
    except (FileNotFoundError, ValueError):
        s = dict(DEFAULT_SETUP)
    if s["nozzle"] not in NOZZLES:
        s["nozzle"] = DEFAULT_SETUP["nozzle"]
    if s["mode"] not in MODES:
        s["mode"] = DEFAULT_SETUP["mode"]
    s["assistant"] = s["assistant"] is True
    if not isinstance(s["packs"], dict):
        s["packs"] = {}
    s["pack_list"] = [p.to_json(packs.is_on(p, s["packs"])) for p in packs.all_packs()]   # (for the viewer)
    s["first_run"] = not SETUP_FILE.exists()     # the viewer then asks for the printer before anything else
    return s


def save_setup(new: dict) -> dict:
    s = get_setup()
    if "nozzle" in new:
        n = float(new["nozzle"])
        if n not in NOZZLES:
            raise ValueError(f"Nozzle must be one of {', '.join(f'{k:g}' for k in NOZZLES)} mm")
        s["nozzle"] = n
    if "bed_mm" in new:
        bed = [float(v) for v in new["bed_mm"]]
        if len(bed) != 3 or not all(50 <= v <= 1000 for v in bed):
            raise ValueError("Bed size must be three numbers between 50 and 1000 mm")
        s["bed_mm"] = bed
    if "printer" in new:
        s["printer"] = str(new["printer"])[:60]
    if "mode" in new:
        if new["mode"] not in MODES:
            raise ValueError(f"Mode must be one of {', '.join(MODES)}")
        s["mode"] = new["mode"]
    if "assistant" in new:
        s["assistant"] = new["assistant"] is True
    if isinstance(new.get("packs"), dict):      # {"pack name": on}; the personal pack is always on
        names = {p.name for p in packs.all_packs() if not p.always}
        s["packs"] = {**s["packs"], **{k: bool(v) for k, v in new["packs"].items() if k in names}}
    s.pop("first_run", None)
    s.pop("pack_list", None)
    SETUP_FILE.write_text(json.dumps(s, indent=2), encoding="utf-8")
    return s


def nozzle() -> SimpleNamespace:
    """The target nozzle: .nozzle, .line (line width), .layer (layer height), .bevel."""
    n = get_setup()["nozzle"]
    return SimpleNamespace(nozzle=n, **NOZZLES[n])


_REUSED = OrderedDict()
_REUSED_MAX = 64


def reuse(fn, *args):
    """fn(*args), remembered between builds: for a part that takes a while and often comes out the same again, such as
    one label of a sheet when only another's text changed. (Designs are loaded afresh for every request, so an
    lru_cache in one is always empty.) It's made again if the nozzle or any shared helper (designs/_*.py) changes, so
    fn must be in a helper, and depend on nothing else. Place what you get with .moved(): that keeps its mesh too."""
    files = tuple((f.name, f.stat().st_mtime_ns) for f in sorted(DESIGNS_DIR.glob("_*.py")))
    key = (fn.__module__, fn.__qualname__, args, get_setup()["nozzle"], files)
    if key not in _REUSED:
        _REUSED[key] = fn(*args)
        while len(_REUSED) > _REUSED_MAX:
            _REUSED.popitem(last=False)
    _REUSED.move_to_end(key)
    return _REUSED[key]


def lines(n_or_fn):
    """A Param value in whole extrusion lines of the target nozzle, e.g. lines(2) for a min,
    or lines(lambda z: round(2.2 / z.line)) for "about 2.2 mm"."""
    def f(z):
        n = n_or_fn(z) if callable(n_or_fn) else n_or_fn
        return round(max(1, n) * z.line, 2)
    return f


def layers(mm):
    """A Param value rounded to whole layers of the target nozzle's standard layer height."""
    return lambda z: round(max(0, round(mm / z.layer)) * z.layer, 2)


# --- vase mode (Bambu Studio's "spiral vase") ------------------------------------------------------
# The slicer prints a solid bottom, then one line spiralling up round the outside: no seam, and fast.
# A design that can print this way adds vase_param() and, when it's on:
#   - sends the slicer a solid (the shape filled in): vase mode follows only its outside, and an inner
#     wall or a hole would spoil it
#   - shows a wall one line thick (nozzle().line), which is what prints
#   - adds vase_slicer(bottom_mm) to its slicer settings
def vase_param(needs: str = "") -> "Param":
    return Param("vase", lambda z: f"Vase mode (one {z.line:g} mm line)", 0, kind="toggle", unit="", needs=needs,
                 help="Prints the wall as a single line spiralling up, with no seam and no layer start points: quick, "
                      "smooth and light, but thin (one line of the target nozzle) and watertight only if printed well. "
                      "The bottom is solid. Goes to Bambu Studio with vase mode turned on.")


def vase_slicer(bottom_mm: float) -> dict:
    z = nozzle()
    return {"spiral_mode": "1", "wall_loops": "1", "top_shell_layers": "0", "sparse_infill_density": "0%",
            "bottom_shell_layers": str(max(0, round(bottom_mm / z.layer))), "bottom_shell_thickness": "0",
            "outer_wall_line_width": f"{z.line:g}"}

# Rough FDM values. E in MPa; strengths in MPa along layers (xy) and across layers (z).
# price_per_kg: default USD per 1 kg spool (editable in the viewer, which remembers your prices).
# For the time estimate, fitted to 76 Bambu Studio slices (five designs, H2D, its Standard profiles and Bambu's
# Basic filaments; within about 10% on average, 35% at worst):
#   flow: average plastic throughput in mm^3/s for each nozzle, at its standard layer height. It isn't in proportion
#     to the nozzle: outer walls and bridges have speeds of their own, and the filament has a top flow.
#   min_layer: seconds a layer takes at least (small layers are slowed down to cool).
MATERIALS = {
    "PLA":  {"E": 3500, "nu": 0.36, "xy": 50, "z": 20, "density": 1.24, "price_per_kg": 20.0,
             "flow": {0.2: 2.2, 0.4: 13.9, 0.6: 21.2, 0.8: 31.1}, "min_layer": 3},
    "PETG": {"E": 2100, "nu": 0.38, "xy": 45, "z": 28, "density": 1.27, "price_per_kg": 22.0,
             "flow": {0.2: 1.2, 0.4: 13.9, 0.6: 19.0, 0.8: 22.1}, "min_layer": 15},
    "ABS":  {"E": 2200, "nu": 0.35, "xy": 38, "z": 18, "density": 1.04, "price_per_kg": 22.0,
             "flow": {0.2: 2.1, 0.4: 13.1, 0.6: 18.4, 0.8: 22.7}, "min_layer": 13},
    "ASA":  {"E": 2300, "nu": 0.35, "xy": 42, "z": 20, "density": 1.07, "price_per_kg": 28.0,
             "flow": {0.2: 2.1, 0.4: 13.1, 0.6: 18.4, 0.8: 22.7}, "min_layer": 13},
}
# Stress-test mesh quality: about how many elements across the part's diagonal (see fea.py).
QUALITY = {"coarse": 30, "normal": 45, "fine": 70}

Selector = Union[str, Callable[[cq.Workplane], list]]


@dataclass
class Param:
    name: str
    label: str
    default: float
    min: float = 0
    max: float | None = 100     # None: no upper limit (the viewer's slider runs to the plate size; the print checks warn past it)
    step: float = 1
    unit: str = "mm"
    # "number", "text", "choice", "toggle" (on/off switch; value 1 or 0) or "text_list"
    # (rows the user can add/remove; each row is a list with one string per field)
    kind: str = "number"
    options: list | None = None   # kind="choice": the choices; kind="text_list": the field labels
    advanced: bool = False        # shown under a collapsed "Advanced" section in the viewer
    # shown in Easy mode. A design that marks none shows every setting that isn't advanced there
    easy: bool = False
    module: str = ""              # the module (bespoke3d.modules) it belongs to: set by Module.settings
    # part of the look that a collection shares (corner radius, grooves, windows...): every piece in a
    # collection takes the collection's value, so a pen holder, a bin and a box made together match
    style: bool = False
    help: str = ""                # what the setting does, shown in the viewer's help
    # only shown when these switches are set: "stack", "!windows & grooves", "scoop | handle"
    # or, for a choice, "style=Open legs".
    # Such a setting goes right under its switch, so list it just after that switch.
    needs: str = ""
    # label, default, min, max and step may also be fn(nozzle()) -> value, so a setting can follow
    # the target nozzle (see lines() and layers()). A number with a nozzle-based step is snapped
    # to whole steps, e.g. walls to whole extrusion lines.

    def concrete(self, z=None) -> "Param":
        z = z or nozzle()
        out = Param(**self.__dict__)
        for f in ("label", "default", "min", "max", "step"):
            v = getattr(self, f)
            if callable(v):
                setattr(out, f, v(z))
        out._snap = callable(self.step)
        return out

    def clean(self, v):
        """v as a value this setting can take: within its limits, one of its choices. (Call it on a concrete() one.)"""
        if self.kind == "number":
            top = math.inf if self.max is None else self.max
            v = min(top, max(self.min, float(v)))
            if self._snap and self.step:
                # whole lines / layers (e.g. a 2.1 mm wall saved for a 0.4 nozzle -> 1.86 on 0.6)
                v = min(top, max(self.min, round(round(v / self.step) * self.step, 3)))
        elif self.kind == "choice" and v not in (self.options or []):
            v = self.default
        elif self.kind == "toggle":
            v = 1 if v and v != "0" else 0
        elif self.kind == "text_list":
            # rows of text fields (one entry per field in options), at most max rows
            nf = len(self.options or [1])
            rows = []
            for r in (v if isinstance(v, list) else self.default)[:int(self.max)]:
                r = r if isinstance(r, list) else [r]
                rows.append([str(r[i])[:60] if i < len(r) else "" for i in range(nf)])
            v = rows or self.default
        elif self.kind == "text":
            v = str(v)[:60]
        return v

    def to_json(self):
        d = self.concrete().__dict__.copy()
        d.pop("_snap", None)
        return d


@dataclass
class Load:
    label: str
    faces: Selector
    direction: Sequence[float] = (0, 0, -1)
    share: float = 1.0        # fraction of the total load carried by this group


@dataclass
class Study:
    fixed: list = field(default_factory=list)
    loads: list = field(default_factory=list)
    default_kg: float = 5.0
    note: str = ""
    # element size in mm, or function(params) -> mm. Thin-walled parts need about
    # 1-1.5x the wall thickness; leave None to size from the part's overall size.
    mesh_size: object = None
    name: str = ""


@dataclass
class Design:
    id: str
    title: str
    params: list
    build: Callable
    studies: list = field(default_factory=list)
    description: str = ""
    path: Path | None = None
    # optional fn(p) -> list of notes: may change params that don't work together (e.g. tighten
    # corners so a label fits) and says what it changed. The notes show in the viewer.
    adjust: Callable | None = None
    # optional inside size, worked out live in the viewer: {outside param: {param: factor}},
    # e.g. {"width": {"wall": -2}} means inside width = width - 2 x wall.
    # Or {"after": param, "rows": [(label, needs, {param: factor})]}: one line each, shown after that param.
    inside: dict | None = None
    section: str = ""          # heading to list it under in the viewer ("" = the main Designs list)
    pieces: Callable | None = None   # optional fn(p) -> list of Piece (bespoke3d.pieces) for designs in several pieces
    # imported STL: fn(p) -> edited meshes (bespoke3d.imports), instead of build: a list of (name, mesh, explode, export),
    # each with an optional fifth item of Piece options, e.g. {"group": "Label", "filament": 2}
    mesh: Callable | None = None
    # Bambu settings for this model only, e.g. {"seam_position": "back"}, or fn(p) -> dict when they follow the settings
    slicer: dict | Callable | None = None
    # optional fn(p) -> places to put something by clicking the model in the viewer (or None): {"what": "coupler",
    # "spots": [{"label", "at": [x, y, z], "normal", "set": {setting: value}, "on": it's here now}], "remove": {setting: value}}
    spots: Callable | None = None
    # optional fn(p) -> the shape the stress tests are run on, for a design with loose pieces (a cap, a saucer): nothing
    # holds those, so the tests need the main one on its own, where the viewer shows it (None: the whole build)
    tested: Callable | None = None
    upside_down: bool = False  # prints upside down: the viewer starts with it turned over, as it is used
    easy: bool = True          # listed under "Other things" in Easy mode (False: a test piece, Advanced only)
    pack: str = ""             # the pack it comes from ("": the core designs)
    removable: bool = False    # an import of yours, which can be taken out of the list

    def slicer_for(self, values: dict | None) -> dict:
        """This model's own slicer settings, for these settings of it."""
        return dict(self.slicer(self.resolve(values)) if callable(self.slicer) else self.slicer or {})

    @property
    def study(self) -> Study | None:
        return self.studies[0] if self.studies else None

    def clean(self, values: dict | None) -> dict:
        """Every setting's value, made one it can take (see Param.clean), before the design's own `adjust`."""
        values = values or {}
        z = nozzle()
        return {p.name: p.clean(values.get(p.name, p.default)) for p in (q.concrete(z) for q in self.params)}

    def resolve(self, values: dict | None) -> SimpleNamespace:
        out = self.clean(values)
        ns = SimpleNamespace(**out)
        ns.notes = list(self.adjust(ns) or []) if self.adjust else []
        return ns

    def key(self, values: dict | None) -> str:
        p = vars(self.resolve(values))
        src = self.path.read_bytes() if self.path else b""
        if self.mesh:
            src += f"imports v{imports.VERSION}".encode()
        elif self.pieces or self.slicer:         # goes to the slicer as a 3MF
            src += f"pieces v{pieces_3mf.VERSION}".encode()
        # shared helpers (designs/_*.py, and a pack's own) change the shape too, so they're part of the key
        own = [self.path.parent] if self.path and self.path.parent != DESIGNS_DIR and self.path.suffix == ".py" else []
        src += b"".join(f.read_bytes() for d in [DESIGNS_DIR, *own] for f in sorted(d.glob("_*.py")))
        # the nozzle changes some shapes directly (e.g. the bottom bevel), so it's part of the key
        p = {**p, "_nozzle": get_setup()["nozzle"]}
        h = hashlib.sha1(json.dumps(p, sort_keys=True).encode() + src).hexdigest()[:10]
        return f"{self.id}-{h}"

    def to_json(self):
        return {
            "id": self.id, "title": self.title, "description": self.description,
            "params": [p.to_json() for p in self.params],
            # some settings follow the target nozzle (walls in whole lines, etc.)
            "nozzle_aware": any(callable(getattr(p, f)) for p in self.params
                                for f in ("default", "min", "max", "step")),
            "inside": self.inside, "section": self.section, "upside_down": self.upside_down, "imported": self.section == "Imported", "slicer": {} if callable(self.slicer) else self.slicer or {}, "easy": self.easy,
            "pack": self.pack, "removable": self.removable,
            "studies": [{
                "name": s.name or f"Scenario {i + 1}", "default_kg": s.default_kg, "note": s.note,
                "loads": [l.label for l in s.loads],
            } for i, s in enumerate(self.studies)],
        }


_pending: list[Design] = []


def design(title: str, params: list | None = None, study: Study | None = None,
           studies: list | None = None, description: str = "", adjust: Callable | None = None,
           inside: dict | None = None, section: str = "", upside_down: bool = False,
           pieces: Callable | None = None, mesh: bool = False,
           slicer: dict | Callable | None = None, easy: bool = True, spots: Callable | None = None,
           tested: Callable | None = None):
    """Register a design (mesh=True: fn returns meshes, as bespoke3d.imports.edited does). Give one `study`, or several `studies` (stress scenarios)."""
    def wrap(fn):
        sts = list(studies or ([study] if study else []))
        _pending.append(Design(id="", title=title, params=params or [], build=None if mesh else fn, studies=sts,
                               description=description or (fn.__doc__ or "").strip(), adjust=adjust,
                               inside=inside, section=section, upside_down=upside_down, pieces=pieces,
                               mesh=fn if mesh else None, slicer=slicer, easy=easy, spots=spots, tested=tested))
        return fn
    return wrap


_LOAD_LOCK = threading.Lock()


def load_designs() -> dict[str, Design]:
    """All designs, re-read from designs/*.py. Loading uses shared state (_pending, sys.modules),
    so requests take turns: two at once could drop or mix up designs."""
    with _LOAD_LOCK:
        return _load_designs()


def _load_designs() -> dict[str, Design]:
    """Import every designs/*.py fresh (so edits are picked up without a restart), then each switched-on pack's.
    Files starting with "_" are shared helpers that designs can import by name (a pack's can use the core's)."""
    found = {}
    on = packs.enabled(get_setup()["packs"])
    sources = [("", DESIGNS_DIR)] + [(p.name, p.dir / "designs") for p in on if (p.dir / "designs").is_dir()]
    DESIGN_DIRS[:] = [d for _, d in sources]
    for d in reversed(DESIGN_DIRS):              # the core's helpers come first
        if str(d) in sys.path:
            sys.path.remove(str(d))
        sys.path.insert(0, str(d))
    every = [str(packs.PACKS_DIR), str(DESIGNS_DIR)]
    for name, mod in list(sys.modules.items()):   # re-import edited helpers too
        if name.startswith("_") and str(getattr(mod, "__file__", "") or "").startswith(tuple(every)):
            del sys.modules[name]
    for pack, path in ((pack, path) for pack, d in sources for path in sorted(d.glob("*.py"))):
        if path.name.startswith("_"):
            continue
        if path.stem in found:
            print(f"[bespoke3d] {pack}: {path.name} has the same name as another design, so it's left out", file=sys.stderr)
            continue
        _pending.clear()
        spec = importlib.util.spec_from_file_location(f"designs.{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as e:  # a broken design shouldn't take the others down
            print(f"[bespoke3d] failed to load {path.name}: {e}", file=sys.stderr)
            continue
        for i, d in enumerate(_pending):
            d.id = path.stem if i == 0 else f"{path.stem}_{i}"
            d.path = path
            d.pack = pack
            found[d.id] = d
    _pending.clear()
    for id_, path, info, pack in imports.load([(p.name, p.dir / "imports") for p in on]):
        found[id_] = Design(id=id_, title=info["title"], params=imports.params(info), build=None, path=path,
                            description=imports.describe(info), section="Imported", pack=pack,
                            removable=pack == packs.PERSONAL, mesh=lambda p, path=path: imports.edited(path, p))
    return found


# --- face selection helpers ------------------------------------------------

def face_normal(f) -> tuple:
    """Outward normal at the face's parametric middle (safe for cones/cylinders,
    where projecting the centre of mass onto the surface can fail)."""
    try:
        return f.normalAt().toTuple()
    except Exception:
        return (0.0, 0.0, 0.0)


def select_faces(shape: cq.Workplane, sel: Selector, p: SimpleNamespace | None = None) -> list:
    """sel: CadQuery selector string, fn(shape) or fn(shape, params)."""
    if callable(sel):
        try:
            nargs = len(inspect.signature(sel).parameters)
        except (TypeError, ValueError):
            nargs = 1
        return list(sel(shape, p) if nargs >= 2 else sel(shape))
    return shape.faces(sel).vals()


def faces_in_box(lo, hi, normal_not: str | None = None, normal: Sequence[float] | None = None):
    """Faces whose center lies inside the box lo..hi.
    normal_not="X" drops faces facing +/-X; normal=(0,0,1) keeps faces facing that way."""
    axis = {"X": 0, "Y": 1, "Z": 2}

    def pick(shape):
        out = []
        for f in shape.faces().vals():
            c = f.Center()
            if not all(lo[i] <= v <= hi[i] for i, v in enumerate((c.x, c.y, c.z))):
                continue
            n = face_normal(f)
            if normal_not and abs(n[axis[normal_not]]) > 0.7:
                continue
            if normal and sum(a * b for a, b in zip(n, normal)) < 0.7:
                continue
            out.append(f)
        return out
    return pick


def faces_facing(direction: Sequence[float], z_min=None, z_max=None):
    """Planar-ish faces whose outward normal points along direction (optionally within a Z band)."""
    def pick(shape):
        out = []
        for f in shape.faces().vals():
            c = f.Center()
            if z_min is not None and c.z < z_min or z_max is not None and c.z > z_max:
                continue
            n = face_normal(f)
            if sum(a * b for a, b in zip(n, direction)) > 0.95:
                out.append(f)
        return out
    return pick


def lowest_faces_facing(direction: Sequence[float] = (0, 0, 1), z_min: float = 0.1, tol: float = 0.05):
    """The lowest flat faces pointing along direction, e.g. a shelf floor (ignores rims, rail tops)."""
    def pick(shape):
        cands = [f for f in shape.faces().vals()
                 if f.Center().z > z_min and sum(a * b for a, b in zip(face_normal(f), direction)) > 0.99]
        if not cands:
            return []
        z0 = min(f.Center().z for f in cands)
        return [f for f in cands if f.Center().z < z0 + tol]
    return pick


def build_shape(d: Design, values: dict | None, testing: bool = False) -> cq.Workplane:
    """The design's shape (testing: what its stress tests are run on)."""
    shape = (testing and d.tested or d.build)(d.resolve(values))
    if isinstance(shape, cq.Shape):
        shape = cq.Workplane("XY").add(shape)
    return shape


def study_markers(d: Design, shape: cq.Workplane, index: int = 0, p: SimpleNamespace | None = None) -> dict:
    """Where a scenario's supports and loads are, for drawing on the model."""
    if index >= len(d.studies):
        return {}
    st = d.studies[index]

    def info(f):
        c = f.Center()
        return {"center": [c.x, c.y, c.z], "normal": list(face_normal(f)), "area": f.Area()}

    try:
        return {
            "fixed": [info(f) for sel in st.fixed for f in select_faces(shape, sel, p)],
            "loads": [{"label": l.label, "direction": list(l.direction),
                       "faces": [info(f) for f in select_faces(shape, l.faces, p)]} for l in st.loads],
        }
    except Exception as e:   # a scenario that doesn't apply to these params mustn't break the build
        return {"fixed": [], "loads": [], "error": str(e)}
