"""Ejecutar la suite en serie y medir el máximo RSS de sus procesos hijos."""
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time


def snapshot():
    memory = Path('/proc/meminfo').read_text().splitlines()
    return {
        'cpu': Path('/proc/stat').read_text().splitlines()[0],
        'memoria': [line for line in memory if line.startswith(('MemAvailable:', 'SwapFree:', 'SwapTotal:'))],
        'disco_libre_bytes': shutil.disk_usage('.').free,
        'red': Path('/proc/net/dev').read_text().splitlines()[2:],
    }


if __name__ == '__main__':
    print('Antes', snapshot(), flush=True)
    start = time.monotonic()
    result = subprocess.run(['nice', '-n', '10', sys.executable, '-m',
                             'unittest', 'discover', '-s', 'tests', '-v'], check=False)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    print('Después', snapshot())
    print(f'Segundos {time.monotonic()-start:.3f}; CPU usuario {usage.ru_utime:.3f}; '
          f'CPU sistema {usage.ru_stime:.3f}; RSS máximo de un hijo {usage.ru_maxrss} KiB')
    raise SystemExit(result.returncode)
