import stat
import wave

from core.config import text
from modules.backups import directory

FORMATS = {'.wav', '.flac', '.mp3', '.m4a', '.ogg', '.opus'}


def metadata(path):
    if path.suffix.casefold() == '.wav':
        try:
            with wave.open(str(path), 'rb') as audio:
                rate = audio.getframerate()
                return {'canales': audio.getnchannels(), 'frecuencia_hz': rate,
                        'segundos': round(audio.getnframes() / rate, 3)}
        except (wave.Error, EOFError, ZeroDivisionError):
            return None
    if path.suffix.casefold() == '.flac':
        with path.open('rb') as audio:
            header = audio.read(42)
        if len(header) == 42 and header[:4] == b'fLaC' and header[4] & 127 == 0:
            if int.from_bytes(header[5:8], 'big') == 34:
                packed = int.from_bytes(header[18:26], 'big')
                rate = packed >> 44
                if rate:
                    return {'canales': ((packed >> 41) & 7) + 1, 'frecuencia_hz': rate,
                            'segundos': round((packed & ((1 << 36) - 1)) / rate, 3)}
    return None


def library(payload, config):
    name = text(payload['root'], 100)
    root = directory(config.get('music_roots', {})[name])
    tracks = []
    visited = 0

    def walk(folder, depth):
        nonlocal visited
        for child in folder.iterdir():
            visited += 1
            if visited > 1000 or depth > 12:
                raise ValueError('Biblioteca seleccionada demasiado grande')
            info = child.lstat()
            if stat.S_ISDIR(info.st_mode):
                walk(child, depth + 1)
            elif stat.S_ISREG(info.st_mode) and child.suffix.casefold() in FORMATS:
                tracks.append({'ruta': str(child.relative_to(root)), 'bytes': info.st_size,
                               'formato': child.suffix.casefold()[1:], 'metadatos': metadata(child)})

    walk(root, 0)
    return {'biblioteca': name, 'pistas': sorted(tracks, key=lambda track: track['ruta'])}
