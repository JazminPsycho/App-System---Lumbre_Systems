import fcntl
import os
import signal
import sqlite3
import subprocess
from contextlib import closing
from sys import executable

from core.config import ROOT, xdg


def history(result=None):
    directory = xdg('state')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(directory / 'history.sqlite', timeout=2)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS runs '
                   '(id INTEGER PRIMARY KEY, module TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP, '
                   'status TEXT, code INTEGER)')
        if result is not None:
            db.execute('INSERT INTO runs(module,status,code) VALUES (?,?,?)', result)
            db.execute('DELETE FROM runs WHERE id <= (SELECT max(id)-1000 FROM runs)')
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            'SELECT module,at,status,code FROM runs ORDER BY id DESC LIMIT 30')]


def run(key, payload, timeout):
    directory = xdg('state')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / 'executor.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            history((key, 'ocupado', 75))
            return 75
        with subprocess.Popen(
            [executable, '-m', 'core.worker', key], stdin=subprocess.PIPE, text=True,
            cwd=ROOT, start_new_session=True, pass_fds=(lock.fileno(),),
        ) as worker:
            try:
                code = worker.communicate(payload, timeout=timeout)
                code = worker.returncode
                status = 'correcto' if code == 0 else 'fallo'
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
                try:
                    os.killpg(worker.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                worker.wait()
                code = 124 if isinstance(error, subprocess.TimeoutExpired) else 130
                status = 'timeout' if code == 124 else 'interrumpido'
        history((key, status, code))
        return code
