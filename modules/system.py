from pathlib import Path
import shutil
import time


def counters():
    values = [int(value) for value in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
    return sum(values), values[3] + values[4]


def monitor(payload, config):
    total_before, idle_before = counters()
    time.sleep(0.2)
    total, idle = counters()
    wanted = {'MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree'}
    memory = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value = line.split(':', 1)
        if key in wanted:
            memory[key] = int(value.split()[0])
    temperatures = {}
    for path in sorted(Path('/sys/class/thermal').glob('thermal_zone*/temp'))[:64]:
        try:
            temperatures[path.parent.name] = int(path.read_text()) / 1000
        except (OSError, ValueError):
            continue
    disk = shutil.disk_usage(Path.cwd())
    return {
        'cpu_pct': round(100 * (1 - (idle-idle_before)/(total-total_before)), 1)
        if total > total_before else None,
        'memoria_kib': memory,
        'disco_repositorio_bytes': {'total': disk.total, 'libre': disk.free},
        'temperatura_c': temperatures or None,
        'estado_sensores': 'disponibles' if temperatures else 'no disponibles',
    }


def space(payload, config):
    maximum = config.get('maintenance', {}).get('disk_used_percent', 85)
    if type(maximum) is not int or not 1 <= maximum <= 100:
        raise ValueError('Umbral inválido')
    disk = shutil.disk_usage(Path.cwd())
    used = round(disk.used / disk.total * 100, 2)
    return {'usado_pct': used, 'umbral_pct': maximum, 'alerta': used >= maximum}


def preventive(payload, config):
    import subprocess

    measurement = monitor(payload, config)
    disk = space(payload, config)
    recommendations = []
    if disk['alerta']:
        recommendations.append('Revisar el uso de almacenamiento antes de añadir más datos.')
    memory = measurement['memoria_kib']
    if memory['MemAvailable'] < memory['MemTotal'] // 10:
        recommendations.append('Revisar la presión de memoria antes de ejecutar tareas pesadas.')
    if measurement['temperatura_c'] is None:
        recommendations.append('Verificar disponibilidad de sensores en el equipo físico.')
    journal = shutil.which('journalctl')
    errors = None
    if journal:
        try:
            result = subprocess.run(
                [journal, '--since=-7days', '--priority=err', '--lines=50',
                 '--output=short-unix', '--quiet', '--no-pager'],
                capture_output=True, timeout=3, check=True,
            )
            if result.stderr == b'' and result.stdout.strip() != b'-- No entries --':
                errors = len(result.stdout.splitlines())
        except subprocess.SubprocessError:
            pass
    if errors:
        recommendations.append('Revisar los errores recientes del journal con acceso autorizado.')
    return {'medicion': measurement, 'espacio': disk, 'recomendaciones': recommendations,
            'lineas_error_visibles': errors, 'ventana_dias': 7}
