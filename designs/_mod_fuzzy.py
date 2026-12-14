"""Fuzzy skin: has Bambu Studio roughen the outside as it prints. A slicer setting only: the shape doesn't change."""
from bespoke3d.modules import Module


def slicer(p):
    # Bambu Studio's fuzzy skin, on the outside only: a fine random roughness that hides layer lines
    return {"fuzzy_skin": "external", "fuzzy_skin_thickness": "0.3", "fuzzy_skin_point_distance": "0.8"}


MODULE = Module(
    "fuzzy", "Fuzzy skin", lambda ctx: None, order=90, slicer=slicer, style=True,
    help="Has Bambu Studio roughen the outside as it prints: a matte, slightly rough finish that hides layer "
         "lines almost completely. Goes to Bambu Studio with the model (the view here stays smooth). "
         "Looks best on a smooth wall; it blurs grooves.",
)
