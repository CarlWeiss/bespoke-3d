"""Front scoop and grip: a U cut down the bin's front wall, with a rolled bead along its edge to hold."""
from _bin_core import BIN_HELP, scoop_cut
from bespoke3d import Param
from bespoke3d.modules import Module


def apply(ctx):
    p = ctx.p
    if p.front >= p.height - 10:
        raise ValueError("Front wall must be at least 10 mm lower than the bin height")
    ctx.body, ctx.rb = scoop_cut(ctx.body, p)


MODULE = Module(
    "scoop", "Front scoop and grip", apply, shapes=("Rectangular",), default=1, order=10, help=BIN_HELP["scoop"],
    params=[
        # the pull sits under the scoop too, so this shows for either
        Param("front", "Front wall height", 64, 20, 200, 1, needs="scoop | handle", help=BIN_HELP["front"], easy=True),
        Param("grip", "Grip lip diameter (0 = none)", 5, 0, 8, 0.5, help=BIN_HELP["grip"], style=True),
        Param("rim_radius", "Scoop-to-rim curve", 10, 3, 25, 1, help=BIN_HELP["rim_radius"], style=True),
    ],
)
