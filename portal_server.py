"""Run: python portal_server.py  then open http://127.0.0.1:8765"""
import json, os, tempfile, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote
import mineru_scan

PAGE = Path(__file__).with_name('index.html')
HOSTS = ('127.0.0.1:8765', 'localhost:8765')
if os.environ.get('CODESPACE_NAME'):
    HOSTS += (os.environ['CODESPACE_NAME'] + '-8765.' + os.environ.get('GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN', 'app.github.dev'),)

class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get('Host') in HOSTS and self.path == '/':
            self.send(200, PAGE.read_bytes(), 'text/html')
        else:
            self.send(404, b'{}')

    def do_POST(self):
        name = Path(unquote(self.headers.get('X-Name', ''))).name
        if self.headers.get('Host') not in HOSTS or self.path != '/scan' or not name:
            return self.send(404, b'{}')
        try:
            data = self.rfile.read(int(self.headers['Content-Length']))
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder, 'input' + Path(name).suffix.lower())
                source.write_bytes(data)
                items, _ = mineru_scan.run_mineru(mineru_scan.as_pdf(str(source), '', folder))
            self.send(200, json.dumps(items).encode())
        except Exception as err:
            traceback.print_exc()
            self.send(500, json.dumps({'error': str(err)}).encode())

print('Open http://127.0.0.1:8765')
ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
