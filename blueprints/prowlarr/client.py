"""
Accès à Prowlarr partagé par la recherche manuelle, la page Prowlarr et le
moniteur de volumes manquants : une seule façon de lire la configuration,
de construire l'URL et d'interroger l'API.
"""
import json
import os
import logging
import time
from urllib.parse import urlparse

import requests
from flask import current_app

from encryption import encrypt, decrypt
from paths import atomic_write_json

logger = logging.getLogger(__name__)


# ------------------------------------------------------------ Configuration

def load_prowlarr_config():
    """Charge la configuration Prowlarr (clé API déchiffrée dans api_key_decrypted)"""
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
    """Sauvegarde la configuration Prowlarr (clé API chiffrée)"""
    config_file = current_app.config['PROWLARR_CONFIG_FILE']
    try:
        config_to_save = dict(config)
        new_key = config_to_save.pop('api_key_decrypted', None)
        if new_key:
            config_to_save['api_key'] = encrypt(new_key)
        # Sinon : 'api_key' est déjà la valeur chiffrée chargée depuis le fichier
        atomic_write_json(config_file, config_to_save, indent=4)
        return True
    except Exception as e:
        logger.error(f"Erreur sauvegarde config Prowlarr : {e}")
        return False


def build_base_url(url, port=None):
    """URL de base de Prowlarr.

    - schéma http:// ajouté s'il manque ;
    - un port présent dans l'URL est conservé ;
    - sinon le champ port est ajouté, sauf s'il vaut 80/443 (port par défaut,
      ex. Prowlarr derrière un reverse proxy en https) ;
    - le chemin éventuel (reverse proxy sur un sous-chemin) est conservé.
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
    """Retourne (base_url, api_key) ou (None, None) si Prowlarr est inutilisable"""
    config = config or load_prowlarr_config()
    if not config.get('enabled'):
        return None, None
    base_url = build_base_url(config.get('url'), config.get('port'))
    api_key = config.get('api_key_decrypted')
    if not base_url or not api_key:
        return None, None
    return base_url, api_key


def prowlarr_host(config=None):
    """Nom d'hôte de Prowlarr (pour autoriser le téléchargement des .torrent)"""
    config = config or load_prowlarr_config()
    base_url = build_base_url(config.get('url'), config.get('port'))
    return urlparse(base_url).hostname if base_url else None


# --------------------------------------------------------------- Recherche

def search_params(config, query):
    """Paramètres de /api/v1/search : requête + indexeurs/catégories choisis"""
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
    """Interroge Prowlarr et retourne la liste brute des résultats.

    Lève requests.RequestException en cas d'erreur réseau, ValueError si
    Prowlarr n'est pas configuré, RuntimeError si Prowlarr répond en erreur.
    """
    config = config or load_prowlarr_config()
    base_url, api_key = get_connection(config)
    if not base_url:
        raise ValueError('Prowlarr non activé ou configuration incomplète')

    params = search_params(config, query)
    logger.debug(f"Recherche Prowlarr « {query} » (paramètres : {params})")
    started = time.monotonic()
    response = requests.get(f"{base_url}/api/v1/search",
                            headers={'X-Api-Key': api_key},
                            params=params, timeout=timeout)
    elapsed = time.monotonic() - started
    if response.status_code != 200:
        logger.warning(f"Prowlarr a répondu HTTP {response.status_code} pour « {query} » en {elapsed:.1f} s")
        raise RuntimeError(f'Erreur Prowlarr ({response.status_code}) : {response.text[:200]}')
    data = response.json()
    results = data if isinstance(data, list) else data.get('results', [])
    logger.info(f"Recherche Prowlarr « {query} » : {len(results)} résultat(s) en {elapsed:.1f} s")
    return results


def relevance_score(query, item_title):
    """Score de pertinence simple d'un titre de résultat par rapport à la requête"""
    query_lower = query.lower()
    title = (item_title or '').lower()
    score = 100 if query_lower in title else 0
    for word in query_lower.split():
        if len(word) > 2:
            if title.startswith(word):
                score += 75
            elif word in title:
                score += 50
    return score


def tracker_from_url(info_url):
    """Nom de domaine du tracker à partir de l'URL d'information"""
    if not info_url:
        return ''
    try:
        parsed = urlparse(info_url)
        return parsed.netloc or parsed.path.split('?')[0]
    except ValueError:
        return info_url[:50]


def format_results(query, items, source=None):
    """Résultats triés par pertinence puis seeders (les non pertinents sont écartés)"""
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
            '_score': score,
        }
        if source:
            result['source'] = source
        results.append(result)

    results.sort(key=lambda r: (-r['_score'], -(r.get('seeders') or 0)))
    for result in results:
        del result['_score']
    return results
