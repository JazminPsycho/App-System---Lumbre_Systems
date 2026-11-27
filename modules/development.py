from datetime import date, timedelta
import os
from pathlib import Path
import shutil
import subprocess

from core.config import text


def git(path, *args, allowed=(0,)):
    executable = shutil.which('git')
    if not executable:
        raise ValueError('Git no disponible')
    environment = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    environment.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL='/dev/null',
                       GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0')
    with subprocess.Popen(
        [executable, '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null',
         '-C', str(path), *args],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=environment,
    ) as process:
        # Acotar la salida incluso para repositorios grandes.
        output = process.stdout.read(131_073)
        if len(output) > 131_072:
            process.kill()
            raise ValueError('Salida Git demasiado extensa')
        if process.wait() not in allowed:
            raise ValueError('Consulta Git fallida')
    return output.decode('utf-8', errors='replace').rstrip('\n')


def repositories(config):
    mapping = config.get('repositories', {})
    if not isinstance(mapping, dict) or len(mapping) > 10:
        raise ValueError('Hasta diez repositorios explícitos')
    for name, value in mapping.items():
        path = Path(text(value, 4096))
        if not path.is_absolute():
            raise ValueError('Ruta relativa')
        yield text(name, 100), path.resolve(strict=True)


def verified(path):
    root = git(path, 'rev-parse', '--show-toplevel')
    if not root or Path(root).resolve() != path:
        raise ValueError('La ruta debe ser la raíz de un repositorio')


def tracking(payload, config):
    selected = payload.get('repository')
    result = []
    for name, path in repositories(config):
        if selected is not None and selected != name:
            continue
        verified(path)
        status = git(path, 'status', '--porcelain=v1', '--branch',
                     '--untracked-files=normal', '--ignore-submodules=all').splitlines()
        head = git(path, 'log', '-1', '--format=%h %s', allowed=(0, 128))
        result.append({'proyecto': name, 'rama': status[0], 'cambios': status[1:],
                       'ultimo_commit': head or None})
    if selected is not None and not result:
        raise ValueError('Repositorio no registrado')
    return result


def commits(path, *arguments):
    verified(path)
    return git(path, 'log', '-n', '30', '--format=%h%x09%s', *arguments,
               allowed=(0, 128)).splitlines()


def daily_changes(day, config):
    day = date.fromisoformat(day)
    tomorrow = day + timedelta(days=1)
    return {name: commits(path, f'--since-as-filter={day} 00:00:00', f'--before={tomorrow} 00:00:00')
            for name, path in repositories(config)}


def documentation(payload, config):
    name = payload['repository']
    for registered, path in repositories(config):
        if registered == name:
            changes = commits(path)
            markdown = '\n'.join(f'- {change.replace(chr(9), " ")}' for change in changes)
            return {'proyecto': name, 'changelog': f'## Cambios recientes\n\n{markdown}',
                    'readme': f'# {name}\n\n## Historial verificable\n\n{markdown}'}
    raise ValueError('Repositorio no registrado')


def linkedin(payload, config):
    name = payload['repository']
    for registered, path in repositories(config):
        if registered == name:
            changes = commits(path)[:3]
            if not changes:
                raise ValueError('Sin commits disponibles')
            evidence = '\n'.join(f'• {change.replace(chr(9), " ")}' for change in changes)
            return {'borrador': f'Avances recientes en {name}\n\n{evidence}',
                    'evidencia': changes}
    raise ValueError('Repositorio no registrado')
