"""TrueScan document reader backed by MinerU 4.x.

The whole document is sent to MinerU in one parse call. This avoids reloading
models for every page and lets MinerU preserve original page indices and
cross-page table context.
"""
import os
import tempfile
from html.parser import HTMLParser

import pypdfium2
from PIL import Image, ImageOps, ImageSequence

IMAGES = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp')


class Table(HTMLParser):
    """Expand HTML row/column spans into a rectangular cell grid."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None
        self.pending = {}  # column -> (remaining rows, text)

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row = {}
        elif tag in ('td', 'th') and self.row is not None:
            a = dict(attrs)
            self.cell = ['', max(1, int(a.get('colspan') or 1)),
                         max(1, int(a.get('rowspan') or 1))]
        elif tag == 'br' and self.cell is not None:
            self.cell[0] += ' '

    def handle_data(self, data):
        if self.cell is not None:
            self.cell[0] += data

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            text, colspan, rowspan = self.cell
            text = ' '.join(text.split())
            col = 0
            while any(c in self.row or c in self.pending for c in range(col, col + colspan)):
                col += 1
            for offset in range(colspan):
                c = col + offset
                self.row[c] = text if offset == 0 else ''
                if rowspan > 1:
                    self.pending[c] = (rowspan, text if offset == 0 else '')
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            for col, (remaining, text) in list(self.pending.items()):
                self.row.setdefault(col, text)
                if remaining <= 1:
                    del self.pending[col]
                else:
                    self.pending[col] = (remaining - 1, text)
            if self.row:
                width = max(self.row) + 1
                self.rows.append([self.row.get(i, '') for i in range(width)])
            self.row = None


def table_rows(markup):
    parser = Table()
    parser.feed(markup or '')
    return parser.rows


def as_pdf(path, password='', folder=None):
    """Normalize image inputs to PDF and unlock encrypted PDFs when a password is supplied."""
    path = str(path)
    folder = folder or tempfile.gettempdir()
    target = os.path.join(folder, 'truescan_input.pdf')
    if path.lower().endswith(IMAGES):
        with Image.open(path) as img:
            frames = [ImageOps.exif_transpose(frame.copy()).convert('RGB')
                      for frame in ImageSequence.Iterator(img)]
        if not frames:
            raise RuntimeError('The selected image contains no readable frames')
        frames[0].save(target, 'PDF', save_all=True, append_images=frames[1:], resolution=200)
        return target
    if password:
        source = pypdfium2.PdfDocument(path, password=password)
        copy = pypdfium2.PdfDocument.new()
        copy.import_pages(source)
        copy.save(target)
        copy.close()
        source.close()
        return target
    # Open once here to fail early on corrupt/encrypted PDFs and validate page count.
    check = pypdfium2.PdfDocument(path)
    if len(check) == 0:
        check.close()
        raise RuntimeError('The PDF contains no pages')
    check.close()
    return path


def _content_list(result):
    """Use MinerU 4.x renderer; retain compatibility with older result wrappers."""
    try:
        from mineru.render import RenderFormat, render
        return render(result.middle_json, RenderFormat.CONTENT_LIST)
    except (ImportError, AttributeError, TypeError):
        # Older MinerU builds exposed a content-list renderer directly.
        from mineru.render.content_list import render_content_list
        return render_content_list(result.middle_json)


def run_mineru(path):
    """Return MinerU Content List V1 blocks and source page count."""
    tier = os.environ.get('MINERU_TIER', 'standard').strip().lower()
    if tier not in {'basic', 'standard', 'advanced'}:
        tier = 'standard'
    ocr_mode = os.environ.get('MINERU_OCR_MODE', 'auto').strip().lower()
    if ocr_mode not in {'auto', 'ocr', 'txt'}:
        ocr_mode = 'auto'
    try:
        from mineru.parser import parse
    except ImportError as err:
        raise RuntimeError(
            'MinerU 4.x is not installed. Run: python -m pip install -r requirements.txt'
        ) from err

    try:
        result = parse(path, tier=tier, ocr_mode=ocr_mode, image_analysis=False)
        items = _content_list(result)
        pages = getattr(result, 'pages', None) or []
        page_count = len(pages)
        if not page_count:
            page_ids = [int(x.get('page_idx', 0)) for x in items if isinstance(x, dict)]
            page_count = max(page_ids, default=-1) + 1
        if not page_count:
            raise RuntimeError('MinerU returned no pages. Check the PDF and model installation.')
        return items, page_count
    except Exception as err:
        message = str(err).strip() or err.__class__.__name__
        raise RuntimeError(f'MinerU {tier}/{ocr_mode} parsing failed: {message}') from err


def scan(path, password=''):
    """Return one list per page, preserving tables, captions and page indices."""
    with tempfile.TemporaryDirectory() as folder:
        normalized = as_pdf(str(path), password, folder)
        items, count = run_mineru(normalized)

    pages = [[] for _ in range(count)]
    for number, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        page_idx = int(item.get('page_idx', 0) or 0)
        if page_idx < 0 or page_idx >= count:
            continue
        page = pages[page_idx]

        def add(value, heading=False):
            if isinstance(value, list):
                value = '\n'.join(str(v) for v in value if v is not None)
            for line in str(value or '').splitlines():
                if line.strip():
                    page.append({'cells': [line.strip()], 'heading': bool(heading)})

        for key, value in item.items():
            if key.endswith('_caption') or key.endswith('_footnote'):
                add(value, True if key.endswith('_caption') else False)

        kind = str(item.get('type', '')).lower()
        if kind == 'table':
            markup = item.get('table_body') or item.get('html') or ''
            rows = table_rows(markup)
            if rows:
                page.extend({'cells': row, 'heading': False, 'table': number} for row in rows)
            else:
                # Some MinerU render versions provide table content as text/markdown.
                fallback = item.get('text') or item.get('content') or markup
                add(fallback)
        else:
            content = item.get('text') or item.get('content') or item.get('code_body')
            if isinstance(content, list):
                content = '\n'.join(
                    str(x.get('content', x)) if isinstance(x, dict) else str(x)
                    for x in content
                )
            add(content, bool(item.get('text_level')) or kind in {'title', 'section_header'})
            for line in item.get('list_items', []) or []:
                add(line)
    return pages


def lines(path, password=''):
    """Every page as text lines, table cells separated by two spaces."""
    return [['  '.join(str(c) for c in row['cells'] if c) for row in page]
            for page in scan(path, password)]
