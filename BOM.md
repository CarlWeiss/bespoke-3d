# Bill of materials

The libraries and programs Bespoke 3D uses, what each is for, and its license.

Versions are the ones it was last checked with (Python 3.13.14, December 2026); `requirements.txt` gives the
lowest versions it needs. Licenses are as each package declares them, with the parts that matter noted. This is a
record of what's used, not legal advice.

## Python libraries Bespoke 3D uses directly

| Library | Needs | Checked with | License | Used for | Where |
| --- | --- | --- | --- | --- | --- |
| [CadQuery](https://github.com/CadQuery/cadquery) | ≥ 2.5 | 2.8.0 | Apache-2.0 | Building every design: the parametric CAD engine | `bespoke3d/`, `designs/`, `serve.py` |
| [OCP](https://github.com/CadQuery/OCP) (`cadquery-ocp`) | via CadQuery | 7.9.3.1.1 | Apache-2.0 (bindings); bundles OpenCASCADE 7.9.3, LGPL-2.1 with the OCCT exception | Exact sizes and geometry checks, straight from OpenCASCADE | `serve.py`, `bespoke3d/` |
| [manifold3d](https://github.com/elalish/manifold) | ≥ 3.0 | 3.5.5 | Apache-2.0 | Editing imported meshes: cutting, splitting, holes, text | `bespoke3d/imports.py` |
| [NumPy](https://numpy.org) | ≥ 2.0 | 2.3.1 | BSD-3-Clause | Mesh and stress-test maths | `bespoke3d/imports.py`, `bespoke3d/fea.py`, `designs/_mod_selfwater.py` |
| [SciPy](https://scipy.org) | ≥ 1.13 | 1.18.1 | BSD-3-Clause | Finding separate parts in an imported mesh; solving stress tests | `bespoke3d/imports.py`, `bespoke3d/fea.py` |
| [Gmsh](https://gmsh.info) | ≥ 4.13 | 4.15.2 | **GPL-2.0-or-later** | Stress tests: meshing the part into tetrahedra | `bespoke3d/fea.py` |
| [scikit-fem](https://github.com/kinnala/scikit-fem) | ≥ 10 | 12.0.2 | BSD-3-Clause | Stress tests: the finite-element solve | `bespoke3d/fea.py` |
| [PyAMG](https://github.com/pyamg/pyamg) | ≥ 5 | 5.4.1 | MIT | Stress tests: a fast solver for large meshes | `bespoke3d/fea.py` |

Gmsh, scikit-fem and PyAMG are only needed for the stress tests (Advanced mode); everything else works without
them.

Everything else in `serve.py` and `bespoke3d/` (the web server, zip files, JSON, XML for 3MF) is Python's own
standard library.

## In the browser

| Library | Version | License | Used for | Loaded from |
| --- | --- | --- | --- | --- |
| [three.js](https://threejs.org) | 0.170.0 | MIT | Showing the model in 3D | `cdn.jsdelivr.net`, set in the import map in `viewer/index.html` |
| three.js `OrbitControls` | 0.170.0 | MIT | Turning and zooming the view | the same package's `examples/jsm/` |
| three.js `STLLoader` | 0.170.0 | MIT | Loading the built model | the same package's `examples/jsm/` |

The page loads these from the CDN each time, so the viewer needs an internet connection. Nothing else is fetched
from outside your computer, unless you switch on the assistant, which asks Claude through your own Claude Code.

## Programs it opens

Bespoke 3D starts these as separate programs, only if you have them; it doesn't include or link to them.

| Program | License | Used for |
| --- | --- | --- |
| [Bambu Studio](https://bambulab.com/en/download/studio) | AGPL-3.0 | Opening models and arranged projects to slice, and slicing in the background for print times |
| [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer) | AGPL-3.0 | The same, as an alternative |
| [Claude Code](https://claude.com/claude-code) | Anthropic's terms | The assistant: asking Claude for settings changes, when it's switched on |

## Installed along with them

`pip install -r requirements.txt` also installs these, because the libraries above need them. Bespoke 3D doesn't use
them itself. Most come with CadQuery, which lists all of them as required even where they're only for features
Bespoke 3D doesn't use, so pip can't leave them out.

- **Loaded every time:** VTK (CadQuery imports it on start-up), plus CasADi, NLopt, ezdxf, multimethod and runtype.
- **Installed but never loaded:** trame and the web-server packages under it (CadQuery's own viewer), Numba and
  llvmlite (CadQuery's NURBS tools), and matplotlib and the packages under it (which VTK lists).

| Package | Checked with | License | Comes with |
| --- | --- | --- | --- |
| cadquery-ocp-proxy | 7.9.3.1.1 | Apache-2.0 | OCP |
| VTK | 9.6.2 | BSD-3-Clause | OCP |
| matplotlib | 3.11.2 | PSF-based (matplotlib license) | VTK |
| contourpy | 1.4.0 | BSD-3-Clause | matplotlib |
| cycler | 0.12.1 | BSD-3-Clause | matplotlib |
| fonttools | 4.68.0 | MIT | matplotlib |
| kiwisolver | 1.5.1 | BSD-3-Clause | matplotlib |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | matplotlib |
| Pillow | 11.3.0 | MIT-CMU | matplotlib |
| pyparsing | 3.3.3 | MIT | matplotlib |
| python-dateutil | 4.0.0 | BSD-3-Clause | matplotlib |
| tzdata | 2026.6 | Apache-2.0 | python-dateutil |
| ezdxf | 1.4.5 | MIT | CadQuery |
| typing_extensions | 4.16.0 | PSF-2.0 | ezdxf |
| multimethod | 1.12 | Apache-2.0 | CadQuery |
| NLopt | 2.11.0 | MIT | CadQuery |
| runtype | 0.5.3 | MIT | CadQuery |
| CasADi | 3.8.2 | LGPL-3.0-or-later | CadQuery |
| Numba | 0.68.1 | BSD-2-Clause | CadQuery |
| llvmlite | 0.50.0 | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | Numba |
| trame | 4.0.0 | Apache-2.0 | CadQuery |
| trame-client | 4.1.4 | MIT | trame |
| trame-common | 1.3.0 | Apache-2.0 | trame-client |
| trame-server | 4.1.2 | Apache-2.0 | trame |
| trame-vtk | 2.11.17 | BSD-3-Clause | CadQuery |
| trame-components | 2.5.0 | Apache-2.0 | CadQuery |
| trame-vuetify | 3.3.0 | MIT | CadQuery |
| wslink | 2.6.0 | BSD-3-Clause | trame-server |
| more-itertools | 11.2.1 | MIT | trame-server |
| PyYAML | 6.0.3 | MIT | trame |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT | wslink |
| aiohappyeyeballs | 2.7.1 | PSF-2.0 | aiohttp |
| aiosignal | 1.4.0 | Apache-2.0 | aiohttp |
| attrs | 26.1.0 | MIT | aiohttp |
| frozenlist | 1.8.0 | Apache-2.0 | aiosignal |
| multidict | 7.2.1 | Apache-2.0 | aiohttp |
| propcache | 0.5.4 | Apache-2.0 | aiohttp |
| yarl | 1.25.1 | Apache-2.0 | aiohttp |
| idna | 3.20 | BSD-3-Clause | yarl |
| msgpack | 1.2.4 | Apache-2.0 | wslink |

## Licenses to know about

- **Gmsh is GPL-2.0-or-later.** Bespoke 3D imports it but doesn't include it: each person installs it themselves,
  and only the stress tests use it. If Bespoke 3D is ever bundled into something you hand out with Gmsh inside it
  (an installer, say), the GPL's terms apply to that bundle.
- **OpenCASCADE (inside OCP) is LGPL-2.1 and CasADi is LGPL-3.0.** Using them as installed packages, as Bespoke 3D
  does, is what the LGPL allows without any further steps.
- **The slicers are AGPL-3.0**, but Bespoke 3D only starts them as separate programs, so their license doesn't
  reach it.

## Keeping this up to date

To check the installed versions and licenses again:

```
pip list
pip show <package>
```

GitHub can also export a machine-readable SBOM (SPDX) from the repository's dependency graph: **Insights →
Dependency graph → Export SBOM**.
