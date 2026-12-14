"""Packs: folders of extra designs that load alongside the core ones.

A pack is a folder in packs/ with a pack.json ({"title", "description", "default"}) and any of:
  designs/   design files, as in the core designs/ (they can use the core's _helpers and add _mod_ features)
  presets/   starting points (<design id>.json, as in the core presets/)
  imports/   ready-made models (an STL plus its .json), opened like an imported model

Packs are switched on and off in Printer setup (setup.json "packs"); "default" says whether a new user has it on.
The personal pack ("Your things") is always on, and it's where the app keeps what you make: saved designs,
collections and imported models. It's left out of git, so your own things never go public by accident."""
import json
from dataclasses import dataclass
from pathlib import Path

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

    @property
    def always(self) -> bool:
        return self.name == PERSONAL

    def to_json(self, on: bool) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description, "on": on,
                "always": self.always}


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
        out.append(Pack(d.name, str(title), str(meta.get("description", "")), bool(meta.get("default", True)), d))
    return sorted(out, key=lambda p: (not p.always, p.title.lower()))


def is_on(pack: Pack, choices: dict) -> bool:
    return pack.always or bool(choices.get(pack.name, pack.default))


def enabled(choices: dict) -> list[Pack]:
    """The packs switched on, given setup.json's {"pack name": on}."""
    return [p for p in all_packs() if is_on(p, choices)]


def personal() -> Path:
    return PACKS_DIR / PERSONAL
