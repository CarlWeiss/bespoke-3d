"""Modules: the optional features a family design is put together from.

A family design (designs/container.py is the first) has a body, picked by its "shape" setting, and modules. A
module is an on/off switch with its own settings. It changes the body (cuts grooves, adds a label holder) or adds
a piece (a drip saucer). Each module is one file, designs/_mod_<name>.py, holding

    MODULE = Module("grooves", "Grooves", apply=apply, shapes=("Round", "Rectangular"), params=[...])

The family picks up every such file, so a new feature is a new file. A module's settings only show while its
switch is on and the body is one of its shapes: that's added to each setting's `needs` here.

What a module gets is a context, ctx: ctx.p (the settings), ctx.shape (the body's shape) and ctx.body (the solid so
far, which it replaces with its result), plus whatever the body and the modules before it left there (see
designs/container.py). Modules run in `order`, lowest first.

In Easy mode the viewer shows each module as a feature to add or remove, with only its settings marked easy=True.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass, field, replace
from typing import Callable

from . import DESIGN_DIRS, Param


def need_met(expr: str, p) -> bool:
    """Whether settings p meet a `needs` expression ("a & !b | shape=Round"), as the viewer reads it."""
    if not expr:
        return True
    for alt in expr.split("|"):
        ok = True
        for t in alt.split("&"):
            t = t.strip()
            if "=" in t:
                k, v = t.split("=", 1)
                ok = ok and str(getattr(p, k.strip())) == v.strip()
            elif t.startswith("!"):
                ok = ok and not getattr(p, t[1:].strip())
            else:
                ok = ok and bool(getattr(p, t))
        if ok:
            return True
    return False


def both(*exprs: str) -> str:
    """`needs` expressions joined with "and". The viewer has no brackets, so the "or"s are multiplied out."""
    alts = [""]
    for e in exprs:
        if e:
            alts = [" & ".join(x for x in (a, b.strip()) if x) for a in alts for b in e.split("|")]
    return " | ".join(alts)


@dataclass
class Module:
    key: str                            # its on/off switch's setting
    label: str                          # the switch's label in the viewer
    apply: Callable                     # fn(ctx): does its work on ctx.body
    shapes: tuple = ()                  # the body shapes it works on (empty: all)
    params: list = field(default_factory=list)  # its own settings. A setting whose needs names the switch is
                                        # taken as it is (e.g. "scoop | handle"); any other only shows with it
    default: int = 0                    # on or off to start with
    order: int = 50                     # when it runs: lowest first
    help: str = ""
    requires: str = ""                  # when it's offered at all, beyond its shapes, e.g. "!windows"
    reserve: Callable | None = None     # fn(ctx) -> [(x0, x1, z0, z1)]: front-wall areas to leave plain, asked of
                                        # every module that's on before any of them runs
    adjust: Callable | None = None      # fn(p) -> notes: settings it has to change (e.g. it needs a closed bottom)
    slicer: Callable | None = None      # fn(p) -> Bambu settings for the model
    style: bool = False                 # a look (grooves, windows): its switch and settings are shared by a collection

    def offered(self, shapes: list) -> str:
        """When its switch shows, as a `needs` expression."""
        only = "" if not self.shapes or set(shapes) <= set(self.shapes) else " | ".join(f"shape={s}" for s in self.shapes)
        return both(only, self.requires)

    def settings(self, shapes: list) -> list:
        """Its switch, then its settings, each with the `needs` that hides it when it doesn't apply."""
        where = self.offered(shapes)
        out = [Param(self.key, self.label, self.default, kind="toggle", unit="", help=self.help, needs=where,
                     module=self.key, style=self.style)]
        for q in self.params:
            own = q.needs
            if self.key in re.findall(r"\w+", own):
                out.append(replace(q, needs=both(where, own), module=self.key, style=q.style or self.style))
            else:
                out.append(replace(q, needs=both(where, self.key, own), module=self.key, style=q.style or self.style))
        return out

    def on(self, p, shape: str) -> bool:
        return bool(getattr(p, self.key)) and (not self.shapes or shape in self.shapes) and need_met(self.requires, p)


def load_modules(prefix: str = "_mod_") -> list:
    """Every designs/<prefix>*.py's MODULE (the core's and the switched-on packs'), in the order they run."""
    found = [importlib.import_module(path.stem).MODULE for d in DESIGN_DIRS for path in sorted(d.glob(f"{prefix}*.py"))]
    return sorted(found, key=lambda m: m.order)
