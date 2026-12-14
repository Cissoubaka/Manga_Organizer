"""
Komga integration: link each series of the library to its page in Komga.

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
    return None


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
