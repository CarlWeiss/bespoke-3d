"""File paths built from what a request sends (a design id, an uploaded file's name, a name in a pack file).

Each place that makes one already checks the name in its own way (a known design, a cleaned-up name, a checked
pack file), but those checks sit elsewhere. inside() is the last check, right where the path is made, so a path can
never leave its folder even if one of those checks changes later. It's written the way code scanners such as
CodeQL recognize (normalize, then check the start), so they can see it too."""
import os
from pathlib import Path


def inside(folder, *names) -> Path:
    """folder/names, refused (ValueError) unless it stays inside folder: no "..", no absolute names, no other drive.
    Links are left alone, so a folder that's a link to somewhere else keeps working."""
    root = os.path.normpath(os.path.abspath(folder))
    path = os.path.normpath(os.path.join(root, *(str(n) for n in names)))
    if not path.startswith(root + os.sep):
        raise ValueError(f"Not an allowed name: {os.path.join(*(str(n) for n in names))}")
    return Path(path)
