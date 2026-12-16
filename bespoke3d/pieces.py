"""Designs made of several pieces: one STL for the viewer (pieces one after another, so the viewer
can move them apart) and a 3MF for the slicer (pieces as separate, named objects).

A piece can ask for a filament of its own (say, inlaid letters in a second colour): the 3MF then carries Bambu
Studio's own settings file (Metadata/model_settings.config), which Bambu Studio and Orca Slicer read, so the
piece arrives on that filament."""
import json
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

import cadquery as cq


@dataclass
class Piece:
    name: str
    shape: object                     # where the viewer shows it
    explode: tuple = (0, 0, 0)        # mm it moves when taken apart all the way
    export: object = None             # where the slicer gets it (default: same as shape)
    # pieces with the same group go to the slicer as parts of one object, so they keep their
    # heights (a slicer drops separate objects to the bed)
    group: str = ""
    # (pitch, mm): a piece on a thread, such as a nut. Taking it apart, it turns about the Z axis through
    # x = y = 0 as it moves, one turn per pitch, for its first mm (until the thread lets go), then slides.
    # Right-hand thread: it turns anticlockwise, seen from above, as it comes off upward.
    screw: tuple = ()
    # the slicer's filament for it, counting from 1 (0: the object's, normally the first). With a group, a piece on
    # another filament is a part of that object in its own colour, e.g. inlaid letters
    filament: int = 0
    # printed on a plate of its own (in Bambu Studio), e.g. a clear window in another material: no filament changes
    # or prime tower for it on the others' plate, and its own temperatures and build plate
    own_plate: bool = False


def solids(shape) -> list:
    return [s for v in (shape.vals() if isinstance(shape, cq.Workplane) else [shape]) for s in v.Solids()]


def mesh(shape, tol=0.05, ang=0.1):
    """(points, triangles) of all the solids in shape (or of an imported mesh)."""
    if hasattr(shape, "f") and hasattr(shape, "v"):
        return shape.v.tolist(), shape.f.tolist()
    pts, tris = [], []
    for s in solids(shape):
        v, f = s.tessellate(tol, ang)
        n = len(pts)
        pts += [p.toTuple() for p in v]
        tris += [(a + n, b + n, c + n) for a, b, c in f]
    return pts, tris


def write_stl(path: Path, pieces: list) -> list:
    """Binary STL of all the pieces. Returns what the viewer needs to move them apart."""
    body, info, total = [], [], 0
    for q in pieces:
        pts, tris = mesh(q.shape)
        for t in tris:
            body.append(struct.pack("<12fH", 0, 0, 0, *pts[t[0]], *pts[t[1]], *pts[t[2]], 0))
        info.append({"name": q.name, "tris": len(tris), "explode": list(q.explode)}
                    | ({"screw": list(q.screw)} if q.screw else {}) | ({"filament": q.filament} if q.filament else {}))
        total += len(tris)
    path.write_bytes(b"Bespoke 3D pieces".ljust(80, b"\0") + struct.pack("<I", total) + b"".join(body))
    return info


def write_3mf(path: Path, pieces: list) -> None:
    objects, items, groups, nid = [], [], {}, 1
    ids = []
    for q in pieces:
        pts, tris = mesh(q.export if q.export is not None else q.shape)
        objects.append(
            f'<object id="{nid}" type="model" name={quoteattr(q.name)}><mesh><vertices>'
            + "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in pts)
            + "</vertices><triangles>"
            + "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
            + "</triangles></mesh></object>")
        if q.group:
            groups.setdefault(q.group, []).append(nid)
        else:
            items.append(nid)
        ids.append(nid)
        nid += 1
    group_ids = {}
    for name, parts in groups.items():
        objects.append(f'<object id="{nid}" type="model" name={quoteattr(name)}><components>'
                       + "".join(f'<component objectid="{i}"/>' for i in parts) + "</components></object>")
        items.append(nid)
        group_ids[name] = nid
        nid += 1
    model = ('<?xml version="1.0" encoding="UTF-8"?>\n'
             '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
             "<resources>" + "".join(objects) + "</resources><build>"
             + "".join(f'<item objectid="{i}"/>' for i in items) + "</build></model>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", model)
        if any(q.filament for q in pieces):
            z.writestr("Metadata/model_settings.config", _model_settings(pieces, ids, group_ids))
        own = sorted({q.group or q.name for q in pieces if q.own_plate})
        if own:                    # for bambu.arranged_project (slicers pass over files they don't know)
            z.writestr("Metadata/bespoke.json", json.dumps({"own_plate": own}))


def _model_settings(pieces, ids, group_ids) -> str:
    """Bambu Studio's settings for the objects and their parts: names, and the filament (its "extruder") of each."""
    meta = lambda k, v: f'<metadata key="{k}" value={quoteattr(str(v))}/>'
    out = []
    for q, i in zip(pieces, ids):
        if not q.group:
            out.append(f'<object id="{i}">{meta("name", q.name)}{meta("extruder", q.filament or 1)}</object>')
    for name, gid in group_ids.items():
        parts = [(q, i) for q, i in zip(pieces, ids) if q.group == name]
        out.append(f'<object id="{gid}">{meta("name", name)}{meta("extruder", parts[0][0].filament or 1)}'
                   + "".join(f'<part id="{i}" subtype="normal_part">{meta("name", q.name)}{meta("extruder", q.filament or 1)}</part>'
                             for q, i in parts) + "</object>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<config>' + "".join(out) + "</config>"
