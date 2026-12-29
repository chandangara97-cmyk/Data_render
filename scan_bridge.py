"""
scan_bridge.py — bridge to the EXISTING, WORKING mineru_scan.py.
Does NOT modify, wrap, reimplement or re-parse mineru_scan.
"""
import os
import tempfile
import mineru_scan   # untouched

PROGRESS = {"done": 0, "total": 0}   # read by server.py


def pages(path):
    """Read embedded text directly and send all remaining pages to MinerU once.

    The old implementation created a one-page PDF and called MinerU separately
    for every image-only page. MinerU model startup was therefore repeated for
    each page. This batches the OCR pages into one parse while preserving the
    original page order and the text-layer fast path.
    """
    if not str(path).lower().endswith(".pdf"):
        PROGRESS.update(done=0, total=1)
        out = mineru_scan.scan(path)
        PROGRESS.update(done=len(out), total=len(out))
        return out

    import pypdfium2
    import textlayer

    text = textlayer.read(path)
    pdf = pypdfium2.PdfDocument(str(path))
    total = len(pdf)
    PROGRESS.update(done=0, total=total)
    out = [page if page is not None else [] for page in text]
    scan_indices = [i for i, page in enumerate(text) if page is None]

    try:
        if scan_indices:
            with tempfile.TemporaryDirectory() as folder:
                batch = pypdfium2.PdfDocument.new()
                try:
                    batch.import_pages(pdf, scan_indices)
                    batch_path = os.path.join(folder, "ocr_pages.pdf")
                    batch.save(batch_path)
                finally:
                    batch.close()
                PROGRESS.update(done=total - len(scan_indices), total=total)
                scanned = mineru_scan.scan(batch_path)
                if len(scanned) != len(scan_indices):
                    raise RuntimeError(
                        f"MinerU returned {len(scanned)} OCR pages for "
                        f"{len(scan_indices)} selected source pages"
                    )
                for source_index, page in zip(scan_indices, scanned):
                    out[source_index] = page
                    PROGRESS["done"] += 1
        else:
            PROGRESS.update(done=total, total=total)
    except Exception as e:
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError(f"Batch OCR failed: {e}") from e
    finally:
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