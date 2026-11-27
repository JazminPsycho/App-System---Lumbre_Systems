"""Movimientos atómicos sin sobrescritura y bitácora de reversión."""
from contextlib import closing, contextmanager, nullcontext
import ctypes
import hashlib
import json
import os
import re
import sqlite3
import stat
from uuid import uuid4

from core.config import xdg

DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def opened_directory(path, parent=None):
    descriptor = os.open(path, DIRECTORY_FLAGS, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def fingerprint(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def inspect_file(directory, name):
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    return fingerprint(info) if stat.S_ISREG(info.st_mode) else []


def rename_exclusive(source, name, destination, new_name):
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(source, os.fsencode(name), destination, os.fsencode(new_name), 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def open_journal():
    parent = xdg('state')
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(parent / 'file-moves.sqlite', timeout=2)
    db.execute('PRAGMA synchronous=FULL')
    db.execute("""CREATE TABLE IF NOT EXISTS batches (
        id TEXT PRIMARY KEY, module TEXT, root TEXT, identity TEXT, plan TEXT,
        at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    return db


def token(items):
    return hashlib.sha256(json.dumps(items, separators=(',', ':'), ensure_ascii=True)
                          .encode('ascii')).hexdigest()


def move_fields(item):
    if isinstance(item, list):
        # Los lotes de 11 y 16 conservan el formato ya escrito en SQLite.
        name, category, expected = item
        return name, category, name, expected
    return item['source'], None, item['destination'], item['fingerprint']


def target_directory(directory, category):
    return nullcontext(directory) if category is None else opened_directory(category, directory)


def apply(directory, plan):
    if not hasattr(ctypes.CDLL(None), 'renameat2'):
        raise ValueError('El sistema no admite movimientos sin sobrescritura')
    result = []
    for item in plan:
        name, category, new_name, expected = move_fields(item)
        if inspect_file(directory, name) != expected:
            result.append({'origen': name, 'estado': 'origen cambiado'})
            continue
        try:
            if category is not None:
                try:
                    os.mkdir(category, mode=0o700, dir_fd=directory)
                except FileExistsError:
                    pass
            with target_directory(directory, category) as target:
                if inspect_file(directory, name) != expected:
                    raise ValueError('Origen cambiado')
                rename_exclusive(directory, name, target, new_name)
            status = 'movido'
        except (OSError, ValueError):
            status = 'conflicto'
        result.append({'origen': name, 'estado': status})
    return result


def undo(directory, plan):
    if not hasattr(ctypes.CDLL(None), 'renameat2'):
        raise ValueError('El sistema no admite movimientos sin sobrescritura')
    result = []
    for item in reversed(plan):
        name, category, new_name, expected = move_fields(item)
        status = 'conflicto'
        try:
            original = inspect_file(directory, name)
            if original == expected:
                result.append({'origen': name, 'estado': 'presente en origen'})
                continue
            if original is None:
                with target_directory(directory, category) as target:
                    if inspect_file(target, new_name) == expected:
                        rename_exclusive(target, new_name, directory, name)
                        status = 'revertido'
        except OSError:
            pass
        result.append({'origen': name, 'estado': status})
    return result


def execute(root, module, payload, plan, revision):
    action = payload['action']
    with opened_directory(root) as directory, closing(open_journal()) as db:
        info = os.fstat(directory)
        identity = json.dumps([info.st_dev, info.st_ino])
        if action == 'batches':
            return {'lotes': [dict(id=row[0], fecha=row[1]) for row in db.execute(
                'SELECT id,at FROM batches WHERE module=? AND root=? AND identity=? '
                'ORDER BY rowid DESC LIMIT 100', (module, str(root), identity))]}
        if action == 'apply':
            bound_revision = token([str(root), info.st_dev, info.st_ino, module, plan])
            if (payload.get('token') != revision or bound_revision != revision
                    or payload.get('confirm') is not True):
                raise ValueError('Se requiere una previsualización vigente y confirmación')
            batch = uuid4().hex
            with db:
                db.execute('INSERT INTO batches(id,module,root,identity,plan) VALUES (?,?,?,?,?)',
                           (batch, module, str(root), identity, json.dumps(plan)))
            return {'lote': batch, 'resultado': apply(directory, plan)}
        batch = payload.get('batch')
        if not isinstance(batch, str) or not re.fullmatch('[0-9a-f]{32}', batch):
            raise ValueError('Lote inválido')
        row = db.execute('SELECT plan FROM batches WHERE id=? AND module=? AND root=? AND identity=?',
                         (batch, module, str(root), identity)).fetchone()
        if row is None:
            raise ValueError('Lote inexistente o raíz cambiada')
        return {'lote': batch, 'resultado': undo(directory, json.loads(row[0]))}
