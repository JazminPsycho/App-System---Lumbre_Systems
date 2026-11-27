from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import shutil
import sqlite3
import subprocess

from core.config import catalog, text, xdg
from modules.development import daily_changes

PROFILES = ('estudio', 'desarrollo', 'profesional', 'concentracion', 'multimedia', 'descanso')


def start(payload, config):
    priorities = sorted((row for row in catalog().values() if row['priority']),
                        key=lambda row: row['priority'])
    disabled = config.get('disabled', [])
    today = date.today().isoformat()
    return {
        'fecha': today,
        'prioridades': [{'id': row['id'], 'nombre': row['name'],
                         'estado': 'desactivado' if row['id'] in disabled else row['status']}
                        for row in priorities],
        'agenda': [item for item in config.get('agenda', []) if item.get('fecha') == today],
        'servicios': {'Bastión': 'sin conexión configurada'},
        'modos': list(PROFILES),
    }


def resources(paths, launch):
    if not isinstance(paths, list) or len(paths) > 10:
        raise ValueError('Hasta diez recursos configurados')
    resolved = []
    for value in paths:
        candidate = Path(text(value, 4096))
        if not candidate.is_absolute():
            raise ValueError('Ruta relativa')
        path = candidate.resolve(strict=True)
        if not (path.is_file() or path.is_dir()):
            raise ValueError('Recurso inválido')
        resolved.append(path)
    if launch and resolved:
        opener = shutil.which('xdg-open')
        if not opener:
            raise ValueError('xdg-open no disponible')
        for path in resolved:
            subprocess.run([opener, str(path)], check=True, timeout=2,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    return [str(path) for path in resolved]


def profile(payload, config):
    name = payload['name']
    if name not in PROFILES:
        raise ValueError('Modo desconocido')
    launch = payload.get('open') is True
    return {'modo': name, 'apertura_solicitada': launch,
            'recursos': resources(config.get('profiles', {}).get(name, []), launch)}


def data_store():
    directory = xdg('data')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(directory / 'productivity.sqlite', timeout=2)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS ideas (
            id INTEGER PRIMARY KEY, at TEXT NOT NULL, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS study (
            id INTEGER PRIMARY KEY, subject TEXT NOT NULL, started TEXT NOT NULL, ended TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS study_active ON study((1)) WHERE ended IS NULL;
        CREATE TABLE IF NOT EXISTS voluntary (
            id INTEGER PRIMARY KEY, label TEXT NOT NULL, started TEXT NOT NULL, ended TEXT);
        CREATE UNIQUE INDEX IF NOT EXISTS voluntary_active ON voluntary((1)) WHERE ended IS NULL;
        CREATE TABLE IF NOT EXISTS focus (
            id INTEGER PRIMARY KEY CHECK(id=1), deadline TEXT NOT NULL);
    """)
    return db


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def ideas(payload, config):
    action = payload.get('action', 'list')
    with closing(data_store()) as db, db:
        if action == 'add':
            cursor = db.execute('INSERT INTO ideas(at,body) VALUES (?,?)',
                                (now(), text(payload['text'])))
            return {'id': cursor.lastrowid}
        if action in ('list', 'export'):
            after = payload.get('after', 0)
            if type(after) is not int or not 0 <= after < 2**63:
                raise ValueError('Paginación inválida')
            return [dict(row) for row in db.execute(
                'SELECT * FROM ideas WHERE id>? ORDER BY id LIMIT 100', (after,))]
        raise ValueError('Acción desconocida')


def study(payload, config):
    action = payload.get('action', 'status')
    with closing(data_store()) as db, db:
        if action == 'start':
            subject = text(payload['subject'], 100)
            paths = config.get('subjects', {})[subject]
            preview = resources(paths, False)
            db.execute('INSERT INTO study(subject, started) VALUES (?,?)', (subject, now()))
            if payload.get('open') is True:
                resources(paths, True)
            return {'materia': subject, 'recursos': preview}
        if action == 'stop':
            result = db.execute('UPDATE study SET ended=? WHERE ended IS NULL', (now(),))
            return {'cerradas': result.rowcount}
        if action == 'status':
            row = db.execute('SELECT * FROM study WHERE ended IS NULL').fetchone()
            return dict(row) if row else None
        raise ValueError('Acción desconocida')


def summary(payload, config):
    day = date.fromisoformat(payload.get('date', date.today().isoformat())).isoformat()
    with closing(data_store()) as db, db:
        sessions = [dict(row) for row in db.execute(
            'SELECT * FROM study WHERE substr(started,1,10)=? ORDER BY id DESC LIMIT 100', (day,))]
        count = db.execute('SELECT count(*) FROM ideas WHERE substr(at,1,10)=?', (day,)).fetchone()[0]
        voluntary = [dict(row) for row in db.execute(
            'SELECT * FROM voluntary WHERE substr(started,1,10)=? ORDER BY id DESC LIMIT 100', (day,))]
    return {'fecha': day, 'sesiones': sessions, 'tiempo_voluntario': voluntary,
            'ideas_capturadas': count,
            'cambios_proyectos': daily_changes(day, config)}


def focus(payload, config):
    action = payload.get('action', 'status')
    with closing(data_store()) as db, db:
        if action == 'start':
            minutes = payload.get('minutes', 25)
            if type(minutes) is not int or not 1 <= minutes <= 180:
                raise ValueError('Duración inválida')
            current = db.execute('SELECT deadline FROM focus WHERE id=1').fetchone()
            if current and datetime.fromisoformat(current[0]) > datetime.now().astimezone():
                raise ValueError('Ya hay una sesión activa')
            mode = profile({'name': 'concentracion', 'open': payload.get('open') is True}, config)
            deadline = (datetime.now().astimezone() + timedelta(minutes=minutes)).isoformat()
            db.execute('INSERT OR REPLACE INTO focus VALUES (1,?)', (deadline,))
        elif action == 'cancel':
            db.execute('DELETE FROM focus WHERE id=1')
        elif action != 'status':
            raise ValueError('Acción desconocida')
        row = db.execute('SELECT deadline FROM focus WHERE id=1').fetchone()
        seconds = max(0, int((datetime.fromisoformat(row[0])
                              - datetime.now().astimezone()).total_seconds())) if row else 0
        result = {'segundos_restantes': seconds, 'activo': seconds > 0}
        if action == 'start':
            result['perfil'] = mode
        return result
