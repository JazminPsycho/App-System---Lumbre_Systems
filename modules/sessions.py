"""Temporizadores y registros de tiempo iniciados explícitamente."""
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from core.config import text
from modules.productivity import data_store, now


def number(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('Número fuera de rango')
    return value


def pomodoro(payload, config):
    action = payload.get('action', 'status')
    with closing(data_store()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS pomodoro (
            id INTEGER PRIMARY KEY CHECK(id=1), started REAL NOT NULL,
            work INTEGER NOT NULL, rest INTEGER NOT NULL, cycles INTEGER NOT NULL)""")
        row = db.execute('SELECT * FROM pomodoro WHERE id=1').fetchone()
        timestamp = datetime.now(timezone.utc).timestamp()
        if action in ('start', 'restart'):
            if action == 'start' and row:
                elapsed = timestamp - row['started']
                duration = row['cycles'] * (row['work'] + row['rest']) - row['rest']
                if elapsed < duration:
                    raise ValueError('Ya hay un Pomodoro activo')
            work = number(payload.get('work_minutes', 25), 1, 120) * 60
            rest = number(payload.get('break_minutes', 5), 1, 60) * 60
            cycles = number(payload.get('cycles', 4), 1, 12)
            db.execute('INSERT OR REPLACE INTO pomodoro VALUES (1,?,?,?,?)',
                       (timestamp, work, rest, cycles))
            row = db.execute('SELECT * FROM pomodoro WHERE id=1').fetchone()
        elif action == 'cancel':
            db.execute('DELETE FROM pomodoro WHERE id=1')
            row = None
        elif action != 'status':
            raise ValueError('Acción desconocida')
        if row is None:
            return {'fase': 'inactivo'}
        elapsed = max(0, int(timestamp - row['started']))
        work, rest, cycles = row['work'], row['rest'], row['cycles']
        if elapsed >= cycles * (work + rest) - rest:
            return {'fase': 'finalizado'}
        cycle, offset = divmod(elapsed, work + rest)
        return {'fase': 'sesión' if offset < work else 'pausa',
                'ciclo': cycle + 1, 'ciclos': cycles,
                'segundos_restantes': (work if offset < work else work + rest) - offset}


def manual_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError('Indicá fecha, hora y zona')
    return parsed.isoformat(timespec='seconds')


def edit(db, table, payload):
    item = number(payload['id'], 1, 2**63 - 1)
    started = manual_time(payload['started'])
    ended = manual_time(payload['ended'])
    if datetime.fromisoformat(ended) < datetime.fromisoformat(started):
        raise ValueError('Intervalo inválido')
    statement = ('UPDATE study SET started=?,ended=? WHERE id=? AND ended IS NOT NULL'
                 if table == 'study' else
                 'UPDATE voluntary SET started=?,ended=? WHERE id=? AND ended IS NOT NULL')
    cursor = db.execute(statement, (started, ended, item))
    if cursor.rowcount != 1:
        raise ValueError('Sesión cerrada inexistente')
    return {'id': item}


def voluntary(payload, config):
    action = payload.get('action', 'list')
    with closing(data_store()) as db, db:
        if action == 'start':
            label = text(payload['label'], 100)
            item = db.execute('INSERT INTO voluntary(label,started) VALUES (?,?)', (label, now()))
            return {'id': item.lastrowid}
        if action == 'stop':
            item = db.execute('UPDATE voluntary SET ended=? WHERE ended IS NULL', (now(),))
            return {'cerradas': item.rowcount}
        if action == 'edit':
            return edit(db, 'voluntary', payload)
        if action != 'list':
            raise ValueError('Acción desconocida')
        after = number(payload.get('after', 0), 0, 2**63 - 1)
        return [dict(row) for row in db.execute(
            'SELECT * FROM voluntary WHERE id>? ORDER BY id LIMIT 100', (after,))]


def grouped(rows, key):
    output = {}
    for row in rows:
        delta = datetime.fromisoformat(row['ended']) - datetime.fromisoformat(row['started'])
        label = row[key]
        item = output.setdefault(label, {'segundos': 0, 'sesiones': 0})
        item['segundos'] += max(0, int(delta.total_seconds()))
        item['sesiones'] += 1
    return output


def weekly(payload, config):
    day = date.fromisoformat(payload.get('date', date.today().isoformat()))
    start = day - timedelta(days=day.weekday())
    stop = start + timedelta(days=7)
    parameters = (start.isoformat(), stop.isoformat())
    with closing(data_store()) as db:
        study = db.execute('SELECT * FROM study WHERE ended IS NOT NULL '
                           'AND substr(started,1,10)>=? AND substr(started,1,10)<?', parameters)
        subjects = grouped(study, 'subject')
        sessions = db.execute('SELECT * FROM voluntary WHERE ended IS NOT NULL '
                              'AND substr(started,1,10)>=? AND substr(started,1,10)<?', parameters)
        return {'desde': parameters[0], 'hasta_exclusivo': parameters[1],
                'estudio': subjects, 'voluntario': grouped(sessions, 'label')}


def study_hours(payload, config):
    action = payload.get('action', 'report')
    with closing(data_store()) as db, db:
        if action == 'edit':
            return edit(db, 'study', payload)
        if action != 'report':
            raise ValueError('Acción desconocida')
        subject = payload.get('subject')
        if subject is not None:
            subject = text(subject, 100)
        rows = db.execute('SELECT * FROM study WHERE ended IS NOT NULL '
                          'AND (? IS NULL OR subject=?)', (subject, subject))
        return {'materias': grouped(rows, 'subject')}
