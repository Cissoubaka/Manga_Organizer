"""
Journal technique de l'application (à ne pas confondre avec le journal d'audit).

Tous les modules écrivent via logging.getLogger(__name__). Ce module installe :
- un fichier data/logs/app.log, avec rotation (5 Mo, 5 fichiers d'archive) ;
- une copie sur la sortie d'erreur (visible avec docker logs).

Deux niveaux réglables depuis la page Configuration, sans redémarrage :
- INFO (normal) : démarrage, tâches, imports, envois, avertissements, erreurs ;
- DEBUG (détaillé) : en plus, chaque requête HTTP reçue et chaque appel aux
  services externes (MangaBaka, Prowlarr, qBittorrent), pour le dépannage.

Les clés d'API, mots de passe et jetons présents dans les messages (URL de
torrent Prowlarr par exemple) sont masqués avant écriture.
"""
import json
import logging
import logging.handlers
import os
import re
import sys
from datetime import datetime

from paths import data_path, atomic_write_json

LOG_DIR = data_path('logs')
LOG_FILE = os.path.join(LOG_DIR, 'app.log')
CONFIG_FILE = data_path('logging_config.json')
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5

LEVELS = ('INFO', 'DEBUG')
DEFAULT_LEVEL = 'INFO'

# 2026-12-13 14:02:11,123 | INFO    | blueprints.library.scanner | message
LOG_FORMAT = '%(asctime)s | %(levelname)-7s | %(name)s | %(message)s'
LINE_RE = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) \| (\w+)\s* \| (\S+) \| (.*)$')

# Bibliothèques trop bavardes : limitées même en mode détaillé
QUIET_LOGGERS = {
    'PIL': logging.WARNING,
    'charset_normalizer': logging.WARNING,
    'apscheduler': logging.WARNING,
    'waitress.queue': logging.ERROR,
}

_SECRET_RE = re.compile(
    r'((?:api_?key|apikey|passkey|password|passwd|token|secret)["\']?\s*[=:]\s*["\']?)([^&\s"\',;]+)',
    re.IGNORECASE)


def redact(text):
    """Masque les secrets (apikey=…, password: …) dans un texte"""
    return _SECRET_RE.sub(r'\1***', text)


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def _handler_tag(handler):
    handler._manga_organizer = True
    return handler


def load_level():
    """Niveau enregistré, sinon LOG_LEVEL de l'environnement, sinon INFO"""
    try:
        with open(CONFIG_FILE) as f:
            level = str(json.load(f).get('level', '')).upper()
    except (OSError, ValueError, AttributeError):
        level = os.environ.get('LOG_LEVEL', DEFAULT_LEVEL).strip().upper()
    return level if level in LEVELS else DEFAULT_LEVEL


def _apply_level(level):
    root = logging.getLogger()
    root.setLevel(level)
    for name, quiet_level in QUIET_LOGGERS.items():
        logging.getLogger(name).setLevel(quiet_level)
    # Le planificateur indique chaque exécution de tâche en mode détaillé
    logging.getLogger('apscheduler').setLevel(logging.INFO if level == 'DEBUG' else logging.WARNING)


def set_level(level):
    """Change le niveau immédiatement et l'enregistre. Lève ValueError si inconnu."""
    level = str(level or '').upper()
    if level not in LEVELS:
        raise ValueError(f"Niveau inconnu : {level}")
    atomic_write_json(CONFIG_FILE, {'level': level})
    _apply_level(level)
    logging.getLogger(__name__).info(f"Niveau de journalisation : {level}")
    return level


def current_level():
    return logging.getLevelName(logging.getLogger().level)


def setup_logging():
    """Installe les gestionnaires (idempotent : rappelable sans doublon)"""
    os.makedirs(LOG_DIR, exist_ok=True)
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, '_manga_organizer', False):
            root.removeHandler(handler)
            handler.close()

    formatter = RedactingFormatter(LOG_FORMAT)
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding='utf-8', delay=True)
    file_handler.setFormatter(formatter)
    root.addHandler(_handler_tag(file_handler))

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    root.addHandler(_handler_tag(console))

    _apply_level(load_level())


# ---------------------------------------------------------------- Lecture

def log_files():
    """Fichiers de log, du plus récent (app.log) au plus ancien (app.log.5)"""
    files = [LOG_FILE] + [f'{LOG_FILE}.{i}' for i in range(1, BACKUP_COUNT + 1)]
    return [f for f in files if os.path.exists(f)]


def _reverse_lines(path, block_size=64 * 1024):
    """Lignes d'un fichier, de la dernière à la première, sans tout charger"""
    with open(path, 'rb') as f:
        f.seek(0, os.SEEK_END)
        position = f.tell()
        remainder = b''
        while position > 0:
            read = min(block_size, position)
            position -= read
            f.seek(position)
            chunk = f.read(read) + remainder
            lines = chunk.split(b'\n')
            remainder = lines.pop(0)
            for line in reversed(lines):
                yield line.decode('utf-8', errors='replace')
        if remainder:
            yield remainder.decode('utf-8', errors='replace')


def iter_entries():
    """Entrées du journal, de la plus récente à la plus ancienne.

    Une entrée regroupe sa ligne d'en-tête et ses lignes de suite (trace
    d'exception par exemple).
    """
    for path in log_files():
        extra = []
        try:
            for line in _reverse_lines(path):
                match = LINE_RE.match(line)
                if not match:
                    if line.strip():
                        extra.append(line)
                    continue
                timestamp, level, name, message = match.groups()
                yield {
                    'time': timestamp,
                    'level': level,
                    'logger': name,
                    'message': message,
                    'details': '\n'.join(reversed(extra)),
                }
                extra = []
        except OSError:
            continue


def _matches_logger(name, wanted):
    return name == wanted or name.startswith(wanted + '.')


def read_entries(levels=None, logger_prefix=None, query=None, since=None, limit=500):
    """Dernières entrées filtrées, de la plus ancienne à la plus récente.

    since : horodatage ('2026-12-13 14:02:11,123') ; seules les entrées
    strictement postérieures sont rendues (suivi en direct).
    """
    levels = {lvl.upper() for lvl in levels} if levels else None
    query = (query or '').strip().lower()
    entries = []
    for entry in iter_entries():
        if since and entry['time'] <= since:
            break
        if levels and entry['level'] not in levels:
            continue
        if logger_prefix and not _matches_logger(entry['logger'], logger_prefix):
            continue
        if query and query not in (entry['message'] + '\n' + entry['details']).lower():
            continue
        entries.append(entry)
        if len(entries) >= limit:
            break
    entries.reverse()
    return entries


def known_loggers(scan_limit=5000):
    """Modules apparus récemment dans le journal (pour le filtre)"""
    names = set()
    for i, entry in enumerate(iter_entries()):
        names.add(entry['logger'])
        if i >= scan_limit:
            break
    return sorted(names)


def total_size():
    return sum(os.path.getsize(f) for f in log_files())


def iter_download():
    """Contenu de tous les fichiers, du plus ancien au plus récent"""
    for path in reversed(log_files()):
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                yield chunk


def download_name():
    return f"manga-organizer-logs-{datetime.now():%Y%m%d-%H%M}.log"
