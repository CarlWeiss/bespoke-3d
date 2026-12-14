"""Generic linear-static stress study for any design with a Study.

  python -m bespoke3d.fea --design wall_hook --params '{"width": 12}' --material PLA --kg 5 --out result.json

Prints progress lines "@@ <percent> <message>" and finally "@@DONE <path>",
so the server can show a progress bar.

Pipeline: build shape -> find tagged faces -> STEP -> gmsh tets -> match tagged
faces to gmsh surfaces (by center + area) -> scikit-fem quadratic tets ->
von Mises -> surface mesh JSON for the viewer.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

import cadquery as cq
import gmsh
import numpy as np
from skfem import Basis, ElementTetP2, ElementVectorH1, FacetBasis, LinearForm, MeshTet, asm, condense
from skfem.helpers import dot
from skfem.models.elasticity import lame_parameters, linear_elasticity

from bespoke3d import MATERIALS, build_shape, load_designs, select_faces, study_markers

G = 9.81
QUALITY = {"coarse": 30, "normal": 45, "fine": 70}
MAX_TETS = 160_000   # ~8 GB peak; keeps runs within a 32 GB machine even with two at once


def progress(pct, msg):
    print(f"@@ {pct} {msg}", flush=True)


def mesh_with_tags(shape: cq.Workplane, tagged: dict[str, list], size: float):
    """Mesh the shape; return MeshTet and, per tag, the set of mesh vertex indices on those faces."""
    solid = shape.val()
    step = Path(tempfile.mkdtemp()) / "part.step"
    cq.exporters.export(shape, str(step))
    diag = solid.BoundingBox().DiagonalLength

    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.occ.importShapes(str(step))
        gmsh.model.occ.synchronize()

        # match CadQuery faces to gmsh surfaces by centre of mass + area
        surfaces = []
        for _, tag in gmsh.model.getEntities(2):
            surfaces.append((tag, np.array(gmsh.model.occ.getCenterOfMass(2, tag)), gmsh.model.occ.getMass(2, tag)))
        surf_for_tag = {}
        for name, faces in tagged.items():
            ids = []
            for f in faces:
                c = np.array(f.Center().toTuple()); a = f.Area()
                best = min(surfaces, key=lambda s: np.linalg.norm(s[1] - c) + abs(s[2] - a) / max(a, 1e-9) * diag)
                if np.linalg.norm(best[1] - c) > 1e-3 * diag or abs(best[2] - a) > 1e-3 * a:
                    raise RuntimeError(f"could not match a '{name}' face to the mesh geometry")
                ids.append(best[0])
            surf_for_tag[name] = ids

        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeMin", size / 2)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 6)  # 12 over-refines flutes/fillets
        gmsh.model.mesh.generate(3)

        tags, coords, _ = gmsh.model.mesh.getNodes()
        _, elem_nodes = gmsh.model.mesh.getElementsByType(4)
        node_sets = {}
        for name, ids in surf_for_tag.items():
            s = set()
            for sid in ids:
                nt, _, _ = gmsh.model.mesh.getNodes(2, sid, includeBoundary=True)
                s.update(nt.astype(np.int64).tolist())
            node_sets[name] = s
    finally:
        gmsh.finalize()

    lookup = np.zeros(int(tags.max()) + 1, dtype=np.int64)
    lookup[tags.astype(np.int64)] = np.arange(len(tags))
    p = coords.reshape(-1, 3).T
    t = lookup[elem_nodes.astype(np.int64)].reshape(-1, 4).T
    used = np.unique(t)
    remap = np.full(p.shape[1], -1); remap[used] = np.arange(len(used))
    mesh = MeshTet(p[:, used], remap[t])
    vsets = {}
    for name, s in node_sets.items():
        idx = remap[lookup[np.fromiter(s, dtype=np.int64)]]
        vsets[name] = np.zeros(mesh.p.shape[1], dtype=bool)
        vsets[name][idx[idx >= 0]] = True
    return mesh, vsets


def facets_on(mesh: MeshTet, vmask: np.ndarray) -> np.ndarray:
    bf = mesh.boundary_facets()
    return bf[vmask[mesh.facets[:, bf]].all(axis=0)]


def outward_boundary(mesh):
    bf = mesh.boundary_facets()
    tri = mesh.facets[:, bf].T.copy()
    elem = mesh.f2t[0, bf]
    T = mesh.t[:, elem].T
    opp = T[~(T[:, :, None] == tri[:, None, :]).any(axis=2)]
    P = mesh.p.T
    n = np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]])
    flip = np.einsum("ij,ij->i", n, P[opp] - P[tri[:, 0]]) > 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    return tri


def run(design_id: str, params: dict, material: str, kg: float, quality: str, out: Path, study: int = 0):
    t0 = time.time()
    designs = load_designs()
    d = designs[design_id]
    if study >= len(d.studies):
        raise RuntimeError(f"{design_id} has no stress scenario #{study}")
    st = d.studies[study]
    pv = d.resolve(params)
    mat = MATERIALS[material]
    load_n = kg * G

    progress(5, "Building shape")
    shape = build_shape(d, params)
    tagged = {"fixed": [f for s in st.fixed for f in select_faces(shape, s, pv)]}
    for i, l in enumerate(st.loads):
        tagged[f"load{i}"] = select_faces(shape, l.faces, pv)
    for name, faces in tagged.items():
        if not faces:
            raise RuntimeError(f"no faces selected for '{name}' — check the design's study selectors")

    bb = shape.val().BoundingBox()
    ms = st.mesh_size
    if ms is not None:
        base = float(ms(pv) if callable(ms) else ms)
        size = base * {"coarse": 1.5, "normal": 1.0, "fine": 0.65}[quality]
    else:
        size = float(np.clip(bb.DiagonalLength / QUALITY[quality], 0.8, 8.0))
    progress(15, f"Meshing (element size {size:.1f} mm)")
    mesh, vsets = mesh_with_tags(shape, tagged, size)
    progress(40, f"Mesh: {mesh.p.shape[1]:,} nodes, {mesh.t.shape[1]:,} tets")
    # Quadratic tets need roughly 50 KB of RAM per tet to assemble and solve.
    # Refuse meshes that would swap the machine instead of grinding for an hour.
    if mesh.t.shape[1] > MAX_TETS:
        raise RuntimeError(f"Mesh too large ({mesh.t.shape[1]:,} tets, limit {MAX_TETS:,}, "
                           f"~{mesh.t.shape[1] * 50 // 1024:,} MB needed). Use the 'coarse' mesh option.")

    e = ElementVectorH1(ElementTetP2())
    ib = Basis(mesh, e)
    lam, mu = lame_parameters(mat["E"], mat["nu"])
    progress(45, "Assembling stiffness")
    K = asm(linear_elasticity(lam, mu), ib)

    f = np.zeros(ib.N)
    load_report = []
    for i, l in enumerate(st.loads):
        facets = facets_on(mesh, vsets[f"load{i}"])
        P = mesh.p.T; tri = mesh.facets[:, facets].T
        area = float(0.5 * np.linalg.norm(np.cross(P[tri[:, 1]] - P[tri[:, 0]], P[tri[:, 2]] - P[tri[:, 0]]), axis=1).sum())
        dvec = np.asarray(l.direction, float); dvec /= np.linalg.norm(dvec)
        traction = dvec * load_n * l.share / area

        @LinearForm
        def lf(v, w, traction=traction):
            return dot(traction[:, None, None] * (1 + 0 * w.x), v)

        f += asm(lf, FacetBasis(mesh, e, facets=facets))
        load_report.append({"label": l.label, "N": round(load_n * l.share, 2), "area_mm2": round(area, 1)})

    applied = np.array([f[ib.nodal_dofs[k]].sum() + f[ib.edge_dofs[k]].sum() for k in range(3)])
    expected = sum(np.asarray(l.direction, float) / np.linalg.norm(l.direction) * load_n * l.share for l in st.loads)
    if np.linalg.norm(applied - expected) > 0.01 * max(load_n, 1e-9):
        raise RuntimeError(f"applied load {applied} does not match expected {expected}")

    fixed = ib.get_dofs(facets_on(mesh, vsets["fixed"])).all()
    progress(55, f"Solving ({ib.N:,} unknowns)")
    A, b, x, I = condense(K, f, D=fixed)
    if A.shape[0] < 120_000:
        from scipy.sparse.linalg import spsolve
        sol = spsolve(A.tocsc(), b)
    else:
        import pyamg
        ml = pyamg.smoothed_aggregation_solver(A.tocsr(), symmetry="symmetric")
        sol = ml.solve(b, tol=1e-8, accel="cg", maxiter=400)
    u = x.copy(); u[I] = sol

    progress(85, "Computing stress")
    grad = ib.interpolate(u).grad
    eps = 0.5 * (grad + np.transpose(grad, (1, 0, 2, 3)))
    tr = np.einsum("ii...", eps)
    s = 2 * mu * eps + lam * np.eye(3)[:, :, None, None] * tr
    vm = np.sqrt(0.5 * ((s[0, 0] - s[1, 1]) ** 2 + (s[1, 1] - s[2, 2]) ** 2 + (s[2, 2] - s[0, 0]) ** 2)
                 + 3 * (s[0, 1] ** 2 + s[1, 2] ** 2 + s[0, 2] ** 2))
    vm_el = vm.max(axis=1)
    nv = mesh.p.shape[1]
    acc = np.zeros(nv); cnt = np.zeros(nv)
    for k in range(4):
        np.add.at(acc, mesh.t[k], vm_el); np.add.at(cnt, mesh.t[k], 1)
    vm_node = acc / np.maximum(cnt, 1)
    disp = u[ib.nodal_dofs[:, :nv]].T
    dmag = np.linalg.norm(disp, axis=1)

    vm_max = float(np.percentile(vm_el, 99.9))
    hot = mesh.p[:, mesh.t[:, vm_el.argmax()]].mean(axis=1)
    summary = {
        "design": design_id, "title": d.title, "params": vars(pv),
        "study": study, "study_name": st.name or f"Scenario {study + 1}",
        "material": material, "kg": kg, "load_N": round(load_n, 1), "loads": load_report,
        "quality": quality, "nodes": int(nv), "tets": int(mesh.t.shape[1]),
        "max_von_mises_MPa": round(vm_max, 2),
        "peak_element_MPa": round(float(vm_el.max()), 2),
        "max_deflection_mm": round(float(dmag.max()), 3),
        "safety_factor_along_layers": round(mat["xy"] / vm_max, 1),
        "safety_factor_layer_adhesion": round(mat["z"] / vm_max, 1),
        "est_failure_kg": [round(kg * mat["z"] / vm_max, 1), round(kg * mat["xy"] / vm_max, 1)],
        "hotspot_xyz_mm": [round(float(c), 1) for c in hot],
        "note": st.note, "seconds": round(time.time() - t0, 1),
    }

    tri = outward_boundary(mesh)
    used = np.unique(tri)
    remap = np.full(nv, -1); remap[used] = np.arange(len(used))
    result = {
        "summary": summary,
        "markers": study_markers(d, shape, study, pv),
        "positions": np.round(mesh.p[:, used].T, 4).ravel().tolist(),
        "indices": remap[tri].ravel().tolist(),
        "stress": np.round(vm_node[used], 3).tolist(),
        "displacement": np.round(disp[used], 6).ravel().tolist(),
    }
    out.write_text(json.dumps(result))
    progress(100, f"Done in {summary['seconds']} s")
    print(f"@@DONE {out}", flush=True)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--design", required=True)
    ap.add_argument("--params", default="{}")
    ap.add_argument("--material", default="PLA", choices=list(MATERIALS))
    ap.add_argument("--kg", type=float, default=None)
    ap.add_argument("--quality", default="normal", choices=list(QUALITY))
    ap.add_argument("--out", required=True)
    ap.add_argument("--study", type=int, default=0)
    a = ap.parse_args()
    try:
        designs = load_designs()
        kg = a.kg if a.kg is not None else designs[a.design].studies[a.study].default_kg
        summary = run(a.design, json.loads(a.params), a.material, kg, a.quality, Path(a.out), a.study)
        for k in ("max_von_mises_MPa", "max_deflection_mm", "safety_factor_along_layers", "safety_factor_layer_adhesion"):
            print(f"{k:32s} {summary[k]}")
    except Exception as e:
        print(f"@@ERROR {e}", flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
