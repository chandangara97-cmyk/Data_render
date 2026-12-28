"""TrueScan web server. Run with: python portal_server.py"""
import base64
import hmac
import html
import json
import os
import tempfile
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import groupby
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pypdfium2
import mineru_scan
import hr_reader
import placer
import localdb

STATE = {'busy': False, 'done': 0, 'total': 0, 'now': '', 'start': 0, 'job': ''}
LOCK = threading.Lock()
JOBS = {}
MAX_UPLOAD = int(os.environ.get('MAX_UPLOAD_MB', '100')) * 1024 * 1024
PAGE = Path(__file__).with_name('index.html')


def allowed_host(header):
    host = (header or '').split(':', 1)[0].lower().rstrip('.')
    allowed = {'127.0.0.1', 'localhost'}
    configured = os.environ.get('APP_HOSTS', '')
    allowed.update(x.strip().lower().rstrip('.') for x in configured.split(',') if x.strip())
    render_host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').lower().rstrip('.')
    if render_host:
        allowed.add(render_host)
    return host in allowed


def authorized(header):
    """Any user name is accepted; the password must equal APP_PASSWORD when that is set."""
    password = os.environ.get('APP_PASSWORD', '')
    if not password:
        return True
    try:
        kind, value = (header or '').split(' ', 1)
        given = base64.b64decode(value).split(b':', 1)[1]
    except (ValueError, IndexError):
        return False
    return kind.lower() == 'basic' and hmac.compare_digest(given, password.encode('utf-8'))


def scan(source, folder):
    """Parse the complete document in one MinerU job and preserve page/table cells."""
    STATE.update(now='Checking document and preparing pages', done=0, total=0)
    with tempfile.TemporaryDirectory() as normalized_folder:
        normalized = mineru_scan.as_pdf(str(source), '', normalized_folder)
        pdf = pypdfium2.PdfDocument(str(normalized))
        total = len(pdf)
        pdf.close()
        if not total:
            raise RuntimeError('The uploaded document contains no pages')
        STATE.update(now=f'Submitting all {total} pages to MinerU', done=0, total=total)
        # One parse for the entire PDF: avoids model reloads and retains cross-page context.
        pages = mineru_scan.scan(normalized)
    STATE.update(now='Preparing extracted tables and text', done=total, total=total)
    blocks = []
    for page_idx, rows in enumerate(pages):
        for table, group in groupby(rows, key=lambda r: r.get('table')):
            if table is not None:
                body = ''.join(
                    '<tr>' + ''.join('<td>' + html.escape(str(cell or '')) + '</td>'
                                     for cell in row.get('cells') or []) + '</tr>'
                    for row in group)
                blocks.append({'type': 'table', 'table_body': f'<table>{body}</table>', 'page_idx': page_idx})
                continue
            for row in group:
                cells = row.get('cells') or []
                if not cells:
                    continue
                blocks.append({'type': 'text', 'text': str(cells[0]),
                               'text_level': 1 if row.get('heading') else 0,
                               'page_idx': page_idx})
    return blocks


def work(job, name, data):
    try:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, 'input' + Path(name).suffix.lower())
            source.write_bytes(data)
            result = scan(source, folder)
            JOBS[job] = (200, json.dumps(result, ensure_ascii=False).encode('utf-8'))
    except Exception as err:
        traceback.print_exc()
        JOBS[job] = (500, json.dumps({'error': str(err)}, ensure_ascii=False).encode('utf-8'))
    finally:
        STATE['busy'] = False
        LOCK.release()


class Handler(BaseHTTPRequestHandler):
    def refused(self):
        if not allowed_host(self.headers.get('Host')):
            self.send(403, b'{"error":"Host not allowed"}')
        elif self.path != '/health' and not authorized(self.headers.get('Authorization')):
            self.send_response(401)
            self.send_header('WWW-Authenticate', 'Basic realm="TrueScan"')
            self.send_header('Content-Length', '0')
            self.end_headers()
        else:
            return False
        return True

    def send(self, code, body, kind='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.refused():
            return
        if self.path == '/health':
            return self.send(200, json.dumps({
                'ok': True, 'mineru_tier': os.environ.get('MINERU_TIER', 'standard'),
                'ocr_mode': os.environ.get('MINERU_OCR_MODE', 'auto')
            }).encode())
        if self.path == '/progress':
            seconds = int(time.time() - STATE['start']) if STATE['busy'] else 0
            return self.send(200, json.dumps({**STATE, 'seconds': seconds}).encode())
        if self.path.startswith('/result/'):
            job = self.path[len('/result/'):].split('?', 1)[0]
            if job in JOBS:
                return self.send(*JOBS[job])
            return self.send(202 if STATE['busy'] and STATE.get('job') == job else 404, b'{}')
        path = self.path.split('?')[0]
        if path.startswith('/db/'):
            return self.send(200, json.dumps(localdb.get(path[4:])).encode('utf-8'))
        if path == '/vikesh.css' or path.startswith('/vendor/'):
            file = PAGE.parent / ('vendor' if 'vendor' in path else '') / Path(path).name
            if file.is_file():
                return self.send(200, file.read_bytes(), 'text/css' if path.endswith('.css') else 'text/javascript')
        if path == '/':
            return self.send(200, PAGE.read_bytes(), 'text/html')
        if path == '/hr_data.html':
            return self.send(200, PAGE.with_name('hr_data.html').read_bytes(), 'text/html')
        if self.path.split('?')[0] == '/synonyms.json':
            return self.send(200, PAGE.with_name('synonyms.json').read_bytes())
        if path == '/live':
            return self.send(200, PAGE.with_name('asi_live.html').read_bytes(), 'text/html')
        return self.send(404, b'{}')

    def change(self):
        if self.refused():
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not self.path.startswith('/db/') or size < 0 or size > MAX_UPLOAD:
                raise ValueError('Not allowed')
            value = json.loads(self.rfile.read(size)) if size else None
            done = localdb.write(self.command, self.path[4:], value)
            return self.send(200, json.dumps(done).encode('utf-8'))
        except Exception as err:
            return self.send(400, json.dumps({'error': str(err)}).encode())

    do_PUT = do_PATCH = do_DELETE = change

    def do_POST(self):
        if self.refused():
            return
        name = Path(unquote(self.headers.get('X-Name', ''))).name
        if self.path == '/place':
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size <= 0 or size > MAX_UPLOAD:
                    raise ValueError('Scan data is empty or too large')
                found = placer.place(json.loads(self.rfile.read(size)))
                return self.send(200, json.dumps(found).encode('utf-8'))
            except Exception as err:
                traceback.print_exc()
                return self.send(500, json.dumps({'error': str(err)}).encode())
        if self.path == '/hr' and name:
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size <= 0 or size > MAX_UPLOAD:
                    raise ValueError('File is empty or too large')
                rows = hr_reader.read(name, self.rfile.read(size))
                return self.send(200, json.dumps(rows, default=str).encode('utf-8'))
            except Exception as err:
                traceback.print_exc()
                return self.send(400, json.dumps({'error': str(err)}).encode())
        if self.path != '/scan' or not name:  # /place and /hr are handled above
            return self.send(404, b'{}')
        if not LOCK.acquire(blocking=False):
            return self.send(429, json.dumps({'error': 'another scan is still running; wait for it to finish'}).encode())
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0 or size > MAX_UPLOAD:
                raise ValueError(f'Upload must be between 1 byte and {MAX_UPLOAD // (1024*1024)} MB')
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError('The file did not upload completely; please try again')
            job = uuid.uuid4().hex
            JOBS.clear()
            STATE.update(busy=True, start=time.time(), now='Receiving the file',
                         done=0, total=0, job=job)
            threading.Thread(target=work, args=(job, name, data), daemon=True).start()
        except Exception as err:
            STATE['busy'] = False
            LOCK.release()
            return self.send(400, json.dumps({'error': str(err)}).encode())
        return self.send(202, json.dumps({'job': job}).encode())

    def log_message(self, fmt, *args):
        print('%s - %s' % (self.address_string(), fmt % args))


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8765'))
    password = os.environ.get('APP_PASSWORD', '')
    hosted = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
    host = os.environ.get('HOST') or ('0.0.0.0' if password or hosted else '127.0.0.1')
    if not password and host not in ('127.0.0.1', 'localhost'):
        raise SystemExit('Set APP_PASSWORD before opening TrueScan to a network (HOST=%s)' % host)
    print(f'TrueScan listening on {host}:{port}')
    print('MinerU tier:', os.environ.get('MINERU_TIER', 'standard'))
    print('OCR mode:', os.environ.get('MINERU_OCR_MODE', 'auto'))
    ThreadingHTTPServer((host, port), Handler).serve_forever()
