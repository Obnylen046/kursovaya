import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .calibration import calibrate
from .integration import integration
from .model import SpecError, record
from .native_core import portable_profile
from .workbench import CASES, demo, evaluate


WEB = Path(__file__).with_name('web')
ASSETS = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/bench': ('bench.html', 'text/html; charset=utf-8'),
    '/bench.css': ('bench.css', 'text/css; charset=utf-8'),
    '/bench.js': ('bench.js', 'text/javascript; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/integration': ('integration.html', 'text/html; charset=utf-8'),
    '/integration.js': ('integration.js', 'text/javascript; charset=utf-8'),
    '/calibration': ('calibration.html', 'text/html; charset=utf-8'),
    '/calibration.js': ('calibration.js', 'text/javascript; charset=utf-8'),
}
MAX_REQUEST = 256 * 1024


class LabHandler(BaseHTTPRequestHandler):
    def reply(self, status, content, media_type):
        self.send_response(status)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(content)

    def reply_json(self, status, data):
        self.reply(status, json.dumps(data, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ASSETS:
            filename, media_type = ASSETS[path]
            self.reply(200, (WEB / filename).read_bytes(), media_type)
        elif path == '/api/gateway-profile':
            self.reply_json(200, portable_profile())
        elif path in tuple(f'/api/demo/{case}' for case in CASES):
            profile, scenario = demo(path.split('/')[-1])
            self.reply_json(200, {'profile': profile, 'scenario': scenario})
        else:
            self.reply_json(404, {'error': 'Страница не найдена'})

    def do_POST(self):
        if self.path not in ('/api/run', '/api/integration', '/api/calibration'):
            self.reply_json(404, {'error': 'Команда не найдена'})
            return
        if self.headers.get_content_type() != 'application/json':
            self.reply_json(415, {'error': 'Ожидается application/json'})
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= MAX_REQUEST:
                self.reply_json(413, {'error': 'Слишком большой или пустой запрос'})
                return
            request = record(json.loads(self.rfile.read(length)), 'Запрос')
            if self.path == '/api/calibration':
                result = calibrate(request)
            elif self.path == '/api/integration':
                result = integration(request)
            else:
                result = evaluate(request.get('case'), request.get('fault', 'none'),
                                  request.get('profile'), request.get('scenario'))
        except (SpecError, ValueError, RecursionError) as error:
            self.reply_json(400, {'error': str(error)})
            return
        self.reply_json(200, result)


def serve(port):
    with ThreadingHTTPServer(('127.0.0.1', port), LabHandler) as server:
        print(f'Виртуальный стенд: http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
