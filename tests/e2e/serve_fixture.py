"""Loopback-only test harness for the exact release ZIP and locked web assets."""

import argparse
import asyncio
import ipaddress
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = 'micyou-decky/'


class Server(ThreadingHTTPServer):
    def __init__(self, routes, rpc=None):
        self.routes, self.rpc = routes, rpc
        super().__init__(('127.0.0.1', 0), Handler)


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind):
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        data = self.server.routes.get(urlsplit(self.path).path)
        if data is None:
            self.send_error(404)
        else:
            self.reply(*data)

    def do_POST(self):
        if self.path != '/rpc' or self.server.rpc is None:
            self.send_error(404)
            return
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 < size <= 4096:
            self.send_error(400)
            return
        req = json.loads(self.rfile.read(size))
        try:
            value = self.server.rpc(req['method'], req['args'])
        except KeyError:
            self.send_error(400, 'Unknown fixture RPC')
        else:
            self.reply(json.dumps(value).encode(), 'application/json')

    def log_message(self, fmt, *args):
        if args and str(args[1]) not in ('200', '404'):
            super().log_message(fmt, *args)


def main(zip_path, upstream):
    assets = upstream / 'tauri-app/crates/micyou-core/assets'
    with tempfile.TemporaryDirectory(prefix='decky-browser-test-') as scratch, zipfile.ZipFile(zip_path) as archive:
        scratch = Path(scratch)
        # Execute only the Python wrapper sources from the package under test, never a native payload.
        for name in ('plugin/__init__.py', 'plugin/main.py', 'plugin/dependency.py'):
            if ROOT + name in archive.namelist():
                dest = scratch / name
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(archive.read(ROOT + name))
        sys.path.insert(0, str(scratch))
        from plugin import main as backend

        os.environ.pop('DECKY_PLUGIN_SETTINGS_DIR', None)
        plugin = backend.Plugin()
        plugin.supervisor = sup = backend.ServerSupervisor(plugin_dir=scratch)
        active, lock = None, threading.Lock()
        pem, key = scratch / 'cert.pem', scratch / 'key.pem'
        subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                        '-subj', '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1',
                        '-out', pem, '-keyout', key], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(pem, key)
        phone_routes = {
            '/': ((assets / 'web_client.html').read_bytes(), 'text/html; charset=utf-8'),
            '/alpine.min.js': ((assets / 'alpine.min.js').read_bytes(), 'text/javascript'),
        }
        address = ipaddress.IPv4Address('127.0.0.1')
        owner = SimpleNamespace(pid=os.getppid(), returncode=None)
        start_time = backend._process_start(Path('/proc') / str(os.getpid()), owner.pid)
        if not start_time:
            raise RuntimeError('A real Linux /proc listener is required')

        def stop():
            nonlocal active
            sup.process = sup.mode = sup._started_listener = sup._cli_pid = sup._cli_start = None
            if active is not None:
                active.shutdown()
                active.server_close()
                active = None

        def rpc(method, args):
            nonlocal active
            with lock:
                if method == 'get_dependency_status':
                    return {'phase': 'ready', 'retryable': False, 'error': None}
                if method == 'get_client_history':
                    return []
                if method == 'start_server':
                    if args[0] != 'web' or active is not None:
                        raise KeyError(method)
                    active = Server(phone_routes)
                    active.socket = tls.wrap_socket(active.socket, server_side=True)
                    threading.Thread(target=active.serve_forever, daemon=True).start()
                    sup.process, sup.mode = owner, 'web'
                    sup._cli_pid, sup._cli_start = os.getpid(), start_time
                    sup._record_started_listener(owner, f'Web server started on port {active.server_port}')
                    return asyncio.run(plugin.get_status())
                if method == 'stop_server':
                    stop()
                    return asyncio.run(plugin.get_status())
                if method == 'get_status':
                    return asyncio.run(plugin.get_status())
                if method == 'get_connection_details':
                    # Stand in for a device-backed LAN adapter, with a failing route table lookup.
                    # The backend still inspects the actual kernel socket table and owner identity.
                    with (patch.object(backend, '_interface_addresses', return_value=[('fixture', address)]),
                          patch.object(backend, '_is_physical_link', return_value=True),
                          patch.object(backend, '_ip_json', side_effect=subprocess.TimeoutExpired('ip route', 1))):
                        return asyncio.run(plugin.get_connection_details(*args))
                raise KeyError(method)

        with Server({
            '/': ((HERE / 'panel.html').read_bytes(), 'text/html; charset=utf-8'),
            '/bundle.js': (archive.read(ROOT + 'dist/index.js'), 'text/javascript'),
            '/react.js': ((HERE / 'node_modules/react/umd/react.production.min.js').read_bytes(), 'text/javascript'),
            '/react-dom.js': ((HERE / 'node_modules/react-dom/umd/react-dom.production.min.js').read_bytes(), 'text/javascript'),
        }, rpc) as panel:
            print(f'http://127.0.0.1:{panel.server_port}', flush=True)
            try:
                panel.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop()


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('zip', type=Path)
    p.add_argument('micyou_source', type=Path)
    args = p.parse_args()
    main(args.zip, args.micyou_source)
