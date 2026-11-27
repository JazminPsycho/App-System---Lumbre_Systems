"""Consultas SSH de solo lectura para destinos autorizados."""
from pathlib import Path
import re
import shlex
import shutil
import subprocess

HOST = re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}')
USER = re.compile(r'[A-Za-z_][A-Za-z0-9_-]{0,31}')
UNIT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@:-]{0,100}\.service')
KNOWN_HOSTS_PATH = re.compile(r'/[A-Za-z0-9_./-]{1,4095}')
REMOTE_PATH = re.compile(r'/[A-Za-z0-9_./ -]{0,239}')

SCRIPT = """
export LC_ALL=C
section() { printf '\\n===%s===\\n' "$1"; }
section uptime
cat /proc/uptime
section cpu
head -n 1 /proc/stat
section memory
grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo
while [ "$#" -gt 0 ]; do
    kind=$1
    item=$2
    shift 2
    section "$kind"
    case "$kind" in
        disk) df -Pk -- "$item" || printf 'no disponible\\n' ;;
        service) printf '%s\\n' "$item"; systemctl is-active -- "$item" || : ;;
        backup) stat --format='%Y %s' -- "$item" || printf 'no disponible\\n' ;;
    esac
done
"""


def arguments(configuration):
    if configuration.get('authorized') is not True:
        raise ValueError('Acceso no autorizado')
    host, user = configuration['host'], configuration['user']
    port = configuration.get('port', 22)
    known_hosts = configuration['known_hosts']
    if not HOST.fullmatch(host) or not USER.fullmatch(user):
        raise ValueError('Destino SSH inválido')
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('Puerto SSH inválido')
    if not KNOWN_HOSTS_PATH.fullmatch(known_hosts):
        raise ValueError('Ruta known_hosts inválida')
    trusted_file = Path(known_hosts)
    if trusted_file.resolve(strict=True) != trusted_file or not trusted_file.is_file():
        raise ValueError('Archivo known_hosts inválido')
    remote = ['sh', '-s', '--']
    for setting, label, pattern in (
        ('disks', 'disk', REMOTE_PATH),
        ('services', 'service', UNIT),
        ('backups', 'backup', REMOTE_PATH),
    ):
        values = configuration.get(setting, [])
        if not isinstance(values, list) or len(values) > 8:
            raise ValueError('Hasta ocho elementos por sección')
        for value in values:
            if not pattern.fullmatch(value) or '..' in value.split('/'):
                raise ValueError('Recurso remoto inválido')
            remote.extend((label, value))
    return [
        '-F', '/dev/null', '-T', '-p', str(port),
        '-oBatchMode=yes', '-oStrictHostKeyChecking=yes',
        '-oGlobalKnownHostsFile=/dev/null', f'-oUserKnownHostsFile={known_hosts}',
        '-oClearAllForwardings=yes', '-oConnectTimeout=3', '-oConnectionAttempts=1',
        '-oServerAliveInterval=2', '-oServerAliveCountMax=1',
        '-oUpdateHostKeys=no', '-oIdentityFile=none', '-oPubkeyAuthentication=yes',
        '-oPreferredAuthentications=publickey', f'{user}@{host}', shlex.join(remote),
    ]


def control(payload, config):
    command = arguments(config.get('bastion', {}))
    executable = shutil.which('ssh')
    if not executable:
        raise ValueError('SSH no disponible')
    with subprocess.Popen([executable, *command], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as session:
        session.stdin.write(SCRIPT.encode('ascii'))
        session.stdin.close()
        output = session.stdout.read(65_537)
        if len(output) > 65_536:
            session.kill()
            raise ValueError('Salida SSH demasiado extensa')
        if session.wait() != 0:
            raise ValueError('Consulta SSH fallida')
    sections = []
    for line in output.decode('utf-8', 'replace').splitlines():
        if re.fullmatch(r'===(uptime|cpu|memory|disk|service|backup)===', line):
            sections.append({'tipo': line[3:-3], 'datos': []})
        elif sections and line:
            sections[-1]['datos'].append(line)
    if [section['tipo'] for section in sections[:3]] != ['uptime', 'cpu', 'memory']:
        raise ValueError('Respuesta SSH incompleta')
    return {'secciones': sections}
