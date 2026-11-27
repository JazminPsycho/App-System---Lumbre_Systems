import os
from pathlib import Path
import stat
import time

from core.config import text
from modules.file_moves import execute, fingerprint, token

CATEGORIES = {
    '.pdf': 'documentos', '.odt': 'documentos', '.txt': 'documentos',
    '.jpg': 'imagenes', '.jpeg': 'imagenes', '.png': 'imagenes',
    '.zip': 'comprimidos', '.gz': 'comprimidos', '.flac': 'audio', '.mp3': 'audio',
}


def preview(payload, config, *, screenshots=False):
    action = payload.get('action', 'preview')
    if action not in ('preview', 'apply', 'undo', 'batches'):
        raise ValueError('Acción desconocida')
    name = text(payload['root'], 100)
    root = Path(text(config.get('file_roots', {})[name], 4096))
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('Raíz inválida')
    module = '16' if screenshots else '11'
    if action in ('undo', 'batches'):
        return execute(root, module, payload, None, None)
    project = None
    if screenshots:
        project = text(payload['project'], 80)
        if project in ('.', '..') or not all(c.isalnum() or c in '-_ ' for c in project):
            raise ValueError('Nombre de proyecto inválido')
    cutoff = time.time() - 10
    moves = []
    plan = []
    for count, path in enumerate(root.iterdir()):
        if count >= 1000:
            raise ValueError('Más de mil elementos en la raíz')
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or path.name.startswith('.') or info.st_mtime > cutoff:
            continue
        suffix = path.suffix.casefold()
        if screenshots and suffix not in ('.png', '.jpg', '.jpeg', '.webp'):
            continue
        if suffix in ('.part', '.tmp', '.crdownload'):
            continue
        category = project or CATEGORIES.get(suffix, 'otros')
        target = root / category / path.name
        safe = not target.parent.is_symlink() and (
            not target.parent.exists() or target.parent.is_dir()
        ) and not target.exists() and not target.is_symlink()
        moves.append({'origen': path.name, 'destino': str(target.relative_to(root)),
                      'disponible': safe})
        if safe:
            plan.append([path.name, category, fingerprint(info)])
    plan.sort()
    root_info = root.stat()
    revision = token([str(root), root_info.st_dev, root_info.st_ino, module, plan])
    if action == 'apply':
        return execute(root, module, payload, plan, revision)
    return {'raiz': name, 'token': revision,
            'movimientos': sorted(moves, key=lambda move: move['origen'])}


def captures(payload, config):
    return preview(payload, config, screenshots=True)


def scan(root):
    visited = 0
    def report_error(error):
        raise error

    for current, directories, files in os.walk(root, followlinks=False, onerror=report_error):
        folder = Path(current)
        if len(folder.relative_to(root).parts) > 16:
            raise ValueError('Árbol demasiado profundo')
        visited += len(directories) + len(files)
        if visited > 3000:
            raise ValueError('Inventario demasiado extenso')
        for name in files:
            source = folder / name
            info = source.lstat()
            if stat.S_ISREG(info.st_mode):
                yield {'ruta': str(source.relative_to(root)), 'bytes': info.st_size,
                       'modificado_ns': info.st_mtime_ns}


def inventory(payload, config):
    from modules.backups import directory

    name = text(payload['root'], 100)
    root = directory(config.get('file_roots', {})[name])
    return {'raiz': name, 'archivos': sorted(scan(root), key=lambda item: item['ruta'])}


def large(payload, config):
    minimum = payload.get('min_bytes', 100 * 1024 * 1024)
    limit = payload.get('limit', 20)
    if type(minimum) is not int or minimum < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Límites inválidos')
    data = inventory(payload, config)
    rows = (item for item in data['archivos'] if item['bytes'] >= minimum)
    return {'raiz': data['raiz'], 'archivos': sorted(
        rows, key=lambda item: (-item['bytes'], item['ruta']))[:limit]}
