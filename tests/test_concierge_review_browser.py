"""Shipped Concierge panel and sidebar, isolated Chromium and synthetic HTTP only."""
import json
import os
from pathlib import Path
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from jinja2 import Environment, FileSystemLoader
from tests.test_knowledge_guidance_browser import chromium_binary, devtools_port

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('width,height', [(960,1040), (1440,1040), (390,844), (390,500)])
def test_review_dock_native(tmp_path, width, height):
    env = Environment(loader=FileSystemLoader(ROOT/'src/app/templates'), autoescape=True)
    rows = [dict(id=str(i), role='assistant', content=('Saved history %s. ' % i)*15,
                 created_at='2026-01-01T00:00:00Z', ordinal=i, origin='typed', turn_id='saved'+str(i))
            for i in range(35)]
    panel = env.get_template('app/_concierge_panel.html').render(
        chat_history=rows, speech_voice_choices=lambda: {}, csrf_token=lambda *a: 'offline')
    history = env.get_template('app/_concierge_history.html').render(chat_history=rows)
    css = (ROOT/'src/app/static/tw.css').read_text(encoding='utf-8')
    fixture = (ROOT/'tests/replays/concierge_review_native.js').read_text(encoding='utf-8')
    page = ('<!doctype html><meta charset="utf-8"><style>'+css+'</style>'
            '<style>html,body{height:100%;margin:0}#cz-pager{height:100%}'
            'body{--c-bg-white:255 255 255;--c-bg-slate-50:248 250 252;--c-bd-slate-200:226 232 240;'
            '--c-tx-navy:11 18 32;--c-tx-slate-500:100 116 139;--c-tx-brand:37 99 235}'
            '[hidden]{display:none!important}</style><div id="cz-pager" class="cz-pager">'+panel+'</div>'
            '<script>window.savedHistory='+json.dumps(history)+';</script><script>'+fixture+'</script>'
            '<script src="/static/concierge_panel.js"></script>')
    reports = []
    completed = threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args): pass
        def do_GET(self):
            if self.path == '/': body, mime = page.encode(), 'text/html'
            elif self.path.startswith('/static/') and '/' not in self.path[8:]:
                file = ROOT/'src/app/static'/self.path[8:]
                if not file.is_file(): self.send_error(404); return
                body, mime = file.read_bytes(), 'text/css' if file.suffix == '.css' else 'text/javascript'
            else: self.send_error(404); return
            self.send_response(200); self.send_header('Content-Type', mime); self.end_headers(); self.wfile.write(body)
        def do_POST(self):
            assert self.path == '/browser-result'
            reports.append(json.loads(self.rfile.read(int(self.headers['content-length']))))
            completed.set(); self.send_response(200); self.end_headers()
    server = ThreadingHTTPServer(('127.0.0.1',0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
    try:
        with (tmp_path/'browser.log').open('w') as log:
            browser = subprocess.Popen([chromium_binary(), '--headless=new', '--no-sandbox', '--disable-gpu',
                # Headless Linux can report no pointer. Exercise the desktop mouse layout explicitly.
                '--blink-settings=primaryPointerType=4,availablePointerTypes=4,primaryHoverType=2,availableHoverTypes=2',
                '--disable-background-networking', '--disable-component-update', '--disable-sync',
                '--no-first-run', '--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
                '--remote-debugging-port=0', '--user-data-dir='+str(tmp_path/'profile'),
                'about:blank'], stdout=log, stderr=log)
            try:
                result = subprocess.run(['node', 'tests/replays/concierge_review_viewport.mjs',
                    devtools_port(tmp_path/'profile'), str(server.server_port), str(width), str(height)],
                    cwd=ROOT, capture_output=True, text=True, timeout=25)
                assert result.returncode == 0, result.stdout+result.stderr
                assert completed.wait(30), (tmp_path/'browser.log').read_text(errors='replace')[-1500:]
            finally:
                if os.name == 'nt': subprocess.run(['taskkill','/PID',str(browser.pid),'/T','/F'],stdout=log,stderr=log,timeout=10)
                else: browser.terminate()
                browser.wait(timeout=10)
    finally: server.shutdown(); server.server_close(); worker.join(timeout=5)
    (tmp_path/'result.json').write_text(json.dumps(reports[0],indent=2),encoding='utf-8')
    assert reports[0]['status'] == 'PASS', reports[0]
