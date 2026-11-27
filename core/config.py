import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def xdg(kind):
    defaults = {'config': '.config', 'state': '.local/state',
                'data': '.local/share', 'cache': '.cache'}
    override = Path(os.environ.get(f'XDG_{kind.upper()}_HOME', ''))
    return (override if override.is_absolute() else Path.home() / defaults[kind]) / 'nexus'


def read_json(path, default=None):
    try:
        with path.open('rb') as source:
            content = source.read(1_048_577)
    except FileNotFoundError:
        if default is not None:
            return default
        raise
    if len(content) > 1_048_576:
        raise ValueError('JSON supera 1 MiB')
    return json.loads(content)


def catalog():
    return {entry['id']: entry for entry in read_json(ROOT / 'catalog.json')}


def configuration():
    result = read_json(xdg('config') / 'config.json', {})
    if not isinstance(result, dict):
        raise ValueError('La configuración debe ser un objeto JSON')
    for key in ('profiles', 'subjects', 'repositories', 'maintenance', 'file_roots',
                'archive_roots', 'backups', 'references', 'music_roots', 'bastion', 'transfer'):
        if key in result and not isinstance(result[key], dict):
            raise ValueError('Se esperaba un objeto de configuración')
    disabled = result.get('disabled', [])
    if not isinstance(disabled, list) or any(not isinstance(key, str) for key in disabled):
        raise ValueError('disabled debe ser una lista de IDs')
    return result


def text(value, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('Texto inválido')
    return value.strip()
