"""
Client for the public MangaBaka API (https://mangabaka.org/developers/api)

- No API key needed for the public /v2/series endpoints.
- Limits: 30 req/min on search, 180 req/min on the rest (per IP).
  Searches are therefore spaced at least SEARCH_MIN_INTERVAL seconds apart and
  the Retry-After header is honoured on a 429.
- Data under the CC BY-NC-SA 4.0 licence (personal use, attribution required).
"""
import difflib
import hashlib
import json
import logging
import os
import re
import unicodedata

import database
import threading
import time

import requests

from paths import COVERS_DIR
from i18n import _

logger = logging.getLogger(__name__)

API_BASE = 'https://api.mangabaka.org/v2'
USER_AGENT = 'MangaOrganizer/1.0 (+https://mangabaka.org)'
SEARCH_MIN_INTERVAL = 2.1   # 30 recherches / minute
OTHER_MIN_INTERVAL = 0.35   # 180 requests / minute
COVER_WIDTH = 360           # Supported widths: 120,180,240,360,480,720,960

# MangaBaka statuses -> French labels (the badges and the missing volume
# monitor test "termin..." and "en cours")
STATUS_LABELS = {
    'completed': 'Terminé',
    'releasing': 'En cours',
    'hiatus': 'En pause',
    'cancelled': 'Abandonné',
    'upcoming': 'À paraître',
}

# MangaBaka genres -> French labels (translated at display time, like the
# statuses). A genre missing here is kept with its English name.
GENRE_LABELS = {
    'Action': 'Action',
    'Adult': 'Adulte',
    'Adventure': 'Aventure',
    'Boys Love': 'Boys Love',
    'Comedy': 'Comédie',
    'Drama': 'Drame',
    'Fantasy': 'Fantasy',
    'Girls Love': 'Girls Love',
    'Hentai': 'Hentai',
    'Historical': 'Historique',
    'Horror': 'Horreur',
    'Martial Arts': 'Arts martiaux',
    'Mystery': 'Mystère',
    'Psychological': 'Psychologique',
    'Romance': 'Romance',
    'Sci-Fi': 'Science-fiction',
    'Slice of Life': 'Tranche de vie',
    'Smut': 'Smut',
    'Supernatural': 'Surnaturel',
    'Thriller': 'Thriller',
    'Tragedy': 'Tragédie',
}
# Audience demographic tags ("Audience Demographics > Male Oriented > Shounen")
DEMOGRAPHIC_LABELS = {
    'Shounen': 'Shōnen', 'Seinen': 'Seinen', 'Shoujo': 'Shōjo', 'Josei': 'Josei', 'Kodomo': 'Kodomo',
}
TAG_WEIGHTS = ('core', 'defining', 'recurrent', 'incidental', 'unweighted')
# Main themes: most important tags first, from these branches of the tag tree
# (character types, tropes or relationships say less about the story)
THEME_BRANCHES = ('Themes', 'World Building', 'Settings', 'Species & Creatures', 'Occupations',
                  'Locations', 'Time Period', 'Activities', 'Tone', 'Objects')
MAX_THEMES = 6


def _tag_rank(tag):
    weight = tag.get('weight') or 'unweighted'
    return TAG_WEIGHTS.index(weight) if weight in TAG_WEIGHTS else len(TAG_WEIGHTS)


def _genres(tags):
    genres = sorted((t for t in tags if t.get('is_genre')), key=_tag_rank)
    labels = []
    for tag in genres:
        label = GENRE_LABELS.get(tag.get('name'), tag.get('name'))
        if label and label not in labels:
            labels.append(label)
    return labels


def _demographic(tags):
    found = [t for t in tags if (t.get('name_path') or '').startswith('Audience Demographics >')
             and t.get('name') in DEMOGRAPHIC_LABELS]
    if not found:
        return None
    return DEMOGRAPHIC_LABELS[min(found, key=_tag_rank)['name']]


def _themes(tags):
    """A few main themes (English names): no genre, no spoiler, nothing explicit"""
    candidates = []
    for tag in tags:
        branch = (tag.get('name_path') or '').split(' > ')[0]
        if (tag.get('is_genre') or tag.get('is_spoiler') or branch not in THEME_BRANCHES
                or tag.get('content_rating') not in ('safe', 'suggestive')
                or tag.get('weight') not in ('core', 'defining')):
            continue
        candidates.append(tag)
    # Keep the most precise tag: "Magic" goes if "Magic > Black/Dark Magic" is there
    parents = {t.get('parent_id') for t in candidates}
    candidates = [t for t in candidates if t.get('id') not in parents]
    candidates.sort(key=lambda t: (_tag_rank(t), THEME_BRANCHES.index(t['name_path'].split(' > ')[0]),
                                   -(t.get('series_count') or 0)))
    return [t['name'] for t in candidates[:MAX_THEMES] if t.get('name')]


class MangaBakaError(Exception):
    pass


class MangaBakaClient:
    """Minimal HTTP client, shared between threads (routes + schedulers)"""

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
                # Temporary network failure: retry after a short pause
                network_errors += 1
                logger.warning(f"MangaBaka injoignable (essai {attempt + 1}/3) : {type(e).__name__}")
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise MangaBakaError(_('MangaBaka injoignable (problème réseau), réessayez plus tard')) from e
            if response.status_code == 429:
                retry_after = _retry_after_seconds(response.headers.get('Retry-After'))
                logger.warning(f"MangaBaka: limite atteinte, nouvel essai dans {retry_after}s")
                time.sleep(min(retry_after, 30))
                continue
            if response.status_code == 404:
                return None
            if response.status_code != 200:
                raise MangaBakaError(_('HTTP {status_code} sur {path}', status_code=response.status_code, path=path))
            return response.json()
        if network_errors:
            raise MangaBakaError(_('MangaBaka injoignable (problème réseau), réessayez plus tard'))
        raise MangaBakaError(_('Limite de requêtes MangaBaka dépassée'))

    # ------------------------------------------------------------- Public API
    def search(self, query, limit=10):
        """Searches series. Returns a list of normalised infos."""
        data = self._get('/series/search', {'q': query, 'limit': limit}, kind='search')
        if not data:
            return []
        return [normalize_series(s) for s in data.get('data', []) if s.get('state') != 'deleted']

    def get_series(self, series_id):
        """Gets a series by its MangaBaka id (follows merges)."""
        for _attempt in range(3):
            data = self._get(f'/series/{int(series_id)}', {'schema': 'full'})
            if not data or not data.get('data'):
                return None
            series = data['data']
            if series.get('state') == 'merged' and series.get('merged_with'):
                series_id = series['merged_with']
                continue
            return normalize_series(series)
        return None

    def search_best_match(self, title, exact=True):
        """Returns the series one of whose titles matches title, or None.

        The comparison ignores case, accents and punctuation. If the full title
        gives nothing, variants are tried (without the detail in
        parentheses, without an edition mention: "Ranma - Édition originale"
        -> "Ranma"). Among several matches, the manga is preferred
        to the novel.

        exact=False: failing that, returns the first result (manual search,
        where the user checks the sheet). Automatic processing
        (enrichment, monitoring) keeps exact=True so as never to
        link a series to another work.
        """
        searched = []  # (variant, results)
        for variant in title_variants(title):
            results = self.search(variant, limit=10)
            searched.append((variant, results))
            matches = [r for r in results if _same_title(variant, r)]
            if matches:
                # Manga before novel; on a tie, the title identical to the
                # character ("Bastard!!" rather than the manhwa "Bastard"),
                # then an entry with a known volume count: the main series
                # rather than its pilot ("Black Clover (Pre-Serialization)")
                raw = _raw(variant)
                return min(matches, key=lambda r: (r.get('type') in TEXT_TYPES,
                                                   raw not in {_raw(t) for t in _all_titles(r)},
                                                   not r.get('total_volumes')))

        # No identical title: accept an almost identical title
        # ("La voleuse de visage" / "La Voleuse de visages")
        best, best_score = None, 0.0
        for variant, results in searched:
            wanted = _simplify(variant)
            for result in results:
                score = max((_similarity(wanted, t) for t in _result_titles(result)), default=0.0)
                if score > best_score:
                    best, best_score = result, score
        if best is not None and best_score >= FUZZY_MIN_SIMILARITY:
            return best

        # Title extending another one, among the very first results:
        # « Crows Zero II » / « Crows Zero II: Suzuran × Housen »,
        # "Bokkô - Stratège" / "Stratège"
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
        """Downloads the cover into COVERS_DIR. Returns 'covers/<file>' or None."""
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
    """Retry-After delay: number of seconds or HTTP date (RFC 9110)"""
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


# Letters that NFKD does not decompose
_TRANSLIT = str.maketrans({'ø': 'o', 'Ø': 'O', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE',
                           'ß': 'ss', '×': 'x', 'đ': 'd', 'Đ': 'D', 'ł': 'l', 'Ł': 'L'})
_ARTICLES = {'le', 'la', 'les', 'l', 'the'}
_BRACKETS_RE = r'\s*[\(\[][^)\]]*[\)\]]'


def _words(text):
    """Comparable words of a title: lowercase, without accents or punctuation,
    without "et / and / &" or a leading article ("Enfants de la Mer (Les)" and
    "Les Enfants de la mer" give the same words)"""
    text = unicodedata.normalize('NFKD', (text or '').translate(_TRANSLIT)).lower()
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[\(\[]\s*(?:le|la|les|l'|the)\s*[\)\]]", ' ', text)
    words = [w for w in re.findall(r'[^\W_]+', text) if w not in ('and', 'et')]
    if len(words) > 1 and words[0] in _ARTICLES:
        words = words[1:]
    return words


def _simplify(text):
    """Comparable form of a title (see _words), in one piece"""
    return ''.join(_words(text))


def _raw(text):
    """Title character for character, ignoring case and spaces"""
    return ''.join((text or '').casefold().split())


def _all_titles(result, brackets=False):
    """Titles of the series; brackets=True adds these titles without their
    detail in parentheses ("Pour le pire (Glénat)")"""
    titles = [t for t in result['all_titles'] + [result.get('title')] if t]
    if brackets:
        titles += [re.sub(_BRACKETS_RE, '', t) for t in titles if re.search(_BRACKETS_RE, t)]
    return titles


def _extends(wanted, title):
    """True if a MangaBaka title extends the searched title (word lists).

    - The MangaBaka title starts or ends with the searched title:
      "Kaguya-sama" / "Kaguya-sama: Love is War".
    - The searched title ends with the MangaBaka title: "Bokkô - Stratège" /
      "Stratège". Not the reverse: "Fairy Tail - La Grande Aventure de
      Happy" is a spin-off, not "Fairy Tail".

    The shorter title must have at least 8 letters ("Shine" is not
    enough for "Shine - Smile Down the Runway"). The rest must contain
    neither a number nor a very short word: "Secret Desire Stories 2" or
    "Dragon Ball Z" are other works.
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


# Minimum similarity to accept an almost identical title (0 to 1)
FUZZY_MIN_SIMILARITY = 0.92
# Minimum length (comparable characters) of a shortened variant: below
# that, the title is too generic ("And (&)" -> "And")
MIN_VARIANT_LENGTH = 4


def _same_title(title, result):
    """True if title is one of the titles of the MangaBaka series result.

    Very short titles once simplified ("And (&)" -> "and"): the
    comparison uses the full title, symbols included, otherwise
    "○ and ×" would match too.
    """
    wanted = _simplify(title)
    if len(wanted) >= MIN_VARIANT_LENGTH:
        return wanted in _result_titles(result)
    raw = ' '.join(title.casefold().split())
    return raw in {' '.join(t.casefold().split()) for t in _all_titles(result)}


def _result_titles(result):
    return {_simplify(t) for t in _all_titles(result, brackets=True)}


def _similarity(a, b):
    """Similarity of two simplified titles (0 to 1).

    0 if one is too short to judge, or if their numbers differ:
    "Dragon Ball" / "Dragon Ball Z" or "Foo" / "Foo 2" are distinct
    works, not spelling variants.
    """
    if min(len(a), len(b)) < 12 or re.findall(r'\d+', a) != re.findall(r'\d+', b):
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# MangaBaka types that are not manga (lower priority for an equal title)
TEXT_TYPES = {'novel', 'other'}

# Edition mentions that are not part of the work's title
_EDITION_RE = (r"(?:(?:nouvelle|new)\s+)?(?:(?:(?!final\b)\w+\s+)?[ée]dition(?:\s+\w+)?|perfect(?:\s+edition)?|deluxe|"
               r"int[ée]grale?|ultimate(?:\s+edition)?|kanzenban|couleurs?|collector|remaster(?:ed)?|"
               r"bunko|omnibus|double|full\s+colou?r|vo|vf|vostfr)")


def title_variants(title):
    """Titles to try, from the most precise to the broadest"""
    variants = [title.strip()]
    # Detail in parentheses/brackets: "Sky-High Survival (Miura-Oba)"
    without_brackets = re.sub(_BRACKETS_RE, '', title).strip()
    variants.append(without_brackets)
    # Edition mentions at the end of the title, possibly several
    # ("Monster - Intégrale Deluxe" -> "Monster")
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
    """Preferred title: official French > English > romanised > first."""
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
    """Converts a MangaBaka series to the format used by the application."""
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
    tags = s.get('tags') if isinstance(s.get('tags'), list) and all(isinstance(t, dict) for t in s['tags']) else None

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
        'rating': round(s['rating']) if isinstance(s.get('rating'), (int, float)) else None,
        'has_anime': bool((s.get('anime') or {}).get('exists') or s.get('has_anime')),
        # Genres, audience and themes come from the tags, only in the full
        # record (get_series): search results do not have them
        'details_loaded': isinstance(tags, list),
        'genres': _genres(tags or []),
        'demographic': _demographic(tags or []),
        'themes': _themes(tags or []),
        'cover_url': template.replace('{width}', str(COVER_WIDTH)).replace('{format}', 'jpg') if template else None,
    }


def save_series_info(db_path, series_id, info, cover_path=None):
    """Saves the MangaBaka info of a series. Returns True if the series exists."""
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
        exists = cursor.rowcount > 0
        if exists and info.get('details_loaded'):
            cursor.execute('''
                UPDATE series SET
                    mangabaka_genres = ?,
                    mangabaka_demographic = ?,
                    mangabaka_themes = ?,
                    mangabaka_type = ?,
                    mangabaka_has_anime = ?,
                    mangabaka_rating = ?,
                    mangabaka_content_rating = ?,
                    mangabaka_details_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (
                json.dumps(info.get('genres') or [], ensure_ascii=False), info.get('demographic'),
                json.dumps(info.get('themes') or [], ensure_ascii=False), info.get('type'),
                int(bool(info.get('has_anime'))), info.get('rating'), info.get('content_rating'),
                series_id,
            ))
        conn.commit()
        return exists
    finally:
        conn.close()


# Delay before a library enrichment retries a series
# not found (MangaBaka adds series, the search improves)
NOT_FOUND_RETRY_DAYS = 30


def mark_not_found(db_path, series_id):
    """Records that a title search found nothing for this series"""
    conn = database.connect(db_path, timeout=30.0)
    try:
        conn.execute('UPDATE series SET mangabaka_not_found_at = CURRENT_TIMESTAMP WHERE id = ?',
                     (series_id,))
        conn.commit()
    finally:
        conn.close()


def enrich_series(db_path, series_id, info, client=None):
    """Downloads the cover then saves the info. Returns True if OK."""
    client = client or MangaBakaClient()
    if not info.get('details_loaded') and info.get('id'):
        # Search result: fetch the full record for genres, audience and themes
        info = client.get_series(info['id']) or info
    cover_path = client.download_cover(info)
    return save_series_info(db_path, series_id, info, cover_path)


def enrich_many(db_path, series):
    """Enriches a list of series [(id, title), ...] by their title.

    Meant to run as a background task (tasks.run_in_background): publishes its
    progress and returns a summary.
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


# Series that no longer change: no point updating them
FINISHED_STATUSES = ('Terminé', 'Abandonné')
# Minimum age of the info of an ongoing series before an update
REFRESH_AFTER_DAYS = 7
# Consecutive errors beyond which MangaBaka is considered unreachable
MAX_CONSECUTIVE_ERRORS = 5


def series_to_refresh(db_path, max_age_days=REFRESH_AFTER_DAYS):
    """Enriched series to update: unfinished ones whose info is older than
    max_age_days, and any series still without genres, audience and themes
    (enriched before they were fetched)"""
    conn = database.connect(db_path, timeout=30.0)
    try:
        return conn.execute(f'''
            SELECT id, title, mangabaka_id, mangabaka_status, mangabaka_total_volumes
            FROM series
            WHERE mangabaka_id IS NOT NULL
              AND (mangabaka_details_at IS NULL
                   OR (COALESCE(mangabaka_status, '') NOT IN ({','.join('?' * len(FINISHED_STATUSES))})
                       AND (mangabaka_updated_at IS NULL OR mangabaka_updated_at < datetime('now', ?))))
            ORDER BY mangabaka_details_at IS NOT NULL, mangabaka_updated_at
        ''', (*FINISHED_STATUSES, f'-{int(max_age_days)} days')).fetchall()
    finally:
        conn.close()


def refresh_ongoing(db_path, max_age_days=REFRESH_AFTER_DAYS):
    """Updates the ongoing series (status, volume count, cover, genres...)
    and fetches the genres, audience and themes of series that lack them.

    Uses the MangaBaka id already known (no title search). Meant
    to run as a background task; returns a summary with the changes.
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
                errors.append({'title': title, 'error': _('Série introuvable sur MangaBaka')})
        except Exception as e:
            consecutive_errors += 1
            logger.error(f"Erreur mise à jour {title}: {e}")
            errors.append({'title': title, 'error': str(e)})
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                errors.append({'title': '', 'error': _('Arrêt : MangaBaka ne répond plus')})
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
