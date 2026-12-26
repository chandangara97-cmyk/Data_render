"""Run: python portal_server.py  then open http://127.0.0.1:8765"""
import base64, hmac, json, os, tempfile, threading, time, traceback, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
import pypdfium2
import mineru_scan

STATE = {'busy': False, 'done': 0, 'total': 0, 'now': '', 'start': 0}
LOCK = threading.Lock()
JOBS = {}  # job id -> (status code, reply) of a finished scan

def scan(source, folder):
    """Scan one page at a time so that progress can be shown."""
    STATE.update(now='Opening the file', done=0, total=0)
    pdf = pypdfium2.PdfDocument(mineru_scan.as_pdf(str(source), '', folder))
    total, found = len(pdf), []
    STATE['total'] = total
    for n in range(total):
        STATE['now'] = f'MinerU is reading page {n + 1} of {total}'
        one, path = pypdfium2.PdfDocument.new(), str(Path(folder, f'page{n}.pdf'))
        one.import_pages(pdf, [n])
        one.save(path)
        one.close()
        for item in mineru_scan.run_mineru(path)[0]:
            item['page_idx'] = n
            found.append(item)
        STATE['done'] = n + 1
    pdf.close()
    return found

def work(job, name, data):
    """Runs in the background, so no web request stays open during the scan."""
    try:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, 'input' + Path(name).suffix.lower())
            source.write_bytes(data)
            JOBS[job] = (200, json.dumps(scan(source, folder)).encode())
    except Exception as err:
        traceback.print_exc()
        JOBS[job] = (500, json.dumps({'error': str(err)}).encode())
    finally:
        STATE['busy'] = False
        LOCK.release()

PAGE = Path(__file__).with_name('index.html')
HOSTS = ('127.0.0.1:8765', 'localhost:8765')
if os.environ.get('CODESPACE_NAME'):
    HOSTS += (os.environ['CODESPACE_NAME'] + '-8765.' + os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN', 'app.github.dev'),)

# Render: its own address, any custom domains, and a password
ON_RENDER = bool(os.environ.get('RENDER'))
if ON_RENDER:
    names = [os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')] + os.environ.get('PORTAL_HOSTS', '').split(',')
    HOSTS += tuple(n.strip() for n in names if n.strip())
PASSWORD = os.environ.get('PORTAL_PASSWORD', '')
USER = os.environ.get('PORTAL_USER', 'asi')

class Handler(BaseHTTPRequestHandler):
    def allowed(self):
        if not PASSWORD:  # no password set: the site is open
            return True
        good = 'Basic ' + base64.b64encode(f'{USER}:{PASSWORD}'.encode()).decode()
        if hmac.compare_digest(self.headers.get('Authorization', '').encode(), good.encode()):
            return True
        self.send_response(401)
        self.send_header('WWW-Authenticate', 'Basic realm="ASI portal"')
        self.send_header('Content-Length', '0')
        self.end_headers()
        return False

    def send(self, code, body, kind='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/healthz':
            return self.send(200, b'{}')
        if not self.allowed():
            return
        if self.headers.get('Host') in HOSTS and self.path == '/progress':
            seconds = int(time.time() - STATE['start']) if STATE['busy'] else 0
            self.send(200, json.dumps({**STATE, 'seconds': seconds}).encode())
        elif self.headers.get('Host') in HOSTS and self.path.startswith('/result/'):
            job = self.path[len('/result/'):]
            if job in JOBS:
                self.send(*JOBS[job])
            else:
                self.send(202 if STATE['busy'] and STATE.get('job') == job else 404, b'{}')
        elif self.headers.get('Host') in HOSTS and self.path == '/':
            self.send(200, PAGE.read_bytes(), 'text/html')
        else:
            self.send(404, b'{}')

    def do_POST(self):
        if not self.allowed():
            return
        name = Path(unquote(self.headers.get('X-Name', ''))).name
        if self.headers.get('Host') not in HOSTS or self.path != '/scan' or not name:
            return self.send(404, b'{}')
        if not LOCK.acquire(blocking=False):
            return self.send(500, json.dumps({'error': 'another scan is still running'}).encode())
        STATE.update(busy=True, start=time.time(), now='Receiving the file', done=0, total=0)
        try:
            size = int(self.headers['Content-Length'])
            data = self.rfile.read(size)
            if len(data) != size:
                raise ValueError('the file did not upload completely, try again')
            job = uuid.uuid4().hex
            JOBS.clear()
            STATE['job'] = job
            threading.Thread(target=work, args=(job, name, data), daemon=True).start()
        except Exception as err:
            STATE['busy'] = False
            LOCK.release()
            return self.send(500, json.dumps({'error': str(err)}).encode())
        self.send(202, json.dumps({'job': job}).encode())

if __name__ == '__main__':
    print('Open http://127.0.0.1:8765')
    address = ('0.0.0.0', int(os.environ.get('PORT', 10000))) if ON_RENDER else ('127.0.0.1', 8765)
    ThreadingHTTPServer(address, Handler).serve_forever()
