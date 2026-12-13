"""
Client pour l'API publique MangaBaka (https://mangabaka.org/developers/api)

- Pas de clé API nécessaire pour les endpoints publics /v2/series.
- Limites : 30 req/min sur la recherche, 180 req/min sur le reste (par IP).
  On espace donc les recherches d'au moins SEARCH_MIN_INTERVAL secondes et on
  respecte l'en-tête Retry-After en cas de 429.
- Données sous licence CC BY-NC-SA 4.0 (usage personnel, attribution requise).
"""
import difflib
import hashlib
import logging
import os
import re
import unicodedata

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
        network_errors = 0
        for attempt in range(3):
            self._throttle(kind)
            try:
                started = time.monotonic()
                response = self.session.get(f'{API_BASE}{path}', params=params, timeout=self.timeout)
                logger.debug(f"MangaBaka GET {path} {params or ''} : HTTP {response.status_code} "
                             f"en {(time.monotonic() - started) * 1000:.0f} ms")
            except (requests.ConnectionError, requests.Timeout) as e:
                # Coupure réseau passagère : nouvel essai après une courte pause
                network_errors += 1
                logger.warning(f"MangaBaka injoignable (essai {attempt + 1}/3) : {type(e).__name__}")
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise MangaBakaError('MangaBaka injoignable (problème réseau), réessayez plus tard') from e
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
        if network_errors:
            raise MangaBakaError('MangaBaka injoignable (problème réseau), réessayez plus tard')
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

        La comparaison ignore casse, accents et ponctuation. Si le titre complet
        ne donne rien, des variantes sont essayées (sans précision entre
        parenthèses, sans mention d'édition : « Ranma - Édition originale »
        -> « Ranma »). Parmi plusieurs correspondances, le manga est préféré
        au roman.

        exact=False : à défaut, renvoie le premier résultat (recherche manuelle,
        où l'utilisateur vérifie la fiche). Les traitements automatiques
        (enrichissement, surveillance) gardent exact=True pour ne jamais
        rattacher une série à une autre œuvre.
        """
        searched = []  # (variante, résultats)
        for variant in title_variants(title):
            results = self.search(variant, limit=10)
            searched.append((variant, results))
            matches = [r for r in results if _same_title(variant, r)]
            if matches:
                # Manga avant roman ; à égalité, le titre identique au caractère
                # près (« Bastard!! » plutôt que le manhwa « Bastard »)
                raw = _raw(variant)
                return min(matches, key=lambda r: (r.get('type') in TEXT_TYPES,
                                                   raw not in {_raw(t) for t in _all_titles(r)}))

        # Pas de titre identique : accepter un titre quasi identique
        # (« La voleuse de visage » / « La Voleuse de visages »)
        best, best_score = None, 0.0
        for variant, results in searched:
            wanted = _simplify(variant)
            for result in results:
                score = max((_similarity(wanted, t) for t in _result_titles(result)), default=0.0)
                if score > best_score:
                    best, best_score = result, score
        if best is not None and best_score >= FUZZY_MIN_SIMILARITY:
            return best

        # Titre qui en prolonge un autre, parmi les tout premiers résultats :
        # « Crows Zero II » / « Crows Zero II: Suzuran × Housen »,
        # « Bokkô - Stratège » / « Stratège »
        for variant, results in searched:
            wanted = _words(variant)
            for result in results[:3]:
                if result.get('type') in TEXT_TYPES:
                    continue
                if any(_extends(wanted, _words(t)) for t in _all_titles(result, brackets=True)):
                    return result

        first_results = searched[0][1] if searched else []
        if exact or not first_results:
            return None
        return first_results[0]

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


# Lettres que NFKD ne décompose pas
_TRANSLIT = str.maketrans({'ø': 'o', 'Ø': 'O', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE',
                           'ß': 'ss', '×': 'x', 'đ': 'd', 'Đ': 'D', 'ł': 'l', 'Ł': 'L'})
_ARTICLES = {'le', 'la', 'les', 'l', 'the'}
_BRACKETS_RE = r'\s*[\(\[][^)\]]*[\)\]]'


def _words(text):
    """Mots comparables d'un titre : minuscules, sans accents ni ponctuation,
    sans « et / and / & » ni article initial (« Enfants de la Mer (Les) » et
    « Les Enfants de la mer » donnent les mêmes mots)"""
    text = unicodedata.normalize('NFKD', (text or '').translate(_TRANSLIT)).lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[\(\[]\s*(?:le|la|les|l'|the)\s*[\)\]]", ' ', text)
    words = [w for w in re.findall(r'[^\W_]+', text) if w not in ('and', 'et')]
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return words


def _simplify(text):
    """Forme comparable d'un titre (voir _words), d'un seul tenant"""
    return ''.join(_words(text))


def _raw(text):
    """Titre au caractère près, hors casse et espaces"""
    return ''.join((text or '').casefold().split())


def _all_titles(result, brackets=False):
    """Titres de la série ; brackets=True ajoute ces titres sans leur
    précision entre parenthèses (« Pour le pire (Glénat) »)"""
    titles = [t for t in result['all_titles'] + [result.get('title')] if t]
    if brackets:
        titles += [re.sub(_BRACKETS_RE, '', t) for t in titles if re.search(_BRACKETS_RE, t)]
    return titles


def _extends(wanted, title):
    """True si un titre MangaBaka prolonge le titre cherché (listes de mots).

    - Le titre MangaBaka commence ou finit par le titre cherché :
      « Kaguya-sama » / « Kaguya-sama: Love is War ».
    - Le titre cherché finit par le titre MangaBaka : « Bokkô - Stratège » /
      « Stratège ». Pas l'inverse : « Fairy Tail - La Grande Aventure de
      Happy » est un spin-off, pas « Fairy Tail ».

    Le titre le plus court doit faire au moins 8 lettres (« Shine » ne
    suffit pas pour « Shine - Smile Down the Runway »). Le reste ne doit
    contenir ni nombre ni mot très court : « Secret Desire Stories 2 » ou
    « Dragon Ball Z » sont d'autres œuvres.
    """
    if len(wanted) < len(title):
        short, long, allowed = wanted, title, ('start', 'end')
    elif len(title) < len(wanted):
        short, long, allowed = title, wanted, ('end',)
    else:
        return False
    if len(''.join(short)) < 8:
        return False
    if 'start' in allowed and long[:len(short)] == short:
        rest = long[len(short):]
    elif long[-len(short):] == short:
        rest = long[:-len(short)]
    else:
        return False
    if any(w.isdigit() for w in rest):
        return False
    return not (len(rest) == 1 and len(rest[0]) <= 3)


# Similarité minimale pour accepter un titre quasi identique (0 à 1)
FUZZY_MIN_SIMILARITY = 0.92
# Longueur minimale (caractères comparables) d'une variante raccourcie : en
# dessous, le titre est trop générique (« And (&) » -> « And »)
MIN_VARIANT_LENGTH = 4


def _same_title(title, result):
    """True si title est l'un des titres de la série MangaBaka result.

    Titres très courts une fois simplifiés (« And (&) » -> « and ») : la
    comparaison porte sur le titre complet, symboles compris, sinon
    « ○ and × » correspondrait aussi.
    """
    wanted = _simplify(title)
    if len(wanted) >= MIN_VARIANT_LENGTH:
        return wanted in _result_titles(result)
    raw = ' '.join(title.casefold().split())
    return raw in {' '.join(t.casefold().split()) for t in _all_titles(result)}


def _result_titles(result):
    return {_simplify(t) for t in _all_titles(result, brackets=True)}


def _similarity(a, b):
    """Similarité de deux titres simplifiés (0 à 1).

    0 si l'un est trop court pour en juger, ou si leurs nombres diffèrent :
    « Dragon Ball » / « Dragon Ball Z » ou « Foo » / « Foo 2 » sont des
    œuvres distinctes, pas des variantes d'écriture.
    """
    if min(len(a), len(b)) < 12 or re.findall(r'\d+', a) != re.findall(r'\d+', b):
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# Types MangaBaka qui ne sont pas des mangas (moins prioritaires à titre égal)
TEXT_TYPES = {'novel', 'other'}

# Mentions d'édition qui ne font pas partie du titre de l'œuvre
_EDITION_RE = (r"(?:(?:nouvelle|new)\s+)?(?:(?:(?!final\b)\w+\s+)?[ée]dition(?:\s+\w+)?|perfect(?:\s+edition)?|deluxe|"
               r"int[ée]grale?|ultimate(?:\s+edition)?|kanzenban|couleurs?|collector|remaster(?:ed)?|"
               r"bunko|omnibus|double|full\s+colou?r|vo|vf|vostfr)")


def title_variants(title):
    """Titres à essayer, du plus précis au plus large"""
    variants = [title.strip()]
    # Précision entre parenthèses/crochets : « Sky-High Survival (Miura-Oba) »
    without_brackets = re.sub(_BRACKETS_RE, '', title).strip()
    variants.append(without_brackets)
    # Mentions d'édition en fin de titre, éventuellement plusieurs
    # (« Monster - Intégrale Deluxe » -> « Monster »)
    stripped, previous = without_brackets, None
    while stripped != previous:
        previous = stripped
        stripped = re.sub(rf'(?:\s*[-–:]\s*|\s+){_EDITION_RE}\s*$', '', stripped,
                          flags=re.IGNORECASE).strip(' -–:')
    variants.append(stripped)

    unique = []
    for index, variant in enumerate(variants):
        variant = variant.strip(' -–:')
        if not variant or variant in unique:
            continue
        if index > 0 and len(_simplify(variant)) < MIN_VARIANT_LENGTH:
            continue
        unique.append(variant)
    return unique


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
                mangabaka_updated_at = CURRENT_TIMESTAMP,
                mangabaka_not_found_at = NULL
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


# Délai avant que l'enrichissement d'une bibliothèque retente une série
# introuvable (MangaBaka ajoute des séries, la recherche s'améliore)
NOT_FOUND_RETRY_DAYS = 30


def mark_not_found(db_path, series_id):
    """Note qu'une recherche par titre n'a rien donné pour cette série"""
    conn = database.connect(db_path, timeout=30.0)
    try:
        conn.execute('UPDATE series SET mangabaka_not_found_at = CURRENT_TIMESTAMP WHERE id = ?',
                     (series_id,))
        conn.commit()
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
                mark_not_found(db_path, series_id)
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


# Séries qui n'évoluent plus : inutile de les remettre à jour
FINISHED_STATUSES = ('Terminé', 'Abandonné')
# Âge minimal des infos d'une série en cours avant mise à jour
REFRESH_AFTER_DAYS = 7
# Erreurs d'affilée au-delà desquelles on considère MangaBaka injoignable
MAX_CONSECUTIVE_ERRORS = 5


def series_to_refresh(db_path, max_age_days=REFRESH_AFTER_DAYS):
    """Séries enrichies, pas terminées, dont les infos ont plus de max_age_days"""
    conn = database.connect(db_path, timeout=30.0)
    try:
        return conn.execute(f'''
            SELECT id, title, mangabaka_id, mangabaka_status, mangabaka_total_volumes
            FROM series
            WHERE mangabaka_id IS NOT NULL
              AND COALESCE(mangabaka_status, '') NOT IN ({','.join('?' * len(FINISHED_STATUSES))})
              AND (mangabaka_updated_at IS NULL OR mangabaka_updated_at < datetime('now', ?))
            ORDER BY mangabaka_updated_at
        ''', (*FINISHED_STATUSES, f'-{int(max_age_days)} days')).fetchall()
    finally:
        conn.close()


def refresh_ongoing(db_path, max_age_days=REFRESH_AFTER_DAYS):
    """Remet à jour les séries en cours (statut, nombre de volumes, couverture...).

    Passe par l'id MangaBaka déjà connu (pas de recherche par titre). Prévu
    pour tourner en tâche de fond ; retourne un résumé avec les changements.
    """
    import tasks

    rows = series_to_refresh(db_path, max_age_days)
    client = MangaBakaClient()
    total = len(rows)
    refreshed, changes, errors = 0, [], []
    consecutive_errors = 0
    tasks.progress(done=0, total=total)

    for index, (series_id, title, mangabaka_id, old_status, old_total) in enumerate(rows, start=1):
        tasks.progress(message=title)
        try:
            info = client.get_series(mangabaka_id)
            consecutive_errors = 0
            if info and enrich_series(db_path, series_id, info, client):
                refreshed += 1
                if (info.get('status'), info.get('total_volumes')) != (old_status, old_total):
                    changes.append({'title': title,
                                    'status': [old_status, info.get('status')],
                                    'total_volumes': [old_total, info.get('total_volumes')]})
            else:
                errors.append({'title': title, 'error': 'Série introuvable sur MangaBaka'})
        except Exception as e:
            consecutive_errors += 1
            logger.error(f"Erreur mise à jour {title}: {e}")
            errors.append({'title': title, 'error': str(e)})
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                errors.append({'title': '', 'error': 'Arrêt : MangaBaka ne répond plus'})
                break
        tasks.progress(done=index)

    if changes:
        logger.info(f"Mise à jour MangaBaka : {len(changes)} série(s) modifiée(s)")
    return {
        'total': total,
        'refreshed_count': refreshed,
        'changes': changes[:100],
        'errors': errors[:50],
    }
