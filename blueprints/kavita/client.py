"""
Kavita integration: link each series of the library to its page in Kavita.

Kavita (https://www.kavitareader.com) reads the same folders as this
application. A series is found by its folder name (the parent folder
settling homonyms), then by its MangaBaka id, then by its title. The link is
kept in memory for an hour.

Authentication: the Auth Key in the x-api-key header (Kavita 0.9 and later);
for older versions, the key is exchanged for a token through
/api/Plugin/authenticate. The key is stored encrypted and never sent back to
the browser.
"""
import json
import logging
import os
import threading
import time

import requests

from blueprints.komga.client import _folders, base_url
from encryption import decrypt, encrypt
from i18n import _
from paths import atomic_write_json, data_path

logger = logging.getLogger(__name__)

CONFIG_FILE = data_path('kavita_config.json')
TIMEOUT = 8
CACHE_SECONDS = 3600        # series found
MISS_CACHE_SECONDS = 300    # series not found: retried sooner
MAX_CANDIDATES = 10         # search results whose folder is checked
PLUGIN_NAME = 'Manga Organizer'

_cache = {}
_tokens = {}                # (url, key) -> token, for Kavita before 0.9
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
        logger.error(f"Configuration Kavita illisible : {e}")
    config['api_key_decrypted'] = (decrypt(config['api_key']) or '') if config['api_key'] else ''
    return config


def save_config(enabled, url, api_key=None):
    """Saves the settings. api_key=None keeps the saved key."""
    current = load_config()
    url = base_url(url)
    if enabled and not url:
        raise ValueError(_("Indiquez l'adresse de Kavita"))
    key = current['api_key'] if api_key is None else (encrypt(api_key) if api_key else '')
    if enabled and not key:
        raise ValueError(_("Indiquez la clé d'API Kavita"))
    atomic_write_json(CONFIG_FILE, {'enabled': bool(enabled), 'url': url, 'api_key': key}, indent=4)
    clear_cache()


def clear_cache():
    with _cache_lock:
        _cache.clear()
        _tokens.clear()


# --------------------------------------------------------------------- API
def _plugin_token(url, api_key):
    """Token of an older Kavita, from the API key (kept in memory)"""
    with _cache_lock:
        token = _tokens.get((url, api_key))
    if token:
        return token
    response = requests.post(f'{url}/api/Plugin/authenticate', timeout=TIMEOUT,
                             params={'apiKey': api_key, 'pluginName': PLUGIN_NAME},
                             headers={'Accept': 'application/json'})
    if response.status_code in (400, 401, 403, 404):
        raise PermissionError(_("Clé d'API Kavita refusée"))
    response.raise_for_status()
    token = (response.json() or {}).get('token')
    if not token:
        raise PermissionError(_("Clé d'API Kavita refusée"))
    with _cache_lock:
        _tokens[(url, api_key)] = token
    return token


def _get(url, api_key, path, params=None):
    headers = {'x-api-key': api_key, 'Accept': 'application/json'}
    response = requests.get(f'{url}{path}', params=params, timeout=TIMEOUT, headers=headers)
    if response.status_code == 401:
        # Kavita before 0.9: no x-api-key, a token from the key instead
        headers = {'Authorization': f'Bearer {_plugin_token(url, api_key)}', 'Accept': 'application/json'}
        response = requests.get(f'{url}{path}', params=params, timeout=TIMEOUT, headers=headers)
        if response.status_code == 401:
            with _cache_lock:
                _tokens.pop((url, api_key), None)
    if response.status_code in (401, 403):
        raise PermissionError(_("Clé d'API Kavita refusée"))
    response.raise_for_status()
    return response.json()


def test_connection(url=None, api_key=None):
    """Checks the address and the key. Returns (success, message for the user)."""
    config = load_config()
    url = base_url(url) or config['url']
    api_key = api_key or config['api_key_decrypted']
    if not url or not api_key:
        return False, _("Indiquez l'adresse de Kavita et la clé d'API")
    try:
        libraries = _get(url, api_key, '/api/Library/libraries')
    except PermissionError as e:
        return False, str(e)
    except requests.RequestException as e:
        return False, _('Kavita injoignable : {error}', error=type(e).__name__)
    except ValueError:
        return False, _("Cette adresse ne répond pas comme un serveur Kavita")
    count = len(libraries) if isinstance(libraries, list) else 0
    return True, _('Connexion réussie : {count} bibliothèque(s) Kavita', count=count)


def _titles(series):
    return {(series.get(k) or '').casefold().strip() for k in ('name', 'localizedName', 'originalName')} - {''}


def pick_series(candidates, title, path, mangabaka_id=None):
    """The Kavita series (SeriesDto) matching this folder, else this MangaBaka
    id, else (only if a single one) this title"""
    name, parent = _folders(path)
    by_folder = [c for c in candidates if name and _folders(c.get('folderPath'))[0] == name]
    if len(by_folder) > 1:
        by_folder = [c for c in by_folder if _folders(c.get('folderPath'))[1] == parent] or by_folder
    if by_folder:
        return by_folder[0]
    if mangabaka_id:
        by_id = [c for c in candidates if str(c.get('mangaBakaId') or '') == str(mangabaka_id)]
        if by_id:
            return by_id[0]
    wanted = (title or '').casefold().strip()
    by_title = [c for c in candidates if wanted and wanted in _titles(c)]
    return by_title[0] if len(by_title) == 1 else None


def find_series(config, title, path, mangabaka_id=None):
    """Searches Kavita by title, then by folder name if it differs"""
    url, key = config['url'], config['api_key_decrypted']
    terms = [title]
    folder = os.path.basename(str(path or '').rstrip('/\\'))
    if folder and folder.casefold() != (title or '').casefold():
        terms.append(folder)
    seen = {}
    for term in terms:
        if not term:
            continue
        found = _get(url, key, '/api/Search/search', {'queryString': term, 'includeChapterAndFiles': 'false'})
        for hit in ((found or {}).get('series') or [])[:MAX_CANDIDATES]:
            series_id = hit.get('seriesId')
            if series_id is None or series_id in seen:
                continue
            # The search gives no folder: the series details do
            seen[series_id] = {**_get(url, key, f'/api/Series/{int(series_id)}'),
                               'libraryId': hit.get('libraryId')}
        match = pick_series(list(seen.values()), title, path, mangabaka_id)
        if match:
            return match
    return None


def series_link(series_id, title, path, mangabaka_id=None):
    """Address of the series page in Kavita, or None (cached)"""
    config = load_config()
    if not (config['enabled'] and config['url'] and config['api_key_decrypted']):
        return None
    key = (series_id, path)
    with _cache_lock:
        cached = _cache.get(key)
    if cached and cached[0] > time.time():
        return cached[1]
    found = find_series(config, title, path, mangabaka_id)
    link = None
    if found and found.get('id') is not None and found.get('libraryId') is not None:
        link = f"{config['url']}/library/{int(found['libraryId'])}/series/{int(found['id'])}"
    with _cache_lock:
        _cache[key] = (time.time() + (CACHE_SECONDS if link else MISS_CACHE_SECONDS), link)
    return link
