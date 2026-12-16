"""Lay a several-piece 3MF out over Bambu Studio plates, before opening it.

A plain 3MF can't say which plate a piece goes on, so Bambu Studio's own command line arranges it and writes
a project. A project also carries printer, process and filament settings, so it is made with the presets that are
selected in Bambu Studio now (as saved: changes you haven't saved to a preset aren't included).

Two things the command line's arrange doesn't do are done here, on the project it writes: a piece that asks for a
plate of its own (Piece.own_plate, such as a clear window) is moved onto one, and on a printer whose nozzles each
miss a strip of the bed (the H2D) the pieces and the prime tower are kept where every nozzle reaches, or the project
won't slice ("G-code in unprintable area")."""
import json
import os
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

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
    f, user = _find(kind, name)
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


def arranged_project(src: Path, out: Path, extra: dict | None = None, timeout=60) -> Path:
    """Arrange the pieces of src (a 3MF) over as many plates as they need, as a Bambu Studio project.
    `extra` settings are put on the objects themselves, so the presets stay as they are."""
    sel = selected()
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
    plates = 0
    if own or bed:
        area = json.loads(files["Metadata/project_settings.config"])["printable_area"]
        plates = _plates(files, list(own), area, (bed or {}).get("real", area))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in infos:
            data = files[item.filename]
            if item.filename == "Metadata/project_settings.config":
                s = json.loads(data)
                if bed:
                    s["printable_area"] = bed["real"]
                    # the prime tower, which every nozzle uses, where they all reach (one place a plate: a plate
                    # without one gets the default, x = 15, which one of an H2D's nozzles can't reach)
                    x0 = _area(bed["arranged"])[0]
                    xs, ys = s.get("wipe_tower_x") or ["15"], s.get("wipe_tower_y") or ["220"]
                    s["wipe_tower_x"] = [f"{max(float(xs[min(i, len(xs) - 1)]), x0 + 5):g}" for i in range(plates)]
                    s["wipe_tower_y"] = [ys[min(i, len(ys) - 1)] for i in range(plates)]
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


def _check(project: Path, src: Path) -> None:
    """Every piece must have ended up on a plate."""
    with zipfile.ZipFile(src) as z:
        want = len(re.findall(r"<item ", z.read("3D/3dmodel.model").decode()))
    with zipfile.ZipFile(project) as z:
        got = z.read("Metadata/model_settings.config").decode().count("<model_instance>")
    if got != want:
        raise RuntimeError(f"Bambu Studio placed {got} of {want} pieces")
