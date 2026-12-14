"""2 1/2" vacuum hose connectors for a plain ringed hose (cut end, no cuff), one for each end of it:
- Vacuum end: male, pushes into the shop vac's hose inlet like the hose's own cuff.
- Tool end: female, wands and accessories push into it.

The hose end works like a cable gland: the hose pushes into a socket split into fingers, with rings inside that
sit in the hose's grooves. A locking collar screws onto the thread below the fingers; its tapered inside squeezes
the fingers onto the hose as it tightens, so the hose can't pull out."""
import math

import cadquery as cq

from bespoke3d import Param, design, lines
from bespoke3d.pieces import Piece

TAPER = 2.5            # how much narrower the fingers are at their tips than at their roots (radius, mm)
SCREW_PITCH, SCREW_DEPTH = 4.0, 1.5


def _thread(r, depth, pitch, z0, length, phase=None):
    """A spiral rib with 45 degree sides (prints without supports) on a round surface of radius r, from z0 for
    length. depth > 0 stands out from a core; depth < 0 stands in from a bore. phase: a height where the rib's
    middle crosses +X, so two threads can be made to mesh. The rib grows out of the wall at 45 degrees at its
    bottom end, as a cut flat across there would leave its first turn overhanging with nothing under it."""
    sink = -0.3 if depth > 0 else 0.3                 # root buried in the wall, so the union is solid
    phase = z0 if phase is None else phase
    start = phase + (math.floor((z0 - phase) / pitch) - 1) * pitch      # start and end past the band, then trim
    helix = cq.Wire.makeHelix(pitch, length + 3 * pitch, r + sink, center=cq.Vector(0, 0, start))
    half = min(abs(depth), pitch * 0.45)              # half the rib's width at its root
    tri = cq.Workplane("XZ").polyline([(r + sink, start - half), (r + depth, start), (r + sink, start + half)]).close()
    rib = tri.sweep(cq.Workplane("XY").add(helix), isFrenet=True)
    # the band the rib is trimmed to: its edge on the rib's side starts at the wall and slopes out (or in) at 45
    # degrees, so the rib's start is a 45 degree ramp, not a flat underside
    s, ramp = (1 if depth > 0 else -1), abs(depth) + 1
    band = _revolve([(r - 2 * s, z0), (r, z0), (r + s * ramp, z0 + ramp),
                     (r + s * ramp, z0 + length), (r - 2 * s, z0 + length)])
    return rib.intersect(band)


def _revolve(pts):
    clean = []
    for q in pts:                                     # one rib ends where the next starts
        if not clean or math.dist(q, clean[-1]) > 1e-6:
            clean.append(q)
    if math.dist(clean[0], clean[-1]) < 1e-6:
        clean.pop()
    return cq.Workplane("XZ").polyline(clean).close().revolve(360, (0, 0, 0), (0, 1, 0))


LABEL_DEPTH = 0.6


def _label(text, r, z_mid, size):
    """Letters to cut into a cylinder of radius r, centred at height z_mid, bent round it one by one so they
    stay the same depth; twice, on opposite sides."""
    if size < 3:
        raise ValueError("The flange is too short for a label: make it at least 5 mm tall, or clear the label")
    gap, space = size * 0.12, size * 0.35
    glyphs = []
    for ch in text:
        if ch == " ":
            glyphs.append((None, space))
            continue
        g = cq.Workplane("XY").text(ch, size, LABEL_DEPTH + 1, kind="bold", halign="center", valign="center").val()
        glyphs.append((g, g.BoundingBox().xlen))
    total = sum(w for _, w in glyphs) + gap * (len(glyphs) - 1)
    if total > math.pi * r * 0.9:
        raise ValueError("The label is too long to fit twice round the flange: shorten it")
    out, s = [], -total / 2
    for g, w in glyphs:
        if g is not None:
            bb = g.BoundingBox()
            # flat, facing out along -Y (reads left to right from outside), then round the axis to its place
            g = (g.translate(cq.Vector(-(bb.xmin + bb.xmax) / 2, -(bb.ymin + bb.ymax) / 2, 0))
                 .rotate(cq.Vector(), cq.Vector(1, 0, 0), 90)
                 .translate(cq.Vector(0, -(r - LABEL_DEPTH), z_mid)))
            ang = math.degrees((s + w / 2) / r)
            for side in (0, 180):
                out.append(g.rotate(cq.Vector(), cq.Vector(0, 0, 1), ang + side))
        s += w + gap
    return cq.Workplane("XY").add(cq.Compound.makeCompound(out))


def _hose_params():
    return [
        Param("hose_od", "Hose: outside diameter at the ridges", 60.0, 40, 90, 0.1),
        Param("hose_valley", "Hose: outside diameter between the ridges", 55.0, 35, 90, 0.1,
              help="The rings inside the fingers reach in to just short of this."),
        Param("pitch", "Hose: ridge spacing", 5.0, 2.5, 15, 0.1,
              help="Ridge to ridge along the hose. Measure across 10 ridges and divide by 10."),
        Param("socket_gap", "Socket clearance", 0.5, 0, 2, 0.05,
              help="Room round the hose's ridges. More if the hose is too hard to push in."),
        Param("ring_gap", "Ring clearance", 1.0, 0, 2.5, 0.05,
              help="How far short of the hose's valleys the rings at the finger tips stop, before the collar squeezes "
                   "them in. Less grips harder, but the hose is harder to push in."),
        Param("grip_length", "Finger length", 25, 12, 50, 1,
              help="The split part that grips the hose. Longer fingers bend more easily."),
        Param("fingers", "Number of fingers", 8, 4, 16, 1, unit=""),
        # 12 gave about 2 turns of engagement, which didn't hold well in a test print; 16 adds a turn (4 mm pitch)
        Param("thread_length", "Collar thread length", 16, 8, 30, 1,
              help="Each 4 mm more adds a full turn of thread. More turns hold better but take longer to screw on."),
        Param("squeeze", "Lock tightness", 1.0, 0.3, 1.5, 0.1,
              help="How far the collar squeezes the fingers in when it's screwed all the way down."),
        Param("screw_gap", "Collar thread clearance", 0.4, 0.1, 1, 0.05,
              help="More if the collar is too stiff to turn."),
    ]


def _common_params(label):
    return [
        Param("flange", "Flange width", 4, 2, 15, 0.5, help="How far the flange stands out past the bottom end."),
        Param("flange_height", "Flange height", 8, 3, 25, 0.5, help="The label's letters are 2 mm shorter than this."),
        Param("label", "Label round the flange", label, kind="text",
              help="Cut into the flange's side, twice, on opposite sides. Leave it empty for none."),
        Param("wall", lambda z: f"Wall thickness ({z.line:g} per line)", lines(lambda z: round(2.5 / z.line)), lines(3),
              lines(lambda z: round(6 / z.line)), lambda z: z.line),
    ]


def _parts(p, male):
    """(connector, collar screwed on, collar on the bed), the height to pull the collar off by, and how far it
    rises before its thread lets go of the connector's."""
    t = p.wall
    ch = min(1.0, t * 0.4)                            # lead-ins; the one at the bottom also takes up elephant's foot
    P, h, c = p.pitch, SCREW_DEPTH, p.screw_gap

    # ---- hose socket sizes ----
    ro = p.hose_od / 2 + p.socket_gap                 # socket bore
    r_ring = p.hose_valley / 2 + p.ring_gap           # how far in the rings reach
    dr = ro - r_ring
    if dr < 0.5:
        raise ValueError("The hose's ridges must be wider than its valleys")
    if dr > P * 0.5:
        raise ValueError("The rings are too deep for the ridge spacing: check the hose sizes, or raise the ring clearance")
    ri2 = p.hose_valley / 2 - 1.5                     # a ledge the hose's end stops against
    Rt = ro + t + TAPER                               # outside of the threaded part, and of the fingers at their roots
    rn = Rt + h + c                                   # collar's bore, before its thread
    Rn = rn + t + 0.5                                 # collar's outside
    # the collar's taper reaches the fingers' tips this far before it's all the way down; its thread must catch first
    if p.squeeze * p.grip_length / (TAPER + p.squeeze + c) > p.thread_length - h - 3:
        raise ValueError("The collar would squeeze the fingers before its thread catches: lengthen the thread, "
                         "shorten the fingers or lower the lock tightness")

    # ---- the vacuum or tool end (bottom) ----
    if male:
        if p.vac_base < p.vac_tip:
            raise ValueError("The vacuum end should be wider at the flange than at the tip")
        rt, rb, L = p.vac_tip / 2, p.vac_base / 2, p.vac_length
        ri_low = rt - t
        bottom_out = [(ri_low, 0), (rt - ch, 0), (rt, ch), (rb, L)]
        bottom_in = [(ri_low, 0)]
        r_low = rb
    else:
        if p.tool_deep > p.tool_mouth:
            raise ValueError("The tool socket should be widest at its mouth")
        rm, rd, L = p.tool_mouth / 2, p.tool_deep / 2, p.tool_depth
        r_low = rm + t
        bottom_out = [(rm + ch, 0), (r_low - ch, 0), (r_low, ch), (r_low, L)]
        bottom_in = [(rd, L), (rm, ch), (rm + ch, 0)]
        ri_low = rd
    if min(ri_low, ri2) < 10:
        raise ValueError("The walls leave too small a hole: make the wall thinner")

    rf = max(r_low + p.flange, Rn)                    # the flange is at least as wide as the collar
    z_flare = L + (rf - r_low)                        # 45 degree underside, so the flange needs no supports
    z_hose = z_flare + p.flange_height                # top of the flange; the hose's end stops here
    z_f0 = z_hose + p.thread_length                   # where the fingers start
    z_top = z_f0 + p.grip_length

    # ---- connector ----
    outer = bottom_out + [(rf, z_flare), (rf, z_hose), (Rt, z_hose), (Rt, z_f0), (Rt - TAPER, z_top)]
    inner = [(ro + ch, z_top), (ro, z_top - ch)]
    # rings down the fingers, 45 degree sides. They get shallower toward the fingers' roots, which hardly bend:
    # full-depth rings there stop the hose after a ring or two. The collar squeezes the tips most anyway.
    z = z_top - 2
    while z - P >= z_f0 + 1:
        k = min(dr, P / 2) * (z - P / 2 - z_f0) / p.grip_length
        if k < 0.3:
            break
        inner += [(ro, z), (ro - k, z - k), (ro, z - 2 * k)]
        z -= P
    inner += [(ro, z_hose), (ri2, z_hose)]
    step = abs(ri_low - ri2)                          # bore: a 45 degree step between the two ends
    zm = max(L + step / 2 + 0.5, (L + z_hose) / 2)
    if zm + step / 2 > z_hose - 0.5:
        raise ValueError("The two ends are too different in size for this flange: make the flange taller")
    inner += [(ri2, zm + step / 2)] + ([(ri_low, zm - step / 2)] if step > 0.01 else []) + bottom_in
    body = _revolve(outer + inner)
    zt0 = z_hose + 1                                  # thread stops below the collar's step down to its taper
    body = body.union(_thread(Rt, h, SCREW_PITCH, zt0, z_f0 - h - 0.5 - zt0))
    slot_w = 2.0
    n = int(p.fingers)
    if 2 * math.pi * ro / n < slot_w + 6:
        raise ValueError("Too many fingers for this size")
    slot = cq.Workplane("XY").box(Rt + 5, slot_w, p.grip_length + 1, centered=(False, True, False)).translate((0, 0, z_f0))
    body = body.cut(cq.Workplane("XY").add(cq.Compound.makeCompound(
        [slot.val().rotate(cq.Vector(), cq.Vector(0, 0, 1), 360 * i / n) for i in range(n)])))
    if p.label.strip():
        body = body.cut(_label(p.label.strip().upper(), rf, (z_flare + z_hose) / 2, p.flange_height - 2))

    # ---- locking collar, screwed all the way down ----
    zb = z_hose + 0.5                                 # stops just short of the flange, so it tightens on the fingers
    # inside taper: clear of the fingers at their roots, squeezing them in by `squeeze` at their tips
    cone = lambda z: Rt + c - (TAPER + p.squeeze + c) * (z - z_f0) / p.grip_length
    rc0, ztn = cone(z_f0), z_f0 - (rn - Rt - c)       # 45 degree step from the thread's bore in to the taper
    nut = _revolve([(rn + ch, zb), (Rn - ch, zb), (Rn, zb + ch), (Rn, z_top - ch), (Rn - ch, z_top),
                    (cone(z_top) + ch, z_top), (cone(z_top), z_top - ch), (rc0, z_f0),
                    (rn, ztn), (rn, zb + ch)])
    nut = nut.union(_thread(rn, -h, SCREW_PITCH, zb + ch, ztn - 0.5 - zb - ch, phase=zt0 + SCREW_PITCH / 2))
    grips = 24
    groove = cq.Workplane("XY").circle(1.2).extrude(z_top - zb).translate((Rn + 0.4, 0, zb))
    nut = nut.cut(cq.Workplane("XY").add(cq.Compound.makeCompound(
        [groove.val().rotate(cq.Vector(), cq.Vector(0, 0, 1), 360 * i / grips) for i in range(grips)])))
    flat = nut.translate((rf + Rn + 8, 0, -zb))       # beside the connector, on the bed, as it's printed
    return body, nut, flat, z_top - zb + 10, (z_f0 - h - 0.5) - (zb + ch)


def _pieces(p, male):
    body, nut, flat, lift, engaged = _parts(p, male)
    return [Piece("Connector", body), Piece("Locking collar", nut, (0, 0, lift), flat, screw=(SCREW_PITCH, engaged))]


def _shape(p, male):
    body, nut, *_ = _parts(p, male)
    return cq.Workplane("XY").add(cq.Compound.makeCompound(body.vals() + nut.vals()))


MEASURE = (" Print the connector upright as shown and the collar flat side down, without supports. Slide the collar "
           "over the hose, push the hose into the fingers, then screw the collar down to lock it. Measure the hose, and "
           "the part it joins, with calipers: sizes differ between brands.")


@design(
    title='Vacuum end (male)',
    section='Vacuum hose 2½"',
    description="Goes on the end of a plain ringed hose that connects to the shop vac: it pushes into the vacuum's "
                "2½\" hose inlet (a RIDGID, say) like the hose's own cuff, and a screw-on collar locks the hose in."
                + MEASURE,
    pieces=lambda p: _pieces(p, True),
    params=[
        # 63 -> 64 mm here printed too big for the inlet; its 59.3 mm bore became the tool end's socket instead.
        # 57 -> 58 then printed about 0.5 mm loose.
        Param("vac_tip", "Vacuum end: outside diameter at the tip", 57.5, 45, 80, 0.1,
              help="Outside diameter at the end that goes into the vacuum. A little under the inlet's inside diameter."),
        Param("vac_base", "Vacuum end: outside diameter at the flange", 58.5, 45, 80, 0.1,
              help="It tapers out to this, so it wedges tight as you push it in. Measure the inlet's "
                   "inside diameter and set this about 0.5 mm over it."),
        Param("vac_length", "Vacuum end: length", 40, 15, 80, 1, help="How far it goes into the vacuum."),
        *_hose_params(), *_common_params('2.5" MALE'),
    ],
)
def vacuum_end(p):
    return _shape(p, True)


@design(
    title='Tool end (female)',
    section='Vacuum hose 2½"',
    description="Goes on the other end of the hose: wands and accessories with a 2½\" end push into it, and a "
                "screw-on collar locks the hose in." + MEASURE,
    pieces=lambda p: _pieces(p, False),
    params=[
        # tested: a straight 59.3 mm bore (printed with a 0.6 nozzle in PLA) takes the wand (56 mm at its tip,
        # 58 mm 35 mm back) well, and 59.3 printed again was about 0.5 mm loose. A socket tapered
        # 57.7 -> 55.7 mm to wedge the wand printed too tight to fit.
        Param("tool_mouth", "Tool socket: inside diameter at the mouth", 58.8, 40, 80, 0.1,
              help="Smaller grips tighter. Printed holes come out a little small, so this is over the wand's "
                   "outside diameter."),
        # 1 mm narrower at the bottom, the same taper as the vacuum end, so the wand wedges in as it goes deeper
        Param("tool_deep", "Tool socket: inside diameter at the bottom", 57.8, 40, 80, 0.1,
              help="The same as the mouth for a straight bore. Less tapers the socket so the wand wedges in; "
                   "never more than the mouth."),
        Param("tool_depth", "Tool socket: depth", 35, 15, 80, 1,
              help="Where you measured the wand's wider diameter, back from its tip."),
        *_hose_params(), *_common_params('2.5" FEMALE'),
    ],
)
def tool_end(p):
    return _shape(p, False)
