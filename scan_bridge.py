"""
scan_bridge.py — bridge to the EXISTING, WORKING mineru_scan.py.
Does NOT modify, wrap, reimplement or re-parse mineru_scan.
"""
import os
import tempfile
import threading
import mineru_scan   # untouched

# the OCR model and pdfium are not safe to use from two threads at once
ENGINE = threading.RLock()


def pages(path, progress=None):
    """Scan a PDF one page at a time, so progress can be shown."""
    PROGRESS = {} if progress is None else progress   # one per job
    if not str(path).lower().endswith(".pdf"):
        PROGRESS.update(done=0, total=1)
        with ENGINE:
            out = mineru_scan.scan(path)
        PROGRESS.update(done=len(out), total=len(out))
        return out
    import pypdfium2, textlayer
    text = textlayer.read(path)
    with ENGINE:
        pdf = pypdfium2.PdfDocument(str(path))
        total, out = len(pdf), []
    PROGRESS.update(done=0, total=total)
    try:
        with tempfile.TemporaryDirectory() as folder:
            for i in range(total):
                if text[i] is not None:
                    out.append(text[i]); PROGRESS["done"] = i + 1
                    continue
                name = os.path.join(folder, f"page{i + 1}.pdf")
                try:
                    with ENGINE:   # held for one page, so other units move on in between
                        one = pypdfium2.PdfDocument.new()
                        one.import_pages(pdf, [i])
                        one.save(name)
                        one.close()
                        found = mineru_scan.scan(name)
                except Exception as e:
                    raise RuntimeError(f"Page {i + 1} of {total}: {e}") from e
                out.append([block for page in found for block in page])
                PROGRESS["done"] = i + 1
    finally:
        with ENGINE:
            pdf.close()
    return out

def as_text(pages_):
    out = []
    for pg in pages_ or []:
        for b in (pg if isinstance(pg, list) else [pg]):
            if isinstance(b, dict):
                if b.get("text"):        out.append(str(b["text"]))
                elif b.get("cells"):     out.append(" | ".join(
                    " ".join(map(str,r)) if isinstance(r,list) else str(r) for r in b["cells"]))
                elif b.get("table_body"):out.append(str(b["table_body"]))
            elif isinstance(b, list):
                out.append(" | ".join(
                    " ".join(map(str,r)) if isinstance(r,list) else str(r) for r in b))
    return "\n".join(out)