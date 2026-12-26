"""The only page reader in this project: every PDF page and image is scanned by MinerU.

There is deliberately no fallback. If MinerU fails, the file fails.
  MINERU_API_URL  address of your MinerU API server (leave unset to run MinerU on this computer)
  MINERU_API_KEY  only if that server needs one
  MINERU_TIER     standard (default), basic or advanced
"""
import os
import tempfile
from html.parser import HTMLParser

import pypdfium2
from PIL import Image, ImageOps, ImageSequence

IMAGES = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp')


class Table(HTMLParser):
    """Turn MinerU's table HTML into rows of cells, keeping merged cells in their columns."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.spans = [], None, None, {}

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = {}
        elif tag in ('td', 'th') and self.row is not None:
            a = dict(attrs)
            self.cell = ['', int(a.get('colspan') or 1), int(a.get('rowspan') or 1)]
        elif tag == 'br' and self.cell:
            self.cell[0] += ' '

    def handle_data(self, data):
        if self.cell:
            self.cell[0] += data

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell:
            j = 0
            while j in self.row or j in self.spans:
                j += 1
            text, across, down = self.cell
            for k in range(across):
                self.row[j + k] = ' '.join(text.split()) if k == 0 else ''
                if down > 1:
                    self.spans[j + k] = down
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            for j, left in list(self.spans.items()):
                self.row.setdefault(j, '')
                if left <= 1:
                    del self.spans[j]
                else:
                    self.spans[j] = left - 1
            if self.row:
                self.rows.append([self.row.get(j, '') for j in range(max(self.row) + 1)])
            self.row = None


def table_rows(markup):
    parser = Table()
    parser.feed(markup)
    return parser.rows


def as_pdf(path, password, folder):
    """Give MinerU a plain PDF: unlock protected files and keep every frame of a TIFF. Nothing is read here."""
    target = os.path.join(folder, 'scan.pdf')
    if path.lower().endswith(IMAGES):
        with Image.open(path) as img:
            frames = [ImageOps.exif_transpose(f.copy()).convert('RGB') for f in ImageSequence.Iterator(img)]
        frames[0].save(target, 'PDF', save_all=True, append_images=frames[1:],
                       resolution=max(frames[0].size) / 11.7)
    elif password:
        source = pypdfium2.PdfDocument(path, password=password)
        copy = pypdfium2.PdfDocument.new()
        copy.import_pages(source)
        copy.save(target)
        copy.close()
        source.close()
    else:
        return path
    return target


def run_mineru(path):
    """Return (MinerU content list, number of pages)."""
    tier = os.environ.get('MINERU_TIER', 'standard')
    try:
        from mineru.render.content_list import render_content_list
        if os.environ.get('MINERU_API_URL'):
            from mineru.parser import MinerUApiParser
            result = MinerUApiParser(tier=tier, ocr_mode='ocr', include_images=False,
                                     poll_timeout_seconds=1800).parse(path)
        else:
            from mineru.parser import parse
            result = parse(path, tier='basic', ocr_mode='ocr', image_analysis=False)
    except ImportError as err:
        raise RuntimeError(f'MinerU is not installed: {err}') from err
    return render_content_list(result.middle_json), len(result.pages)


def scan(path, password=''):
    """Return one list per page; each row is {'cells': [...], 'heading': bool}."""
    with tempfile.TemporaryDirectory() as folder:
        items, count = run_mineru(as_pdf(str(path), password, folder))
    pages = [[] for _ in range(count)]
    for item in items:
        page = pages[item['page_idx']]

        def add(value, heading=False):
            for line in str(value or '').splitlines():
                if line.strip():
                    page.append({'cells': [line.strip()], 'heading': heading})

        kind = item['type']
        for key, value in item.items():
            if key.endswith('_caption'):
                for line in value:
                    add(line, True)
        if kind == 'table':
            rows = table_rows(item.get('table_body', ''))
            if not rows:
                raise RuntimeError(f'MinerU found a table on page {item["page_idx"] + 1} but could not read it')
            page += [{'cells': cells, 'heading': False} for cells in rows]
        else:
            add(item.get('text') or item.get('content') or item.get('code_body'), bool(item.get('text_level')))
            for line in item.get('list_items', []):
                add(line)
        for key, value in item.items():
            if key.endswith('_footnote'):
                for line in value:
                    add(line)
    return pages


def lines(path, password=''):
    """Every page as text lines, table cells separated by two spaces."""
    return [['  '.join(c for c in row['cells'] if c) for row in page] for page in scan(path, password)]
