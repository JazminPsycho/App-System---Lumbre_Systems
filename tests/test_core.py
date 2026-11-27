import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from core.config import catalog, xdg
from core.runner import history, run


class NexusTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.enterContext(patch.dict(os.environ, {
            f'XDG_{kind.upper()}_HOME': str(self.root / kind)
            for kind in ('config', 'state', 'data', 'cache')
        }))
        xdg('config').mkdir(parents=True)
        self.material = self.root / 'apuntes.txt'
        self.material.write_text('Fixture de estudio')
        self.configure({'subjects': {'Álgebra': [str(self.material)]},
                        'profiles': {'estudio': [str(self.material)]}})

    def configure(self, data):
        (xdg('config') / 'config.json').write_text(json.dumps(data))

    def cli(self, *args, payload=None, expected=0):
        result = subprocess.run([sys.executable, '-m', 'cli', *args],
                                input='' if payload is None else json.dumps(payload),
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout

    def test_catalog_and_home(self):
        entries = catalog()
        self.assertEqual(list(entries), [f'{i:02d}' for i in range(1, 101)])
        self.assertEqual(len(self.cli('list', '--top').splitlines()), 20)
        panel = json.loads(self.cli('home'))
        self.assertEqual(panel['prioridades'][0]['id'], '31')

    def test_profile_and_disabled(self):
        preview = json.loads(self.cli('profile', 'estudio'))
        self.assertEqual(preview['recursos'], [str(self.material)])
        self.assertFalse(preview['apertura_solicitada'])
        self.configure({'disabled': ['32']})
        self.cli('profile', 'estudio', expected=69)
        self.assertIn('[desactivado]', self.cli('list'))

    def test_failure_and_private_history(self):
        self.cli('run', '32', payload={'name': 'secreto-ficticio'}, expected=1)
        result = self.cli('history')
        self.assertNotIn('secreto-ficticio', result)
        self.assertEqual(json.loads(result)[0]['status'], 'fallo')
        self.cli('run', '00', expected=69)

    def test_timeout_and_lock_recovery(self):
        self.assertEqual(run('01', '{}', 0.001), 124)
        self.assertEqual(history()[0]['status'], 'timeout')
        self.cli('home')

    def test_busy(self):
        xdg('state').mkdir(parents=True)
        with (xdg('state') / 'executor.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.cli('home', expected=75)
        self.assertEqual(history()[0]['status'], 'ocupado')
        self.cli('home')

    def test_config_error(self):
        (xdg('config') / 'config.json').write_text('{')
        self.cli('home', expected=2)

    def test_daily_flow(self):
        self.cli('home')
        self.cli('profile', 'estudio')
        new = {'action': 'start', 'subject': 'Álgebra'}
        self.cli('run', '41', payload=new)
        self.cli('run', '41', payload=new, expected=1)
        self.cli('run', '33', payload={'action': 'add', 'text': 'Idea de prueba'})
        self.cli('run', '41', payload={'action': 'stop'})
        report = json.loads(self.cli('run', '34'))
        self.assertEqual(report['ideas_capturadas'], 1)
        self.assertTrue(report['sesiones'][0]['ended'])
        exported = json.loads(self.cli('run', '33', payload={'action': 'export'}))
        self.assertEqual(exported[0]['body'], 'Idea de prueba')

    def test_focus_cancel(self):
        active = json.loads(self.cli('run', '35', payload={'action': 'start', 'minutes': 1}))
        self.assertTrue(active['activo'])
        state = json.loads(self.cli('run', '35', payload={'action': 'cancel'}))
        self.assertFalse(state['activo'])
        self.cli('run', '35', payload={'action': 'start', 'minutes': 0}, expected=1)

    def test_monitor(self):
        data = json.loads(self.cli('run', '01'))
        self.assertGreater(data['memoria_kib']['MemTotal'], 0)
        self.assertIn(data['estado_sensores'], {'disponibles', 'no disponibles'})

    def test_git_evidence(self):
        repo = self.root / 'repo'
        subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        (repo / 'readme.txt').write_text('versión 1')
        subprocess.run(['git', '-C', str(repo), 'add', 'readme.txt'], check=True)
        subprocess.run(['git', '-C', str(repo), '-c', 'user.name=Nexus Test',
                        '-c', 'user.email=test@localhost', '-c', 'commit.gpgsign=false',
                        'commit', '-qm', 'Agregar ejemplo'], check=True)
        (repo / 'readme.txt').write_text('versión 2')
        self.configure({'repositories': {'Ejemplo': str(repo)}})
        dashboard = json.loads(self.cli('run', '51'))[0]
        self.assertIn('Agregar ejemplo', dashboard['ultimo_commit'])
        self.assertIn('readme.txt', dashboard['cambios'][0])
        self.assertIn('Agregar ejemplo', self.cli('run', '52', payload={'repository': 'Ejemplo'}))
        self.assertIn('Agregar ejemplo', self.cli('run', '82', payload={'repository': 'Ejemplo'}))
        self.assertIn('Agregar ejemplo', self.cli('run', '34'))
        self.cli('run', '51', payload={'repository': 'No registrado'}, expected=1)
        self.assertIn('readme.txt', self.cli('run', '54'))

    def test_preventive_report(self):
        self.configure({'maintenance': {'disk_used_percent': 85}})
        report = json.loads(self.cli('run', '02'))
        self.assertEqual(report['ventana_dias'], 7)
        self.assertEqual(report['espacio']['umbral_pct'], 85)
        self.assertEqual(report['espacio']['alerta'],
                         report['espacio']['usado_pct'] >= 85)
        self.configure({'maintenance': {'disk_used_percent': 0}})
        self.cli('run', '06', expected=1)

    def test_file_previews_are_read_only(self):
        import time

        root = self.root / 'descargas'
        root.mkdir()
        old = time.time() - 60
        (root / 'imagenes').mkdir()
        (root / 'imagenes' / 'captura.png').write_bytes(b'collision')
        for name in ('captura.png', 'apunte.pdf', 'partial.part'):
            source = root / name
            source.write_bytes(b'fixture')
            os.utime(source, (old, old))
        (root / 'reciente.png').write_bytes(b'fixture')
        (root / 'enlace.png').symlink_to(self.material)
        self.configure({'file_roots': {'descargas': str(root)}})
        criteria = {'root': 'descargas'}
        preview = json.loads(self.cli('run', '11', payload=criteria))
        self.assertEqual([m['origen'] for m in preview['movimientos']],
                         ['apunte.pdf', 'captura.png'])
        self.assertFalse(preview['movimientos'][1]['disponible'])
        criteria['project'] = 'Álgebra'
        captures = json.loads(self.cli('run', '16', payload=criteria))
        self.assertEqual(captures['movimientos'][0]['destino'], 'Álgebra/captura.png')
        self.cli('run', '16', payload={**criteria, 'project': '../escape'}, expected=1)
        self.cli('run', '11', payload={**criteria, 'action': 'apply'}, expected=1)
        self.assertTrue((root / 'apunte.pdf').exists())
        self.assertFalse((root / 'Álgebra').exists())

    def test_backup_restore_and_reject_invalid(self):
        source, store, restore = [self.root / name for name in ('project', 'store', 'restore')]
        for path in (source, store, restore):
            path.mkdir()
        (source / 'nested').mkdir()
        (source / 'nested' / 'file').write_bytes(b'version 1')
        self.configure({'backups': {'Ejemplo': {'source': str(source),
                                                'store': str(store),
                                                'restore': str(restore)}}})
        args = {'project': 'Ejemplo'}
        created = json.loads(self.cli('run', '21', payload={**args, 'action': 'create'}))
        version = created['version']
        (source / 'nested' / 'file').write_bytes(b'version 2')
        self.assertEqual(json.loads(self.cli('run', '21', payload=args))['versiones'], [version])
        restore_args = {**args, 'action': 'restore', 'version': version}
        self.cli('run', '21', payload=restore_args)
        self.assertEqual((restore / version / 'nested' / 'file').read_bytes(), b'version 1')
        self.cli('run', '21', payload=restore_args, expected=1)
        self.assertEqual((source / 'nested' / 'file').read_bytes(), b'version 2')
        self.cli('run', '21', payload={**restore_args, 'version': '../project'}, expected=1)
        newer = json.loads(self.cli('run', '21', payload={**args, 'action': 'create'}))['version']
        (store / newer / 'files' / 'nested' / 'file').write_bytes(b'alterado')
        self.cli('run', '21', payload={**restore_args, 'version': newer}, expected=1)
        self.assertFalse((restore / newer).exists())
        (source / 'link').symlink_to(self.material)
        self.cli('run', '21', payload={**args, 'action': 'create'}, expected=1)
        self.assertEqual(len(list(store.iterdir())), 2)
        source.rename(self.root / 'project-moved')
        self.assertIn(version, json.loads(self.cli('run', '21', payload=args))['versiones'])
        alternate = self.root / 'restore-alternate'
        alternate.mkdir()
        self.configure({'backups': {'Ejemplo': {'source': str(source),
                                                'store': str(store),
                                                'restore': str(alternate)}}})
        self.cli('run', '21', payload=restore_args)
        self.assertEqual((alternate / version / 'nested' / 'file').read_bytes(), b'version 1')

    def test_application_records(self):
        added = json.loads(self.cli('run', '81', payload={
            'action': 'add', 'company': 'Empresa Ejemplo', 'role': 'Práctica', 'cv': 'CV1',
        }))
        self.cli('run', '81', payload={
            'action': 'update', 'id': added['id'], 'status': 'entrevista',
            'cv': 'CV2', 'follow_up': '2026-12-01',
        })
        self.cli('run', '81', payload={'action': 'update', 'id': added['id'], 'status': 'cerrada'})
        rows = json.loads(self.cli('run', '81'))
        self.assertEqual(rows[0]['status'], 'cerrada')
        self.assertEqual(rows[0]['cv'], 'CV2')
        self.assertEqual(rows[0]['follow_up'], '2026-12-01')
        self.cli('run', '81', payload={'action': 'update', 'id': 99}, expected=1)

    def test_knowledge_index_atomic_refresh(self):
        reference = self.root / 'matrices.md'
        reference.write_text('Operaciones sobre MATRÍCES')
        self.configure({'references': {'Álgebra': str(reference)}})
        self.cli('run', '42', payload={'action': 'index'})
        params = {'query': 'matríces'}
        entries = json.loads(self.cli('run', '42', payload=params))
        self.assertEqual(entries[0]['name'], 'Álgebra')
        self.configure({'references': {'Ruta inválida': 'relative.md'}})
        self.cli('run', '42', payload={'action': 'index'}, expected=1)
        self.assertEqual(json.loads(self.cli('run', '42', payload=params)), entries)

    def test_install_clean_destination(self):
        source = Path(__file__).resolve().parents[1]
        destination = self.root / 'copia local'
        command = [sys.executable, str(source / 'scripts/install.py'), str(destination)]
        subprocess.run(command, check=True)
        launcher = destination / 'nexus'
        result = subprocess.run([str(launcher), 'home'], cwd=self.root,
                                check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)['prioridades'][0]['id'], '31')
        retry = subprocess.run(command, capture_output=True)
        self.assertEqual(retry.returncode, 2)
        self.assertTrue(launcher.is_file())

    def test_music_catalog(self):
        import wave

        folder = self.root / 'música'
        folder.mkdir()
        with wave.open(str(folder / 'fixture.wav'), 'wb') as song:
            song.setnchannels(1)
            song.setsampwidth(2)
            song.setframerate(8000)
            song.writeframes(bytes(16_000))
        (folder / 'link.wav').symlink_to(folder / 'fixture.wav')
        self.configure({'music_roots': {'Ejemplo': str(folder)}})
        snapshot = json.loads(self.cli('run', '91', payload={'root': 'Ejemplo'}))
        self.assertEqual(len(snapshot['pistas']), 1)
        self.assertEqual(snapshot['pistas'][0]['metadatos']['segundos'], 1)
        self.cli('run', '91', payload={'root': 'Otra'}, expected=1)

    def test_panel_backend(self):
        from gui.__main__ import rows

        self.configure({'disabled': ['01']})
        panel = {entry[0]: entry for entry in rows()}
        self.assertEqual(len(panel), 100)
        self.assertFalse(panel['01'][-1])
        self.assertFalse(panel['20'][-1])
        self.assertTrue(panel['31'][-1])

    def test_explicit_resource_open_with_fixture(self):
        opener = self.root / 'xdg-open'
        marker = self.root / 'opened'
        opener.write_text('#!/bin/sh\nprintf "%s\\n" "$1" > "$NEXUS_TEST_MARKER"\n')
        opener.chmod(0o700)
        self.enterContext(patch.dict(os.environ, {
            'PATH': str(self.root) + os.pathsep + os.environ['PATH'],
            'NEXUS_TEST_MARKER': str(marker),
        }))
        self.cli('profile', 'estudio')
        self.assertFalse(marker.exists())
        self.cli('profile', 'estudio', '--open')
        self.assertEqual(marker.read_text().strip(), str(self.material))
        marker.unlink()
        self.cli('run', '41', payload={'action': 'start', 'subject': 'Álgebra', 'open': True})
        self.assertEqual(marker.read_text().strip(), str(self.material))
        self.cli('run', '41', payload={'action': 'stop'})
        marker.unlink()
        self.configure({'profiles': {'concentracion': [str(self.material)]}})
        action = {'action': 'start', 'minutes': 2}
        focus = json.loads(self.cli('run', '35', payload=action))
        self.assertEqual(focus['perfil']['recursos'], [str(self.material)])
        self.assertFalse(marker.exists())
        self.cli('run', '35', payload={**action, 'open': True}, expected=1)
        self.cli('run', '35', payload={'action': 'cancel'})
        self.cli('run', '35', payload={**action, 'open': True})
        self.assertEqual(marker.read_text().strip(), str(self.material))


    def test_file_apply_restore_and_changed_preview(self):
        import time

        root = self.root / 'fixtures'
        root.mkdir()
        source = root / 'captura.png'
        source.write_bytes(b'original')
        old = time.time() - 60
        os.utime(source, (old, old))
        self.configure({'file_roots': {'fixtures': str(root)}})
        criteria = {'root': 'fixtures', 'project': 'Álgebra'}
        preview = json.loads(self.cli('run', '16', payload=criteria))
        action = {**criteria, 'action': 'apply', 'token': preview['token'], 'confirm': True}
        self.cli('run', '16', payload={**action, 'confirm': False}, expected=1)
        source.write_bytes(b'changed')
        os.utime(source, (old, old))
        self.cli('run', '16', payload=action, expected=1)
        preview = json.loads(self.cli('run', '16', payload=criteria))
        action['token'] = preview['token']
        target = root / 'Álgebra' / 'captura.png'
        target.parent.mkdir()
        target.write_bytes(b'collision')
        self.cli('run', '16', payload=action, expected=1)
        self.assertEqual(target.read_bytes(), b'collision')
        target.unlink()
        result = json.loads(self.cli('run', '16', payload=action))
        self.assertEqual(result['resultado'][0]['estado'], 'movido')
        self.assertFalse(source.exists())
        undo = {'root': 'fixtures', 'action': 'undo', 'batch': result['lote']}
        batches = json.loads(self.cli('run', '16', payload={'root': 'fixtures', 'action': 'batches'}))
        self.assertEqual(batches['lotes'][0]['id'], result['lote'])
        source.write_bytes(b'new')
        self.assertIn('conflicto', self.cli('run', '16', payload=undo))
        self.assertEqual(source.read_bytes(), b'new')
        self.assertEqual(target.read_bytes(), b'changed')
        source.unlink()
        self.assertIn('revertido', self.cli('run', '16', payload=undo))
        self.assertIn('presente en origen', self.cli('run', '16', payload=undo))
        self.assertEqual(source.read_bytes(), b'changed')

    def test_file_journal_recovers_interrupted_batch(self):
        import time
        from modules import file_moves
        from modules.files import preview

        root = self.root / 'interrupted'
        root.mkdir()
        previous = time.time() - 60
        for name in ('a.txt', 'b.txt'):
            path = root / name
            path.write_text(name)
            os.utime(path, (previous, previous))
        config = {'file_roots': {'fixture': str(root)}}
        self.configure(config)
        args = {'root': 'fixture'}
        revision = preview(args, config)['token']
        apply = file_moves.apply

        def interrupt(directory, plan):
            apply(directory, plan[:1])
            raise KeyboardInterrupt

        with patch.object(file_moves, 'apply', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                preview({**args, 'action': 'apply', 'confirm': True, 'token': revision}, config)
        self.assertTrue((root / 'documentos' / 'a.txt').exists())
        self.assertTrue((root / 'b.txt').exists())
        batch = json.loads(self.cli('run', '11', payload={**args, 'action': 'batches'}))['lotes'][0]['id']
        self.cli('run', '11', payload={**args, 'action': 'undo', 'batch': batch})
        self.assertEqual((root / 'a.txt').read_text(), 'a.txt')
        self.assertEqual((root / 'b.txt').read_text(), 'b.txt')

    def test_bastion_ssh_contract_fixture(self):
        from modules.server import arguments

        ssh = self.root / 'ssh'
        marker = self.root / 'ssh-called'
        known = self.root / 'hosts'
        known.touch()
        ssh.write_text("""#!/bin/sh
cat > "$NEXUS_TEST_MARKER"
case "$NEXUS_TEST_MODE" in
 problem) exit 255 ;;
 large) head -c 70000 /dev/zero; exit 0 ;;
esac
printf '\\n===uptime===\\n123.4 10.0\\n===cpu===\\ncpu 10 2\\n===memory===\\nMemTotal: 1234 kB\\n'
""")
        ssh.chmod(0o700)
        self.enterContext(patch.dict(os.environ, {
            'PATH': str(self.root) + os.pathsep + os.environ['PATH'],
            'NEXUS_TEST_MARKER': str(marker),
        }))
        self.cli('run', '61', expected=1)
        self.assertFalse(marker.exists())
        config = {'authorized': True, 'host': 'bastion.invalid', 'user': 'nexus_read',
                  'known_hosts': str(known), 'disks': ['/solo copia'],
                  'services': ['nexus-example.service']}
        command = arguments(config)
        self.assertIn('-oStrictHostKeyChecking=yes', command)
        self.assertIn('-oClearAllForwardings=yes', command)
        self.assertIn("'/solo copia'", command[-1])
        self.configure({'bastion': config})
        result = json.loads(self.cli('run', '61'))
        self.assertEqual(result['secciones'][2]['datos'], ['MemTotal: 1234 kB'])
        self.assertIn('df -Pk -- "$item"', marker.read_text())
        with patch.dict(os.environ, {'NEXUS_TEST_MODE': 'problem'}):
            self.cli('run', '61', expected=1)
        with patch.dict(os.environ, {'NEXUS_TEST_MODE': 'large'}):
            self.cli('run', '61', expected=1)
        self.configure({'bastion': {**config, 'host': '-oProxyCommand=invalid'}})
        self.cli('run', '61', expected=1)

    def test_transfer_loopback_https(self):
        from http.client import HTTPSConnection
        import shutil
        import socket
        import ssl
        from threading import Thread
        from modules.transfer import endpoint, serve

        with self.assertRaises(ValueError):
            serve({'authorized': False}, 'fixture')
        with self.assertRaises(ValueError):
            serve({'authorized': True, 'bind': '0.0.0.0'}, 'fixture')
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM):
                pass
        except PermissionError:
            self.skipTest('El sandbox no permite sockets TCP, ni siquiera loopback')
        openssl = shutil.which('openssl')
        if not openssl:
            self.skipTest('OpenSSL CLI no disponible para certificado temporal')
        pem, key = self.root / 'cert.pem', self.root / 'key.pem'
        subprocess.run([openssl, 'req', '-x509', '-newkey', 'ec',
                        '-pkeyopt', 'ec_paramgen_curve:prime256v1', '-nodes',
                        '-keyout', str(key), '-out', str(pem), '-days', '1',
                        '-subj', '/CN=localhost', '-addext', 'subjectAltName=IP:127.0.0.1'],
                       check=True, capture_output=True, timeout=3)
        server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_tls.load_cert_chain(pem, key)
        client_tls = ssl.create_default_context(cafile=str(pem))
        inbox, outbox = self.root / 'inbox', self.root / 'outbox'
        inbox.mkdir()
        outbox.mkdir()
        (outbox / 'sample.txt').write_bytes(b'download')
        (outbox / 'link.txt').symlink_to(self.material)
        auth = {'X-Nexus-Token': 'token-fixture-local-012345'}
        with endpoint(('127.0.0.1', 0), inbox, outbox, auth['X-Nexus-Token'], 16, server_tls) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
            thread.start()

            def request(method, path, content=None, headers=None):
                conn = HTTPSConnection('127.0.0.1', server.server_port, context=client_tls, timeout=3)
                self.addCleanup(conn.close)
                conn.request(method, path, content, headers or {})
                response = conn.getresponse()
                result = response.status, response.read()
                conn.close()
                return result

            try:
                self.assertEqual(request('GET', '/')[0], 200)
                self.assertEqual(request('GET', '/file/sample.txt')[0], 403)
                self.assertEqual(request('GET', '/file/sample.txt', headers=auth), (200, b'download'))
                self.assertEqual(request('GET', '/file/link.txt', headers=auth)[0], 404)
                self.assertEqual(request('POST', '/file/..%2Fescape', b'bad', auth)[0], 400)
                self.assertEqual(request('POST', '/file/large.txt', bytes(17), auth)[0], 413)
                self.assertEqual(request('POST', '/file/upload.txt', b'first', auth)[0], 201)
                self.assertEqual(request('POST', '/file/upload.txt', b'second', auth)[0], 409)
                self.assertEqual((inbox / 'upload.txt').read_bytes(), b'first')
                self.assertEqual([child.name for child in inbox.iterdir()], ['upload.txt'])
            finally:
                server.shutdown()
                thread.join(3)

    def test_transfer_requests_without_network(self):
        from io import BytesIO
        import time
        from types import SimpleNamespace
        from modules.transfer import Transfer

        inbox, outbox = self.root / 'inbound', self.root / 'outbound'
        inbox.mkdir()
        outbox.mkdir()
        (outbox / 'sample.txt').write_bytes(b'download')
        (outbox / 'link.txt').symlink_to(self.material)
        server = SimpleNamespace(
            inbox=os.open(inbox, os.O_RDONLY | os.O_DIRECTORY),
            outbox=os.open(outbox, os.O_RDONLY | os.O_DIRECTORY),
            token=b'token-fixture', limit=16, budget=64, remaining=24,
            ends=time.monotonic() + 10,
        )
        self.addCleanup(os.close, server.inbox)
        self.addCleanup(os.close, server.outbox)

        def request(method, path, data=b'', auth=True, length=None):
            header = f'{method} {path} HTTP/1.0\r\n'
            if auth:
                header += 'X-Nexus-Token: token-fixture\r\n'
            if method == 'POST':
                header += f'Content-Length: {len(data) if length is None else length}\r\n'
            incoming = BytesIO(header.encode() + b'\r\n' + data)
            sent = BytesIO()
            connection = SimpleNamespace(makefile=lambda *_: incoming, sendall=sent.write)
            Transfer(connection, ('127.0.0.1', 0), server)
            response = sent.getvalue()
            status = int(response.split(b' ', 2)[1])
            return status, response.split(b'\r\n\r\n', 1)[1]

        self.assertEqual(request('GET', '/')[0], 200)
        self.assertEqual(request('GET', '/file/sample.txt', auth=False)[0], 403)
        self.assertEqual(request('GET', '/file/sample.txt'), (200, b'download'))
        self.assertEqual(request('GET', '/file/link.txt')[0], 404)
        self.assertEqual(request('POST', '/file/..%2Fescape', b'data')[0], 400)
        self.assertEqual(request('POST', '/file/long.txt', bytes(17))[0], 413)
        self.assertEqual(request('POST', '/file/upload.txt', b'first')[0], 201)
        self.assertEqual(request('POST', '/file/upload.txt', b'second')[0], 409)
        self.assertEqual(request('POST', '/file/truncated.txt', b'x', length=3)[0], 400)
        self.assertEqual((inbox / 'upload.txt').read_bytes(), b'first')
        self.assertEqual([child.name for child in inbox.iterdir()], ['upload.txt'])

    def test_integrity_and_missing_backups(self):
        import hashlib

        source, store, restore = [self.root / name for name in ('origin', 'archive', 'restored')]
        for path in (source, store, restore):
            path.mkdir()
        (source / 'one.txt').write_bytes(b'old')
        self.configure({'backups': {'demo': {'source': str(source), 'store': str(store),
                                              'restore': str(restore)}}})
        args = {'project': 'demo'}
        manifest = json.loads(self.cli('run', '25', payload=args))['entradas']
        self.assertEqual(manifest[0]['sha256'], hashlib.sha256(b'old').hexdigest())
        archived = json.loads(self.cli('run', '21', payload={**args, 'action': 'create'}))
        version = archived['version']
        check = {**args, 'version': version, 'action': 'verify'}
        self.assertTrue(json.loads(self.cli('run', '25', payload=check))['integro'])
        (source / 'one.txt').write_bytes(b'new')
        (source / 'two.txt').write_bytes(b'new file')
        delta = json.loads(self.cli('run', '26', payload=args))
        self.assertEqual(delta['nuevos'], ['two.txt'])
        self.assertEqual(delta['modificados'], ['one.txt'])
        self.cli('run', '27', payload={**args, 'version': version})
        self.assertEqual((restore / version / 'one.txt').read_bytes(), b'old')
        (store / version / 'files' / 'one.txt').write_bytes(b'tampered')
        self.assertFalse(json.loads(self.cli('run', '25', payload=check))['integro'])

    def test_inventory_and_largest(self):
        root = self.root / 'inventory'
        root.mkdir()
        (root / 'a').write_bytes(b'a')
        inside = root / 'nested'
        inside.mkdir()
        (inside / 'b').write_bytes(b'bbb')
        (root / 'prohibited').symlink_to(self.material)
        self.configure({'file_roots': {'demo': str(root)}})
        args = {'root': 'demo'}
        items = json.loads(self.cli('run', '17', payload=args))['archivos']
        self.assertEqual([item['ruta'] for item in items], ['a', 'nested/b'])
        info = json.loads(self.cli('run', '19', payload={**args, 'min_bytes': 2}))
        self.assertEqual([item['ruta'] for item in info['archivos']], ['nested/b'])
        self.cli('run', '19', payload={**args, 'min_bytes': -1}, expected=1)

    def test_pomodoro_and_arithmetic(self):
        from contextlib import closing
        from modules.productivity import data_store

        args = {'action': 'start', 'work_minutes': 1, 'break_minutes': 1, 'cycles': 2}
        self.assertEqual(json.loads(self.cli('run', '36', payload=args))['fase'], 'sesión')
        self.cli('run', '36', payload=args, expected=1)
        with closing(data_store()) as db, db:
            db.execute('UPDATE pomodoro SET started=started-65')
        self.assertEqual(json.loads(self.cli('run', '36'))['fase'], 'pausa')
        self.cli('run', '36', payload={**args, 'action': 'restart'})
        self.assertEqual(json.loads(self.cli('run', '36', payload={'action': 'cancel'}))['fase'], 'inactivo')
        problem = json.loads(self.cli('run', '46', payload={'seed': 123}))
        a, b = map(int, problem['ejercicio'].split(' + '))
        result = {key: problem[key] for key in ('seed', 'operation', 'difficulty')}
        self.assertTrue(json.loads(self.cli('run', '46', payload={
            **result, 'action': 'check', 'answer': a + b,
        }))['correcta'])
        self.assertFalse(json.loads(self.cli('run', '46', payload={
            **result, 'action': 'check', 'answer': a + b + 1,
        }))['correcta'])

    def test_explicit_time_edit_and_reports(self):
        self.cli('run', '39', payload={'action': 'start', 'label': 'Lectura personal'})
        self.cli('run', '39', payload={'action': 'start', 'label': 'Otra'}, expected=1)
        self.cli('run', '39', payload={'action': 'stop'})
        self.cli('run', '41', payload={'action': 'start', 'subject': 'Álgebra'})
        self.cli('run', '41', payload={'action': 'stop'})
        edit = {'action': 'edit', 'id': 1, 'started': '2026-11-26T09:00:00+00:00',
                'ended': '2026-11-26T09:30:00+00:00'}
        self.cli('run', '39', payload=edit)
        self.cli('run', '47', payload=edit)
        self.cli('run', '47', payload={**edit, 'ended': '2026-11-26T08:00:00+00:00'}, expected=1)
        weekly = json.loads(self.cli('run', '40', payload={'date': '2026-11-26'}))
        self.assertEqual(weekly['voluntario']['Lectura personal']['segundos'], 1800)
        self.assertEqual(weekly['estudio']['Álgebra']['sesiones'], 1)
        report = json.loads(self.cli('run', '47'))['materias']
        self.assertEqual(report['Álgebra']['segundos'], 1800)
        daily = json.loads(self.cli('run', '34', payload={'date': '2026-11-26'}))
        self.assertEqual(daily['tiempo_voluntario'][0]['label'], 'Lectura personal')

    def test_duplicate_hashes_and_date_preview(self):
        root = self.root / 'files'
        root.mkdir()
        (root / 'folder').mkdir()
        fixtures = {'a.txt': b'abc', 'folder/a.txt': b'abc', 'b.txt': b'xyz'}
        for name, content in fixtures.items():
            path = root / name
            path.write_bytes(content)
            os.utime(path, (1_735_689_600, 1_735_689_600))
        (root / 'symlink').symlink_to(self.material)
        (root / 'folder-link').symlink_to(root / 'folder', target_is_directory=True)
        self.configure({'file_roots': {'files': str(root)}})
        args = {'root': 'files'}
        result = json.loads(self.cli('run', '12', payload=args))
        self.assertEqual(len(result['duplicados']), 1)
        self.assertEqual(result['duplicados'][0]['archivos'], ['a.txt', 'folder/a.txt'])
        self.cli('run', '14', payload=args, expected=1)
        preview = json.loads(self.cli('run', '14', payload={**args, 'basis': 'mtime_utc'}))
        self.assertEqual(len(preview['propuestas']), 3)
        self.assertEqual(preview['propuestas'][0]['destino_propuesto'], '2025/01/a.txt')
        self.assertTrue(preview['propuestas'][0]['colision_en_propuesta'])
        self.assertFalse((root / '2025').exists())
        for name, content in fixtures.items():
            self.assertEqual((root / name).read_bytes(), content)

    def test_zip_extraction_guards(self):
        from zipfile import ZipFile, ZipInfo
        import stat

        source, output = self.root / 'archives', self.root / 'extracted'
        source.mkdir()
        output.mkdir()
        self.configure({'file_roots': {'fixtures': str(source)},
                        'archive_roots': {'isolated': str(output)}})
        args = {'root': 'fixtures', 'archive': 'test.zip', 'output': 'isolated',
                'destination': 'one', 'confirm': True}
        with ZipFile(source / 'test.zip', 'w') as archive:
            archive.writestr('carpeta/apunte.txt', 'fixture')
        self.cli('run', '15', payload={**args, 'confirm': False}, expected=1)
        self.cli('run', '15', payload=args)
        self.assertEqual((output / 'one/carpeta/apunte.txt').read_text(), 'fixture')
        self.cli('run', '15', payload=args, expected=1)
        for filename in ('../escape', '/absolute', 'back\\slash', 'nested/../escape'):
            with ZipFile(source / 'test.zip', 'w') as archive:
                archive.writestr(filename, 'invalid')
            self.cli('run', '15', payload={**args, 'destination': 'two'}, expected=1)
            self.assertFalse((output / 'two').exists())
        with ZipFile(source / 'test.zip', 'w') as archive:
            entry = ZipInfo('link')
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(entry, str(self.material))
        self.cli('run', '15', payload={**args, 'destination': 'three'}, expected=1)
        with ZipFile(source / 'test.zip', 'w') as archive:
            for index in range(301):
                archive.writestr(f'{index}.txt', 'x')
        self.cli('run', '15', payload={**args, 'destination': 'four'}, expected=1)
        self.assertEqual([path.name for path in output.iterdir()], ['one'])

    def test_rename_batch_preview_apply_and_undo(self):
        root = self.root / 'rename'
        root.mkdir()
        source = root / 'Álgebra 01.txt'
        source.write_text('apunte')
        identity = source.stat().st_ino
        self.configure({'file_roots': {'fixtures': str(root)}})
        args = {'root': 'fixtures', 'renames': [{'from': source.name, 'to': 'Álgebra 02.txt'}]}
        preview = json.loads(self.cli('run', '13', payload=args))
        self.assertTrue(preview['aplicable'])
        self.assertEqual([path.name for path in root.iterdir()], [source.name])
        self.assertFalse((xdg('state') / 'file-moves.sqlite').exists())
        command = {**args, 'action': 'apply', 'token': preview['token']}
        self.cli('run', '13', payload=command, expected=1)
        source.write_text('apunte actualizado')
        self.cli('run', '13', payload={**command, 'confirm': True}, expected=1)
        preview = json.loads(self.cli('run', '13', payload=args))
        result = json.loads(self.cli('run', '13', payload={
            **command, 'confirm': True, 'token': preview['token'],
        }))
        self.assertEqual(result['resultado'][0]['estado'], 'movido')
        target = root / 'Álgebra 02.txt'
        self.assertFalse(source.exists())
        self.assertEqual(target.stat().st_ino, identity)
        rollback = {'root': 'fixtures', 'action': 'undo', 'batch': result['lote']}
        source.write_text('otro archivo')
        self.assertIn('conflicto', self.cli('run', '13', payload=rollback))
        self.assertEqual(source.read_text(), 'otro archivo')
        self.assertEqual(target.read_text(), 'apunte actualizado')
        source.unlink()
        self.assertIn('revertido', self.cli('run', '13', payload=rollback))
        self.assertIn('presente en origen', self.cli('run', '13', payload=rollback))
        self.assertEqual(source.read_text(), 'apunte actualizado')
        self.assertFalse(target.exists())

    def test_rename_batch_rejects_conflicts_and_unsafe_names(self):
        root = self.root / 'rename'
        root.mkdir()
        for name in ('a', 'b', 'occupied'):
            (root / name).write_text(name)
        (root / 'dangling').symlink_to(root / 'missing')
        (root / 'directory').mkdir()
        self.configure({'file_roots': {'fixtures': str(root)}})
        invalid = (
            (('a', 'b'), ('b', 'a')),
            (('a', 'b'), ('b', 'c')),
            (('a', 'c'), ('b', 'c')),
            (('a', 'c'), ('a', 'd')),
            (('a', 'a'),),
            (('b', 'occupied'), ('a', 'c')),
            (('a', 'dangling'),),
            (('dangling', 'new'),),
            (('directory', 'new'),),
        )
        for pairs in invalid:
            with self.subTest(pairs=pairs):
                args = {'root': 'fixtures', 'renames': [
                    {'from': source, 'to': target} for source, target in pairs
                ]}
                preview = json.loads(self.cli('run', '13', payload=args))
                self.assertFalse(preview['aplicable'])
                self.assertIsNone(preview['token'])
                self.assertTrue(any(row['conflictos'] for row in preview['renombrados']))
                self.cli('run', '13', payload={
                    **args, 'action': 'apply', 'confirm': True,
                }, expected=1)
        for name in ('../escape', '/absolute', 'sub\\name', '.', 'bad\x00name', 'é' * 128):
            self.cli('run', '13', payload={
                'root': 'fixtures', 'renames': [{'from': 'a', 'to': name}],
            }, expected=1)
        self.assertEqual(sorted(path.name for path in root.iterdir()),
                         ['a', 'b', 'dangling', 'directory', 'occupied'])

    def test_rename_batch_recovers_interruption_and_late_collision(self):
        from modules import file_moves
        from modules.renames import rename_batch

        root = self.root / 'rename'
        root.mkdir()
        (root / 'a').write_text('first')
        (root / 'b').write_text('second')
        config = {'file_roots': {'fixtures': str(root)}}
        self.configure(config)
        args = {'root': 'fixtures', 'renames': [
            {'from': 'a', 'to': 'c'}, {'from': 'b', 'to': 'd'},
        ]}
        preview = rename_batch(args, config)
        apply = file_moves.apply

        def interrupt(directory, plan):
            apply(directory, plan[:1])
            raise KeyboardInterrupt

        with patch.object(file_moves, 'apply', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt):
                rename_batch({**args, 'action': 'apply', 'confirm': True,
                              'token': preview['token']}, config)
        self.assertEqual((root / 'c').read_text(), 'first')
        self.assertEqual((root / 'b').read_text(), 'second')
        lookup = {'root': 'fixtures', 'action': 'batches'}
        batch = json.loads(self.cli('run', '13', payload=lookup))['lotes'][0]['id']
        self.cli('run', '13', payload={**lookup, 'action': 'undo', 'batch': batch})
        self.assertEqual((root / 'a').read_text(), 'first')
        self.assertFalse((root / 'c').exists())

        preview = rename_batch(args, config)
        rename = file_moves.rename_exclusive

        def collide(source, name, destination, new_name):
            if new_name == 'c':
                (root / 'c').write_text('late collision')
            return rename(source, name, destination, new_name)

        with patch.object(file_moves, 'rename_exclusive', side_effect=collide):
            result = rename_batch({**args, 'action': 'apply', 'confirm': True,
                                   'token': preview['token']}, config)
        self.assertEqual([row['estado'] for row in result['resultado']], ['conflicto', 'movido'])
        self.assertEqual((root / 'c').read_text(), 'late collision')
        self.cli('run', '13', payload={**lookup, 'action': 'undo', 'batch': result['lote']})
        self.assertEqual((root / 'a').read_text(), 'first')
        self.assertEqual((root / 'b').read_text(), 'second')
        self.assertEqual((root / 'c').read_text(), 'late collision')
