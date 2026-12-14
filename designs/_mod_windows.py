"""Windows through the bin's sides and back, so you can see what's inside."""
import cadquery as cq

from _bin_core import BIN_HELP
from _windows import SHAPES, shape_key, wall_windows
from bespoke3d import Param
from bespoke3d.modules import Module


def apply(ctx):
    """Window cut-outs through the side and back walls (flat parts only, clear of the corners)."""
    p = ctx.p
    if p.window <= 0:
        return
    a, c = p.window / 2, p.window * p.window_tall / 2
    tools = wall_windows(shape_key(p.window_shape), p.width, p.depth, p.wall, p.corner, ctx.side_z0 + p.win_band_bottom,
                         p.height - p.win_band_top, a, c, p.bar)
    if not tools:
        raise ValueError("No windows fit: make them smaller, or lower the solid bands")
    ctx.body = ctx.body.cut(cq.Workplane("XY").add(cq.Compound.makeCompound(tools)))


# Hexagons printed best in the window tests. 16 x 35 mm with 8 mm bars and a 24 mm band under the rim: squeeze
# safety 1.7x at 10 kg; 2 rows of windows fit on a 127 mm bin.
MODULE = Module(
    "windows", "Windows", apply, shapes=("Rectangular",), default=1, order=20, help=BIN_HELP["windows"], style=True,
    params=[
        Param("window_shape", "Window shape", "Hexagons", kind="choice", options=SHAPES, help=BIN_HELP["window_shape"],
              easy=True),
        Param("window", "Window width", 16, 6, 40, 1, help=BIN_HELP["window"], easy=True),
        Param("window_tall", "Window height / width (diamonds look best ~1.6)", 2.2, 1, 6, 0.1, "x", help=BIN_HELP["window_tall"]),
        Param("bar", "Bar width between windows", 8, 3, 12, 0.5, help=BIN_HELP["bar"]),
        Param("win_band_top", "Solid band under the rim", 24, 8, 40, 1, help=BIN_HELP["win_band_top"]),
        Param("win_band_bottom", "Solid band above the base", 8, 4, 30, 1, help=BIN_HELP["win_band_bottom"]),
    ],
)
