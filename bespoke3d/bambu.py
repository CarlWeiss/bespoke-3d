"""Lay a several-piece 3MF out over Bambu Studio plates, before opening it.

A plain 3MF can't say which plate a piece goes on, so Bambu Studio's own command line arranges it and writes
a project. A project also carries printer, process and filament settings, so it is made with the presets that are
selected in Bambu Studio now (as saved: changes you haven't saved to a preset aren't included).

Two things the command line's arrange doesn't do are done here, on the project it writes: a piece that asks for a
plate of its own (Piece.own_plate, such as a part in clear filament) is moved onto one, and on a printer whose nozzles each
miss a strip of the bed (the H2D) the pieces and the prime tower are kept where every nozzle reaches, or the project
won't slice ("G-code in unprintable area")."""
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np

EXE = Path(r"C:\Program Files\Bambu Studio\bambu-studio.exe")
BUNDLED = EXE.parent / "resources" / "profiles" / "BBL"
# Bambu Studio's numbers for the build plate types
BED_TYPES = {1: "Cool Plate", 2: "Engineering Plate", 3: "High Temp Plate", 4: "Textured PEI Plate", 5: "Supertack Plate"}
DATA = Path(os.environ.get("APPDATA", "")) / "BambuStudio"
PRINT_WIDE = {"spiral_mode"}       # no per-object setting for these: set for the whole project


def selected() -> dict:
    """Names of the presets selected in Bambu Studio, and the filament colours and build plate (nothing else is used)."""
    text = (DATA / "BambuStudio.conf").read_text(encoding="utf-8")
    conf = json.loads(text[:text.rindex("}") + 1])
    p = conf["presets"]
    return {"machine": p["machine"], "process": p["process"], "filaments": list(p["filaments"]),
            "colors": [c for c in p.get("filament_colors", "").split(",") if c],
            "flush": [str(float(x)) for x in p.get("flush_volumes_matrix", "").split("|") if x],
            "bed": BED_TYPES.get(int(conf.get("app", {}).get("curr_bed_type") or 0))}


def _find(kind: str, name: str) -> tuple[Path, bool]:
    """(file, is a user preset)."""
    for f in (BUNDLED / kind / f"{name}.json", DATA / "system" / "BBL" / kind / f"{name}.json"):
        if f.exists():
            return f, False
    near = {name, name.replace("/", " "), name.replace("/", "-")}      # "PLA/PETG" is in a file called "PLA-PETG"
    for root in (BUNDLED, DATA / "system" / "BBL"):           # other makers' presets are in subfolders
        f = next((q for q in (root / kind).rglob("*.json") if q.stem in near), None)
        if f:
            return f, False
    for f in (DATA / "user").glob(f"*/{kind}/**/{name}.json"):
        return f, True
    raise FileNotFoundError(f"Bambu preset not found: {name}")


def _flat(kind: str, name: str) -> dict:
    """A preset with everything it inherits filled in."""
    try:
        f, user = _find(kind, name)
    except FileNotFoundError:
        # one that came with a project, "My PLA(box.3mf)", is only in that project: use the preset it's a copy of
        near = [name[:i].rstrip() for i, c in enumerate(name) if c == "("] if name.endswith(".3mf)") else []
        for original in reversed(near):
            try:
                return _flat(kind, original)
            except FileNotFoundError:
                pass
        raise
    d = json.loads(f.read_text(encoding="utf-8"))
    out = _flat(kind, d["inherits"]) if d.get("inherits") else {}
    for inc in d.get("include", []):
        out.update(_flat(kind, inc))
    parent = d.get("inherits", "")
    out.update({k: v for k, v in d.items() if k != "include"})
    out.update(name=name, type=kind)
    out["from"] = "User" if user else "system"
    if user:
        out["inherits"] = parent
    else:
        out.pop("inherits", None)
    return out


def arranged_project(src: Path, out: Path, extra: dict | None = None, timeout=60, sel: dict | None = None) -> Path:
    """Arrange the pieces of src (a 3MF) over as many plates as they need, as a Bambu Studio project.
    `extra` settings are put on the objects themselves, so the presets stay as they are.
    `sel`: the presets to use (default: the ones selected in Bambu Studio)."""
    sel = sel or selected()
    with zipfile.ZipFile(src) as z:       # pieces that print on a plate of their own (pieces.write_3mf)
        own = json.loads(z.read("Metadata/bespoke.json"))["own_plate"] if "Metadata/bespoke.json" in z.namelist() else []
    bed = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        def save(kind, name, i=0):
            s = _flat(kind, name)
            if kind == "machine" and _shared_area(s):
                # arranged where every nozzle reaches (an H2D's nozzles each miss a strip at one side, and the
                # command line's arrange doesn't know): the real bed goes back in the project after
                bed.update(real=s["printable_area"], arranged=_shared_area(s))
                s["printable_area"] = bed["arranged"]
            p = tmp / f"{kind}{i}.json"
            p.write_text(json.dumps(s), encoding="utf-8")
            return str(p)
        result = tmp / "out.3mf"
        cmd = [str(EXE), "--load-settings", f"{save('machine', sel['machine'])};{save('process', sel['process'])}",
               "--load-filaments", ";".join(save("filament", n, i) for i, n in enumerate(sel["filaments"])),
               "--arrange", "1", "--ensure-on-bed", "--export-3mf", str(result), str(src)]
        if len(sel["colors"]) == len(sel["filaments"]):
            cmd[1:1] = ["--filament-colour", ";".join(sel["colors"])]
        r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode or not result.exists():
            raise RuntimeError(f"Bambu Studio couldn't arrange the pieces (exit {r.returncode}) {(r.stdout + r.stderr)[-300:]}")
        _check(result, src)
        _finish(result, out, sel, extra or {}, own, bed)
    return out


# Bambu Studio lays a project's plates out in a grid, columns first, a fifth of a plate apart (its
# LOGICAL_PART_PLATE_GAP); a piece's position in the project is on that grid.
PLATE_GAP = 0.2


def _area(points: list) -> tuple:
    """(x0, y0, x1, y1) of a printable_area: ["0x0", "350x0", ...]."""
    xy = [tuple(map(float, p.split("x"))) for p in points]
    return min(x for x, _ in xy), min(y for _, y in xy), max(x for x, _ in xy), max(y for _, y in xy)


def _shared_area(machine: dict) -> list | None:
    """The part of the bed every nozzle reaches, as a printable_area (None: one nozzle, or each reaches it all)."""
    each = machine.get("extruder_printable_area") or []
    if len(each) < 2:
        return None
    boxes = [_area(a.split(",")) for a in each]
    x0, y0 = max(b[0] for b in boxes), max(b[1] for b in boxes)
    x1, y1 = min(b[2] for b in boxes), min(b[3] for b in boxes)
    if (x0, y0, x1, y1) == _area(machine["printable_area"]):
        return None
    return [f"{x0:g}x{y0:g}", f"{x1:g}x{y0:g}", f"{x1:g}x{y1:g}", f"{x0:g}x{y1:g}"]


def _grid(n: int, area: list) -> list:
    """Where each of n plates starts in a project, for a bed with this printable_area (Bambu Studio's own layout)."""
    x0, y0, x1, y1 = _area(area)
    r = round(n ** 0.5)
    cols = r + 1 if n ** 0.5 > r else r
    return [((i % cols) * (x1 - x0) * (1 + PLATE_GAP), -(i // cols) * (y1 - y0) * (1 + PLATE_GAP)) for i in range(n)]


def _plates(files: dict, own: list, arranged: list, real: list) -> int:
    """Lay the project's plates out again: each piece named in `own` that shares a plate goes on a new plate of its
    own (where it was on its old plate), and every piece moves with its plate from the grid it was arranged on to the
    real bed's. Returns how many plates there are."""
    ms = files["Metadata/model_settings.config"].decode()
    names = dict(re.findall(r'<object id="(\d+)">\s*<metadata key="name" value="([^"]*)"', ms))
    blocks = re.findall(r"[ \t]*<plate>.*?</plate>\n?", ms, re.S)
    inst = lambda b: re.findall(r"[ \t]*<model_instance>.*?</model_instance>\n?", b, re.S)
    oid = lambda i: re.search(r'key="object_id" value="(\d+)"', i)[1]
    plates = [inst(b) for b in blocks]               # each plate's pieces
    was = {oid(i): n for n, p in enumerate(plates) for i in p}
    for n in range(len(blocks)):
        for i in list(plates[n]):
            if names.get(oid(i)) in own and len(plates[n]) > 1:
                plates[n].remove(i)
                plates.append([i])
    now = {oid(i): n for n, p in enumerate(plates) for i in p}
    old, new = _grid(len(blocks), arranged), _grid(len(plates), real)

    def move(m):
        if m[1] not in was:
            return m[0]
        t = m[2].split()
        (ox, oy), (nx, ny) = old[was[m[1]]], new[now[m[1]]]
        t[9], t[10] = f"{float(t[9]) - ox + nx:g}", f"{float(t[10]) - oy + ny:g}"
        return m[0].replace(m[2], " ".join(t))
    model = files["3D/3dmodel.model"].decode()
    files["3D/3dmodel.model"] = re.sub(r'<item objectid="(\d+)"[^>]*transform="([^"]+)"', move, model).encode()
    # the plates, numbered from 1; a new one has no pictures yet (Bambu Studio makes them when it slices)
    template = blocks[0]
    out = []
    for n, p in enumerate(plates):
        b = blocks[n] if n < len(blocks) else re.sub(r'(key="(?:thumbnail_file|thumbnail_no_light_file|top_file|'
                                                     r'pick_file)" value=")[^"]*', r"\1", template)
        b = re.sub(r'(key="plater_id" value=")\d+', rf"\g<1>{n + 1}", b)
        out.append(re.sub(r"[ \t]*<model_instance>.*</model_instance>\n?", lambda _: "".join(p), b, flags=re.S))
    start = ms.index(blocks[0])
    end = ms.index(blocks[-1]) + len(blocks[-1])
    files["Metadata/model_settings.config"] = (ms[:start] + "".join(out) + ms[end:]).encode()
    if "Metadata/filament_sequence.json" in files:
        seq = json.loads(files["Metadata/filament_sequence.json"])
        empty = {"nozzle_sequence": [], "optimal_assignment": [], "sequence": []}
        files["Metadata/filament_sequence.json"] = json.dumps(
            {f"plate_{n + 1}": seq.get(f"plate_{n + 1}", empty) for n in range(len(plates))}).encode()
    return len(plates)


def _finish(project: Path, out: Path, sel: dict, extra: dict, own: list = (), bed: dict | None = None) -> None:
    """Fill in what the command line leaves out when it doesn't slice: the build plate, the printer's nozzles
    (two on an H2D; without them the project won't slice), a nozzle for each filament (Bambu still chooses
    automatically) and the filament flushing amounts. Then the pieces that print on a plate of their own (`own`) get
    one, and a project arranged on part of the bed (`bed`: see arranged_project) gets the real bed back, with the
    prime tower where every nozzle reaches it."""
    n = len(sel["filaments"])
    # settings Bambu Studio only has for the whole print, not per object: they go in the project's settings
    whole = {k: v for k, v in extra.items() if k in PRINT_WIDE}
    extra = {k: v for k, v in extra.items() if k not in PRINT_WIDE}
    with zipfile.ZipFile(project) as src:
        infos = src.infolist()
        files = {i.filename: src.read(i.filename) for i in infos}
    ps = json.loads(files["Metadata/project_settings.config"])
    real = (bed or {}).get("real", ps["printable_area"])
    if own or bed:
        _plates(files, list(own), ps["printable_area"], real)
    # the prime tower, which the command line's arrange doesn't keep clear of: one place a plate, clear of its pieces
    # (and where every nozzle reaches)
    towers = _towers(files, ps, real, (bed or {}).get("arranged", real))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in infos:
            data = files[item.filename]
            if item.filename == "Metadata/project_settings.config":
                s = json.loads(data)
                if bed:
                    s["printable_area"] = bed["real"]
                if towers:
                    s["wipe_tower_x"] = [f"{x:g}" for x, _ in towers]
                    s["wipe_tower_y"] = [f"{y:g}" for _, y in towers]
                if sel["bed"]:
                    s["curr_bed_type"] = sel["bed"]
                s.update(whole)
                for k in ("filament_map", "filament_map_2", "filament_volume_map", "filament_nozzle_map"):
                    if isinstance(s.get(k), list) and len(s[k]) == 1:
                        s[k] = s[k] * n
                noz = s.get("nozzle_diameter") or ["0.4"]
                if len(s.get("extruder_nozzle_diameter") or []) != len(noz):
                    kinds = (s.get("default_nozzle_volume_type") or ["Standard"]) * len(noz)
                    s["extruder_nozzle_count"] = ["1"] * len(noz)
                    s["extruder_nozzle_diameter"] = list(noz)
                    s["extruder_nozzle_slot"] = [str(i) for i in range(len(noz))]
                    s["extruder_nozzle_volume_type"] = kinds[:len(noz)]
                    s["extruder_nozzle_stats"] = s["extruder_nozzle_stats_new"] = [f"{k}#1" for k in kinds[:len(noz)]]
                if len(sel["flush"]) == n * n * len(noz):
                    s["flush_volumes_matrix"] = sel["flush"]
                data = json.dumps(s, indent=4).encode()
            elif item.filename == "Metadata/model_settings.config":
                data = re.sub(r'(key="filament_(?:volume_)?maps" value=")(\d+)(")',
                              lambda m: m[1] + " ".join([m[2]] * n) + m[3], data.decode()).encode()
                if extra:
                    keys = "".join(f'\n    <metadata key="{k}" value="{v}"/>' for k, v in extra.items())
                    data = re.sub(r'<object id="[^"]*">', lambda m: m[0] + keys, data.decode()).encode()
            dst.writestr(item.filename, data)


# The prime tower's room: a square of prime_tower_width, at most TOWER_MAX (Bambu Studio sizes the tower itself, and
# the setting can be far more: 60 on an H2D, whose towers come out under 30), its brim, and TOWER_CLEAR from the pieces
TOWER_MAX, TOWER_CLEAR = 40, 5


def _footprints(files: dict, area: list) -> list:
    """Each plate's pieces as (x0, y0, x1, y1) boxes, on that plate."""
    meshes, comps = {}, {}
    attr = lambda tag, k: (re.search(rf'\b{k}="([^"]*)"', tag) or [None, None])[1]
    for name, data in files.items():
        if not (name.startswith("3D/") and name.endswith(".model")):
            continue
        for tag, body in re.findall(r"(<object [^>]*>)(.*?)</object>", data.decode(), re.S):
            key = ("/" + name, attr(tag, "id"))
            v = re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', body)
            if v:
                meshes[key] = np.array(v, float)
            comps[key] = [((attr(c, "p:path") or key[0]), attr(c, "objectid"), attr(c, "transform"))
                          for c in re.findall(r"<component [^>]*>", body)]

    def points(key, t):
        m = np.array([float(x) for x in t.split()]) if t else np.array([1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0.])
        own = [meshes[key]] if key in meshes else []
        p = np.vstack(own + [points((path, oid), ct) for path, oid, ct in comps.get(key, [])] or [np.zeros((0, 3))])
        return p @ m[:9].reshape(3, 3) + m[9:]
    ms = files["Metadata/model_settings.config"].decode()
    plates = [re.findall(r'key="object_id" value="(\d+)"', b) for b in re.findall(r"<plate>.*?</plate>", ms, re.S)]
    origin = _grid(len(plates), area)
    model = files["3D/3dmodel.model"].decode()
    where = {o: n for n, p in enumerate(plates) for o in p}
    out = [[] for _ in plates]
    for tag in re.findall(r"<item [^>]*>", model):
        o = attr(tag, "objectid")
        p = points(("/3D/3dmodel.model", o), attr(tag, "transform"))
        if o in where and len(p):
            (ox, oy), n = origin[where[o]], where[o]
            out[n].append((p[:, 0].min() - ox, p[:, 1].min() - oy, p[:, 0].max() - ox, p[:, 1].max() - oy))
    return out


def _towers(files: dict, s: dict, area: list, reach: list) -> list:
    """Where each plate's prime tower goes (its corner, as wipe_tower_x and _y): where the preset puts it if that's
    clear of the pieces, the printer's no-print corner (bed_exclude_area) and the edges of `reach`, or else the
    nearest place that is. (A plate with no clear place keeps the preset's: Bambu Studio then says so when it
    slices, and the tower can be dragged.)"""
    plates = _footprints(files, area)
    side = min(float(s.get("prime_tower_width") or 35), TOWER_MAX)
    brim = max(float(s.get("prime_tower_brim_width") or 3), 3)          # -1: chosen by Bambu Studio
    xs, ys = s.get("wipe_tower_x") or ["15"], s.get("wipe_tower_y") or ["220"]
    no_print = [_area(s["bed_exclude_area"])] if len(s.get("bed_exclude_area") or []) >= 3 else []
    x0, y0, x1, y1 = _area(reach)
    lo_x, lo_y, hi_x, hi_y = x0 + brim, y0 + brim, x1 - side - brim, y1 - side - brim
    hit = lambda a, b, gap: a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap
    out = []
    for n, pieces in enumerate(plates):
        want = (float(xs[min(n, len(xs) - 1)]), float(ys[min(n, len(ys) - 1)]))
        want = (min(max(want[0], lo_x), hi_x), min(max(want[1], lo_y), hi_y))

        def clear(x, y):
            t = (x - brim, y - brim, x + side + brim, y + side + brim)
            return not any(hit(t, p, TOWER_CLEAR) for p in pieces) and not any(hit(t, e, 1) for e in no_print)
        spots = [(x, y) for x in np.arange(lo_x, hi_x + 0.01, 2.5) for y in np.arange(lo_y, hi_y + 0.01, 2.5)]
        best = want if clear(*want) else min((p for p in spots if clear(*p)), default=want,
                                             key=lambda p: (p[0] - want[0]) ** 2 + (p[1] - want[1]) ** 2)
        out.append((round(float(best[0]), 1), round(float(best[1]), 1)))
    return out


def _with_material(sel: dict, material: str) -> tuple[dict, bool]:
    """sel with a filament of this material ("PETG") first, as the one pieces print in unless they ask for another;
    and whether there is one (if not, sel is as it was)."""
    def kind(n):
        try:
            return str((_flat("filament", n).get("filament_type") or [""])[0]).upper()
        except FileNotFoundError:            # a preset that was deleted or renamed: its material is unknown
            return ""
    kinds = [kind(n) for n in sel["filaments"]]
    i = next((i for i, k in enumerate(kinds) if k == material.upper()), None)
    if i is None:
        return sel, False
    if i == 0:
        return sel, True
    first = lambda v: [v[i], *v[:i], *v[i + 1:]] if len(v) == len(kinds) else v
    # (the flushing amounts go by the old order: left out, Bambu Studio uses its own)
    return {**sel, "filaments": first(sel["filaments"]), "colors": first(sel["colors"]), "flush": []}, True


def slice_model(src: Path, extra: dict | None = None, material: str = "", timeout=600) -> dict:
    """Slice src (an STL or 3MF) with the presets selected in Bambu Studio now, without opening it, and return what it
    says: {"seconds", "grams", "plates", "machine", "process", "filament", "nozzle", "material_found"}. `material`
    picks which of the selected filaments to print in, if one is that material."""
    sel, found = _with_material(selected(), material) if material else (selected(), True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "sliced.3mf"
        if src.suffix == ".3mf":       # as it opens in Bambu Studio: laid out over plates, with its own settings
            cmd = [str(arranged_project(src, tmp / "project.3mf", extra, sel=sel))]
        else:
            files = {}
            for kind, name, more in (("machine", sel["machine"], {}), ("process", sel["process"], extra or {}),
                                     ("filament", sel["filaments"][0], {})):
                files[kind] = tmp / f"{kind}.json"
                files[kind].write_text(json.dumps({**_flat(kind, name), **more}), encoding="utf-8")
            cmd = ["--load-settings", f"{files['machine']};{files['process']}", "--load-filaments", str(files["filament"]),
                   *(["--curr-bed-type", sel["bed"]] if sel["bed"] else []), "--arrange", "1", "--ensure-on-bed", str(src)]
        r = subprocess.run([str(EXE), "--slice", "0", "--export-3mf", str(out), *cmd], cwd=tmp, capture_output=True,
                           text=True, errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode or not out.exists():
            raise RuntimeError(f"Bambu Studio couldn't slice it: {_why(tmp, r)}")
        with zipfile.ZipFile(out) as z:
            info = z.read("Metadata/slice_info.config").decode()
    plates = re.findall(r"<plate>.*?</plate>", info, re.S)
    total = lambda key: sum(float(v) for p in plates for v in re.findall(rf'key="{key}" value="([\d.]+)"', p))
    if not total("prediction"):
        raise RuntimeError("Bambu Studio sliced it but gave no time")
    nozzle = (_flat("machine", sel["machine"]).get("nozzle_diameter") or ["0"])[0]
    return {"seconds": round(total("prediction")), "grams": round(total("weight"), 1), "plates": len(plates),
            "machine": sel["machine"], "process": sel["process"], "filament": sel["filaments"][0],
            "nozzle": float(nozzle), "material_found": found}


def _why(folder: Path, r) -> str:
    """What the command line says went wrong (it writes it to result.json)."""
    try:
        why = json.loads((folder / "result.json").read_text(encoding="utf-8")).get("error_string", "")
    except (OSError, ValueError):
        why = ""
    return why or (r.stdout + r.stderr).strip()[-300:] or f"exit {r.returncode}"


def _check(project: Path, src: Path) -> None:
    """Every piece must have ended up on a plate."""
    with zipfile.ZipFile(src) as z:
        want = len(re.findall(r"<item ", z.read("3D/3dmodel.model").decode()))
    with zipfile.ZipFile(project) as z:
        got = z.read("Metadata/model_settings.config").decode().count("<model_instance>")
    if got != want:
        raise RuntimeError(f"Bambu Studio placed {got} of {want} pieces")
