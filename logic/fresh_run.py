"""Logic 5: remove a unit's saved result so old wrong values are not merged in."""
import os, shutil

def clear(unit, folder):
    saved = os.path.join(folder, unit + ".json")
    if not os.path.isfile(saved):
        return False
    shutil.move(saved, saved + ".bak")   # kept, in case manual entries are needed
    return True
