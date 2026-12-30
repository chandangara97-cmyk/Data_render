"""
refine.py — scanned pages -> refined PDF. Does NOT touch mineru_scan.
Deps: pypdfium2, opencv-python-headless, numpy, img2pdf
"""
import json
from pathlib import Path

def refine_pdf(src_pdf, out_pdf=None, reorder=None, drop_blanks=True, max_skew_deg=10.0):
    import pypdfium2 as pdfium
    import cv2, numpy as np, img2pdf

    out_pdf = out_pdf or str(Path(src_pdf).with_name(Path(src_pdf).stem + "_refined.pdf"))
    pdf = pdfium.PdfDocument(src_pdf)
    n = len(pdf)
    order = reorder or list(range(1, n + 1))

    pages_png, kept_map = [], []
    for orig_pn in order:
        pil = pdf[orig_pn - 1].render(scale=2.0).to_pil().convert("L")
        arr = np.array(pil)
        arr = _deskew(arr, max_skew_deg)
        arr = _crop_borders(arr)
        arr = _denoise(arr)
        arr = _contrast(arr)
        if drop_blanks and _is_blank(arr):
            continue
        ok, buf = cv2.imencode(".png", arr)
        pages_png.append(buf.tobytes())
        kept_map.append(orig_pn)

    with open(out_pdf, "wb") as f:
        f.write(img2pdf.convert(pages_png))
    Path(out_pdf).with_suffix(".map.json").write_text(
        json.dumps({"refined_to_original": kept_map}, indent=2))
    return out_pdf

def _deskew(gray, max_skew_deg):
    import cv2, numpy as np
    inv = cv2.bitwise_not(gray)
    thr = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thr > 0))
    if len(coords) < 50: return gray
    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.3 or abs(angle) > max_skew_deg: return gray
    h, w = gray.shape
    M = cv2.getRotationMatrix2D((w/2, h/2), angle, 1.0)
    return cv2.warpAffine(gray, M, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)

def _crop_borders(gray, pad=8):
    import cv2, numpy as np
    thr = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    ys, xs = np.where(thr > 0)
    if len(xs) == 0: return gray
    return gray[max(ys.min()-pad,0):min(ys.max()+pad,gray.shape[0]),
                max(xs.min()-pad,0):min(xs.max()+pad,gray.shape[1])]

def _denoise(gray):
    import cv2
    return cv2.fastNlMeansDenoising(gray, None, h=7,
                                    templateWindowSize=7, searchWindowSize=11)

def _contrast(gray):
    import cv2
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)

def _is_blank(gray, ink_ratio=0.002):
    import cv2
    thr = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    return (thr > 0).mean() < ink_ratio