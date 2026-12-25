#!/usr/bin/env python3
"""TrueScan: PDF or image -> Excel laid out like the original, compared entry by entry.

  pip install pdfplumber openpyxl reportlab        (scanned pages also need Tesseract OCR)
  python truescan.py                       open the dashboard and upload a file
  python truescan.py Input.pdf             convert, open live dashboard, re-sync on every change
  python truescan.py Input.pdf --once      convert and exit
  python truescan.py Input.pdf --once --instruction "balance sheet only" --pdf
      instructions: balance sheet | profit and loss | without schedules | financial only
  python truescan.py --online              web server, private workspace per browser (use behind HTTPS)
                                           optional: set TRUESCAN_PASSWORD to require sign-in
  python truescan.py scan.jpg --once       JPG, PNG and TIFF also work
  python truescan.py locked.pdf --password SECRET
"""
import argparse, base64, csv, hashlib, hmac, html, io, json, os, re, shutil, struct, subprocess, sys
import tempfile, threading, time, webbrowser, secrets
from urllib.parse import unquote
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import extract
from align import align
import pdfplumber
import pypdfium2                      # second, independent PDF engine (ships with pdfplumber)
from pdfminer.pdftypes import resolve1
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PIL import Image, ImageOps, ImageSequence

AMOUNT = re.compile(r'^(\((\d{1,3}(,\d{2,3})*|\d+)\.\d\d\)|-?(\d{1,3}(,\d{2,3})*|\d+)\.\d\d)$')
PERCENT = re.compile(r'^\d+(\.\d+)?%$')
AMT_FMT = '#,##0.00;(#,##0.00);"-"'
RED = PatternFill('solid', fgColor='F4B6B6')
IMAGES = ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp')
# whole numbers: western (1,234,567) or Indian (12,34,567) grouping
WESTERN = re.compile(r'^-?\d{1,3}(,\d{3})+$')
INDIAN = re.compile(r'^\d{1,2}(,\d\d)+,\d{3}$')
INDIAN_D = re.compile(r'^\d{1,2}(,\d\d)+,\d{3}\.\d\d$')
IN_FMT = '[>=10000000]##\\,##\\,##\\,##0;[>=100000]##\\,##\\,##0;##,##0'
IN_FMT_D = '[>=10000000]##\\,##\\,##\\,##0.00;[>=100000]##\\,##\\,##0.00;##,##0.00'
CURRENT = threading.local()       # which visitor's workspace this thread is serving
SESSIONS = {}                     # online mode: one private workspace per browser
IDLE_LIMIT, MAX_SESSIONS, MAX_JOBS = 3600, 30, 3
JOBS = threading.BoundedSemaphore(MAX_JOBS)


def blank_state():
    return {'status': 'Upload a PDF or image', 'pages': [], 'issues': [], 'version': 0, 'time': '',
            'instruction': '', 'job': 0, 'seen': time.time()}


LOCAL_STATE = blank_state()


class Workspace:
    """Behaves like a dictionary holding the current visitor's files and results."""
    def data(self):
        return getattr(CURRENT, 'state', LOCAL_STATE)

    def __getattr__(self, name):
        return getattr(self.data(), name)

    def __getitem__(self, key):
        return self.data()[key]


STATE = Workspace()


PDF_LOCK = threading.RLock()      # the PDF engine must not be used by two threads at once


def is_value(t):
    return bool(AMOUNT.match(t) or PERCENT.match(t) or WESTERN.match(t) or INDIAN.match(t)
                or t == '-' or re.match(r'^\d{1,12}$', t))


# ---------------- extraction ----------------
def progress(stage, page=0, total=0):
    """Note what the current job is doing, for the status bar."""
    state = STATE.data()
    old = state.get('progress') or {}
    state['progress'] = {'stage': stage, 'page': page, 'total': total, 'start': old.get('start') or time.time()}


def ocr_words(image):
    if not shutil.which('tesseract'):
        raise RuntimeError('Scanned page found: install Tesseract OCR')
    image = image.convert('L')
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, 'p.png')
        image.save(png)
        osd = subprocess.run(['tesseract', png, '-', '--psm', '0'], capture_output=True, text=True).stdout
        turn = re.search(r'Rotate: (\d+)', osd)
        if turn and int(turn[1]):
            image = image.rotate(-int(turn[1]), expand=True, fillcolor=255)
            image.save(png)
        tsv = subprocess.run(['tesseract', png, '-', '--psm', '6', 'tsv'],
                             capture_output=True, text=True, check=True).stdout
    k = 842 / max(image.size)                    # scale any resolution to page points
    out = []
    for r in csv.DictReader(io.StringIO(tsv), delimiter='\t', quoting=csv.QUOTE_NONE):
        t = (r['text'] or '').strip().strip('|')
        if r['level'] == '5' and t:
            x, y, w, h = (int(r[n]) * k for n in ('left', 'top', 'width', 'height'))
            out.append(dict(text=t, x0=x, x1=x + w, top=y, bottom=y + h, conf=float(r['conf'])))
    return out


def read_figure(picture, box):
    """Second reading of one figure, cut out of the scanned page."""
    x0, top, x1, bottom = (v * 300 / 72 for v in box)
    cut = picture.crop((int(x0) - 6, int(top) - 4, int(x1) + 6, int(bottom) + 4))
    out = io.BytesIO()
    cut.resize((cut.width * 2, cut.height * 2)).save(out, 'PNG')
    run = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '7', '-c',
                          'tessedit_char_whitelist=0123456789,.()-%'], input=out.getvalue(), capture_output=True)
    return run.stdout.decode(errors='ignore').strip()


def page_tilt(words):
    """Slope of the text lines: the one that lines the most words up. 0 for a straight page."""
    pts = [((w['x0'] + w['x1']) / 2, (w['top'] + w['bottom']) / 2) for w in words]

    def score(slope):
        bins = Counter()
        for x, y in pts:
            v = (y - slope * x) / 3
            bins[int(v)] += 1
            bins[int(v + .5) + 100000] += 1          # second, shifted set of bins
        return sum(n * n for n in bins.values())

    if len(pts) < 20:
        return 0
    best = max((i / 1000 for i in range(-60, 61)), key=lambda t: (score(t), -abs(t)))
    return best if score(best) > 1.08 * score(0) else 0


def phrases_by_line(words):
    tilt = page_tilt(words)
    level = lambda w: (w['top'] + w['bottom']) / 2 - tilt * (w['x0'] + w['x1']) / 2
    lines = []
    for w in sorted(words, key=level):
        mid = level(w)
        if lines and abs(mid - lines[-1][0]) < 4:
            lines[-1][1].append(w)
        else:
            lines.append((mid, [w]))
    result = []
    for _, line in lines:
        ph = []
        for w in sorted(line, key=lambda w: w['x0']):
            h = w['bottom'] - w['top']
            if ph and w['x0'] - ph[-1]['x1'] < 0.6:        # one number stored as two pieces
                ph[-1].update(text=ph[-1]['text'] + w['text'], x1=w['x1'], bottom=max(ph[-1]['bottom'], w['bottom']),
                              conf=min(ph[-1]['conf'], w.get('conf', 100)))
            elif ph and w['x0'] - ph[-1]['x1'] < h * 0.7 and not (is_value(w['text']) and AMOUNT.match(ph[-1]['text'])):
                ph[-1].update(text=ph[-1]['text'] + ' ' + w['text'], x1=w['x1'], bottom=max(ph[-1]['bottom'], w['bottom']),
                              conf=min(ph[-1]['conf'], w.get('conf', 100)))
            else:
                ph.append(dict(text=w['text'], x0=w['x0'], x1=w['x1'], top=w['top'], bottom=w['bottom'],
                               conf=w.get('conf', 100)))
        result.append(ph)
    return result


def grid(lines):
    """Number columns are found by right edge, text columns by repeated left edge."""
    edges = sorted((p['x1'], p['x0']) for l in lines for p in l if is_value(p['text']) and len(l) > 1)
    nums = []                                   # [left, right, count]
    for x1, x0 in edges:
        if nums and x1 - nums[-1][1] < 14:
            nums[-1] = [min(nums[-1][0], x0), x1, nums[-1][2] + 1]
        else:
            nums.append([x0, x1, 1])
    nums = [c for c in nums if c[2] > 1] or nums
    texts = []
    for x0 in sorted(p['x0'] for l in lines for p in l[1:] if not is_value(p['text'])):
        if texts and x0 - texts[-1][-1] < 6:
            texts[-1].append(x0)
        else:
            texts.append([x0])
    texts = [t[0] for t in texts if len(t) > 2 and not any(c[0] - 6 <= t[0] <= c[1] for c in nums)]
    starts = [l[0]['x0'] for l in lines if l]
    left = min(starts, default=0)
    cols = sorted([(c[0], c[1], True) for c in nums] + [(x, x, False) for x in texts if x > left + 40])
    first = cols[0][0] if cols else 10**6
    rows = []
    for line in lines:
        row = {}
        for k, p in enumerate(line):
            if (k == 0 and p['x0'] < first - 40) or not cols:
                j = 0
            else:
                value = is_value(p['text'])

                def distance(i):
                    l, r, number = cols[i]
                    if value:
                        return abs(r - p['x1']) if number else abs(l - p['x0']) + 20
                    return abs((l + r) / 2 - (p['x0'] + p['x1']) / 2) if number else abs(l - p['x0'])
                over = [(min(p['x1'], r) - max(p['x0'], l), i) for i, (l, r, number) in enumerate(cols) if number]
                best = max(over, default=(0, 0))
                starts_in = [i for i, (l, r, number) in enumerate(cols)
                             if number and l - 6 <= p['x0'] and p['x1'] <= r + 10]
                if not value and starts_in:
                    j = 1 + starts_in[0]            # a label sitting inside a number column
                elif not value and best[0] > 0.5 * (cols[best[1]][1] - cols[best[1]][0]):
                    j = 1 + best[1]                 # a heading sitting above a number column
                else:
                    j = 1 + min(range(len(cols)), key=distance)
            if j in row:
                a = row[j]                  # two pieces share a column: keep both positions
                row[j] = dict(a, text=a['text'] + ' ' + p['text'], conf=min(a['conf'], p['conf']),
                              x1=p['x1'], parts=a.get('parts', [a]) + [p])
            else:
                row[j] = p
        rows.append(row)
    # labels that start at the same point belong together: follow the widest one
    labels = [(r, j, p) for r in rows for j, p in r.items() if j and not is_value(p['text'])]
    for r, j, p in labels:
        lead = max((q for q in labels if abs(q[2]['x0'] - p['x0']) < 3), key=lambda q: q[2]['x1'])
        if lead[1] != j and lead[1] not in r and j in r:
            r[lead[1]] = r.pop(j)
    used = sorted({j for r in rows for j in r})   # drop empty columns
    return [{used.index(j): p for j, p in r.items()} for r in rows]


# ---------------- layout and comparison ----------------
def boxes(p):
    return [(q['x0'], q['top'], q['x1'], q['bottom']) for q in p.get('parts', [p])]


def hex_colour(c):
    if not isinstance(c, (list, tuple)):
        c = (c,)
    if len(c) == 3 and all(isinstance(v, (int, float)) for v in c):
        rgb = c
    elif len(c) == 1 and isinstance(c[0], (int, float)):
        rgb = c * 3
    else:
        return None
    return ''.join(f'{round(max(0, min(1, v)) * 255):02X}' for v in rgb)


def bold_fonts(page):
    """Names of bold fonts, read from the font name or the weight stored inside the font."""
    names = {c['fontname'] for c in page.chars if re.search('bold|black|heavy', c['fontname'], re.I)}
    try:
        fonts = resolve1(resolve1(page.page_obj.resources).get('Font', {}))
        for font in fonts.values():
            font = resolve1(font)
            name = getattr(font.get('BaseFont'), 'name', '')
            if 'DescendantFonts' in font:
                font = resolve1(resolve1(font['DescendantFonts'])[0])
            info = resolve1(font.get('FontDescriptor')) or {}
            if 'FontFile2' not in info:
                continue
            data = resolve1(info['FontFile2']).get_data()
            for i in range(struct.unpack('>H', data[4:6])[0]):
                tag, _, offset, _ = struct.unpack('>4sIII', data[12 + 16 * i:28 + 16 * i])
                if tag == b'OS/2' and struct.unpack('>H', data[offset + 4:offset + 6])[0] >= 600:
                    names.add(name)
    except Exception:          # styling only: never stop a conversion for it
        pass
    return names


def decorate(page, rows):
    """Copy bold type, shading and ruled lines from the PDF page onto each entry."""
    bold = bold_fonts(page)
    heavy = [c for c in page.chars if c['fontname'] in bold and c['text'].strip()]
    fills, rules = [], []
    for r in page.rects + page.lines:
        if r['height'] < 1.5 and r['width'] > 10:
            rules.append(r)
        elif r.get('fill') and r['height'] > 5:
            colour = hex_colour(r.get('non_stroking_color'))
            if colour and colour not in ('FFFFFF', '000000'):
                fills.append((r, colour))
    for row in rows:
        for p in row.values():
            x0, top, x1, bottom = boxes(p)[0]
            inside = sum(x0 - 1 <= c['x0'] <= x1 and top - 2 <= c['top'] <= bottom for c in heavy)
            p['bold'] = inside > len(p['text'].replace(' ', '')) / 2
            mid_x, mid_y = (x0 + x1) / 2, (top + bottom) / 2
            for r, colour in fills:
                if r['x0'] <= mid_x <= r['x1'] and r['top'] <= mid_y <= r['bottom']:
                    p['fill'] = colour
            near = [r for r in rules if r['x0'] - 2 <= mid_x <= r['x1'] + 2]
            p['over'] = any(-2 < top - r['top'] < 4 for r in near)
            p['under'] = any(-2 < r['top'] - bottom < 4 for r in near)


def compare(xlsx, pdf_path, pages, password):
    """Read the PDF again at each entry's own position and compare it with the Excel cell."""
    wb = load_workbook(xlsx)
    doc = None
    if not pdf_path.lower().endswith(IMAGES):
        doc = pypdfium2.PdfDocument(pdf_path, password=password)
    results = []
    squash = lambda t: ''.join(c for c in t if not c.isspace() and c.isprintable())
    for k, pg in enumerate(pages, 1):
        n = pg['number']
        progress('Checking entries', k, len(pages))
        ws = wb[f'Page {n}']
        page = doc[n - 1] if doc and not pg['ocr'] else None
        usable = page is not None and page.get_rotation() == 0 and page.get_bbox()[:2] == (0, 0)
        textpage = page.get_textpage() if usable else None
        picture = None
        if pg['ocr'] and doc and shutil.which('tesseract') and doc[n - 1].get_rotation() == 0:
            picture = doc[n - 1].render(scale=300 / 72).to_pil().convert('L')
        for i, row in enumerate(pg['rows'], 1):
            for j, p in sorted(row.items()):
                cell = ws.cell(i, j + 1)
                excel = show(cell.value, cell.number_format)
                if textpage is None:
                    source, state = '', 'CHECK BY EYE'
                    if picture and excel != '-' and is_value(excel):
                        source = read_figure(picture, boxes(p)[0])
                        if source.strip(' ,.:;|_') == excel:
                            state = 'TWO READS AGREE'
                else:
                    height = page.get_height()
                    source = ' '.join(textpage.get_text_bounded(x0 + .3, height - bottom + 1.5, x1 - .3,
                                                                height - top - 1.5)
                                      for x0, top, x1, bottom in boxes(p))
                    state = 'MATCH' if squash(source) == squash(excel) else 'MISMATCH'
                p['state'] = state
                results.append((n, cell.coordinate, source.strip(), excel, state))
    if doc:
        doc.close()
    return results


# ---------------- Excel ----------------
def show(value, fmt):
    """Text exactly as Excel displays the cell."""
    if isinstance(value, str) or value is None:
        return value or ''
    if fmt == AMT_FMT:
        if value == 0:
            return '-'
        return f'({-value:,.2f})' if value < 0 else f'{value:,.2f}'
    if fmt in (IN_FMT, IN_FMT_D):
        whole, _, dec = (f'{value:.2f}' if fmt == IN_FMT_D else str(int(value))).partition('.')
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r'(\d)(?=(\d\d)+$)', r'\1,', head)
        return (head + ',' if head else '') + tail + ('.' + dec if dec else '')
    if fmt == '#,##0':
        return f'{value:,.0f}'
    if fmt.endswith('%'):
        d = len(fmt.split('.')[1]) - 1 if '.' in fmt else 0
        return f'{value * 100:.{d}f}%'
    return str(value)


def typed(t):
    """Make a number only if it will display exactly as printed; otherwise keep the text."""
    value, fmt = t, '@'
    if AMOUNT.match(t) and not INDIAN_D.match(t):
        v = float(re.sub(r'[(),]', '', t))
        value, fmt = (-v if t[0] == '(' else v), AMT_FMT
    elif t == '-':
        value, fmt = 0, AMT_FMT
    elif PERCENT.match(t):
        d = len(t[:-1].split('.')[1]) if '.' in t else 0
        value, fmt = float(t[:-1]) / 100, ('0.' + '0' * d if d else '0') + '%'
    elif INDIAN_D.match(t):
        value, fmt = float(t.replace(',', '')), IN_FMT_D
    elif INDIAN.match(t):
        value, fmt = int(t.replace(',', '')), IN_FMT
    elif WESTERN.match(t):
        value, fmt = int(t.replace(',', '')), '#,##0'
    elif re.match(r'^(0|[1-9]\d{0,11})$', t):
        value, fmt = int(t), '0'
    return (value, fmt) if show(value, fmt) == t else (t, '@')


def column_layout(pg):
    """Excel column widths proportional to where the columns sit on the PDF page."""
    cols = max((max(r) for r in pg['rows'] if r), default=0) + 1
    title = lambda r: len(r) == 1 and len(next(iter(r.values()))['text']) > 30
    widths = []
    for j in range(cols):
        here = [r[j] for r in pg['rows'] if j in r and not title(r)]
        start = min((p['x0'] for p in here), default=0)
        after = [p['x0'] for r in pg['rows'] if not title(r) for k, p in r.items() if k == j + 1]
        span = (min(after) - start) if after else max((p['x1'] - start for p in here), default=40)
        longest = max((len(p['text']) for p in here), default=4)
        widths.append(round(min(70, max(6, span / 5.2, longest * 1.05 + 1)), 1))
    return widths


def alignment(row, j, pg):
    """'center' for headings centred on the page, otherwise follow the text / number side."""
    p = row[j]
    if len(row) == 1 and abs((p['x0'] + p['x1']) / 2 - pg['width'] / 2) < pg['width'] * .05:
        return 'center'
    return 'right' if is_value(p['text']) else 'left'


def write_book(pages):
    wb = Workbook()
    wb.remove(wb.active)
    thin = Side(style='thin', color='000000')
    for pg in pages:
        ws = wb.create_sheet(f'Page {pg["number"]}')
        ws.sheet_view.showGridLines = False
        widths = pg['widths'] = column_layout(pg)
        for j, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(j + 1)].width = w
        previous = None
        for i, row in enumerate(pg['rows'], 1):
            top = min((p['top'] for p in row.values()), default=None)
            if previous is not None and top is not None:       # keep vertical gaps
                ws.row_dimensions[i].height = min(45, max(13, (top - previous) * 1.05))
            previous = top
            for j, p in row.items():
                value, fmt = typed(p['text'])
                align = p['align'] = alignment(row, j, pg)
                c = ws.cell(i, 1 if align == 'center' else j + 1, value)
                if align == 'center' and j:       # centred headings move to A and are merged
                    row_key = i
                    pg['moved'].add((row_key, j))
                if isinstance(value, str):
                    c.data_type = 's'             # never let PDF text become a formula
                c.number_format = fmt
                c.font = Font(name='Arial', size=10, bold=p.get('bold', False))
                c.alignment = Alignment(horizontal=align, vertical='bottom')
                c.border = Border(top=thin if p.get('over') else None, bottom=thin if p.get('under') else None)
                if p.get('fill'):
                    c.fill = PatternFill('solid', fgColor=p['fill'])
                if p['conf'] < 80:
                    c.fill = RED
            if len(row) == 1 and next(iter(row.values()))['align'] == 'center' and len(widths) > 1:
                fill = next(iter(row.values())).get('fill')
                for k in range(2, len(widths) + 1):
                    if fill:
                        ws.cell(i, k).fill = PatternFill('solid', fgColor=fill)
                ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=len(widths))
        ws.page_setup.orientation = 'landscape' if pg['width'] > pg['height'] else 'portrait'
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    return wb


# ---------------- verification ----------------
def fingerprint(text):
    chars = Counter(c for c in text if not c.isspace() and c.isprintable())
    nums = Counter(re.findall(r'\(?\d+(?:,\d{2,3})*(?:\.\d+)?\)?', text))
    return chars, nums


def verify(xlsx, pdf_path, pages, password):
    """Re-open the saved file and compare each sheet with a second PDF engine."""
    wb = load_workbook(xlsx)
    if all(pg['ocr'] for pg in pages):
        return []
    doc = pypdfium2.PdfDocument(pdf_path, password=password)
    failures = []
    for n, pg in enumerate(pages, 1):
        if pg['ocr']:
            continue
        excel = ' '.join(show(c.value, c.number_format) for r in wb[f'Page {n}'] for c in r)
        source = doc[n - 1].get_textpage().get_text_range()
        (ec, en), (pc, pn) = fingerprint(excel), fingerprint(source)
        pg['amounts'] = sum(pn.values())
        if ec != pc or en != pn:
            diff = list((pn - en).elements()) + list((en - pn).elements())
            failures.append(f'Page {n} differs from the PDF: {diff[:5] or dict((pc - ec) + (ec - pc))}')
    doc.close()
    return failures


def tie_out(pages):
    """Figures on a statement row that cites a schedule must appear in that schedule."""
    where = {}
    for n, pg in enumerate(pages):
        for s in re.findall(r'Schedule\s*[-–:]?\s*0?(\d{1,2})\b', pg['text']):
            where.setdefault(int(s), set()).add(n)
    issues = []
    for n, pg in enumerate(pages):
        for i, row in enumerate(pg['rows']):
            cells = [row[j]['text'] for j in sorted(row)]
            refs = [int(t) for t in cells[1:] if re.match(r'^\d{1,2}$', t)]
            amounts = [t for t in cells if AMOUNT.match(t)]
            if len(refs) != 1 or not amounts:
                continue
            targets = where.get(refs[0], set()) - {n}
            figures = [float(x.replace(',', '')) for t in targets
                       for x in re.findall(r'\d[\d,]*\.\d\d', pages[t]['text'])]
            # a statement may show the sum of two schedule figures (two partners, two schedules)
            sums = {round(x + y, 2) for k, x in enumerate(figures) for y in figures[k + 1:]}
            for a in amounts:
                number = float(re.sub(r'[(),]', '', a))
                if targets and number not in sums and not any(a in pages[t]['text'] for t in targets):
                    issues.append(f'"{cells[0]}" shows {a} on page {n + 1}, but Schedule {refs[0]} '
                                  f'(page {min(targets) + 1}) does not contain that figure.')
    return issues


# ---------------- pipeline ----------------
def add_comparison(path, results):
    wb = load_workbook(path)
    ws = wb.create_sheet('Comparison')
    for r in [('Page', 'Cell', 'PDF at that position', 'Excel shows', 'Result')] + results:
        ws.append([str(v) for v in r])
        for c in ws[ws.max_row]:
            c.data_type = 's'
            if r[-1] == 'MISMATCH':
                c.fill = RED
    for letter, w in zip('ABCDE', (7, 7, 55, 55, 15)):
        ws.column_dimensions[letter].width = w
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    ok = wb.create_sheet('Matched')            # only entries proven equal to the PDF
    for r in [('Page', 'Cell', 'Entry')] + [(n, c, x) for n, c, _, x, state in results if state in ('MATCH', 'TWO READS AGREE')]:
        ok.append([str(v) for v in r])
        for c in ok[ok.max_row]:
            c.data_type = 's'
    for letter, w in zip('ABC', (7, 7, 70)):
        ok.column_dimensions[letter].width = w
    for c in ok[1]:
        c.font = Font(bold=True)
    ok.freeze_panes = 'A2'
    wb.save(path)


def read_pages(path, password):
    """Yield (words, needs_ocr_review, reason) for each page of a PDF or image."""
    if path.lower().endswith(IMAGES):
        with Image.open(path) as img:
            total = getattr(img, 'n_frames', 1)
            for n, frame in enumerate(ImageSequence.Iterator(img), 1):
                progress('Reading', n, total)
                picture = ImageOps.exif_transpose(frame.copy()).convert('RGB')
                k = 842 / max(picture.size)
                yield ocr_words(picture), True, 'image', (picture.width * k, picture.height * k), None
        return
    with pdfplumber.open(path, password=password) as pdf:
        total = len(pdf.pages)
        for n, page in enumerate(pdf.pages, 1):
            progress('Reading', n, total)
            size = (page.width, page.height)
            words = page.dedupe_chars().extract_words(x_tolerance=1.5)
            area = sum(max(0, i['x1'] - i['x0']) * max(0, i['bottom'] - i['top']) for i in page.images)
            scanned = area > 0.5 * page.width * page.height
            if scanned:     # keep the OCR layer's own order, so letters of two lines never mix
                words = page.dedupe_chars().extract_words(x_tolerance=1.5, use_text_flow=True)
            if not words or (scanned and len(words) < 30):
                yield ocr_words(page.to_image(resolution=300).original), True, 'scan', size, page
            elif scanned:       # searchable scan: its hidden text is someone else's OCR
                yield words, True, 'searchable scan', size, page
            elif sum(not w['upright'] for w in words) > 0.2 * len(words):
                yield words, True, 'sideways text', size, page
            else:
                yield words, False, 'exact text', size, page


def convert(pdf_path, password='', instruction='', make_pdf=False):
    read_instruction(instruction)
    base = os.path.splitext(pdf_path)[0]
    final, temp = base + '_verified.xlsx', base + '_checking.xlsx'
    pages = []
    for n, (words, ocr, how, size, page) in enumerate(read_pages(pdf_path, password), 1):
        for w in words:
            w.setdefault('conf', 100)
        rows = grid(phrases_by_line(words))
        text = '\n'.join(' '.join(r[j]['text'] for j in sorted(r)) for r in rows)
        if page is not None and not ocr:
            decorate(page, rows)
        pages.append(dict(rows=rows, ocr=ocr, text=text, amounts=0, width=size[0], height=size[1], moved=set(), number=n))
        print(f'  page {n}: {how}')
    if not any(pg['rows'] for pg in pages):
        raise RuntimeError('No readable text found')
    progress('Writing the Excel file')
    write_book(pages).save(temp)
    # centred headings now live in column A
    for pg in pages:
        for i, j in pg['moved']:
            pg['rows'][i - 1] = {0: pg['rows'][i - 1][j]}
    failures = verify(temp, pdf_path, pages, password)
    results = compare(temp, pdf_path, pages, password)
    failures += [f'Page {n} cell {c}: PDF has "{a}", Excel has "{b}"'
                 for n, c, a, b, state in results if state == 'MISMATCH'][:20]
    if failures:                                   # a wrong file is never released as verified
        bad = base + '_REJECTED.xlsx'
        os.replace(temp, bad)
        if os.path.exists(final):
            os.remove(final)
        add_comparison(bad, results)
        return pages, failures, 'REJECTED - see issues', bad, results
    scanned = [str(i + 1) for i, p in enumerate(pages) if p['ocr']]
    if scanned:
        if os.path.exists(final):
            os.remove(final)
        final = base + '_NEEDS_REVIEW.xlsx'
    issues = tie_out(pages)
    skipped = []
    if instruction.strip():                        # the full file passed; now apply the instruction
        pages, skipped = select(pages, instruction)
        write_book(pages).save(temp)
        for pg in pages:
            for i, j in pg['moved']:
                pg['rows'][i - 1] = {0: pg['rows'][i - 1][j]}
        results = compare(temp, pdf_path, pages, password)
        if any(r[-1] == 'MISMATCH' for r in results):
            issues = issues + [f'CHECK: page {n} cell {c}: PDF has "{a}", Excel has "{b}"'
                               for n, c, a, b, state in results if state == 'MISMATCH']
    if issues:                                     # page sheets stay untouched; notes go separately
        wb = load_workbook(temp)
        ws = wb.create_sheet('Check notes')
        ws.column_dimensions['A'].width = 120
        for i, text in enumerate(['Differences inside the PDF itself (copied as printed):'] + issues, 1):
            cell = ws.cell(i, 1, text)
            cell.data_type = 's'
            cell.alignment = Alignment(wrap_text=True)
        wb.save(temp)
    add_comparison(temp, results)
    add_sheets(temp, pages, skipped)
    os.replace(temp, final)
    if make_pdf:                                   # a bad PDF copy must not hold back the checked Excel
        progress('Making the PDF copy')
        try:
            write_pdf(os.path.splitext(final)[0] + '.pdf', pages)
        except Exception as err:
            issues = issues + [f'PDF copy warning: {err}']
    for old in (base + '_REJECTED.xlsx',):
        if os.path.exists(old):
            os.remove(old)
    wrong = any(r[-1] == 'MISMATCH' for r in results)
    status = (f'NEEDS REVIEW - some filtered entries do not match' if wrong else
              f'NEEDS REVIEW - OCR pages {", ".join(scanned)} cannot be proven exact'
              if scanned else 'VERIFIED - every page matches the PDF text')
    if instruction.strip():
        status += f' - applied "{instruction.strip()}"'
    return pages, issues, status, final, results


# ---------------- instructions: keep only what was asked for ----------------
HEADER = re.compile(r'description|particulars|as at|year ended|figures for|31st|half|rate of|dep\.|amount', re.I)
TITLE = re.compile(r'balance sheet|profit (and|&) loss|schedule|healthcare|limited|ltd', re.I)


def read_instruction(text):
    t = (text or '').lower()
    want = dict(balance=bool(re.search(r'balance[ -]?sheet', t)),
                profit=bool(re.search(r'profit (and|&) loss|p ?& ?l\b', t)),
                schedules=not re.search(r'(without|no|exclude|skip) (the )?schedules?', t),
                financial=bool(re.search(r'balance[ -]?sheet|profit|p ?& ?l\b|financial|paragraph', t)))
    if t.strip() and not (want['balance'] or want['profit'] or want['financial']):
        raise ValueError(f'Instruction not understood: "{text}". Use: balance sheet, profit and loss, '
                         'without schedules, financial only')
    return want


def pick_pages(pages, want):
    """Pages of the requested statement, plus the schedules that statement cites."""
    if not (want['balance'] or want['profit']):
        return list(range(len(pages)))
    heading = {'balance': r'balance[ -]?sheet', 'profit': r'profit (and|&) loss'}
    main = []
    for key, pattern in heading.items():
        if want[key]:
            found = [n for n, pg in enumerate(pages)
                     if any(len(r) == 1 and re.match(pattern, next(iter(r.values()))['text'], re.I)
                            for r in pg['rows'])]
            if not found:
                raise ValueError(f'No page headed "{key}" was found in this file')
            main += found
    keep = set(main)
    if want['schedules']:
        for n in main:
            for row in pages[n]['rows']:
                cells = [row[j]['text'] for j in sorted(row)]
                refs = [t for t in cells[1:] if re.match(r'^\d{1,2}$', t)]
                amounts = [t for t in cells if AMOUNT.match(t)]
                if len(refs) != 1 or not amounts:
                    continue
                cited = [k for k, pg in enumerate(pages) if k not in main and
                         re.search(rf'Schedule\s*[-–:]?\s*0?{refs[0]}\b', pg['text'])]
                # if a heading number is repeated by mistake, prefer the page holding the figure
                exact = [k for k in cited if any(a in pages[k]['text'] for a in amounts)]
                keep.update(exact or cited)
    return sorted(keep)


def money(t):
    return bool(AMOUNT.match(t) or WESTERN.match(t) or INDIAN.match(t) or PERCENT.match(t))


def split_rows(rows):
    """Separate financial rows and their headings from paragraphs, notes and signatures."""
    has_money = [any(money(p['text']) for p in r.values()) or
                 (len(r) > 1 and any(p['text'] == '-' for p in r.values())) for r in rows]
    last = max((i for i, m in enumerate(has_money) if m), default=-1)
    kept, skipped = [], []
    for i, row in enumerate(rows):
        text = '  '.join(row[j]['text'] for j in sorted(row))
        heading = i < last and (
            (len(row) == 1 and len(text) <= 60 and not text.startswith(('(', '['))) or
            (len(row) == 1 and TITLE.search(text) and len(text) <= 100) or
            (re.match(r'schedule', text, re.I) and len(text) <= 60) or
            HEADER.search(text) and len(text) <= 120)
        (kept if has_money[i] or (heading and last >= 0) else skipped).append(row)
    return kept, skipped


def select(pages, instruction):
    want = read_instruction(instruction)
    chosen, skipped = [], []
    wanted = pick_pages(pages, want)
    for n, pg in enumerate(pages):
        if n not in wanted:
            skipped.append((n + 1, '(whole page: not part of the instruction)'))
            continue
        rows, dropped = split_rows(pg['rows']) if want['financial'] else (pg['rows'], [])
        skipped += [(n + 1, '  '.join(r[j]['text'] for j in sorted(r))) for r in dropped]
        chosen.append(dict(pg, rows=[{j: dict(p) for j, p in r.items()} for r in rows], moved=set()))
    return chosen, skipped


def data_records(pages):
    """One flat row per amount, for other software to import."""
    records = []
    for pg in pages:
        headings, title = {}, ''
        for row in pg['rows']:
            texts = [row[j]['text'] for j in sorted(row)]
            if len(row) == 1 and re.search(r'balance sheet|profit|schedule', texts[0], re.I):
                title, headings = texts[0], {}
            elif not any(money(t) for t in texts) and len(row) > 1:
                for j, p in row.items():
                    if j:
                        headings[j] = (headings.get(j, '') + ' ' + p['text']).strip()
            label = row[0]['text'] if 0 in row and not money(row[0]['text']) else ''
            for j in sorted(row):
                if money(row[j]['text']):
                    records.append((pg['number'], title, label, headings.get(j, ''), row[j]['text']))
    return records


def add_sheets(path, pages, skipped):
    wb = load_workbook(path)

    def sheet(name, head, rows, widths):
        ws = wb.create_sheet(name)
        for row in [head] + rows:
            ws.append(['' for _ in row])
            for k, v in enumerate(row):
                c = ws.cell(ws.max_row, k + 1)
                value, fmt = typed(v) if isinstance(v, str) and money(v) else (v, 'General')
                c.value, c.number_format = value, fmt
                if isinstance(value, str):
                    c.data_type = 's'
        for c in ws[1]:
            c.font = Font(bold=True)
        for k, w in enumerate(widths):
            ws.column_dimensions[get_column_letter(k + 1)].width = w
        ws.freeze_panes = 'A2'

    sheet('Data', ('Page', 'Statement', 'Particulars', 'Column', 'Value'), data_records(pages),
          (7, 36, 48, 30, 20))
    if skipped:
        sheet('Skipped', ('Page', 'Skipped text'), skipped, (7, 110))
    wb.save(path)


def write_pdf(path, pages):
    """A clean text PDF (selectable, not a picture), then read back to prove nothing was lost."""
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas
    fonts = ('Helvetica', 'Helvetica-Bold')
    for regular, bold in (('arial.ttf', 'arialbd.ttf'), ('DejaVuSans.ttf', 'DejaVuSans-Bold.ttf')):
        try:
            pdfmetrics.registerFont(TTFont('R', regular))
            pdfmetrics.registerFont(TTFont('B', bold))
            fonts = ('R', 'B')
            break
        except Exception:
            pass
    c = canvas.Canvas(path)
    for pg in pages:
        widths = column_layout(pg)
        size = landscape(A4) if pg['width'] > pg['height'] else A4
        scale = (size[0] - 56) / (sum(widths) * 6)
        x = [28]
        for w in widths:
            x.append(x[-1] + w * 6 * scale)
        c.setPageSize(size)
        y = size[1] - 36
        for row in pg['rows']:
            if y < 30:
                c.showPage()
                c.setPageSize(size)
                y = size[1] - 36
            for j, p in sorted(row.items()):
                align = alignment(row, j, pg)
                font = fonts[1 if p.get('bold') else 0]
                left, right = (28, size[0] - 28) if align == 'center' else (x[j], x[j + 1])
                points = 8.0
                room = right - left - 3
                wide = pdfmetrics.stringWidth(p['text'], font, points)
                if wide > room and len(row) > 1:
                    points *= room / wide
                c.setFont(font, points)
                if align == 'center':
                    c.drawCentredString(size[0] / 2, y, p['text'])
                elif align == 'right':
                    c.drawRightString(right - 2, y, p['text'])
                else:
                    c.drawString(left + 1, y, p['text'])
            y -= 12
        c.showPage()
    c.save()
    doc = pypdfium2.PdfDocument(path)
    written = ''.join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    doc.close()
    written = written.replace('\x02', '-').replace('\ufffe', '-')
    expected = ''.join(p['text'] for pg in pages for r in pg['rows'] for p in r.values())
    got, want = fingerprint(written)[0], fingerprint(expected)[0]
    if got != want:
        raise ValueError(f'CHECK THE PDF COPY: it does not fully match the extracted data (missing {dict(want - got)}, '
                         f'extra {dict(got - want)})')


# ---------------- live dashboard ----------------
def page_png(n):
    with PDF_LOCK:
        return render_page(n)


def render_page(n):
    path, password = STATE.get('shown') or STATE.get('path', ''), STATE.get('password', '')
    if path != STATE.get('path', ''):
        password = ''
    if path.lower().endswith(IMAGES):
        with Image.open(path) as img:
            img.seek(n)
            picture = ImageOps.exif_transpose(img.copy()).convert('RGB')
    else:
        doc = pypdfium2.PdfDocument(path, password=password)
        picture = doc[n].render(scale=1.6).to_pil()
        doc.close()
    out = io.BytesIO()
    picture.save(out, 'PNG')
    return out.getvalue()


def table(pg):
    widths = pg.get('widths', [10])
    out = ['<table><colgroup>' + ''.join(f'<col style="width:{w * 7:.0f}px">' for w in widths)
           + f'</colgroup>']
    headings = {}
    for i, row in enumerate(pg['rows']):
        texts = [row[j]['text'] for j in sorted(row)]
        amounts = [[headings.get(j, ''), row[j]['text']] for j in sorted(row) if j and money(row[j]['text'])]
        if not any(money(t) for t in texts) and len(row) > 1:
            for j, p in row.items():
                if j:
                    headings[j] = (headings.get(j, '') + ' ' + p['text']).strip()
        out.append('<tr>')
        if len(row) == 1 and next(iter(row.values())).get('align') == 'center':
            cells = [(next(iter(row.values())), len(widths))]
        else:
            cells = [(row.get(j), 1) for j in range(len(widths))]
        for p, span in cells:
            if p is None:
                out.append('<td></td>')
                continue
            style = f'text-align:{p.get("align", "left")};'
            style += 'font-weight:bold;' if p.get('bold') else ''
            style += f'background:#{p["fill"]};color:#000;' if p.get('fill') else ''
            style += 'border-top:1px solid;' if p.get('over') else ''
            style += 'border-bottom:1px solid;' if p.get('under') else ''
            out.append(f'<td colspan="{span}" class="{p.get("state", "")[:2]}" style="{style}">'
                       f'{html.escape(p["text"])}</td>')
        if amounts and 0 in row and not money(row[0]['text']):
            data = html.escape(json.dumps([pg['number'], i, row[0]['text'], amounts]))
            out.append(f'<td style="width:210px"><select class="asi" data-row="{data}"></select></td>')
        out.append('</tr>')
    return ''.join(out) + '</table>'


ASI_ITEMS = r'''{"A":[["A_1","Schedule Despatch (DSL) No."],["A_2","PSL No."],["A_3","Scheme code (Census-1, Sample-2)"],["A_4","Industry code as per frame (NIC-2008, 4-digit)"],["A_5","Industry code as per return (NIC-2008, 5-digit)"],["A_6","Description of Industry"],["A_7","State code"],["A_8","District code"],["A_9","Sector (Rural-1, Urban-2)"],["A_10","RO/SRO code"],["A_11","No. of units"],["A_12","Status of unit (code)"]],"B":[["B_1","Name of industrial undertaking"],["B_1_1","Vill./Town (factory)"],["B_1_2","District name (factory)"],["B_1_3","State name (factory)"],["B_1_4","PIN code (factory)"],["B_1_5","Email Id"],["B_1_6","Mobile number"],["B_2","Type of organisation (code)"],["B_3","Corporate Identification Number (CIN)"],["B_4","ISO 14000 certification (yes-1, no-2)"],["B_5","Year of initial production"],["B_6","Accounting year"],["B_7","Number of months of operation"],["B_8","Share capital includes foreign entities (yes-1, no-2)"],["B_9","R&D unit in factory (DSIR-1, others-2, no-3)"],["B_9_1-9_3","R&D employees: male / female / transgender"],["B_10_1-10_4","Contact person: name, designation, email, mobile"],["B_11","Formal training offered (yes-1, no-2)"],["B_11_1-11_3","Employees trained: male / female / transgender"],["B_12","GSTIN"]],"C":[["C_1","Land"],["C_2","Land improvement"],["C_3","Building"],["C_4","Plant and machinery"],["C_5","Transport"],["C_6","Pollution control"],["C_7","ICT equipment"],["C_8","Software"],["C_9","R&D / IPP"],["C_10","Others"],["C_11","Capital WIP"]],"D":[["D_1","Raw and packing material"],["D_2","Fuels"],["D_3","Spares, stores"],["D_5","Semi-finished / WIP"],["D_6","Finished goods"],["D_8","Cash and bank"],["D_9","Debtors"],["D_10","Other current assets"],["D_12","Creditors"],["D_13","Cash credit / overdraft"],["D_14","Other current liabilities"],["D_17","Outstanding loans"]],"E":[["E_4","Direct workers wages"],["E_5","Contract workers"],["E_7","Managerial"],["E_8","Other employees"],["E_11","Bonus"],["E_12","PF and funds"],["E_13","Welfare"]],"F":[["F1","Work done by others"],["F2I","Building repair"],["F2II","Other repair"],["F3","Operating expenses"],["F4","Own construction material"],["F5","Insurance"],["F6","Rent, machinery"],["F7","R&D"],["F8","Rent, buildings"],["F9","Rent, land / royalty"],["F10","Interest paid"],["F11","Goods bought for resale"],["F12","Inward freight, road"],["F13","Inward freight, other"],["F14","Outward freight, road"],["F15","Outward freight, other"]],"G":[["G1","Manufacturing services"],["G2","Other services"],["G3","Electricity sold"],["G4","Own construction"],["G6","Rent received, machinery"],["G8","Rent received, building"],["G9","Rent received, land"],["G10","Interest received"],["G11","Resale of goods"],["G12","Subsidies"]],"H":[["H_1","Major basic item 1 (indigenous)"],["H_2","Major basic item 2"],["H_3","Major basic item 3"],["H_4","Major basic item 4"],["H_5","Major basic item 5"],["H_6","Major basic item 6"],["H_7","Major basic item 7"],["H_8","Major basic item 8"],["H_9","Major basic item 9"],["H_10","Major basic item 10"],["H_11","Other basic items (indigenous)"],["H_12","Total basic items (1 to 11)"],["H_13","Non-basic chemicals - all kinds"],["H_14","Packing items"],["H_15","Electricity own generated"],["H_16","Electricity purchased & consumed"],["H_17","Petrol, diesel, oil, lubricants consumed"],["H_18","Coal consumed"],["H_19","Gas consumed"],["H_20","Other fuel consumed"],["H_21","Consumable store"],["H_22","Total non-basic items (13 to 21)"],["H_23","Total inputs (12 + 22)"],["H_24","Additional requirement of electricity (unmet demand)"]],"I":[["I_1","Major imported item 1"],["I_2","Major imported item 2"],["I_3","Major imported item 3"],["I_4","Major imported item 4"],["I_5","Major imported item 5"],["I_6","Other imported items"],["I_7","Total imports consumed (1 to 6)"]],"J":[["J_1",""],["J_2",""],["J_3",""],["J_4",""],["J_5",""],["J_6",""],["J_7",""],["J_8",""],["J_9",""],["J_10",""],["J_11","Other products/by-products (aggregate)"],["J_12","Total (items 1 to 11)"],["J_13","Share (%) of products/by-products directly exported"]],"K":[["K_1","Factory used computer(s) during the year?"],["K_2","Factory used the internet during the year?"],["K_3","Factory has a website as on date of survey?"],["K_4","Factory received orders via the internet during the year?"],["K_5","Factory placed orders for business purpose via the internet?"],["K_6","Factory connected to internet via narrowband / fixed / mobile broadband?"],["K_7","Factory has a LAN as on date of survey?"],["K_manual_1","3.12.1 Block-K: item 1: Which of the following digital infrastructure have been used in the establishment during the ref"],["K_manual_2","3.12.2 Block-K: item 2: For what primary purpose(s) has the factory utilized smart sensors and connected IoT devices on "],["K_manual_3","3.12.3 Block-K: item 3: In which specific area(s) of the operations has the establishment actively used Artificial Intel"],["K_manual_4","3.12.4 Block-K: item 4: How does the factory describe the level of automation across the manufacturing processes during "],["K_manual_5","3.12.5 Block-K: item 5: How has the factory used robotics across the manufacturing processes during the reference period"],["K_manual_6","3.12.5 Block-K: item 6: What is the primary reason the factory does not adopt, or struggles to scale up, modern technolo"]],"L":[["L_1","Electrical saving?"],["L_2","Coal saving?"],["L_3","Oil saving?"],["L_4","Gas saving?"],["L_manual_1","3.13.1 Block-L: item 1: whether the establishment conducted energy audit or assessment during the reference period? The "],["L_manual_2","3.13.2 Block-L: item 2 : whether the establishment installed equipment or any retrofits for the primary purpose of impro"],["L_manual_3","3.13.3 Block-L: item 3: What is the main reason this establishment has not adopted energy efficiency measures? If the es"],["L_manual_4","3.13.4 Block-L: item 4: whether any on-site renewable energy source operational and powering the factory during the refe"],["L_manual_5","3.13.5 Block-L: item 5: what is (are) the primary type of renewable energy operational at the factory? (Select all that "],["L_manual_6","3.13.6 Block-L: item 6: what is the total installed capacity of the on-site renewable energy system(s) in the establishm"]],"P2":[["P2_1","Apr, 2025"],["P2_2","May, 2025"],["P2_3","Jun, 2025"],["P2_4","Jul, 2025"],["P2_5","Aug, 2025"],["P2_6","Sep, 2025"],["P2_7","Oct, 2025"],["P2_8","Nov, 2025"],["P2_9","Dec, 2025"],["P2_10","Jan, 2026"],["P2_11","Feb, 2026"],["P2_12","Mar, 2026"]]}'''
ASI_JS = r'''const ITEMS=__ITEMS__;
let mem={};try{mem=JSON.parse(localStorage.asi||'{}')}catch(e){}
const list=document.querySelectorAll('select.asi'),key=s=>{const d=JSON.parse(s.dataset.row);return d[0]+'|'+d[1]+'|'+d[2]};
for(const s of list){s.add(new Option('ASI item',''));
for(const b in ITEMS){const g=document.createElement('optgroup');g.label='Block '+b;for(const[k,n]of ITEMS[b])g.append(new Option(k.replace('_','')+' '+n,k));s.append(g)}
s.value=mem[key(s)]||'';s.onchange=()=>{mem[key(s)]=s.value;try{localStorage.asi=JSON.stringify(mem)}catch(e){}count()}}
function count(){const bar=document.getElementById('blocks');if(!list.length){bar.textContent='';return}
bar.replaceChildren(...Object.entries(ITEMS).map(([b,v])=>{const n=[...list].filter(s=>v.some(x=>x[0]===s.value)).length,c=document.createElement('span');c.textContent=(b=='P2'?'Part II':'Block '+b)+': '+n;if(n)c.className='has';return c}))}
count();
function asiCsv(){const q=v=>'"'+String(v).replace(/^(?=[=+@]|-(?![\d,.]+$))/,"'").replace(/"/g,'""')+'"',out=[['page','section','entry','column','value','item','original']];
for(const s of list){if(!s.value)continue;const[p,i,label,am]=JSON.parse(s.dataset.row);for(const[h,v]of am)out.push([p,'TrueScan',label,h,v,s.value,i])}
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([out.map(r=>r.map(q).join(',')).join('\n')],{type:'text/csv'}));a.download='truescan_asi.csv';a.click()}'''


def asi_script():
    return ASI_JS.replace('__ITEMS__', ASI_ITEMS)


MINERU_PANEL = """<h2>MinerU scan</h2>
<p>Choose a file in the box at the top, then <button onclick="mineru()" id="mub">Scan with MinerU</button></p>
<p id="mus" role="status"></p>
<iframe id="muo" sandbox="" title="MinerU result" hidden style="width:100%;height:75vh;border:1px solid var(--l);background:#fff"></iframe>
<script>async function mineru(){const x=f.files[0];if(!x){mus.textContent='Choose a file first';return}
mub.disabled=true;muo.hidden=true;const t=Date.now(),tick=setInterval(()=>mus.textContent='MinerU is reading '+x.name+' · '+Math.round((Date.now()-t)/1000)+' s',1000);
try{const r=await fetch('/mineru',{method:'POST',body:x,headers:{'X-Name':encodeURIComponent(x.name)}}),body=await r.text();clearInterval(tick);
if(r.ok){muo.srcdoc=body;muo.hidden=false;mus.textContent='Result for '+x.name+'. Check the figures against the original.'}else mus.textContent=body}
catch(e){clearInterval(tick);mus.textContent='The scan did not finish. Check that TrueScan is still running.'}
mub.disabled=false}</script>"""


def mineru_html(path, folder):
    """Run MinerU on one file and return its result as a small web page."""
    tool = shutil.which('mineru-kit')
    if not tool:
        raise RuntimeError('MinerU is not installed. Run: pip install "mineru>=4.0,<5" markdown')
    import markdown
    out = os.path.join(folder, 'result.md')
    run = subprocess.run([tool, 'parse', path, '-o', out, '--tier', os.environ.get('MINERU_TIER', 'standard')],
                         capture_output=True, text=True, errors='replace', timeout=3600)
    if run.returncode or not os.path.exists(out):
        lines = (run.stderr or run.stdout).strip().splitlines()
        raise RuntimeError(lines[-1] if lines else 'no result was produced')
    with open(out, encoding='utf-8') as f:
        body = markdown.markdown(f.read(), extensions=['tables'])
    return ('<!doctype html><meta charset="utf-8"><style>body{font:14px Arial,sans-serif;margin:12px;'
            'color:#13233f;background:#fff}table{border-collapse:collapse}td,th{border:1px solid #bcd6d1;'
            'padding:3px 6px}img{display:none}</style>' + body)


def dashboard():
    e = html.escape
    body = []
    for pg in STATE['pages']:
        n = pg['number'] - 1
        states = Counter(p.get('state') for r in pg['rows'] for p in r.values())
        summary = ' · '.join(f'{v} {k.lower()}' for k, v in states.items() if k)
        body.append(f'<h3>Page {n + 1}: {summary}</h3><div class="pair">'
                    f'<img loading="lazy" src="/page/{n}.png?v={STATE["version"]}" alt="Page {n + 1}">'
                    f'<div>{table(pg)}</div></div>')
    issues = ''.join(f'<li>{e(i)}</li>' for i in STATE['issues'])
    excel = ('<a href="/excel">Download Excel</a>' if STATE.get('file') else '')
    if STATE.get('file') and os.path.exists(os.path.splitext(STATE['file'])[0] + '.pdf'):
        excel += ' · <a href="/pdf">Download PDF</a>'
    if STATE.get('file'):
        excel += ' · <button onclick="asiCsv()">Download ASI choices</button>'
    return f'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>TrueScan: ASI 2025-26</title><style>:root{{color-scheme:light dark;--bg:#eef5f4;--p:#fff;--t:#13233f;--g:#0f7b6c;--n:#16306b;--l:#bcd6d1}}
@media(prefers-color-scheme:dark){{:root{{--bg:#0f1a24;--p:#172634;--t:#e6f0f2;--l:#2f4b55}}}}
body{{font:14px "Noto Sans",Arial,sans-serif;margin:0;padding:0 14px 24px;background:var(--bg);color:var(--t)}}
header{{margin:0 -14px;padding:16px;background:var(--n);color:#fff;border-bottom:6px solid var(--g)}}
header h1{{margin:0;font:700 22px "Noto Serif",Georgia,serif}}header p{{margin:4px 0 0}}
h2{{font-size:16px;border-left:5px solid var(--g);padding-left:8px}}h3{{font-size:14px}}
.up{{background:var(--p);border:1px solid var(--l);padding:10px}}
input,select,button{{font:inherit;padding:7px;border:1px solid var(--l);border-radius:4px;background:var(--p);color:var(--t);max-width:100%}}
button{{background:var(--g);color:#fff;border:0;font-weight:700}}a{{color:var(--g)}}
#blocks{{display:flex;flex-wrap:wrap;gap:4px;position:sticky;top:0;background:var(--bg);padding:6px 0;z-index:2}}
#blocks span{{border:1px solid var(--l);background:var(--p);padding:4px 9px;border-radius:4px}}#blocks .has{{background:var(--g);color:#fff}}
.pair{{display:flex;gap:14px;flex-wrap:wrap;align-items:flex-start}}.pair>*{{flex:1 1 420px;min-width:0}}
img{{max-width:100%;background:#fff;border:1px solid var(--l)}}.pair>div{{overflow-x:auto;background:var(--p)}}
table{{border-collapse:collapse;table-layout:fixed}}td{{padding:3px 5px;white-space:nowrap;border-bottom:1px solid var(--l)}}
.MI{{outline:2px solid #d22}}.CH{{outline:1px dashed #d90}}</style>
<header><h1>Annual Survey of Industries 2025-26</h1>
<p>TrueScan: read a unit’s accounts and tag each line to a schedule item</p></header>
<h2>{e(STATE["status"])}</h2>
<div id="pbox" hidden><progress id="pbar" max="1" style="width:100%;height:18px"></progress><p id="ptext"></p></div>
<p class="up"><input type="file" id="f" accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.bmp">
<input type="password" id="pw" placeholder="PDF password, if any">
<input id="ins" size="38" placeholder="Instruction, e.g. balance sheet only" value="{e(STATE.get("instruction", ""))}">
<button onclick="send()">Upload and compare</button> {excel}</p>
<p>Only this browser can see your upload. It is deleted after an hour without use.</p><p><a href="/unit">HR, balance sheet and other data</a></p><ul>{issues}</ul>{MINERU_PANEL}<div id="blocks"></div>{"".join(body)}
<script>async function send(){{let x=f.files[0];if(!x)return;
let r=await fetch('/upload',{{method:'POST',body:x,headers:{{'X-Name':encodeURIComponent(x.name),
'X-Password':encodeURIComponent(pw.value),'X-Instruction':encodeURIComponent(ins.value)}}}});
if(!r.ok)document.querySelector('h2').textContent=await r.text()}}
setInterval(async()=>{{let v=await(await fetch('/version')).text();
if(v!='{STATE["version"]}')location.reload();
let p=await(await fetch('/progress',{{cache:'no-store'}})).json();pbox.hidden=!p.stage;if(!p.stage)return;
if(p.total){{pbar.max=p.total;pbar.value=p.page-1}}else pbar.removeAttribute('value');
ptext.textContent=p.stage+(p.total?' · page '+p.page+' of '+p.total:'')+' · '+Math.floor(p.seconds/60)+' min '+p.seconds%60+' s'}},2000)</script><script>{asi_script()}</script>'''


def records():
    """Every entry with its result, for index.html."""
    file = STATE.get('file', '')
    return {'version': STATE['version'], 'status': STATE['status'], 'issues': STATE['issues'],
            'excel': bool(file) and os.path.exists(file),
            'pdf': bool(file) and os.path.exists(os.path.splitext(file)[0] + '.pdf'),
            'entries': [[pg['number'], f'{get_column_letter(j + 1)}{i}', p['text'], p.get('state', '')]
                        for pg in STATE['pages'] for i, row in enumerate(pg['rows'], 1)
                        for j, p in sorted(row.items())]}


def remove_session(sid):
    state = SESSIONS.pop(sid, None)
    if state:
        shutil.rmtree(os.path.join('uploads', sid), ignore_errors=True)


def clean_up():
    """Delete workspaces nobody has used for an hour."""
    for sid, state in list(SESSIONS.items()):
        if time.time() - state['seen'] > IDLE_LIMIT:
            remove_session(sid)


def process(state):
    CURRENT.state = state
    try:
        sync(state['path'], state['password'], state['instruction'], True)
    except Exception as err:
        state.update(status=f'Could not read this file: {err}', version=state['version'] + 1)
    finally:
        state['progress'] = None
        JOBS.release()


class Handler(BaseHTTPRequestHandler):
    def workspace(self):
        """Online, each browser gets a random secret cookie and sees only its own files."""
        self.cookie = None
        if not self.server.online:
            CURRENT.state = LOCAL_STATE
            return
        found = re.search(r'(?:^|; )ts=([A-Za-z0-9_-]{32})', self.headers.get('Cookie', ''))
        self.sid = found[1] if found else secrets.token_urlsafe(24)
        if not found:
            secure = '; Secure' if self.headers.get('X-Forwarded-Proto') == 'https' else ''
            self.cookie = f'ts={self.sid}; Path=/; HttpOnly; SameSite=Strict{secure}'
        CURRENT.state = SESSIONS.get(self.sid) or blank_state()
        CURRENT.state['seen'] = time.time()

    def signed_in(self):
        """Online mode: every request needs the shared password."""
        password = self.server.password
        if not password:
            return True
        kind, _, token = self.headers.get('Authorization', '').partition(' ')
        try:
            given = base64.b64decode(token).decode().partition(':')[2]
        except Exception:
            given = ''
        if kind == 'Basic' and hmac.compare_digest(given.encode(), password.encode()):
            return True
        time.sleep(1)                      # slows down password guessing
        self.reply(b'Password required', code=401, extra={'WWW-Authenticate': 'Basic realm="TrueScan"'})
        return False

    def local(self):
        """Refuse requests that did not come from this dashboard."""
        port = self.server.server_address[1]
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        origin = self.headers.get('Origin')
        if self.server.online:             # public address: the page and the request must share it
            return not origin or origin.split('//')[-1] == self.headers.get('Host')
        return self.headers.get('Host') in hosts and (not origin or origin.split('//')[-1] in hosts)

    def reply(self, data, kind='text/html; charset=utf-8', code=200, extra=None):
        self.send_response(code)
        headers = {'Content-Type': kind, 'Content-Length': str(len(data)), 'Cache-Control': 'no-store',
                   **(extra or {})}
        if getattr(self, 'cookie', None):
            headers['Set-Cookie'] = self.cookie
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.signed_in():
            return
        if not self.local():
            return self.reply(b'refused', code=403)
        self.workspace()
        page = re.match(r'/page/(\d+)\.png', self.path)
        if self.path == '/unit':
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data.html'), 'rb') as f:
                self.reply(f.read())
        elif self.path == '/app':
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html'), 'rb') as f:
                self.reply(f.read())
        elif self.path == '/data':
            self.reply(json.dumps(records()).encode(), 'application/json')
        elif self.path == '/progress':
            now = STATE.data().get('progress')
            now = dict(now, seconds=int(time.time() - now['start'])) if now else {}
            self.reply(json.dumps(now).encode(), 'application/json')
        elif self.path == '/version':
            self.reply(str(STATE['version']).encode())
        elif page and int(page[1]) in [pg['number'] - 1 for pg in STATE['pages']]:
            self.reply(page_png(int(page[1])), 'image/png')
        elif self.path == '/excel' and os.path.exists(STATE.get('file', '')):
            with open(STATE['file'], 'rb') as f:
                name = os.path.basename(STATE['file'])
                self.reply(f.read(), 'application/octet-stream',
                           extra={'Content-Disposition': f'attachment; filename="{name}"'})
        elif self.path == '/pdf' and os.path.exists(os.path.splitext(STATE.get('file', ''))[0] + '.pdf'):
            out = os.path.splitext(STATE['file'])[0] + '.pdf'
            with open(out, 'rb') as f:
                self.reply(f.read(), 'application/pdf',
                           extra={'Content-Disposition': f'attachment; filename="{os.path.basename(out)}"'})
        else:
            self.reply(dashboard().encode())

    def extract_data(self, name, size):
        """Read one unit file and return its rows; the file is not kept."""
        if not self.local() or not 0 < size <= 25_000_000:
            return self.reply(b'Choose a file up to 25 MB', code=400)
        if self.server.online and not JOBS.acquire(blocking=False):
            return self.reply(b'Server busy, try again in a minute', code=429)
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, name or 'upload')
                with open(path, 'wb') as f:
                    f.write(self.rfile.read(size))
                self.send_response(200)
                self.send_header('Content-Type', 'application/x-ndjson')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Accel-Buffering', 'no')
                if self.cookie:
                    self.send_header('Set-Cookie', self.cookie)
                self.end_headers()
                events = extract.stream(self.headers.get('X-Kind', ''), path)
                try:
                    while True:
                        with PDF_LOCK:             # held while reading, not while sending
                            event = next(events, None)
                        if event is None:
                            break
                        self.wfile.write((json.dumps(event, default=str) + '\n').encode())
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as err:
                    self.wfile.write((json.dumps({'error': f'Could not read this file: {err}'}) + '\n').encode())
                finally:
                    with PDF_LOCK:
                        events.close()
        finally:
            if self.server.online:
                JOBS.release()

    def scan_mineru(self, name, size):
        if (not self.local() or not 0 < size <= 25_000_000
                or not name.lower().endswith(('.pdf',) + IMAGES)):
            return self.reply(b'Choose a PDF or image up to 25 MB', 'text/plain', 400)
        if self.server.online and not JOBS.acquire(blocking=False):
            return self.reply(b'Server busy, try again in a minute', 'text/plain', 429)
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, name)
                with open(path, 'wb') as f:
                    f.write(self.rfile.read(size))
                try:
                    page = mineru_html(path, folder)
                except Exception as err:
                    return self.reply(f'MinerU could not read this file: {err}'.encode(),
                                      'text/plain; charset=utf-8', 500)
                self.reply(page.encode('utf-8'))
        finally:
            if self.server.online:
                JOBS.release()

    def do_POST(self):
        if not self.signed_in():
            return
        self.workspace()
        clean_up()
        size = int(self.headers.get('Content-Length', 0))
        name = os.path.basename(unquote(self.headers.get('X-Name', '')).replace('\\', '/'))
        name = re.sub(r'[^\w. -]', '_', name)
        if self.path == '/extract':
            return self.extract_data(name, size)
        if self.path == '/mineru':
            return self.scan_mineru(name, size)
        if (not self.local() or self.path != '/upload' or not 0 < size <= 25_000_000
                or not name.lower().endswith(('.pdf',) + IMAGES)):
            return self.reply(b'refused', code=400)
        state, folder = CURRENT.state, 'uploads'
        if self.server.online:
            if self.sid not in SESSIONS and len(SESSIONS) >= MAX_SESSIONS:
                return self.reply(b'Server busy, try again later', code=429)
            if not JOBS.acquire(blocking=False):
                return self.reply(b'Server busy, try again in a minute', code=429)
            SESSIONS[self.sid] = state
            shutil.rmtree(os.path.join('uploads', self.sid), ignore_errors=True)
            folder = os.path.join('uploads', self.sid, str(state['job'] + 1))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, 'wb') as f:
            f.write(self.rfile.read(size))
        state.update(path=path, password=unquote(self.headers.get('X-Password', '')), fresh=True,
                     instruction=unquote(self.headers.get('X-Instruction', '')), job=state['job'] + 1,
                     pages=[], issues=[], file='', progress=None, status=f'Reading {name}...', version=state['version'] + 1)
        if self.server.online:
            threading.Thread(target=process, args=(state,), daemon=True).start()
        self.reply(b'ok')

    def log_message(self, *a):
        pass


def sync(path, password='', instruction='', make_pdf=False):
    job = STATE.get('job')
    progress('Waiting for another file to finish')
    with PDF_LOCK:
        progress('Turning the pages upright')
        try:
            shown = align(path, password)
        except Exception as err:                 # read the file as it came
            shown = path
            print(f'  could not align: {err}')
        pages, issues, status, out, results = convert(shown, password if shown == path else '', instruction, make_pdf)
    if STATE.get('job') != job:            # uploaded again meanwhile: show the newer file
        return
    matched = sum(r[-1] == 'MATCH' for r in results)
    agreed = sum(r[-1] == 'TWO READS AGREE' for r in results)
    status += f' ({matched} of {len(results)} entries matched by position)'
    if agreed:
        status += f' - {agreed} scanned entries read the same twice, {len(results) - matched - agreed} to check by eye'
    STATE.update(pages=pages, issues=issues, status=status, file=out, path=path, shown=shown, password=password,
                 version=STATE['version'] + 1, time=time.strftime('%H:%M:%S'))
    STATE.data()['progress'] = None
    print(f'\n{status}\nSaved: {out}')
    for i in issues:
        print('  ! ' + i)


def digest(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    a = argparse.ArgumentParser()
    a.add_argument('pdf', nargs='?')
    a.add_argument('--once', action='store_true')
    a.add_argument('--password', default='')
    a.add_argument('--instruction', default='')
    a.add_argument('--pdf', dest='make_pdf', action='store_true')
    a.add_argument('--port', type=int, default=int(os.environ.get('PORT', 8000)))
    a.add_argument('--online', action='store_true')
    args = a.parse_args()
    if args.once:
        if not args.pdf:
            a.error('--once needs a file')
        try:
            sync(args.pdf, args.password, args.instruction, args.make_pdf)
        except ValueError as err:
            sys.exit(str(err))
        sys.exit(1 if STATE['status'].startswith('REJECTED') else 0)
    password = os.environ.get('TRUESCAN_PASSWORD', '') if args.online else ''
    if password and len(password) < 12:
        sys.exit('TRUESCAN_PASSWORD must be at least 12 characters (or leave it unset)')
    server = ThreadingHTTPServer(('0.0.0.0' if args.online else '127.0.0.1', args.port), Handler)
    server.password, server.online = password, args.online
    if args.online:
        shutil.rmtree('uploads', ignore_errors=True)     # nothing survives a restart

        def sweeper():
            while True:
                time.sleep(300)
                clean_up()
        threading.Thread(target=sweeper, daemon=True).start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{args.port}'
    print(f'Dashboard: {url}   (Ctrl+C to stop)')
    seen = None
    STATE.update(path=args.pdf or '', password=args.password, status='Upload a PDF or image', instruction=args.instruction)
    if not args.online:
        webbrowser.open(url)
    try:
        while True:
            try:
                path = STATE['path']
                now = (path, digest(path)) if path else None
                if now != seen or STATE.pop('fresh', False):
                    if path:
                        sync(path, STATE['password'], STATE['instruction'], True)
                    seen = now
            except Exception as err:       # half-copied PDF, or Excel file left open: retry
                msg = f'Waiting to retry: {err}'
                if STATE['status'] != msg:
                    STATE.update(status=msg, version=STATE['version'] + 1)
                    print(msg)
            time.sleep(2)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == '__main__':
    main()
