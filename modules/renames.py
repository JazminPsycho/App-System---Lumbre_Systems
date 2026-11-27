"""Renombrar archivos seleccionados dentro de una raíz aprobada."""
from collections import Counter
import os

from modules.file_checks import selected
from modules.file_moves import execute, inspect_file, opened_directory, token

MODULE = '13'


def filename(value, limit):
    if (not isinstance(value, str) or value in ('', '.', '..') or '/' in value
            or '\\' in value or any(ord(char) < 32 or ord(char) == 127 for char in value)
            or len(value.encode('utf-8')) > limit):
        raise ValueError('Nombre de archivo inválido')
    return value


def rename_batch(payload, config):
    name, root = selected(payload, config)
    action = payload.get('action', 'preview')
    if action in ('batches', 'undo'):
        return execute(root, MODULE, payload, None, None)
    if action not in ('preview', 'apply'):
        raise ValueError('Acción desconocida')
    requests = payload['renames']
    if not isinstance(requests, list) or not 1 <= len(requests) <= 100:
        raise ValueError('Indicá de uno a cien pares de nombres')

    plan, preview = [], []
    with opened_directory(root) as directory:
        limit = min(255, os.fpathconf(directory, 'PC_NAME_MAX'))
        if limit < 0:
            limit = 255
        pairs = [(filename(item['from'], limit), filename(item['to'], limit))
                 for item in requests]
        sources = Counter(source for source, _ in pairs)
        destinations = Counter(destination for _, destination in pairs)

        for source, destination in sorted(pairs):
            fingerprint = inspect_file(directory, source)
            conflicts = []
            if not fingerprint:
                conflicts.append('El origen debe ser un archivo regular existente')
            if sources[source] > 1:
                conflicts.append('Origen repetido')
            if destinations[destination] > 1:
                conflicts.append('Destino repetido')
            if destination in sources:
                conflicts.append('El destino se usa como origen del lote')
            elif inspect_file(directory, destination) is not None:
                conflicts.append('El destino ya existe')
            preview.append({'origen': source, 'destino': destination, 'conflictos': conflicts})
            if not conflicts:
                plan.append({'source': source, 'destination': destination, 'fingerprint': fingerprint})

        info = os.fstat(directory)
        ready = len(plan) == len(pairs)
        revision = token([str(root), info.st_dev, info.st_ino, MODULE, plan]) if ready else None
    if action == 'apply':
        if not ready:
            raise ValueError('La vista previa contiene conflictos')
        return execute(root, MODULE, payload, plan, revision)
    return {'raiz': name, 'aplicable': ready, 'token': revision, 'renombrados': preview}
