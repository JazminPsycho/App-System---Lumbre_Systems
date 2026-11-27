import json
import os
import sqlite3
from zipfile import BadZipFile
import sys
from subprocess import SubprocessError

from core.config import configuration
from modules import (archives, backups, development, education, file_checks, files, media,
                     productivity, records, renames, server, sessions, system)

HANDLERS = {
    '01': system.monitor,
    '02': system.preventive,
    '06': system.space,
    '11': files.preview,
    '12': file_checks.duplicates,
    '13': renames.rename_batch,
    '14': file_checks.date_preview,
    '15': archives.extract,
    '16': files.captures,
    '17': files.inventory,
    '19': files.large,
    '21': backups.versioned,
    '25': backups.integrity,
    '26': backups.missing,
    '27': backups.restore_test,
    '31': productivity.start,
    '32': productivity.profile,
    '33': productivity.ideas,
    '34': productivity.summary,
    '35': productivity.focus,
    '36': sessions.pomodoro,
    '39': sessions.voluntary,
    '40': sessions.weekly,
    '41': productivity.study,
    '42': records.knowledge,
    '46': education.arithmetic,
    '47': sessions.study_hours,
    '51': development.tracking,
    '52': development.documentation,
    '54': development.tracking,
    '61': server.control,
    '81': records.applications,
    '82': development.linkedin,
    '91': media.library,
}


def main():
    os.umask(0o077)
    key = sys.argv[1]
    try:
        config = configuration()
        if key in config.get('disabled', []):
            return 69
        payload = json.loads(sys.stdin.read(65_537))
        if not isinstance(payload, dict):
            raise ValueError('argumentos inválidos')
        print(json.dumps(HANDLERS[key](payload, config), ensure_ascii=False, indent=2))
    except (KeyError, ValueError, TypeError, AttributeError, OSError, sqlite3.Error, SubprocessError, BadZipFile, NotImplementedError, RuntimeError):
        print('La operación falló. Revisá argumentos, configuración y disponibilidad.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
