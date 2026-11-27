from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
from uuid import uuid4

from core.config import read_json, text

MAX_BYTES = 64 * 1024 * 1024
VERSION = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{32}')


def directory(value):
    path = Path(text(value, 4096))
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError('Directorio inválido')
    return path


def separate(one, other):
    if one == other or one in other.parents or other in one.parents:
        raise ValueError('Los destinos deben estar separados del origen')


def copy_tree(source, destination=None):
    entries = []
    total = 0
    item_count = 0

    def walk(source_fd, target, prefix):
        nonlocal total, item_count
        with os.scandir(source_fd) as children:
            for child in children:
                item_count += 1
                if item_count > 1000 or len(prefix.parts) > 24:
                    raise ValueError('Árbol demasiado grande')
                path = prefix / child.name
                metadata = child.stat(follow_symlinks=False)
                if stat.S_ISDIR(metadata.st_mode):
                    target_dir = target / child.name if target is not None else None
                    with_fd = os.open(child.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                      dir_fd=source_fd)
                    try:
                        if target_dir is not None:
                            target_dir.mkdir()
                        entries.append({'ruta': str(path), 'tipo': 'directorio'})
                        walk(with_fd, target_dir, path)
                    finally:
                        os.close(with_fd)
                    continue
                if not stat.S_ISREG(metadata.st_mode):
                    raise ValueError('Sólo se permiten archivos regulares y directorios')
                digest = hashlib.sha256()
                size = 0
                descriptor = os.open(child.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                     dir_fd=source_fd)
                with os.fdopen(descriptor, 'rb') as content:
                    before = os.fstat(content.fileno())
                    if not stat.S_ISREG(before.st_mode):
                        raise ValueError('Origen modificado')
                    writer = (target / child.name).open('xb') if target is not None else nullcontext()
                    with writer as output:
                        while chunk := content.read(65_536):
                            total += len(chunk)
                            size += len(chunk)
                            if total > MAX_BYTES:
                                raise ValueError('Se excede el límite de 64 MiB')
                            digest.update(chunk)
                            if output is not None:
                                output.write(chunk)
                    after = os.fstat(content.fileno())
                    if (size != before.st_size or before.st_mtime_ns != after.st_mtime_ns
                            or before.st_ctime_ns != after.st_ctime_ns):
                        raise ValueError('El archivo cambió durante la copia')
                entries.append({'ruta': str(path), 'tipo': 'archivo', 'bytes': size,
                                'sha256': digest.hexdigest()})

    descriptor = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        walk(descriptor, destination, Path())
    finally:
        os.close(descriptor)
    return sorted(entries, key=lambda entry: entry['ruta'])


def projects(payload, config):
    project = text(payload['project'], 100)
    settings = config['backups'][project]
    origin = Path(text(settings['source'], 4096))
    if not origin.is_absolute() or origin.resolve() != origin:
        raise ValueError('Origen inválido')
    store = directory(settings['store'])
    separate(origin, store)
    return project, settings, origin, store


def available_versions(store):
    versions = []
    with os.scandir(store) as children:
        for index, child in enumerate(children):
            if index >= 1000:
                raise ValueError('Demasiadas entradas en el destino')
            manifest = store / child.name / 'manifest.json'
            if (VERSION.fullmatch(child.name) and child.is_dir(follow_symlinks=False)
                    and not manifest.is_symlink() and manifest.is_file()):
                versions.append(child.name)
    return sorted(versions, reverse=True)


def load_version(project, store, version):
    version = text(version, 60)
    if not VERSION.fullmatch(version):
        raise ValueError('Versión inválida')
    snapshot = directory(str(store / version))
    manifest_path = snapshot / 'manifest.json'
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError('Manifiesto incompleto')
    manifest = read_json(manifest_path)
    if manifest['proyecto'] != project or manifest['version'] != version:
        raise ValueError('Manifiesto incorrecto')
    return snapshot, manifest


def versioned(payload, config):
    project, settings, source, store = projects(payload, config)
    action = payload.get('action', 'list')
    if action == 'list':
        return {'proyecto': project, 'versiones': available_versions(store)}
    if action == 'create':
        source = directory(str(source))
        version = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex
        target = store / version
        target.mkdir(mode=0o700)
        try:
            data = target / 'files'
            data.mkdir()
            entries = copy_tree(source, data)
            manifest = {'proyecto': project, 'version': version, 'entradas': entries}
            pending = target / '.manifest.tmp'
            encoded = json.dumps(manifest, ensure_ascii=True)
            if len(encoded) > 1_048_576:
                raise ValueError('Manifiesto demasiado extenso')
            pending.write_text(encoded, encoding='utf-8')
            pending.rename(target / 'manifest.json')
        except BaseException:
            shutil.rmtree(target)
            raise
        return {'version': version, 'entradas': len(entries)}
    if action != 'restore':
        raise ValueError('Acción desconocida')
    version = payload['version']
    snapshot, manifest = load_version(project, store, version)
    restore = directory(settings['restore'])
    separate(source, restore)
    separate(store, restore)
    output = restore / version
    output.mkdir(mode=0o700)
    try:
        entries = copy_tree(directory(str(snapshot / 'files')), output)
        if entries != manifest['entradas']:
            raise ValueError('La copia no coincide con su manifiesto')
    except BaseException:
        shutil.rmtree(output)
        raise
    return {'version': version, 'destino': str(output), 'entradas_verificadas': len(entries)}


def differences(expected, actual):
    old = {item['ruta']: item for item in expected}
    new = {item['ruta']: item for item in actual}
    return {'nuevos': sorted(new.keys() - old.keys()),
            'faltantes': sorted(old.keys() - new.keys()),
            'modificados': sorted(path for path in old.keys() & new.keys() if old[path] != new[path])}


def integrity(payload, config):
    project, _, source, store = projects(payload, config)
    action = payload.get('action', 'manifest')
    if action == 'manifest':
        return {'proyecto': project, 'entradas': copy_tree(directory(str(source)))}
    if action != 'verify':
        raise ValueError('Acción desconocida')
    version = payload['version']
    snapshot, manifest = load_version(project, store, version)
    actual = copy_tree(directory(str(snapshot / 'files')))
    delta = differences(manifest['entradas'], actual)
    return {'version': version, 'integro': not any(delta.values()), **delta}


def missing(payload, config):
    project, _, source, store = projects(payload, config)
    version = payload.get('version')
    if version is None:
        versions = available_versions(store)
        if not versions:
            raise ValueError('No hay respaldos disponibles')
        version = versions[0]
    _, manifest = load_version(project, store, version)
    return {'version': version, **differences(
        manifest['entradas'], copy_tree(directory(str(source))))}


def restore_test(payload, config):
    return versioned({**payload, 'action': 'restore'}, config)
