import argparse
import getpass
import re
import json
import os
import sqlite3
import sys

from core.config import catalog, configuration
from core.runner import history, run
from core.worker import HANDLERS
from modules.transfer import serve


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog='nexus', description='Automatizaciones locales')
    commands = parser.add_subparsers(dest='command', required=True)
    listing = commands.add_parser('list', help='Listar catálogo')
    listing.add_argument('--top', action='store_true')
    commands.add_parser('history', help='Mostrar historial reciente')
    commands.add_parser('transfer', help='Abrir transferencia HTTPS temporal autorizada')
    launch = commands.add_parser('run', help='Ejecutar un módulo')
    launch.add_argument('id')
    launch.add_argument('--input', metavar='JSON', default='-', help='Usar stdin con -')
    commands.add_parser('home', help='Mostrar inicio')
    profile = commands.add_parser('profile', help='Previsualizar o abrir un perfil')
    profile.add_argument('name')
    profile.add_argument('--open', action='store_true')
    args = parser.parse_args()
    try:
        entries = catalog()
        config = configuration()
        disabled = config.get('disabled', [])
        if args.command == 'transfer':
            if '20' in disabled or config.get('transfer', {}).get('authorized') is not True:
                print('Transferencia LAN desactivada o sin autorización.', file=sys.stderr)
                return 69
            if not sys.stdin.isatty():
                return 69
            token = getpass.getpass('Clave temporal aleatoria de 24 a 80 caracteres: ')
            if not re.fullmatch(r'[A-Za-z0-9_-]{24,80}', token):
                raise ValueError('Clave temporal inválida')
            try:
                serve(config['transfer'], token)
            except KeyboardInterrupt:
                return 130
            return 0
        if args.command == 'list':
            rows = list(entries.values())
            if args.top:
                rows = sorted((row for row in rows if row['priority']), key=lambda row: row['priority'])
            for row in rows:
                status = 'desactivado' if row['id'] in disabled else row['status']
                print(f"{row['id']}  {row['name']}  [{status}]")
            return 0
        if args.command == 'history':
            print(json.dumps(history(), ensure_ascii=False, indent=2))
            return 0
        if args.command == 'home':
            key, payload = '31', {}
        elif args.command == 'profile':
            key, payload = '32', {'name': args.name, 'open': args.open}
        else:
            key = args.id
            if args.input == '-' and not sys.stdin.isatty():
                raw = sys.stdin.read(65_537)
            else:
                raw = '{}' if args.input == '-' else args.input
            if len(raw) > 65_536:
                raise ValueError('Entrada demasiado extensa')
            payload = json.loads(raw or '{}')
        if key not in HANDLERS or key in disabled:
            print('Módulo desconocido, pendiente o desactivado.', file=sys.stderr)
            return 69
        if not isinstance(payload, dict):
            raise ValueError('La entrada debe ser un objeto')
        encoded = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        if len(encoded) > 65_536:
            raise ValueError('Entrada demasiado extensa')
        return run(key, encoded, entries[key]['timeout'])
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f'Error de entrada, acceso o estado ({type(error).__name__}).', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
