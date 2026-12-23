"""Label holder: slide-in rails for an 80 x 22 mm label (the Container label design), on the front pull if there is
one, otherwise on the front wall. Its size never changes, so every label fits every bin."""
from _bin_core import BIN_HELP, label_box, label_holder, too_narrow
from _label_spec import LABEL_W, RAIL_W, label_rails
from bespoke3d.modules import Module

PULL_LABEL_FRONT = LABEL_W + 2 * RAIL_W     # flat front the label on the pull needs


def reserve(ctx):
    return [] if ctx.p.handle else [label_box(ctx.side_z0)]


def apply(ctx):
    p = ctx.p
    if ctx.label_at:                              # on the pull's face
        y, z, hw = ctx.label_at
        if hw < PULL_LABEL_FRONT:
            if p.width - 2 * p.corner >= PULL_LABEL_FRONT:
                raise ValueError(f"Pull is too narrow for the label: make it at least {PULL_LABEL_FRONT:g} mm wide")
            raise too_narrow(p, PULL_LABEL_FRONT, "the label on the pull")
        ctx.body = ctx.body.union(label_rails(y, z))
    else:
        ctx.body = ctx.body.union(label_holder(p, ctx.side_z0, ctx.rb))


MODULE = Module("label", "Label holder", apply, shapes=("Rectangular",), default=1, order=50, help=BIN_HELP["label"],
                reserve=reserve)
