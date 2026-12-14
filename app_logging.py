"""
Technical log of the application (not to be confused with the audit log).

Every module writes through logging.getLogger(__name__). This module installs:
- a data/logs/app.log file, with rotation (5 MB, 5 archive files);
- a copy on standard error (visible with docker logs).

Two levels, adjustable from the Settings page without a restart:
- INFO (normal): startup, tasks, imports, downloads sent, warnings, errors;
- DEBUG (detailed): in addition, every HTTP request received and every call to
  external services (MangaBaka, Prowlarr, qBittorrent), for troubleshooting.

API keys, passwords and tokens found in messages (Prowlarr torrent URLs
for example) are masked before writing.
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

# Overly chatty libraries: limited even in detailed mode
QUIET_LOGGERS = {
    'PIL': logging.WARNING,
    'charset_normalizer': logging.WARNING,
    'apscheduler': logging.WARNING,
    'waitress.queue': logging.ERROR,
}

_SECRET_RE = re.compile(
    r'((?:api_?key|apikey|passkey|password|passwd|token|secret)["\']?\s*[=:]\s*["\']?)([^&\s"\',;]+)',
    re.IGNORECASE)


# Discord webhook URL: the last part is its secret token
_WEBHOOK_RE = re.compile(r'(discord(?:app)?\.com/api/webhooks/\d+/)[\w-]+')


def redact(text):
    """Masks secrets (apikey=…, password: …, webhook tokens) in a text"""
    return _WEBHOOK_RE.sub(r'\1***', _SECRET_RE.sub(r'\1***', text))


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def _handler_tag(handler):
    handler._manga_organizer = True
    return handler


def load_level():
    """Saved level, otherwise LOG_LEVEL from the environment, otherwise INFO"""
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
    # The scheduler reports every job run in detailed mode
    logging.getLogger('apscheduler').setLevel(logging.INFO if level == 'DEBUG' else logging.WARNING)


def set_level(level):
    """Changes the level immediately and saves it. Raises ValueError if unknown."""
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
    """Installs the handlers (idempotent: can be called again without duplicates)"""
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
    """Log files, from the newest (app.log) to the oldest (app.log.5)"""
    files = [LOG_FILE] + [f'{LOG_FILE}.{i}' for i in range(1, BACKUP_COUNT + 1)]
    return [f for f in files if os.path.exists(f)]


def _reverse_lines(path, block_size=64 * 1024):
    """Lines of a file, from last to first, without loading everything"""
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
    """Log entries, from newest to oldest.

    An entry groups its header line and its continuation lines (exception
    traceback for example).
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
    """Latest filtered entries, from oldest to newest.

    since: timestamp ('2026-12-13 14:02:11,123'); only strictly later
    entries are returned (live follow).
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
    """Modules seen recently in the log (for the filter)"""
    names = set()
    for i, entry in enumerate(iter_entries()):
        names.add(entry['logger'])
        if i >= scan_limit:
            break
    return sorted(names)


def total_size():
    return sum(os.path.getsize(f) for f in log_files())


def iter_download():
    """Content of all files, from oldest to newest"""
    for path in reversed(log_files()):
        with open(path, 'rb') as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                yield chunk


def download_name():
    return f"manga-organizer-logs-{datetime.now():%Y%m%d-%H%M}.log"
