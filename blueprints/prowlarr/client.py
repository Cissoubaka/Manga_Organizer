"""
Prowlarr access shared by the manual search, the Prowlarr page and the
missing volume monitor: a single way to read the settings,
build the URL and query the API.
"""
import json
import os
import logging
import re
import time
import unicodedata
from urllib.parse import urlparse

import requests
from flask import current_app

from encryption import encrypt, decrypt
from paths import atomic_write_json
from i18n import _

logger = logging.getLogger(__name__)


# ------------------------------------------------------------ Configuration

def load_prowlarr_config():
    """Loads the Prowlarr settings (decrypted API key in api_key_decrypted)"""
    config_file = current_app.config['PROWLARR_CONFIG_FILE']
    cfg = current_app.config['PROWLARR_CONFIG'].copy()

    if os.path.exists(config_file):
        try:
            with open(config_file, 'r') as f:
                cfg.update(json.load(f))
        except (OSError, ValueError) as e:
            logger.error(f"Configuration Prowlarr illisible ({e}) : valeurs par défaut utilisées")

    api_key = cfg.get('api_key', '')
    if api_key:
        decrypted = decrypt(api_key)
        if decrypted:
            cfg['api_key_decrypted'] = decrypted

    return cfg


def save_prowlarr_config(config):
    """Saves the Prowlarr settings (encrypted API key)"""
    config_file = current_app.config['PROWLARR_CONFIG_FILE']
    try:
        config_to_save = dict(config)
        new_key = config_to_save.pop('api_key_decrypted', None)
        if new_key:
            config_to_save['api_key'] = encrypt(new_key)
        # Otherwise: 'api_key' is already the encrypted value loaded from the file
        atomic_write_json(config_file, config_to_save, indent=4)
        return True
    except Exception as e:
        logger.error(f"Erreur sauvegarde config Prowlarr : {e}")
        return False


def build_base_url(url, port=None):
    """Base URL of Prowlarr.

    - http:// scheme added if missing;
    - a port present in the URL is kept;
    - otherwise the port field is added, unless it is 80/443 (default port,
      e.g. Prowlarr behind an https reverse proxy);
    - a possible path (reverse proxy on a sub-path) is kept.
    """
    url = (url or '').strip().rstrip('/')
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url
    parsed = urlparse(url)
    try:
        has_port = parsed.port is not None
    except ValueError:
        has_port = False
    try:
        port = int(port) if port not in (None, '') else None
    except (TypeError, ValueError):
        port = None
    if not has_port and port and port not in (80, 443):
        netloc = f"{parsed.hostname}:{port}"
        url = parsed._replace(netloc=netloc).geturl()
    return url


def get_connection(config=None):
    """Returns (base_url, api_key), or (None, None) if Prowlarr cannot be used"""
    config = config or load_prowlarr_config()
    if not config.get('enabled'):
        return None, None
    base_url = build_base_url(config.get('url'), config.get('port'))
    api_key = config.get('api_key_decrypted')
    if not base_url or not api_key:
        return None, None
    return base_url, api_key


def prowlarr_host(config=None):
    """Host name of Prowlarr (to allow downloading the .torrent files)"""
    config = config or load_prowlarr_config()
    base_url = build_base_url(config.get('url'), config.get('port'))
    return urlparse(base_url).hostname if base_url else None


# --------------------------------------------------------------- Search

def search_params(config, query):
    """Parameters of /api/v1/search: query + chosen indexers/categories"""
    params = {'query': query, 'type': 'search'}
    selected_indexers = config.get('selected_indexers', [])
    if selected_indexers:
        params['indexerIds'] = selected_indexers

    selected_categories = config.get('selected_categories', {})
    categories = set()
    for indexer_id in selected_indexers:
        categories.update(selected_categories.get(str(indexer_id), []))
    if categories:
        params['categories'] = sorted(categories)
    return params


def raw_search(query, timeout=30, config=None):
    """Queries Prowlarr and returns the raw list of results.

    Raises requests.RequestException on a network error, ValueError if
    Prowlarr is not configured, RuntimeError if Prowlarr answers with an error.
    """
    config = config or load_prowlarr_config()
    base_url, api_key = get_connection(config)
    if not base_url:
        raise ValueError(_('Prowlarr non activé ou configuration incomplète'))

    params = search_params(config, query)
    logger.debug(f"Recherche Prowlarr « {query} » (paramètres : {params})")
    started = time.monotonic()
    response = requests.get(f"{base_url}/api/v1/search",
                            headers={'X-Api-Key': api_key},
                            params=params, timeout=timeout)
    elapsed = time.monotonic() - started
    if response.status_code != 200:
        logger.warning(f"Prowlarr a répondu HTTP {response.status_code} pour « {query} » en {elapsed:.1f} s")
        raise RuntimeError(_('Erreur Prowlarr ({status_code}) : {value}', status_code=response.status_code, value=response.text[:200]))
    data = response.json()
    results = data if isinstance(data, list) else data.get('results', [])
    logger.info(f"Recherche Prowlarr « {query} » : {len(results)} résultat(s) en {elapsed:.1f} s")
    return results


# A result is "close" to the search from this relevance on (every word of the search is in it)
CLOSE_RELEVANCE = 70


def _tokens(text):
    """Words of a title: lowercase, without accents; dots, dashes and
    underscores of release names separate words ("Black.Clover.T01")"""
    text = unicodedata.normalize('NFKD', text or '').lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+', text)


def _contains_sequence(tokens, sequence):
    n = len(sequence)
    return any(tokens[i:i + n] == sequence for i in range(len(tokens) - n + 1))


def relevance_score(query, item_title):
    """Relevance of a result title to the search, from 0 to 100:
    70 for the share of the search words found as whole words in the title
    (or the search glued together, "BlackClover"), +20 if they follow each
    other as in the search, +10 if the title starts with them."""
    wanted = _tokens(query)
    title = _tokens(item_title)
    if not wanted or not title:
        return 0
    words = list(dict.fromkeys(wanted))
    if ''.join(wanted) in ''.join(title) and len(''.join(wanted)) >= 4:
        coverage = 1.0
    else:
        coverage = sum(1 for word in words if word in title) / len(words)
    if not coverage:
        return 0
    in_order = _contains_sequence(title, wanted)
    at_start = title[:len(wanted)] == wanted
    return round(coverage * 70 + (20 if in_order else 0) + (10 if at_start else 0))


def tracker_from_url(info_url):
    """Domain name of the tracker from the info URL"""
    if not info_url:
        return ''
    try:
        parsed = urlparse(info_url)
        return parsed.netloc or parsed.path.split('?')[0]
    except ValueError:
        return info_url[:50]


def preferred_teams():
    """Ordered team preferences of the import settings ([] outside the app)"""
    try:
        from blueprints.library.routes import load_library_import_config
        return load_library_import_config().get('preferred_teams') or []
    except Exception:
        return []


def result_quality(title, teams):
    """Team, type and resolution read in a result title, with the rank of the team"""
    from blueprints.library.release_tags import parse_release, team_rank
    info = parse_release(f'{title or ""}.cbz')
    return {'team': info['team'], 'type': info['type'], 'resolution': info['resolution'],
            'team_rank': team_rank(info['team'], teams)}


def format_results(query, items, source=None):
    """Results sorted by relevance then seeders (irrelevant ones are dropped).

    Each result carries its quality (team, type, resolution read in the title)
    for the quality sort.
    """
    teams = preferred_teams()
    results = []
    for item in items:
        score = relevance_score(query, item.get('title'))
        if score <= 0:
            continue
        info_url = item.get('infoUrl', '')
        result = {
            'title': item.get('title', 'Sans titre'),
            'indexer': item.get('indexer', 'Prowlarr'),
            'link': item.get('link', ''),
            'guid': item.get('guid', ''),
            'download_url': item.get('downloadUrl', ''),
            'size': item.get('size', 0),
            'seeders': item.get('seeders', 0),
            'peers': item.get('peers', 0),
            'publish_date': item.get('publishDate', ''),
            'description': item.get('description', ''),
            'tracker': tracker_from_url(info_url),
            'info_url': info_url,
            'relevance': score,
            'quality': result_quality(item.get('title'), teams),
        }
        if source:
            result['source'] = source
        results.append(result)

    results.sort(key=lambda r: (-r['relevance'], -(r.get('seeders') or 0)))
    return results
