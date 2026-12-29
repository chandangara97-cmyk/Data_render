from .fill_pl import fill_from_pl
from .derive_pl import derive_pl, reconcile_to_book

def roundtrip(unit, pl_book, pl_rows, bs, blockchecks, entries, notes=None, scale=1):
    V = {}
    fill = fill_from_pl(unit, V, pl_rows, bs, blockchecks, entries, notes)
    derived = derive_pl(V)
    rec = reconcile_to_book(derived, pl_book, unit, scale)
    return {"unit": unit, "fill": fill, "derived": derived, "reconcile": rec}