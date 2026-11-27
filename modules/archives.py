"""Extraer archivos ZIP acotados en un directorio nuevo y autorizado."""
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import stat
import struct
import zipfile

from modules.backups import directory
from modules.file_checks import selected

MAX_COMPRESSED = 16 * 1024 * 1024
MAX_EXTRACTED = 64 * 1024 * 1024
MAX_ENTRIES = 300
SAFE = re.compile(r'[\w][\w .()_-]{0,119}')


def safe_path(name):
    parts = name.rstrip('/').split('/')
    if any(not SAFE.fullmatch(part) or part.endswith((' ', '.')) for part in parts):
        raise ValueError('Nombre ZIP no permitido')
    if len(parts) > 12:
        raise ValueError('Ruta demasiado profunda')
    return PurePosixPath(*parts)


def validate_header(source):
    # Limitar la tabla central antes de que zipfile cargue todas sus entradas.
    source.seek(0, os.SEEK_END)
    size = source.tell()
    if not 22 <= size <= MAX_COMPRESSED:
        raise ValueError('Tamaño ZIP fuera de rango')
    source.seek(-min(size, 65_557), os.SEEK_END)
    tail = source.read()
    offset = tail.rfind(b'PK\x05\x06')
    if offset < 0 or len(tail) - offset < 22:
        raise ValueError('Cabecera central ausente')
    if offset >= 20 and tail[offset-20:offset-16] == b'PK\x06\x07':
        raise ValueError('ZIP64 fuera del perfil admitido')
    _, disk, other, on_disk, entries, central_size, _, comment = struct.unpack_from(
        '<4s4H2LH', tail, offset)
    if (disk or other or on_disk != entries or entries > MAX_ENTRIES
            or central_size > 256_000 or len(tail) - offset != 22 + comment):
        raise ValueError('Tabla central inválida o demasiado grande')
    source.seek(0)
    return entries


def extract(payload, config):
    _, root = selected(payload, config)
    if payload.get('confirm') is not True:
        raise ValueError('Se requiere confirmación explícita')
    name = payload['archive']
    if not isinstance(name, str) or '/' in name or safe_path(name).suffix.casefold() != '.zip':
        raise ValueError('Elegí un ZIP directamente en la raíz')
    destination = payload['destination']
    if not isinstance(destination, str) or not SAFE.fullmatch(destination):
        raise ValueError('Nombre de destino inválido')
    target_root = directory(config.get('archive_roots', {})[payload['output']])
    target = target_root / destination
    fd = os.open(root / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError('Origen no regular')
        entries = validate_header(source)
        with zipfile.ZipFile(source) as archive:
            members = archive.infolist()
            if (len(members) != entries or sum(item.file_size for item in members) > MAX_EXTRACTED):
                raise ValueError('Límites de extracción excedidos')
            plan = {}
            for member in members:
                path = safe_path(member.orig_filename)
                mode = stat.S_IFMT(member.external_attr >> 16)
                if (mode not in (0, stat.S_IFREG, stat.S_IFDIR) or path in plan
                        or member.flag_bits & 1
                        or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise ValueError('Entrada ZIP no permitida')
                plan[path] = member
            for path in plan:
                if any(parent in plan and not plan[parent].is_dir() for parent in path.parents):
                    raise ValueError('Colisión entre archivo y carpeta')
            target.mkdir(mode=0o700)
            total = 0
            try:
                for path, member in plan.items():
                    output = target / Path(path)
                    if member.is_dir():
                        output.mkdir(parents=True, exist_ok=True)
                        continue
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as content, output.open('xb') as file:
                        while chunk := content.read(65_536):
                            total += len(chunk)
                            if total > MAX_EXTRACTED:
                                raise ValueError('Extracción excede 64 MiB')
                            file.write(chunk)
            except BaseException:
                shutil.rmtree(target)
                raise
    return {'destino': str(target), 'entradas': entries, 'bytes': total}
