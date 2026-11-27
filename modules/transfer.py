"""HTTPS temporal para transferencias explícitas dentro de la LAN."""
from contextlib import contextmanager
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import ipaddress
import json
import os
import re
import signal
import ssl
import stat
import time
from urllib.parse import unquote
from uuid import uuid4

from modules.backups import directory

NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._ -]{0,119}')
MAX_UPLOAD = 16 * 1024 * 1024
PRIVATE = tuple(ipaddress.ip_network(net) for net in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
PAGE = b"""<!doctype html>
<html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Nexus | Transferencia</title>
<style>body{background:#f9f5ff;color:#261534;font:16px system-ui;margin:5vh auto;padding:0 1rem;max-width:32rem}h1{color:#542c70}input,button{box-sizing:border-box;display:block;margin:.6rem 0;padding:.6rem;width:100%}button{background:#542c70;color:white;border:0;border-radius:.35rem}section{border-top:1px solid #bfa9c9;margin-top:1rem}</style>
<h1>Transferencia Nexus</h1>
<label>Clave temporal<input id="token" type="password" autocomplete="off"></label>
<section><h2>Enviar a Linux</h2><input id="file" type="file" aria-label="Archivo">
<label>Nombre de destino<input id="name" maxlength="120"></label><button id="send">Enviar</button></section>
<section><h2>Descargar desde Linux</h2><label>Nombre exacto<input id="wanted" maxlength="120"></label>
<button id="get">Descargar</button></section><p id="status" role="status"></p>
<script src="/transfer.js"></script></html>
"""
SCRIPT = b"""'use strict';
const byId = id => document.getElementById(id);
const status = byId('status');
byId('file').onchange = () => { byId('name').value = byId('file').files[0]?.name || ''; };
async function move(upload) {
  const name = byId(upload ? 'name' : 'wanted').value;
  const file = byId('file').files[0];
  if (!name || !byId('token').value || (upload && !file)) {
    status.textContent = 'Completa los campos requeridos.'; return;
  }
  byId('send').disabled = byId('get').disabled = true;
  try {
    const response = await fetch('/file/' + encodeURIComponent(name), {
      method: upload ? 'POST' : 'GET',
      headers: {'X-Nexus-Token': byId('token').value},
      body: upload ? file : undefined
    });
    if (!response.ok) throw new Error('Respuesta ' + response.status);
    if (!upload) {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(await response.blob());
      link.download = name; link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    }
    status.textContent = 'Transferencia completada.';
  } catch (err) { status.textContent = err.message; }
  finally { byId('send').disabled = byId('get').disabled = false; }
}
byId('send').onclick = () => move(true);
byId('get').onclick = () => move(false);
"""


class TransferServer(HTTPServer):
    allow_reuse_address = False

    def handle_error(self, *_):
        pass

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        if self.tls_context is None:
            return connection, address
        try:
            return self.tls_context.wrap_socket(connection, server_side=True), address
        except OSError:
            connection.close()
            raise


@contextmanager
def endpoint(address, inbox, outbox, token, limit, context=None):
    with TransferServer(address, Transfer) as server:
        server.tls_context = context
        server.token = token.encode('ascii')
        server.limit = limit
        server.budget = 4 * limit
        server.remaining = 24
        server.timeout = 0.3
        server.ends = time.monotonic() + 300
        server.inbox = os.open(inbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            server.outbox = os.open(outbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                yield server
            finally:
                os.close(server.outbox)
        finally:
            os.close(server.inbox)


class Transfer(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, data=b'', media='text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(data)))
        self.security_headers()
        self.end_headers()
        if data:
            self.wfile.write(data)

    def security_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy',
                         "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")

    def authorized_name(self):
        header = self.headers.get('X-Nexus-Token', '').encode('ascii', errors='replace')
        if not hmac.compare_digest(header, self.server.token):
            self.reply(403)
            return None
        if self.server.remaining <= 0:
            self.reply(429)
            return None
        self.server.remaining -= 1
        name = unquote(self.path.removeprefix('/file/'), errors='replace')
        if not self.path.startswith('/file/') or not NAME.fullmatch(name) or name.endswith((' ', '.')):
            self.reply(400)
            return None
        return name

    def copy(self, source, destination, remaining):
        while remaining:
            if time.monotonic() >= self.server.ends:
                raise TimeoutError('Sesión terminada')
            chunk = source.read1(min(remaining, 65_536))
            if not chunk:
                raise OSError('Transferencia incompleta')
            destination.write(chunk)
            remaining -= len(chunk)

    def do_POST(self):
        name = self.authorized_name()
        if name is None:
            return
        value = self.headers.get('Content-Length', '')
        if (len(self.headers.get_all('Content-Length', [])) != 1
                or self.headers.get('Transfer-Encoding') is not None
                or not re.fullmatch(r'[0-9]{1,9}', value)):
            self.reply(400)
            return
        size = int(value)
        if size > self.server.limit or size > self.server.budget:
            self.reply(413)
            return
        folder = self.server.inbox
        temporary = '.nexus-' + uuid4().hex
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             mode=0o600, dir_fd=folder)
        self.server.budget -= size
        try:
            with os.fdopen(descriptor, 'wb') as destination:
                self.copy(self.rfile, destination, size)
            os.link(temporary, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
        except FileExistsError:
            self.reply(409)
        except OSError:
            self.reply(400)
        else:
            self.reply(201)
        finally:
            os.unlink(temporary, dir_fd=folder)

    def do_GET(self):
        if self.path == '/':
            self.reply(200, PAGE, 'text/html; charset=utf-8')
            return
        if self.path == '/transfer.js':
            self.reply(200, SCRIPT, 'text/javascript; charset=utf-8')
            return
        name = self.authorized_name()
        if name is None:
            return
        try:
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                 dir_fd=self.server.outbox)
        except OSError:
            self.reply(404)
            return
        with os.fdopen(descriptor, 'rb') as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode):
                self.reply(404)
                return
            if info.st_size > self.server.limit or info.st_size > self.server.budget:
                self.reply(413)
                return
            self.server.budget -= info.st_size
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Content-Length', str(info.st_size))
            self.send_header('Content-Disposition', f'attachment; filename="{name}"')
            self.security_headers()
            self.end_headers()
            self.copy(source, self.wfile, info.st_size)


def serve(config, token):
    if config.get('authorized') is not True:
        raise ValueError('LAN no autorizada')
    address = ipaddress.IPv4Address(config['bind'])
    if not (address.is_loopback or any(address in network for network in PRIVATE)):
        raise ValueError('Se requiere una dirección privada explícita')
    port = config.get('port', 8443)
    limit = config.get('max_bytes', MAX_UPLOAD)
    seconds = config.get('seconds', 180)
    if (type(port) is not int or not 1024 <= port <= 65535
            or type(limit) is not int or not 1 <= limit <= MAX_UPLOAD
            or type(seconds) is not int or not 10 <= seconds <= 300):
        raise ValueError('Límites inválidos')
    inbox, outbox = directory(config['inbox']), directory(config['outbox'])
    if inbox == outbox or inbox in outbox.parents or outbox in inbox.parents:
        raise ValueError('Separá recepción y archivos para compartir')
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(config['cert'], config['key'])
    with endpoint((str(address), port), inbox, outbox, token, limit, context) as server:
        server.ends = time.monotonic() + seconds
        print(json.dumps({'url': f'https://{address}:{port}', 'duración_segundos': seconds}), flush=True)
        def expire(*_):
            raise KeyboardInterrupt

        previous = signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, seconds)
        try:
            while time.monotonic() < server.ends:
                server.handle_request()
        except KeyboardInterrupt:
            if time.monotonic() < server.ends:
                raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
