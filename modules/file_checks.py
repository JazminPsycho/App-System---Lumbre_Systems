"""Informes de duplicados y fechas, con raíces aprobadas."""
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import os
import stat

from core.config import text
from modules.backups import MAX_BYTES, directory
from modules.file_moves import opened_directory


def selected(payload, config):
    name = text(payload['root'], 100)
    return name, directory(config.get('file_roots', {})[name])


def verify_scan(root, visitor):
    count = 0

    def walk(fd, prefix):
        nonlocal count
        if len(prefix) > 16:
            raise ValueError('Árbol demasiado profundo')
        with os.scandir(fd) as items:
            for item in items:
                count += 1
                if count > 3000:
                    raise ValueError('Inventario demasiado extenso')
                info = item.stat(follow_symlinks=False)
                path = (*prefix, item.name)
                if stat.S_ISDIR(info.st_mode):
                    with opened_directory(item.name, fd) as nested:
                        walk(nested, path)
                elif stat.S_ISREG(info.st_mode):
                    visitor(fd, path, info)

    with opened_directory(root) as fd:
        walk(fd, ())


def duplicates(payload, config):
    name, root = selected(payload, config)
    counts = defaultdict(int)
    verify_scan(root, lambda _, path, info: counts.__setitem__(
        info.st_size, counts[info.st_size] + 1))
    groups = defaultdict(list)
    total = 0

    def inspect(folder, path, info):
        nonlocal total
        size = info.st_size
        if counts[size] < 2:
            return
        total += size
        if total > MAX_BYTES:
            raise ValueError('Candidatos superan el límite de 64 MiB')
        fd = os.open(path[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        with os.fdopen(fd, 'rb') as file:
            initial = os.fstat(file.fileno())
            if not stat.S_ISREG(initial.st_mode) or initial.st_size != size:
                raise ValueError('Archivo modificado durante la consulta')
            digest = hashlib.sha256()
            remaining = size
            while remaining:
                chunk = file.read(min(remaining, 65_536))
                if not chunk:
                    raise ValueError('Archivo reducido durante la consulta')
                digest.update(chunk)
                remaining -= len(chunk)
            final = os.fstat(file.fileno())
            if initial.st_ctime_ns != final.st_ctime_ns or initial.st_mtime_ns != final.st_mtime_ns:
                raise ValueError('Archivo modificado durante la consulta')
        groups[size, digest.hexdigest()].append('/'.join(path))

    verify_scan(root, inspect)
    return {'raiz': name, 'duplicados': [
        {'bytes': size, 'sha256': digest, 'archivos': sorted(paths)}
        for (size, digest), paths in sorted(groups.items()) if len(paths) > 1
    ]}


def date_preview(payload, config):
    if payload.get('basis') != 'mtime_utc':
        raise ValueError('Elegí explícitamente mtime_utc')
    name, root = selected(payload, config)
    entries = []

    def inspect(_, path, info):
        timestamp = datetime.fromtimestamp(info.st_mtime, timezone.utc)
        entries.append({'origen': '/'.join(path),
                        'destino_propuesto': f'{timestamp:%Y/%m}/{path[-1]}',
                        'modificado_utc': timestamp.isoformat(timespec='seconds')})

    verify_scan(root, inspect)
    destinations = defaultdict(int)
    for entry in entries:
        destinations[entry['destino_propuesto']] += 1
    for entry in entries:
        entry['colision_en_propuesta'] = destinations[entry['destino_propuesto']] > 1
    return {'raiz': name, 'criterio': 'mtime_utc',
            'propuestas': sorted(entries, key=lambda entry: entry['origen'])}
