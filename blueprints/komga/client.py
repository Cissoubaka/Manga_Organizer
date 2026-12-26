"""
Komga integration: link each series of the library to its page in Komga,
and show the reading progress of the Komga user owning the API key.

Komga (https://komga.org) reads the same folders as this application. A series
is found by its folder name, the name of the library folder settling
homonyms, then by its title. The link is kept in memory for an hour.

The API key is stored encrypted and never sent back to the browser.
"""
import json
import logging
import os
import threading
import time
from urllib.parse import unquote, urlparse

import requests

from encryption import decrypt, encrypt
from i18n import _
from paths import atomic_write_json, data_path

logger = logging.getLogger(__name__)

CONFIG_FILE = data_path('komga_config.json')
TIMEOUT = 8
CACHE_SECONDS = 3600        # series found
MISS_CACHE_SECONDS = 300    # series not found: retried sooner
SEARCH_SIZE = 50
PAGE_SIZE = 500             # series fetched per request for the progress
PROGRESS_CACHE_SECONDS = 60

_cache = {}
_cache_lock = threading.Lock()


# ----------------------------------------------------------------- Settings
def load_config():
    """Settings with the decrypted API key in 'api_key_decrypted' ('' if none)"""
    config = {'enabled': False, 'url': '', 'api_key': ''}
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        config.update({k: saved.get(k, config[k]) for k in config})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        logger.error(f"Configuration Komga illisible : {e}")
    config['api_key_decrypted'] = (decrypt(config['api_key']) or '') if config['api_key'] else ''
    return config


def save_config(enabled, url, api_key=None):
    """Saves the settings. api_key=None keeps the saved key."""
    current = load_config()
    url = base_url(url)
    if enabled and not url:
        raise ValueError(_("Indiquez l'adresse de Komga"))
    key = current['api_key'] if api_key is None else (encrypt(api_key) if api_key else '')
    if enabled and not key:
        raise ValueError(_("Indiquez la clé d'API Komga"))
    atomic_write_json(CONFIG_FILE, {'enabled': bool(enabled), 'url': url, 'api_key': key}, indent=4)
    clear_cache()


def base_url(url):
    """http:// added if missing, no trailing slash"""
    url = str(url or '').strip().rstrip('/')
    if url and not url.startswith(('http://', 'https://')):
        url = 'http://' + url
    return url


def clear_cache():
    with _cache_lock:
        _cache.clear()
        _all_series_cache.clear()


_all_series_cache = {}


# --------------------------------------------------------------------- API
def _get(url, api_key, path, params=None):
    response = requests.get(f'{url}{path}', params=params, timeout=TIMEOUT,
                            headers={'X-API-Key': api_key, 'Accept': 'application/json'})
    if response.status_code in (401, 403):
        raise PermissionError(_("Clé d'API Komga refusée"))
    response.raise_for_status()
    return response.json()


def test_connection(url=None, api_key=None):
    """Checks the address and the key. Returns (success, message for the user)."""
    config = load_config()
    url = base_url(url) or config['url']
    api_key = api_key or config['api_key_decrypted']
    if not url or not api_key:
        return False, _("Indiquez l'adresse de Komga et la clé d'API")
    try:
        libraries = _get(url, api_key, '/api/v1/libraries')
    except PermissionError as e:
        return False, str(e)
    except requests.RequestException as e:
        return False, _('Komga injoignable : {error}', error=type(e).__name__)
    except ValueError:
        return False, _("Cette adresse ne répond pas comme un serveur Komga")
    count = len(libraries) if isinstance(libraries, list) else 0
    return True, _('Connexion réussie : {count} bibliothèque(s) Komga', count=count)


def _folders(path_or_url):
    """(folder name, parent folder name) in lower case, from a path or a file: URL"""
    text = unquote(str(path_or_url or ''))
    if text.startswith('file:'):
        text = urlparse(text).path or text[5:]
    parts = [p for p in text.replace('\\', '/').rstrip('/').split('/') if p]
    name = parts[-1].casefold() if parts else ''
    parent = parts[-2].casefold() if len(parts) > 1 else ''
    return name, parent


def _title(series):
    return ((series.get('metadata') or {}).get('title') or series.get('name') or '').casefold().strip()


def pick_series(candidates, title, path):
    """The Komga series matching this folder (or, failing that, this title)"""
    name, parent = _folders(path)
    by_folder = [c for c in candidates if name and _folders(c.get('url'))[0] == name]
    if len(by_folder) > 1:
        by_folder = [c for c in by_folder if _folders(c.get('url'))[1] == parent] or by_folder
    if by_folder:
        return by_folder[0]
    wanted = (title or '').casefold().strip()
    by_title = [c for c in candidates if wanted and _title(c) == wanted]
    return by_title[0] if len(by_title) == 1 else None


def find_series(config, title, path):
    """Searches Komga by title, then by folder name if it differs"""
    terms = [title]
    folder = os.path.basename(str(path or '').rstrip('/\\'))
    if folder and folder.casefold() != (title or '').casefold():
        terms.append(folder)
    for term in terms:
        if not term:
            continue
        data = _get(config['url'], config['api_key_decrypted'], '/api/v1/series',
                    {'search': term, 'size': SEARCH_SIZE})
        found = pick_series((data or {}).get('content') or [], title, path)
        if found:
            return found
    # The Komga search misses some titles ("Gantz E", titled "Gantz:E" in
    # Komga, finds nothing): last resort, the full list of series
    return pick_series(all_series(config), title, path)


def series_link(series_id, title, path):
    """Address of the series page in Komga, or None (cached)"""
    config = load_config()
    if not (config['enabled'] and config['url'] and config['api_key_decrypted']):
        return None
    key = (series_id, path)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and cached[0] > time.time():
        return cached[1]
    found = find_series(config, title, path)
    link = f"{config['url']}/series/{found['id']}" if found and found.get('id') else None
    with _cache_lock:
        _cache[key] = (time.time() + (CACHE_SECONDS if link else MISS_CACHE_SECONDS), link)
    return link



# ---------------------------------------------------------- Reading progress
def reading_progress(komga_series):
    """{total, read, in_progress, unread, status} of a Komga series

    status: 'read' (every book read), 'in_progress' (some read or started)
    or 'unread'. The progress is the one of the Komga user owning the key.
    """
    total = komga_series.get('booksCount') or 0
    read = komga_series.get('booksReadCount') or 0
    in_progress = komga_series.get('booksInProgressCount') or 0
    unread = komga_series.get('booksUnreadCount')
    if unread is None:
        unread = max(total - read - in_progress, 0)
    if total and read >= total:
        status = 'read'
    elif read or in_progress:
        status = 'in_progress'
    else:
        status = 'unread'
    return {'total': total, 'read': read, 'in_progress': in_progress, 'unread': unread,
            'status': status}


def all_series(config):
    """Every Komga series (cached for a minute)"""
    key = config['url']
    with _cache_lock:
        cached = _all_series_cache.get(key)
    if cached and cached[0] > time.time():
        return cached[1]
    series, page = [], 0
    while True:
        data = _get(config['url'], config['api_key_decrypted'], '/api/v1/series',
                    {'page': page, 'size': PAGE_SIZE}) or {}
        series.extend(data.get('content') or [])
        page += 1
        if data.get('last', True) or page >= (data.get('totalPages') or 0) or page > 1000:
            break
    with _cache_lock:
        _all_series_cache[key] = (time.time() + PROGRESS_CACHE_SECONDS, series)
    return series


def progress_by_series(rows):
    """{series id: progress} for the rows (id, title, path) found in Komga.

    None when Komga is not set up.
    """
    config = load_config()
    if not (config['enabled'] and config['url'] and config['api_key_decrypted']):
        return None
    komga = all_series(config)
    by_folder, by_title = {}, {}
    for item in komga:
        by_folder.setdefault(_folders(item.get('url'))[0], []).append(item)
        by_title.setdefault(_title(item), []).append(item)
    result = {}
    for series_id, title, path in rows:
        name = _folders(path)[0]
        candidates = by_folder.get(name) or by_title.get((title or '').casefold().strip()) or []
        found = pick_series(candidates, title, path)
        if found:
            result[series_id] = {**reading_progress(found),
                                 'url': f"{config['url']}/series/{found['id']}"}
    return result


def series_details(series_id, title, path):
    """Link, progress and per-file progress of a series in Komga, or None.

    books: {file name (lower case): {'completed', 'page', 'pages'}}
    """
    config = load_config()
    if not (config['enabled'] and config['url'] and config['api_key_decrypted']):
        return None
    link = series_link(series_id, title, path)
    if not link:
        return {'url': None, 'progress': None, 'books': {}}
    komga_id = link.rstrip('/').rsplit('/', 1)[-1]
    api_key = config['api_key_decrypted']
    series = _get(config['url'], api_key, f'/api/v1/series/{komga_id}') or {}
    data = _get(config['url'], api_key, f'/api/v1/series/{komga_id}/books',
                {'size': 2000, 'sort': 'metadata.numberSort,asc'}) or {}
    books = {}
    for book in data.get('content') or []:
        filename = os.path.basename(unquote(str(book.get('url') or '')).replace('\\', '/')).casefold()
        if not filename:
            continue
        progress = book.get('readProgress') or {}
        books[filename] = {'completed': bool(progress.get('completed')),
                           'page': progress.get('page') or 0,
                           'pages': (book.get('media') or {}).get('pagesCount') or 0}
    return {'url': link, 'progress': reading_progress(series), 'books': books}
