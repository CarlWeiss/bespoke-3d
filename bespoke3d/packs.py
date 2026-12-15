"""Packs: folders of extra designs that load alongside the core ones.

A pack is a folder in packs/ with a pack.json ({"title", "description", "default"}) and any of:
  designs/   design files, as in the core designs/ (they can use the core's _helpers and add _mod_ features)
  presets/   starting points (<design id>.json, as in the core presets/)
  imports/   ready-made models (an STL plus its .json), opened like an imported model

Packs are switched on and off in Printer setup (setup.json "packs"); "default" says whether a new user has it on.
The personal pack ("Your things") is always on, and it's where the app keeps what you make: saved designs,
collections and imported models. It's left out of git, so your own things never go public by accident."""
import io
import json
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .paths import inside

ROOT = Path(__file__).resolve().parent.parent
PACKS_DIR = ROOT / "packs"
PERSONAL = "personal"


@dataclass
class Pack:
    name: str
    title: str
    description: str
    default: bool
    dir: Path
    added: bool = False          # added from a pack file (so it can be removed)

    @property
    def always(self) -> bool:
        return self.name == PERSONAL

    def to_json(self, on: bool) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description, "on": on,
                "always": self.always, "added": self.added}


def all_packs() -> list[Pack]:
    """Every pack, the personal one first (made if it isn't there: it holds what you save)."""
    (PACKS_DIR / PERSONAL).mkdir(parents=True, exist_ok=True)
    out = []
    for d in sorted(p for p in PACKS_DIR.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))):
        try:
            meta = json.loads((d / "pack.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            meta = {}
        title = meta.get("title") or ("Your things" if d.name == PERSONAL else d.name.replace("_", " ").capitalize())
        out.append(Pack(d.name, str(title), str(meta.get("description", "")), bool(meta.get("default", True)), d,
                        bool(meta.get("added")) and d.name != PERSONAL))
    return sorted(out, key=lambda p: (not p.always, p.title.lower()))


def is_on(pack: Pack, choices: dict) -> bool:
    return pack.always or bool(choices.get(pack.name, pack.default))


def enabled(choices: dict) -> list[Pack]:
    """The packs switched on, given setup.json's {"pack name": on}."""
    return [p for p in all_packs() if is_on(p, choices)]


def personal() -> Path:
    return PACKS_DIR / PERSONAL


# --- sharing: a pack as one .zip file ----------------------------------------------------------------------------
# A pack file holds pack.json and the pack's designs/, presets/ and imports/, as in a pack folder. Export makes one
# from your own designs and models (each design with the assets and _helpers it uses, and its saved settings);
# import checks one and adds it as a pack of its own, switched on. Designs are Python programs that run on this
# computer, so the viewer says so before anything is added: only add packs from people you trust.
MAX_PACK_BYTES = 200 * 1024 * 1024        # the file, and everything in it unzipped
MAX_PACK_FILES = 2000
REMOVED = "_removed"                       # where removed and replaced packs go (left out of the list: "_")
_SAFE_PART = re.compile(r"[\w\-. ()]+")


def _safe(name: str) -> bool:
    """A path inside a pack file that can only land inside the pack, in a place packs use."""
    parts = name.split("/")
    if not all(_SAFE_PART.fullmatch(p) and p not in (".", "..") and not p.startswith(".") for p in parts):
        return False
    if name == "pack.json":
        return True
    top, rest = parts[0], parts[1:]
    if top == "designs":
        return (len(rest) == 1 and rest[0].endswith(".py")) or (len(rest) >= 2 and rest[0] == "assets")
    if top == "presets":
        return len(rest) == 1 and rest[0].endswith(".json")
    if top == "imports":
        return len(rest) == 1 and rest[0].endswith((".stl", ".json"))
    return False


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:40] or "pack"


def _uses(source: str, designs_dir: Path, seen: set) -> list[Path]:
    """The assets and _helpers a design's source uses: "assets" / "name" and imports of _modules beside it."""
    out = []
    for name in re.findall(r"""["']assets["']\s*/\s*["']([^"'/\\]+)["']""", source):
        p = designs_dir / "assets" / name
        if p.exists() and p not in seen:
            seen.add(p)
            out += [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file())
    for name in re.findall(r"^\s*(?:from|import)\s+(_\w+)", source, re.M):
        p = designs_dir / f"{name}.py"
        if p.is_file() and p not in seen:
            seen.add(p)
            out.append(p)
            out += _uses(p.read_text(encoding="utf-8"), designs_dir, seen)
    return out


def export(title: str, description: str, design_files: list[Path], model_files: list[Path]) -> bytes:
    """A pack file of these designs (with what each uses, and their saved settings) and imported models (STLs)."""
    title = title.strip()[:60] or "Shared designs"
    files: dict[str, Path] = {}
    seen: set = set()
    for f in design_files:
        dd = f.parent
        files[f"designs/{f.name}"] = f
        for u in _uses(f.read_text(encoding="utf-8"), dd, seen):
            files["designs/" + u.relative_to(dd).as_posix()] = u
        preset = dd.parent / "presets" / f"{f.stem}.json"
        if preset.is_file():
            files[f"presets/{preset.name}"] = preset
    for f in model_files:
        for g in (f, f.with_suffix(".json")):
            if g.is_file():
                files[f"imports/{g.name}"] = g
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pack.json", json.dumps({"title": title, "description": description.strip()[:300],
                                            "default": True, "made": time.strftime("%Y-%m-%d")}, indent=2))
        for name, f in sorted(files.items()):
            z.write(f, name)
    return buf.getvalue()


def _open(data: bytes) -> tuple[zipfile.ZipFile, dict]:
    """The pack file, checked: every path safe, not too big, with a pack.json."""
    if len(data) > MAX_PACK_BYTES:
        raise ValueError(f"This file is too big: the limit is {MAX_PACK_BYTES // 1024 // 1024} MB")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("This isn't a pack file (a .zip made with Share designs)")
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > MAX_PACK_FILES or sum(i.file_size for i in infos) > MAX_PACK_BYTES:
        raise ValueError("This pack is too big")
    bad = [i.filename for i in infos if not _safe(i.filename)]
    if bad:
        raise ValueError(f"This pack has files that don't belong in one: {', '.join(bad[:3])}")
    try:
        meta = json.loads(z.read("pack.json"))
        assert isinstance(meta, dict)
    except (KeyError, ValueError, AssertionError):
        raise ValueError("This isn't a pack file: it has no pack.json")
    return z, meta


def _installed_name(title: str) -> tuple[str, bool]:
    """The folder an added pack goes in, and whether it replaces an added pack of that name. (Never the personal
    pack or one that comes with the app: those get a new name.)"""
    base = slug(title)
    name, n = base, 1
    while (PACKS_DIR / name).exists():
        try:
            if json.loads((PACKS_DIR / name / "pack.json").read_text(encoding="utf-8")).get("added") and name != PERSONAL:
                return name, True
        except (FileNotFoundError, ValueError):
            pass
        n += 1
        name = f"{base}_{n}"
    return name, False


def inspect(data: bytes) -> dict:
    """What a pack file holds, before it's added: its designs (programs that will run), models and settings."""
    z, meta = _open(data)
    names = [i.filename for i in z.infolist() if not i.is_dir()]
    title = str(meta.get("title") or "Shared designs")[:60]
    name, replaces = _installed_name(title)
    return {"title": title, "description": str(meta.get("description", ""))[:300], "made": meta.get("made"),
            "name": name, "replaces": replaces,
            "designs": sorted(n[8:-3] for n in names if re.fullmatch(r"designs/[^/]+\.py", n) and not n[8:].startswith("_")),
            "helpers": sorted(n[8:] for n in names if re.fullmatch(r"designs/_[^/]+\.py", n)),
            "models": sorted(n[8:-4] for n in names if n.startswith("imports/") and n.endswith(".stl")),
            "settings": sorted(n[8:-5] for n in names if n.startswith("presets/")),
            "assets": sum(n.startswith("designs/assets/") for n in names)}


def install(data: bytes) -> dict:
    """Add a pack file as a pack (replacing an added pack of the same name: the old one goes to packs/_removed)."""
    z, meta = _open(data)
    info = inspect(data)
    name = info["name"]
    stage = PACKS_DIR / f"_adding_{name}_{int(time.time())}"
    stage.mkdir(parents=True)
    try:
        for i in z.infolist():
            if not i.is_dir():
                out = inside(stage, i.filename)     # (each name is checked by _open too)
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(i))
        (stage / "pack.json").write_text(json.dumps({**meta, "title": info["title"], "added": time.strftime("%Y-%m-%d %H:%M")},
                                                    indent=2), encoding="utf-8")
        (stage / ".gitignore").write_text("*\n", encoding="utf-8")    # someone else's things: left out of git, like yours
        if info["replaces"]:
            _put_away(name)
        stage.rename(PACKS_DIR / name)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return info


def _put_away(name: str) -> None:
    (PACKS_DIR / REMOVED).mkdir(exist_ok=True)
    (PACKS_DIR / REMOVED / ".gitignore").write_text("*\n", encoding="utf-8")
    inside(PACKS_DIR, name).rename(inside(PACKS_DIR, REMOVED, f"{name}_{time.strftime('%Y%m%d_%H%M%S')}"))


def remove(name: str) -> None:
    """Take an added pack away (to packs/_removed, so it can be put back by hand). Only packs added from a file."""
    p = next((p for p in all_packs() if p.name == name), None)
    if p is None or not p.added:
        raise ValueError("Only packs you've added from a file can be removed")
    _put_away(name)
