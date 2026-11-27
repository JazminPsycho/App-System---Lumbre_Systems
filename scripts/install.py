"""Instalar una copia independiente en un directorio nuevo de la usuaria."""
import argparse
from pathlib import Path
import shutil

SOURCE = Path(__file__).resolve().parent.parent
PACKAGES = ('cli', 'core', 'gui', 'modules')
FILES = ('catalog.json', 'README.md', 'SECURITY.md', 'config/config.example.json')


def install(target):
    if not target.is_absolute() or target.parent.resolve(strict=True) != target.parent:
        raise ValueError('Usá un destino absoluto con padre existente y canónico')
    target.mkdir(mode=0o700)
    try:
        for name in PACKAGES:
            package = target / name
            package.mkdir()
            for source in (SOURCE / name).glob('*.py'):
                if source.is_file() and not source.is_symlink():
                    shutil.copyfile(source, package / source.name)
        for name in FILES:
            path = target / name
            path.parent.mkdir(exist_ok=True)
            shutil.copyfile(SOURCE / name, path)
        launcher = target / 'nexus'
        launcher.write_text(
            '#!/bin/sh\n'
            'set -eu\n'
            'cd -- "$(dirname -- "$0")"\n'
            'if [ "${1:-}" = gui ]; then shift; exec python3 -m gui "$@"; fi\n'
            'exec python3 -m cli "$@"\n',
            encoding='utf-8',
        )
        launcher.chmod(0o700)
    except BaseException:
        shutil.rmtree(target)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    arguments = parser.parse_args()
    try:
        install(arguments.destination)
    except (OSError, ValueError):
        parser.exit(2, 'No se pudo instalar en el destino solicitado.\n')
