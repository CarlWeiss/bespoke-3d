"""Local server for Bespoke 3D: design and alter 3D-printable models to your exact measurements, then send them
straight to your slicer.

Static files from viewer/, plus a JSON API (127.0.0.1 only, and only for requests addressed to localhost or
127.0.0.1: see LOCAL_HOSTS):

  GET  /api/designs                       designs with their params and study
  POST /api/build   {design, params}      build (cached) -> stl url, size, markers, print checks
  POST /api/fea     {design, params, material, kg, quality}  -> {job}
  GET  /api/jobs/<id>                     progress / result of a stress run
  GET  /api/runs?design=<id>              saved stress runs, newest first
  POST /api/open    {design, params, app}  open STL in a slicer
  POST /api/slice   {design, params, material}  -> {job}: Bambu Studio's own print time, sliced in the background
  POST /api/open_project {items: [{design, params}], app}  several designs in one slicer project
  GET  /api/setup                         settings (printer, target nozzle, Easy/Advanced mode, packs) from setup.json
  POST /api/setup   {bed_mm?, nozzle?, printer?, mode?, packs?, assistant?}   change them
  POST /api/assist  {design, params, text, units?, history?}   settings changes for a plain request, from Claude
                                          (only when switched on; see bespoke3d/assist.py)
  GET  /api/gallery                       Easy mode's start screen: starting points, saved settings, other designs,
                                          collections
  GET  /api/collections                   collections: pieces sharing one style (packs/personal/presets/_collections.json)
  POST /api/collections {name, design, style?, item?: {name, params}}   make or change one (style merges in)
  POST /api/collections/delete {name, item?}   take a piece out, or (no item) delete the collection
  GET  /api/presets?design=<id>           starting points and saved settings for a design (presets/<id>.json, each
                                          switched-on pack's, then yours: packs/personal/presets/<id>.json)
  POST /api/presets {design, name, params}   save settings under a name, in your pack (same name replaces)
  GET  /api/packs/export?title=&description=&design=..&model=..   a pack file (.zip) of your designs and models
  POST /api/packs/inspect   (a pack file)    what it holds, before adding it
  POST /api/packs/install   (a pack file)    add it as a pack, switched on
  POST /api/packs/remove {name}              take away a pack added from a file (to packs/_removed)
  POST /api/presets/delete {design, name}    delete saved settings (only yours)

Designs live in designs/*.py (and each switched-on pack's designs/) and are re-imported on every request, so
edits show up on the next rebuild without restarting. What you make (saved settings, collections, imports) goes
in packs/personal, which git leaves alone.

Run:  python serve.py [port]
"""
import errno
import json
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import cadquery as cq
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib

from bespoke3d.bambu import arranged_project, slice_model
from bespoke3d.pieces import Piece, write_3mf, write_stl
from bespoke3d import assist, imports, packs
from bespoke3d.paths import inside
from bespoke3d import CACHE_DIR, MATERIALS, NOZZLES, QUALITY, build_shape, get_setup, load_designs, save_setup, study_markers

ROOT = Path(__file__).resolve().parent
VIEWER = ROOT / "viewer"
RUNS_DIR = CACHE_DIR / "runs"
RUNS_DIR.mkdir(parents=True, exist_ok=True)
SLICERS = {
    "bambu": Path(r"C:\Program Files\Bambu Studio\bambu-studio.exe"),
    "orca": Path(r"C:\Program Files\OrcaSlicer\orca-slicer.exe"),
}

PRESETS_DIR = ROOT / "presets"   # starting points that come with the app, one JSON file per design
MY_PRESETS = packs.personal() / "presets"      # what you save (packs can add starting points: see bespoke3d/packs.py)
PRESETS_LOCK = threading.Lock()
# Collections: pieces that share one look (the settings marked style=True: radii, walls, grooves, windows...).
# {name: {"style": {setting: value}, "items": [{"name", "design", "params" (without the style), "saved"}]}}
# The gallery passes over this file: no design has this name.
COLLECTIONS_FILE = MY_PRESETS / "_collections.json"
BUILD_LOCK = threading.Lock()   # OCCT is not reliably thread-safe
SLICE_LOCK = threading.Lock()   # one slice at a time: each uses every core
JOBS: dict[str, dict] = {}


def exact_size(shape) -> list:
    """Width, depth and height from the geometry itself. A shape's own BoundingBox() comes from its mesh once it
    has one (and exporting the STL gives it one), which can be a few tenths of a mm too big."""
    if isinstance(shape, cq.Workplane):
        shape = cq.Compound.makeCompound(shape.vals())
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    x0, y0, z0, x1, y1, z1 = box.Get()
    return [x1 - x0, y1 - y0, z1 - z0]


def build(design_id: str, params: dict) -> dict:
    designs = load_designs()
    d = designs[design_id]
    key = d.key(params)
    stl = CACHE_DIR / f"{key}.stl"
    meta_path = CACHE_DIR / f"{key}.json"
    if stl.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if not d.pieces or "pieces" in meta:      # (older cached builds don't have the pieces)
            return with_checks(d, params, meta)

    with BUILD_LOCK:
        t0 = time.time()
        if d.mesh:
            meta = build_import(d, params, key, stl, t0)
            meta_path.write_text(json.dumps(meta))
            return with_checks(d, params, meta)
        shape = build_shape(d, params)
        solid = shape.val()
        if not solid.isValid():
            raise ValueError("The shape came out invalid (self-intersecting or broken geometry)")
        pieces = d.pieces(d.resolve(params)) if d.pieces else None
        piece_sizes = []
        if pieces:
            pieces_info = write_stl(stl, pieces)
            write_3mf(CACHE_DIR / f"{key}.3mf", pieces)     # separate objects for the slicer
            # each piece prints on its own: the plate check is on each, not on them put together
            piece_sizes = [[q.name, [round(v, 1) for v in exact_size(q.export if q.export is not None else q.shape)]]
                           for q in pieces]
        else:
            pieces_info = []
            cq.exporters.export(shape, str(stl), tolerance=0.05, angularTolerance=0.1)
            if d.slicer_for(params):      # a 3MF, so the model's own slicer settings can go along
                write_3mf(CACHE_DIR / f"{key}.3mf", [Piece(d.title, solid)])
        size = exact_size(solid)
        volume_cm3 = solid.Volume() / 1000
        tested = build_shape(d, params, testing=True) if d.tested else shape
        meta = {
            "design": design_id, "key": key, "params": vars(d.resolve(params)),
            "stl": f"cache/{stl.name}", "pieces": pieces_info, "size_mm": [round(s, 1) for s in size],
            "volume_cm3": round(volume_cm3, 1),
            "area_cm2": round(solid.Area() / 100, 1),
            "grams": {m: round(volume_cm3 * v["density"], 0) for m, v in MATERIALS.items()},
            "markers": [study_markers(d, tested, i, d.resolve(params)) for i in range(len(d.studies))],
            "build_seconds": round(time.time() - t0, 2), "piece_sizes": piece_sizes,
        }
        meta_path.write_text(json.dumps(meta))
        return with_checks(d, params, meta)


def mesh_parts(parts) -> list:
    """A mesh design's parts as (name, mesh, explode, export, Piece options): the options (e.g. its group and
    filament) are an optional fifth item."""
    return [(n, m, e, x, dict(o[0]) if o else {}) for n, m, e, x, *o in parts]


def build_import(d, params, key, stl, t0) -> dict:
    """An imported STL, after its edits."""
    p = d.resolve(params)
    parts = mesh_parts(d.mesh(p))
    piece_sizes = []
    if len(parts) > 1:
        pieces = [Piece(n, m, e, x, **o) for n, m, e, x, o in parts]
        info = write_stl(stl, pieces)
        # each piece prints on its own: the plate check is on each, not on them put together
        piece_sizes = [[n, [round(float(s), 1) for s in (x if x is not None else m).size]] for n, m, _, x, _ in parts]
        write_3mf(CACHE_DIR / f"{key}.3mf", pieces)
    else:
        info = []
        stl.write_bytes(parts[0][1].stl())
        if d.slicer_for(params):          # a 3MF, so its slicer settings can go along
            # (what the slicer gets can differ from the view: a vase-mode cup goes as a solid)
            write_3mf(CACHE_DIR / f"{key}.3mf", [Piece(d.title, parts[0][1], export=parts[0][3])])
    lo = [min(float(m.lo[k]) for _, m, _, _, _ in parts) for k in range(3)]
    hi = [max(float(m.hi[k]) for _, m, _, _, _ in parts) for k in range(3)]
    volume_cm3 = sum(m.volume for _, m, _, _, _ in parts) / 1000
    return {"design": d.id, "key": key, "params": vars(p), "stl": f"cache/{stl.name}", "pieces": info,
            "size_mm": [round(b - a, 1) for a, b in zip(lo, hi)], "volume_cm3": round(volume_cm3, 1),
            "area_cm2": round(sum(m.area for _, m, _, _, _ in parts) / 100, 1),
            "grams": {m: round(volume_cm3 * v["density"], 0) for m, v in MATERIALS.items()},
            "part_boxes": imports.part_boxes(d.path, p) if d.section == "Imported" else [],
            "markers": [], "build_seconds": round(time.time() - t0, 2), "piece_sizes": piece_sizes}


def with_checks(d, params, meta: dict) -> dict:
    """Print checks, worked out on every request (not cached): the printer can change. And where things can be put by
    clicking the model."""
    p = d.resolve(params)
    checks = [{"level": "warn", "text": n} for n in p.notes]
    bed = get_setup()["bed_mm"]
    plate = " x ".join(f"{b:g}" for b in bed) + " mm"
    # pieces printed apart are checked one by one, as they're laid out for printing
    for name, size in meta.get("piece_sizes") or [[None, meta["size_mm"]]]:
        what = f"The {name.lower()} is too big" if name else "Too big"
        if any(s > b + 1e-6 for s, b in zip(sorted(size), sorted(bed))):
            checks.append({"level": "bad", "text": f"{what} for a {plate} printer in any orientation"})
        elif not (size[2] <= bed[2] + 1e-6 and (max(size[:2]) <= max(bed[:2]) + 1e-6 and min(size[:2]) <= min(bed[:2]) + 1e-6)):
            # it's sent to the slicer as built: say so when it only fits turned another way
            what = f"The {name.lower()} is bigger" if name else "Bigger"
            checks.append({"level": "warn", "bed": True, "text": f"{what} than the {plate} printer the way it's built "
                           f"({' x '.join(f'{s:g}' for s in size)} mm): it only fits turned on its side or corner"})
    return {**meta, "checks": checks, "spots": d.spots(p) if d.spots else None}


def start_fea(body: dict) -> str:
    design_id = body["design"]
    params = body.get("params", {})
    material = body.get("material", "PLA")
    kg = float(body.get("kg", 5))
    quality = body.get("quality", "normal")
    study = int(body.get("study", 0))
    # both go into the result's file name, so only the known ones
    if material not in MATERIALS:
        raise ValueError(f"Unknown material: choose one of {', '.join(MATERIALS)}")
    if quality not in QUALITY:
        raise ValueError(f"Unknown mesh quality: choose one of {', '.join(QUALITY)}")
    designs = load_designs()
    key = designs[design_id].key(params)
    run_id = f"{key}-s{study}-{material}-{kg:g}kg-{quality}"
    out = inside(RUNS_DIR, f"{run_id}.json")
    job_id = uuid.uuid4().hex[:8]
    job = JOBS[job_id] = {"id": job_id, "run": run_id, "state": "running", "pct": 0, "msg": "Starting",
                          "design": design_id, "result": None, "error": None}
    if out.exists():
        job.update(state="done", pct=100, msg="Cached result", result=f"cache/runs/{out.name}")
        return job_id

    def worker():
        cmd = [sys.executable, "-m", "bespoke3d.fea", "--design", design_id, "--params", json.dumps(params),
               "--material", material, "--kg", str(kg), "--quality", quality, "--out", str(out),
               "--study", str(study)]
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("@@DONE"):
                job.update(result=f"cache/runs/{out.name}")
            elif line.startswith("@@ERROR"):
                job.update(error=line[8:])
            elif line.startswith("@@ "):
                pct, _, msg = line[3:].partition(" ")
                job.update(pct=int(pct), msg=msg)
        proc.wait()
        job["state"] = "done" if proc.returncode == 0 and job["result"] else "error"
        if job["state"] == "error" and not job["error"]:
            job["error"] = "Stress run failed (see server log)"

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def start_slice(body: dict) -> str:
    """Slice a design in Bambu Studio, in the background, for its real print time (nothing opens)."""
    design_id, params, material = body["design"], body.get("params", {}), body.get("material", "")
    if material and material not in MATERIALS:
        raise ValueError(f"Unknown material: choose one of {', '.join(MATERIALS)}")
    if not SLICERS["bambu"].exists():
        raise ValueError("This needs Bambu Studio, which wasn't found on this computer")
    stl = (VIEWER / build(design_id, params)["stl"]).resolve()
    extra = load_designs()[design_id].slicer_for(params)
    src = stl.with_suffix(".3mf")          # what "Open in Bambu" sends
    src = src if src.exists() else stl
    job_id = uuid.uuid4().hex[:8]
    job = JOBS[job_id] = {"id": job_id, "state": "running", "result": None, "error": None}

    def worker():
        try:
            with SLICE_LOCK:
                job["result"] = slice_model(src, extra, material)
            job["state"] = "done"
        except subprocess.TimeoutExpired:
            job.update(state="error", error="Bambu Studio took too long to slice it")
        except Exception as e:
            traceback.print_exc()
            job.update(state="error", error=str(e))

    threading.Thread(target=worker, daemon=True).start()
    return job_id


def list_runs(design_id: str | None) -> list:
    runs = []
    for p in sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            with p.open() as fh:
                head = json.load(fh)["summary"]
        except Exception:
            continue
        if design_id and head.get("design") != design_id:
            continue
        runs.append({"file": f"cache/runs/{p.name}", "summary": head})
    return runs


def _presets_file(design_id: str) -> tuple[Path, object]:
    """Your presets file for a design (where saving goes), and the design."""
    designs = load_designs()
    if design_id not in designs:          # also keeps the file name to known design ids
        raise ValueError("unknown design")
    return inside(MY_PRESETS, f"{design_id}.json"), designs[design_id]


def _preset_dirs() -> list:
    """Where presets come from, in order (a later one with the same name wins): the app's, each switched-on
    pack's, yours."""
    on = [p for p in packs.enabled(get_setup()["packs"]) if not p.always]
    return [PRESETS_DIR, *(p.dir / "presets" for p in on), MY_PRESETS]


def _all_presets(design_id: str) -> dict:
    """{name: {..., "mine": it's one of yours}} for a design, from every place presets come from."""
    out = {}
    for folder in _preset_dirs():
        for name, v in _read_presets(inside(folder, f"{design_id}.json")).items():
            out[name] = {**v, "mine": folder == MY_PRESETS}
    return out


def _read_presets(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def list_presets(design_id: str) -> list:
    _presets_file(design_id)
    items = _all_presets(design_id)
    return sorted(({"name": n, **v} for n, v in items.items()), key=lambda x: x["name"].lower())


def save_preset(body: dict) -> list:
    path, d = _presets_file(body["design"])
    name = str(body.get("name", "")).strip()[:60]
    if not name:
        raise ValueError("Give the settings a name")
    known = {p.name for p in d.params}
    params = {k: v for k, v in (body.get("params") or {}).items() if k in known}
    with PRESETS_LOCK:
        MY_PRESETS.mkdir(parents=True, exist_ok=True)
        items = _read_presets(path)
        # saving over a starting point keeps its blurb and place in the gallery (your copy replaces it)
        was = {k: v for k, v in _all_presets(d.id).get(name, {}).items() if k != "mine"}
        items[name] = {**was, "params": params, "saved": time.strftime("%Y-%m-%d %H:%M")}
        path.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return list_presets(body["design"])


def delete_preset(body: dict) -> list:
    path, _ = _presets_file(body["design"])
    with PRESETS_LOCK:
        items = _read_presets(path)
        name = str(body.get("name", ""))
        if name not in items and name in _all_presets(body["design"]):
            raise ValueError("This one comes with the app or a pack, so it can't be deleted")
        items.pop(name, None)
        if not items and not path.exists():
            return list_presets(body["design"])
        path.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return list_presets(body["design"])


def gallery() -> dict:
    """Easy mode's start screen. Presets that come with the app or a pack are starting points (in their "order"),
    and so are yours with a "blurb"; the rest of yours are your saved designs. Then every design meant for Easy
    mode, with its pack (under "Other things" for the app's own); a design with starting points also gets a
    "Start blank" card, so it's left out of those."""
    designs = load_designs()
    starts, saved = [], []
    ids = {path.stem for folder in _preset_dirs() for path in folder.glob("*.json")}
    for d in (designs[i] for i in sorted(ids) if i in designs):
        for name, v in _all_presets(d.id).items():
            item = {"design": d.id, "title": d.title, "name": name, "params": v.get("params", {}),
                    "blurb": v.get("blurb", ""), "order": v.get("order", 99)}
            (saved if v["mine"] and not v.get("blurb") else starts).append(item)
    starts.sort(key=lambda x: (x["order"], x["name"].lower()))
    saved.sort(key=lambda x: (x["title"].lower(), x["name"].lower()))
    families = {s["design"] for s in starts}
    blank = [{"design": i, "title": designs[i].title, "description": designs[i].description} for i in sorted(families)]
    others = [{"design": d.id, "title": d.title, "description": d.description, "section": d.section, "pack": d.pack}
              for d in designs.values() if d.easy and d.id not in families]
    return {"starts": starts, "blank": blank, "saved": saved, "others": others, "collections": list_collections()}


def list_collections() -> list:
    cols = _read_presets(COLLECTIONS_FILE)
    return [{"name": n, **v} for n, v in sorted(cols.items(), key=lambda kv: kv[0].lower())]


def save_collection(body: dict) -> list:
    """Make a collection or change one: its style (merged into what it has: a piece only sends the style settings
    that apply to it, so a round pot leaves the bins' windows alone) and/or one piece in it (same name replaces)."""
    name = str(body.get("name", "")).strip()[:60]
    if not name:
        raise ValueError("Give the collection a name")
    d = load_designs().get(body.get("design"))
    if d is None:
        raise ValueError("unknown design")
    style_names = {p.name for p in d.params if p.style}
    style = {k: v for k, v in (body.get("style") or {}).items() if k in style_names}
    item = body.get("item")
    with PRESETS_LOCK:
        MY_PRESETS.mkdir(parents=True, exist_ok=True)
        cols = _read_presets(COLLECTIONS_FILE)
        c = cols.setdefault(name, {"style": {}, "items": []})
        c["style"].update(style)
        if item:
            piece = str(item.get("name", "")).strip()[:60] or d.title
            known = {p.name for p in d.params} - style_names
            params = {k: v for k, v in (item.get("params") or {}).items() if k in known}
            c["items"] = [i for i in c["items"] if i["name"] != piece] + [
                {"name": piece, "design": d.id, "params": params, "saved": time.strftime("%Y-%m-%d %H:%M")}]
        COLLECTIONS_FILE.write_text(json.dumps(cols, indent=2), encoding="utf-8")
    return list_collections()


def delete_collection(body: dict) -> list:
    name, piece = str(body.get("name", "")), body.get("item")
    with PRESETS_LOCK:
        cols = _read_presets(COLLECTIONS_FILE)
        if name in cols and piece is not None:
            cols[name]["items"] = [i for i in cols[name]["items"] if i["name"] != piece]
        else:
            cols.pop(name, None)
        if cols or COLLECTIONS_FILE.exists():
            COLLECTIONS_FILE.write_text(json.dumps(cols, indent=2), encoding="utf-8")
    return list_collections()


def launch(cmd: list) -> None:
    """Start a program that stays open when this server stops (stopping it ends its child processes too).
    A helper starts it and exits, so the program isn't this server's child."""
    helper = [sys.executable, "-c", "import subprocess,sys; subprocess.Popen(sys.argv[1:], close_fds=True)", *cmd]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        p = subprocess.Popen(helper, creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), **quiet)
    except OSError:                               # not allowed to leave its job: the helper alone usually does it
        p = subprocess.Popen(helper, creationflags=flags, **quiet)
    if p.wait(timeout=15):
        raise ValueError("The slicer couldn't be started")


def open_in_slicer(body: dict) -> dict:
    app = body.get("app", "bambu")
    exe, note = SLICERS.get(app), ""
    if not exe or not exe.exists():
        raise ValueError(f"slicer '{app}' not found")
    if "design" in body:
        stl = (VIEWER / build(body["design"], body.get("params", {}))["stl"]).resolve()
        extra = load_designs()[body["design"]].slicer_for(body.get("params", {}))
        if stl.with_suffix(".3mf").exists():      # several pieces: open them as separate objects
            stl = stl.with_suffix(".3mf")
            if app == "bambu":
                try:          # laid out over plates, with the presets selected in Bambu Studio
                    stl = arranged_project(stl, stl.with_suffix(".bambu.3mf"), extra)
                except Exception as e:      # still usable: the pieces just need Arrange
                    traceback.print_exc()
                    note = f" (couldn't lay it out: press Arrange. {e})"
                    if extra:
                        note += " Set these yourself: " + ", ".join(f"{k} {v}" for k, v in extra.items())
            elif extra:
                note = " Set these yourself: " + ", ".join(f"{k} {v}" for k, v in extra.items())
    else:
        raise ValueError("Say which design to open")
    launch([str(exe), str(stl)])
    return {"ok": True, "opened": stl.name, "app": app, "note": note}


def _item_pieces(item: dict) -> tuple[list, dict]:
    """One project item's pieces, in print position and named after its design, and its slicer settings."""
    d = load_designs()[item["design"]]
    params = item.get("params", {})
    build(d.id, params)                           # checks it builds (and caches it for the viewer)
    with BUILD_LOCK:                              # OCCT is not reliably thread-safe
        return _item_pieces_locked(d, params)


def _item_pieces_locked(d, params) -> tuple[list, dict]:
    p = d.resolve(params)
    if d.mesh:
        parts = mesh_parts(d.mesh(p))
        pieces = ([Piece(n, m, e, x, **o) for n, m, e, x, o in parts] if len(parts) > 1
                  else [Piece(d.title, parts[0][1], export=parts[0][3])])
    else:
        pieces = d.pieces(p) if d.pieces else None
        if not pieces:
            pieces = [Piece(d.title, build_shape(d, params))]
    if len(pieces) > 1:
        pieces = [Piece(f"{d.title} - {q.name}", q.export if q.export is not None else q.shape,
                        group=f"{d.title} - {q.group}" if q.group else "", filament=q.filament, own_plate=q.own_plate)
                  for q in pieces]
    return pieces, d.slicer_for(params)


def _project_pieces(items: list) -> tuple[list, list]:
    """Every item's pieces, and each item's slicer settings. Pieces with the same group become one object in the
    slicer, so each item's groups get names of their own: two of a design with a grouped part (a label with inlaid
    letters, say) keep two objects, "<design> - Label" and "<design> - Label (2)", instead of becoming one."""
    pieces, extras, taken = [], [], set()
    for item in items:
        got, extra = _item_pieces(item)
        named = {}
        for g in dict.fromkeys(q.group for q in got if q.group):
            n, i = g, 2
            while n in taken:
                n, i = f"{g} ({i})", i + 1
            named[g] = n
            taken.add(n)
        for q in got:
            q.group = named.get(q.group, q.group)
        pieces += got
        extras.append(extra)
    return pieces, extras


def open_project(body: dict) -> dict:
    """Several designs (each with its own settings) as one project, laid out over plates in Bambu Studio."""
    app = body.get("app", "bambu")
    exe = SLICERS.get(app)
    if not exe or not exe.exists():
        raise ValueError(f"slicer '{app}' not found")
    items = body.get("items") or []
    if not items:
        raise ValueError("The project is empty: add some models to it first")
    pieces, extras = _project_pieces(items)
    key = uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(items, sort_keys=True)).hex[:10]
    src = CACHE_DIR / f"project-{key}.3mf"
    write_3mf(src, pieces)
    # slicer settings go on every object, so they're only sent when the models all want the same
    same = all(e == extras[0] for e in extras)
    extra, note = (extras[0] if same else {}), ""
    if not same and any(extras):
        note = " Some models have their own slicer settings; set them per object: " + "; ".join(
            f"{i['design']}: " + ", ".join(f"{k} {v}" for k, v in e.items()) for i, e in zip(items, extras) if e)
    out = src
    if app == "bambu":
        try:
            out = arranged_project(src, src.with_suffix(".bambu.3mf"), extra)
        except Exception as e:
            traceback.print_exc()
            note = f" (couldn't lay it out: press Arrange. {e})" + note
    else:
        note = " Press Arrange to lay the pieces out." + note
    launch([str(exe), str(out)])
    return {"ok": True, "opened": out.name, "app": app, "pieces": len(pieces), "note": note}


def export_pack(title: str, description: str, design_ids: list, model_ids: list) -> bytes:
    """A pack file of your own designs (packs/personal/designs) and imported models, by id."""
    found = load_designs()
    mine = lambda i: found.get(i) if found.get(i) is not None and found[i].pack == packs.PERSONAL else None
    designs, models = [], []
    for i in design_ids:
        d = mine(i)
        if d is None or d.section == "Imported":
            raise ValueError(f"{i} isn't one of your designs")
        designs.append(Path(d.path))
    for i in model_ids:
        d = mine(i)
        if d is None or d.section != "Imported":
            raise ValueError(f"{i} isn't one of your imported models")
        models.append(imports.IMPORTS_DIR / f"{i.removeprefix('import_')}.stl")
    if not designs and not models:
        raise ValueError("Choose something to share")
    return packs.export(title, description, sorted(set(designs)), models)


def inspect_pack(data: bytes) -> dict:
    """What a pack file holds, and which of its designs have the same name as one you have (those are left out)."""
    info = packs.inspect(data)
    have = {d.id for d in load_designs().values() if not (info["replaces"] and d.pack == info["name"])}
    info["clashes"] = [d for d in info["designs"] if d in have]
    return info


def install_pack(data: bytes) -> dict:
    info = packs.install(data)
    save_setup({"packs": {info["name"]: True}})
    return {**info, "setup": get_setup()}


# The names this server answers to. Listening on 127.0.0.1 keeps other computers out, but not other websites: one can
# point its own name at 127.0.0.1 ("DNS rebinding"), and the browser then treats this server as part of that site and
# lets it call the API freely (adding a pack, which runs code). Such a request still carries the site's name in its
# Host header, so anything not addressed to this computer by name is turned away.
LOCAL_HOSTS = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?")


def local_host(host: str | None) -> bool:
    """Whether a Host header ("localhost:8080", "127.0.0.1", "[::1]:8080") names this computer, and nothing else."""
    return bool(host and LOCAL_HOSTS.fullmatch(host.strip().lower()))


class Handler(SimpleHTTPRequestHandler):
    def parse_request(self):
        """Every request, before it's handled: refuse any not addressed to this computer (see LOCAL_HOSTS)."""
        if not super().parse_request():
            return False
        if not local_host(self.headers.get("Host")):
            self.send_error(403, "Bespoke 3D only answers to http://localhost or http://127.0.0.1")
            return False
        return True

    def log_message(self, fmt, *args):
        if "/api/jobs/" not in str(args[0] if args else ""):  # don't log progress polling
            super().log_message(fmt, *args)

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        try:
            if url.path == "/api/designs":
                setup = get_setup()
                return self._json(200, {"designs": [d.to_json() for d in load_designs().values()],
                                        "materials": MATERIALS, "bed_mm": setup["bed_mm"], "setup": setup,
                                        "nozzles": NOZZLES})
            if url.path == "/api/setup":
                return self._json(200, {"setup": get_setup(), "nozzles": NOZZLES})
            if url.path == "/api/gallery":
                return self._json(200, gallery())
            if url.path == "/api/collections":
                return self._json(200, {"collections": list_collections()})
            if url.path.startswith("/api/jobs/"):
                job = JOBS.get(url.path.rsplit("/", 1)[-1])
                return self._json(200 if job else 404, job or {"error": "no such job"})
            if url.path == "/api/runs":
                return self._json(200, {"runs": list_runs(q.get("design", [None])[0])})
            if url.path == "/api/presets":
                return self._json(200, {"presets": list_presets(q.get("design", [""])[0])})
            if url.path == "/api/packs/export":
                title = q.get("title", [""])[0]
                data = export_pack(title, q.get("description", [""])[0], q.get("design", []), q.get("model", []))
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                # a fixed name: nothing from the request goes in a header. The viewer names the download itself.
                self.send_header("Content-Disposition", 'attachment; filename="shared_designs.bespoke-pack.zip"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
        except Exception as e:
            traceback.print_exc()
            return self._json(500, {"error": str(e)})
        return super().do_GET()

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            if url.path == "/api/import":
                # a file upload. This content type keeps other websites from posting here (it needs a CORS preflight)
                if self.headers.get("Content-Type") != "application/octet-stream":
                    raise ValueError("send the STL or 3MF as application/octet-stream")
                if length > imports.MAX_BYTES:
                    self.close_connection = True
                    raise ValueError(f"This file is too big: the limit is {imports.MAX_BYTES // 1024 // 1024} MB")
                name = parse_qs(url.query).get("name", [""])[0]
                return self._json(200, {"id": imports.add(name, self.rfile.read(length))})
            if url.path in ("/api/packs/inspect", "/api/packs/install"):
                # a pack holds programs: only this content type, which other websites can't post without asking.
                # (Read first, so the error reaches the browser rather than a cut connection.)
                if length > packs.MAX_PACK_BYTES:
                    self.close_connection = True
                    raise ValueError(f"This file is too big: the limit is {packs.MAX_PACK_BYTES // 1024 // 1024} MB")
                data = self.rfile.read(length)
                if self.headers.get("Content-Type") != "application/octet-stream":
                    raise ValueError("send the pack file as application/octet-stream")
                if url.path.endswith("inspect"):
                    return self._json(200, inspect_pack(data))
                return self._json(200, install_pack(data))
            if url.path == "/api/packs/remove":
                if self.headers.get("Content-Type") != "application/json":
                    raise ValueError("send JSON")
                packs.remove(json.loads(self.rfile.read(length) or b"{}").get("name", ""))
                return self._json(200, {"setup": get_setup()})
            raw = self.rfile.read(length)
            # the assistant costs money and sends settings out, /api/setup switches it on and /api/slice ties up the
            # machine: JSON only, which other
            # websites can't post without asking (it needs a CORS preflight)
            if url.path in ("/api/assist", "/api/setup", "/api/slice") and self.headers.get("Content-Type") != "application/json":
                raise ValueError("send JSON")
            body = json.loads(raw or b"{}")
            if url.path == "/api/assist":
                try:
                    return self._json(200, assist.ask(load_designs()[body["design"]], body.get("params", {}),
                                                      body.get("text", ""), body.get("units", "mm"), body.get("history")))
                except assist.AssistError as e:      # something for the user to act on, not a fault to log
                    return self._json(400, {"error": str(e)})
            if url.path == "/api/build":
                return self._json(200, build(body["design"], body.get("params", {})))
            if url.path == "/api/fea":
                return self._json(200, {"job": start_fea(body)})
            if url.path == "/api/open":
                return self._json(200, open_in_slicer(body))
            if url.path == "/api/slice":
                return self._json(200, {"job": start_slice(body)})
            if url.path == "/api/open_project":
                return self._json(200, open_project(body))
            if url.path == "/api/presets":
                return self._json(200, {"presets": save_preset(body)})
            if url.path == "/api/setup":
                return self._json(200, {"setup": save_setup(body)})
            if url.path == "/api/import/remove":
                imports.remove(body["design"])
                return self._json(200, {"ok": True})
            if url.path == "/api/collections":
                return self._json(200, {"collections": save_collection(body)})
            if url.path == "/api/collections/delete":
                return self._json(200, {"collections": delete_collection(body)})
            if url.path == "/api/presets/delete":
                return self._json(200, {"presets": delete_preset(body)})
            return self._json(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            return self._json(400, {"error": str(e)})

    def _json(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


class Server(ThreadingHTTPServer):
    """The web server, which won't start on a port that's already in use. (On Windows, the usual SO_REUSEADDR lets a
    second server bind a port another one holds, without an error, and the old one goes on answering: so a restart
    seems to work but changes nothing. An exclusive bind refuses that, and keeps any other server off this one's port.)"""
    if sys.platform == "win32":
        allow_reuse_address = False

        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    try:
        server = Server(("127.0.0.1", port), partial(Handler, directory=str(VIEWER)))
    except OSError as e:
        # in use: EADDRINUSE (10048 on Windows), or EACCES (10013) when the other holds it exclusively
        if e.errno in (errno.EADDRINUSE, errno.EACCES) or getattr(e, "winerror", None) in (10048, 10013):
            sys.exit(f"Port {port} is already in use: is Bespoke 3D (or something else) still running? Stop it, or "
                     f"start on another port: python serve.py {port + 1}")
        raise
    print(f"Bespoke 3D at http://localhost:{port}", flush=True)
    server.serve_forever()
