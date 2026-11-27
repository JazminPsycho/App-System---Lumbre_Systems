from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3

from core.config import text, xdg


def database():
    directory = xdg('data')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(directory / 'records.sqlite', timeout=2)
    connection.row_factory = sqlite3.Row
    return connection


def applications(payload, config):
    action = payload.get('action', 'list')
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY, company TEXT NOT NULL, role TEXT NOT NULL,
            status TEXT NOT NULL, cv TEXT, follow_up TEXT)""")
        if action in ('add', 'update'):
            current = {'status': 'pendiente', 'follow_up': None, 'cv': None}
            if action == 'update':
                key = payload['id']
                if type(key) is not int or not 1 <= key < 2**63:
                    raise ValueError('ID inválido')
                current = db.execute('SELECT * FROM applications WHERE id=?', (key,)).fetchone()
                if current is None:
                    raise ValueError('Postulación inexistente')
            status = payload.get('status', current['status'])
            if status not in ('pendiente', 'enviada', 'entrevista', 'cerrada'):
                raise ValueError('Estado inválido')
            follow_up = payload.get('follow_up', current['follow_up'])
            if follow_up is not None:
                follow_up = date.fromisoformat(follow_up).isoformat()
            cv = payload.get('cv', current['cv'])
            if cv is not None:
                cv = text(cv, 100)
            if action == 'add':
                company = text(payload['company'], 150)
                role = text(payload['role'], 150)
                item = db.execute(
                    'INSERT INTO applications(company,role,status,cv,follow_up) VALUES (?,?,?,?,?)',
                    (company, role, status, cv, follow_up),
                )
                return {'id': item.lastrowid}
            db.execute(
                'UPDATE applications SET status=?,cv=?,follow_up=? WHERE id=?',
                (status, cv, follow_up, key),
            )
            return {'id': key}
        if action != 'list':
            raise ValueError('Acción desconocida')
        after = payload.get('after', 0)
        if type(after) is not int or not 0 <= after < 2**63:
            raise ValueError('Paginación inválida')
        return [dict(row) for row in db.execute(
            'SELECT * FROM applications WHERE id>? ORDER BY id LIMIT 100', (after,))]


def knowledge(payload, config):
    action = payload.get('action', 'search')
    with closing(database()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS references_index (
            name TEXT PRIMARY KEY, path TEXT NOT NULL, normalized TEXT NOT NULL)""")
        if action == 'index':
            selected = config.get('references', {})
            if not isinstance(selected, dict) or len(selected) > 40:
                raise ValueError('Hasta cuarenta referencias seleccionadas')
            db.execute('DELETE FROM references_index')
            for name, raw in selected.items():
                name = text(name, 150)
                path = Path(text(raw, 4096))
                if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
                    raise ValueError('Referencia inválida')
                if path.suffix.casefold() not in ('.md', '.txt'):
                    raise ValueError('Formato no disponible')
                with path.open('rb') as source:
                    data = source.read(65_537)
                if len(data) > 65_536:
                    raise ValueError('Referencia supera 64 KiB')
                normalized = (name + '\n' + data.decode('utf-8')).casefold()
                db.execute('INSERT INTO references_index VALUES (?,?,?)',
                           (name, str(path), normalized))
            return {'indexadas': len(selected)}
        if action != 'search':
            raise ValueError('Acción desconocida')
        query = text(payload['query'], 150).casefold()
        return [dict(row) for row in db.execute(
            'SELECT name,path FROM references_index WHERE instr(normalized,?)>0 ORDER BY name',
            (query,))]
