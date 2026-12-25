"""Turn scanned pages upright and level before they are read."""
import io
import os
import re
import shutil
import subprocess
import tempfile

import pdfplumber
import pypdfium2
from PIL import Image, ImageOps, ImageSequence

IMAGES = ('.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp')


def quarter_turn(picture):
    """Degrees to turn anticlockwise (0, 90, 180, 270), only when Tesseract is fairly sure."""
    if not shutil.which('tesseract'):
        return 0
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, 'p.png')
        picture.save(png)
        out = subprocess.run(['tesseract', png, '-', '--psm', '0'], capture_output=True, text=True).stdout
    turn = re.search(r'Rotate: (\d+)', out)
    sure = re.search(r'Orientation confidence: ([\d.]+)', out)
    return (360 - int(turn[1])) % 360 if turn and sure and float(sure[1]) > 2 else 0


def tilt(picture):
    """Small angle that makes the text lines level: the sharpest row-by-row ink pattern."""
    small = picture.convert('L')
    small.thumbnail((900, 900))
    grey = sorted(small.getdata())
    paper = grey[len(grey) // 2]
    ink = small.point(lambda v: 255 if v < paper - 45 else 0)

    def score(angle):
        turned = ink.rotate(angle, resample=Image.BILINEAR, fillcolor=0)
        rows = list(turned.resize((1, turned.height), Image.BOX).getdata())
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    coarse = max(range(-10, 11), key=lambda i: (score(i / 2), -abs(i))) / 2
    best = max((coarse + i / 10 for i in range(-4, 5)), key=score)
    return round(best, 1) if score(best) > 1.05 * score(0) else 0


def straighten(picture):
    """Return (upright level picture, whether anything was changed)."""
    turn = quarter_turn(picture)
    if turn:
        picture = picture.rotate(turn, expand=True, fillcolor='white')
    angle = tilt(picture)
    if abs(angle) >= 0.3:
        picture = picture.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor='white')
    return picture, bool(turn) or abs(angle) >= 0.3


def as_page(picture, dpi):
    out = io.BytesIO()
    picture.save(out, 'PDF', resolution=dpi)
    return pypdfium2.PdfDocument(out.getvalue())


def align(path, password=''):
    """Return the path of a straightened PDF copy, or the original path if nothing needed turning."""
    target = os.path.splitext(path)[0] + '_aligned.pdf'
    new, changed = pypdfium2.PdfDocument.new(), 0
    if path.lower().endswith(IMAGES):
        with Image.open(path) as img:
            for frame in ImageSequence.Iterator(img):
                picture, turned = straighten(ImageOps.exif_transpose(frame.copy()).convert('RGB'))
                changed += turned
                new.import_pages(as_page(picture, max(picture.size) / 11.7))
    else:
        source = pypdfium2.PdfDocument(path, password=password or None)
        with pdfplumber.open(path, password=password) as pdf:
            for i, page in enumerate(pdf.pages):
                area = sum(max(0, m['x1'] - m['x0']) * max(0, m['bottom'] - m['top']) for m in page.images)
                if area > 0.5 * page.width * page.height:       # scanned page
                    picture, turned = straighten(source[i].render(scale=300 / 72).to_pil().convert('RGB'))
                    if turned:
                        changed += 1
                        new.import_pages(as_page(picture, 300))
                        continue
                new.import_pages(source, [i])                   # keep its exact text
        source.close()
    if not changed:
        return path
    new.save(target)
    return target
