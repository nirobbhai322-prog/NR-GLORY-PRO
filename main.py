#!/usr/bin/env python3
"""ONLY NR GLORY local control panel for bot_core.py."""
import os, sys, time, threading, subprocess, re, json
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(BASE, 'templates', 'index.html')
HOST, PORT = '127.0.0.1', 8765
LOCK = threading.RLock()
PROCESS = None
LOGS = []
MAX_LOGS = 5000
LOG_SEQ = 0
STATUS = 'OFF'
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')

def add_log(line):
    global LOG_SEQ
    line = str(line).rstrip('\r\n')
    if not line:
        return
    clean = ANSI.sub('', line)
    stamp = time.strftime('%H:%M:%S')
    with LOCK:
        LOG_SEQ += 1
        LOGS.append({'id': LOG_SEQ, 'time': stamp, 'text': clean})
        del LOGS[:-MAX_LOGS]
    print(line, flush=True)

def reader(proc):
    global PROCESS, STATUS
    try:
        for line in iter(proc.stdout.readline, ''):
            add_log(line)
    finally:
        try: proc.stdout.close()
        except Exception: pass
        code = proc.wait()
        with LOCK:
            if PROCESS is proc:
                PROCESS = None
                STATUS = 'OFF'
        add_log(f'[SYSTEM] Process finished (exit code: {code}).')

def start_bot():
    global PROCESS, STATUS
    with LOCK:
        if PROCESS is not None and PROCESS.poll() is None:
            return False, 'Already running.'
        add_log('[SYSTEM] Starting ONLY NR GLORY...')
        try:
            proc = subprocess.Popen([sys.executable, '-u', os.path.join(BASE, 'bot_core.py')],
                cwd=BASE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1)
            PROCESS, STATUS = proc, 'ON'
            threading.Thread(target=reader, args=(proc,), daemon=True).start()
            return True, 'Started.'
        except Exception as exc:
            STATUS = 'OFF'
            add_log(f'[ERROR] Could not start: {exc}')
            return False, str(exc)

def stop_bot():
    global PROCESS, STATUS
    with LOCK:
        proc = PROCESS
        if proc is None or proc.poll() is not None:
            PROCESS, STATUS = None, 'OFF'
            return False, 'Not running.'
        add_log('[SYSTEM] Stop requested...')
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    with LOCK:
        if PROCESS is proc:
            PROCESS, STATUS = None, 'OFF'
    add_log('[SYSTEM] Bot stopped.')
    return True, 'Stopped.'

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def send_data(self, code, data, ctype='application/json; charset=utf-8'):
        raw = data if isinstance(data, bytes) else (json.dumps(data).encode() if ctype.startswith('application/json') else data.encode())
        self.send_response(code); self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(raw))); self.send_header('Cache-Control', 'no-store')
        self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/':
            try:
                with open(TEMPLATE, 'rb') as f: self.send_data(200, f.read(), 'text/html; charset=utf-8')
            except OSError: self.send_data(500, 'templates/index.html missing', 'text/plain')
        elif path == '/api/logs':
            with LOCK: data = {'status': STATUS, 'running': PROCESS is not None and PROCESS.poll() is None, 'logs': LOGS[-1200:]}
            self.send_data(200, data)
        else: self.send_data(404, {'error':'Not found'})
    def do_POST(self):
        path = urlparse(self.path).path
        if path == '/api/start': ok, msg = start_bot()
        elif path == '/api/stop': ok, msg = stop_bot()
        elif path == '/api/restart':
            stop_bot(); time.sleep(.4); ok, msg = start_bot()
        elif path == '/api/input':
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0 or length > 8192:
                    raise ValueError('Invalid message size.')
                payload = json.loads(self.rfile.read(length).decode('utf-8'))
                message = str(payload.get('message', '')).strip()
                if not message:
                    raise ValueError('Message is empty.')
                if len(message) > 2000:
                    raise ValueError('Message is too long (max 2000 characters).')
                with LOCK:
                    proc = PROCESS
                    if proc is None or proc.poll() is not None or proc.stdin is None:
                        raise RuntimeError('Bot is not running or does not accept input.')
                    proc.stdin.write(message + '\n')
                    proc.stdin.flush()
                add_log('[WEB INPUT] ' + message)
                self.send_data(200, {'ok': True, 'message': 'Input sent to running process.'})
            except Exception as exc:
                self.send_data(400, {'ok': False, 'message': str(exc)})
            return
        else: self.send_data(404, {'error':'Not found'}); return
        self.send_data(200 if ok else 409, {'ok':ok, 'message':msg})

if __name__ == '__main__':
    os.makedirs(os.path.join(BASE, 'templates'), exist_ok=True)
    print('\n  ONLY NR GLORY LOCAL CONTROL PANEL', flush=True)
    print(f'  Open in browser: http://{HOST}:{PORT}', flush=True)
    print('  Keep this Termux session running for live logs and controls.\n', flush=True)
    try:
        ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        stop_bot()
        print('\n[SYSTEM] Dashboard closed.', flush=True)
