"""Lay a several-piece 3MF out over Bambu Studio plates, before opening it.

A plain 3MF can't say which plate a piece goes on, so Bambu Studio's own command line arranges it and writes
a project. A project also carries printer, process and filament settings, so it is made with the presets that are
selected in Bambu Studio now (as saved: changes you haven't saved to a preset aren't included)."""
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
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        def save(kind, name, i=0):
            p = tmp / f"{kind}{i}.json"
            p.write_text(json.dumps(_flat(kind, name)), encoding="utf-8")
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
        _finish(result, out, sel, extra or {})
    return out


def _finish(project: Path, out: Path, sel: dict, extra: dict) -> None:
    """Fill in what the command line leaves out when it doesn't slice: the build plate, the printer's nozzles
    (two on an H2D; without them the project won't slice), a nozzle for each filament (Bambu still chooses
    automatically) and the filament flushing amounts."""
    n = len(sel["filaments"])
    # settings Bambu Studio only has for the whole print, not per object: they go in the project's settings
    whole = {k: v for k, v in extra.items() if k in PRINT_WIDE}
    extra = {k: v for k, v in extra.items() if k not in PRINT_WIDE}
    with zipfile.ZipFile(project) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "Metadata/project_settings.config":
                s = json.loads(data)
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
