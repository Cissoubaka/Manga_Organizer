"""
Client pour l'API publique MangaBaka (https://mangabaka.org/developers/api)

- Pas de clé API nécessaire pour les endpoints publics /v2/series.
- Limites : 30 req/min sur la recherche, 180 req/min sur le reste (par IP).
  On espace donc les recherches d'au moins SEARCH_MIN_INTERVAL secondes et on
  respecte l'en-tête Retry-After en cas de 429.
- Données sous licence CC BY-NC-SA 4.0 (usage personnel, attribution requise).
"""
import hashlib
import logging
import os
import database
import threading
import time

import requests

from paths import COVERS_DIR

logger = logging.getLogger(__name__)

API_BASE = 'https://api.mangabaka.org/v2'
USER_AGENT = 'MangaOrganizer/1.0 (+https://mangabaka.org)'
SEARCH_MIN_INTERVAL = 2.1   # 30 recherches / minute
OTHER_MIN_INTERVAL = 0.35   # 180 requêtes / minute
COVER_WIDTH = 360           # Largeurs supportées : 120,180,240,360,480,720,960

# Statuts MangaBaka -> libellés français (les badges et le moniteur de volumes
# manquants testent "termin..." et "en cours")
STATUS_LABELS = {
    'completed': 'Terminé',
    'releasing': 'En cours',
    'hiatus': 'En pause',
    'cancelled': 'Abandonné',
    'upcoming': 'À paraître',
}

class MangaBakaError(Exception):
    pass


class MangaBakaClient:
    """Client HTTP minimal, partagé entre threads (routes + schedulers)"""

    _lock = threading.Lock()
    _last_call = {'search': 0.0, 'other': 0.0}

    def __init__(self, timeout=15):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': USER_AGENT, 'Accept': 'application/json'})

    # ------------------------------------------------------------------ HTTP
    def _throttle(self, kind):
        interval = SEARCH_MIN_INTERVAL if kind == 'search' else OTHER_MIN_INTERVAL
        with self._lock:
            wait = self._last_call[kind] + interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call[kind] = time.monotonic()

    def _get(self, path, params=None, kind='other'):
        for attempt in range(3):
            self._throttle(kind)
            response = self.session.get(f'{API_BASE}{path}', params=params, timeout=self.timeout)
            if response.status_code == 429:
                retry_after = _retry_after_seconds(response.headers.get('Retry-After'))
                logger.warning(f"MangaBaka: limite atteinte, nouvel essai dans {retry_after}s")
                time.sleep(min(retry_after, 30))
                continue
            if response.status_code == 404:
                return None
            if response.status_code != 200:
                raise MangaBakaError(f'HTTP {response.status_code} sur {path}')
            return response.json()
        raise MangaBakaError('Limite de requêtes MangaBaka dépassée')

    # ------------------------------------------------------------- Public API
    def search(self, query, limit=10):
        """Recherche des séries. Retourne une liste d'infos normalisées."""
        data = self._get('/series/search', {'q': query, 'limit': limit}, kind='search')
        if not data:
            return []
        return [normalize_series(s) for s in data.get('data', []) if s.get('state') != 'deleted']

    def get_series(self, series_id):
        """Récupère une série par son id MangaBaka (suit les fusions)."""
        for _ in range(3):
            data = self._get(f'/series/{int(series_id)}')
            if not data or not data.get('data'):
                return None
            series = data['data']
            if series.get('state') == 'merged' and series.get('merged_with'):
                series_id = series['merged_with']
                continue
            return normalize_series(series)
        return None

    def search_best_match(self, title, exact=True):
        """Retourne la série dont un des titres correspond à title, ou None.

        exact=False : à défaut, renvoie le premier résultat (recherche manuelle,
        où l'utilisateur vérifie la fiche). Les traitements automatiques
        (enrichissement, surveillance) gardent exact=True pour ne jamais
        rattacher une série à une autre œuvre.
        """
        results = self.search(title, limit=10)
        if not results:
            return None
        wanted = _simplify(title)
        for result in results:
            if wanted in {_simplify(t) for t in result['all_titles']}:
                return result
        return None if exact else results[0]

    # ----------------------------------------------------------------- Covers
    def download_cover(self, info):
        """Télécharge la couverture dans COVERS_DIR. Retourne 'covers/<fichier>' ou None."""
        url = info.get('cover_url')
        if not url:
            return None
        try:
            os.makedirs(COVERS_DIR, exist_ok=True)
            filename = f"mb_{hashlib.md5(url.encode()).hexdigest()}.jpg"
            filepath = os.path.join(COVERS_DIR, filename)
            if not os.path.exists(filepath):
                response = self.session.get(url, timeout=self.timeout)
                if response.status_code != 200:
                    logger.warning(f"Couverture MangaBaka: HTTP {response.status_code}")
                    return None
                tmp = filepath + '.part'
                with open(tmp, 'wb') as f:
                    f.write(response.content)
                os.replace(tmp, filepath)
            return f'covers/{filename}'
        except Exception as e:
            logger.error(f"Erreur téléchargement couverture MangaBaka: {e}")
            return None


# ---------------------------------------------------------------------- Utils
def _retry_after_seconds(value, default=10):
    """Délai de Retry-After : nombre de secondes ou date HTTP (RFC 9110)"""
    if not value:
        return default
    try:
        return max(0, int(float(value)))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime
        from datetime import datetime, timezone
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0, int((when - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError):
        return default


def _simplify(text):
    return ''.join(c for c in (text or '').lower() if c.isalnum())


def _pick_title(titles):
    """Titre préféré : français officiel > anglais > romanisé > premier."""
    def find(lang, trait=None):
        for t in titles:
            if t.get('language') == lang and (trait is None or trait in (t.get('traits') or [])):
                return t.get('title')
        return None
    return (find('fr', 'official') or find('fr') or find('en', 'official') or find('en')
            or find('ja-Latn') or (titles[0].get('title') if titles else None))


def _year(date_str):
    try:
        return int(date_str[:4]) if date_str else None
    except (TypeError, ValueError):
        return None


def _to_int(value):
    try:
        return int(float(value)) if value not in (None, '') else None
    except (TypeError, ValueError):
        return None


def normalize_series(s):
    """Convertit une série MangaBaka au format utilisé par l'application."""
    titles = s.get('titles') or []
    publishers = s.get('publishers') or []
    fr_publishers = [p['name'] for p in publishers if p.get('language') == 'fr' and p.get('name')]
    ja_publishers = [p['name'] for p in publishers if p.get('language') == 'ja' and p.get('name')]
    people = []
    for name in (s.get('authors') or []) + (s.get('artists') or []):
        if name and name not in people:
            people.append(name)
    cover = s.get('cover') or {}
    template = cover.get('url_template')
    published = s.get('published') or {}

    return {
        'id': s.get('id'),
        'title': _pick_title(titles),
        'all_titles': [t.get('title') for t in titles if t.get('title')],
        'url': s.get('canonical_url'),
        'type': s.get('type'),
        'status_raw': s.get('status'),
        'status': STATUS_LABELS.get(s.get('status')),
        'total_volumes': _to_int(s.get('final_volume')),
        'total_chapters': _to_int(s.get('total_chapters')),
        'editor': ', '.join(fr_publishers or ja_publishers) or None,
        'editor_is_french': bool(fr_publishers),
        'mangaka': ', '.join(people) or None,
        'year_start': _year(published.get('start_date')),
        'year_end': _year(published.get('end_date')),
        'description': s.get('description'),
        'content_rating': s.get('content_rating'),
        'cover_url': template.replace('{width}', str(COVER_WIDTH)).replace('{format}', 'jpg') if template else None,
    }


def save_series_info(db_path, series_id, info, cover_path=None):
    """Enregistre les infos MangaBaka d'une série. Retourne True si la série existe."""
    conn = database.connect(db_path, timeout=30.0)
    try:
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE series SET
                mangabaka_id = ?,
                mangabaka_url = ?,
                mangabaka_cover_path = COALESCE(?, mangabaka_cover_path),
                mangabaka_total_volumes = ?,
                mangabaka_editor = ?,
                mangabaka_status = ?,
                mangabaka_mangaka = ?,
                mangabaka_year_start = ?,
                mangabaka_year_end = ?,
                mangabaka_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (
            info.get('id'), info.get('url'), cover_path, info.get('total_volumes'),
            info.get('editor'), info.get('status'), info.get('mangaka'),
            info.get('year_start'), info.get('year_end'), series_id,
        ))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def enrich_series(db_path, series_id, info, client=None):
    """Télécharge la couverture puis enregistre les infos. Retourne True si OK."""
    client = client or MangaBakaClient()
    cover_path = client.download_cover(info)
    return save_series_info(db_path, series_id, info, cover_path)


def enrich_many(db_path, series):
    """Enrichit une liste de séries [(id, titre), ...] par leur titre.

    Prévu pour tourner en tâche de fond (tasks.run_in_background) : publie sa
    progression et retourne un résumé.
    """
    import tasks

    client = MangaBakaClient()
    total = len(series)
    enriched, not_found, errors = 0, [], []
    tasks.progress(done=0, total=total)

    for index, (series_id, title) in enumerate(series, start=1):
        tasks.progress(message=title)
        try:
            info = client.search_best_match(title)
            if info and enrich_series(db_path, series_id, info, client):
                enriched += 1
            else:
                not_found.append(title)
        except Exception as e:
            logger.error(f"Erreur enrichissement {title}: {e}")
            errors.append({'title': title, 'error': str(e)})
        tasks.progress(done=index)

    return {
        'total': total,
        'enriched_count': enriched,
        'failed_count': len(not_found) + len(errors),
        'not_found': not_found[:50],
        'errors': errors[:50],
    }
