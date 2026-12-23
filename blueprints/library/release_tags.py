"""Release tags of a file name and the choice between two copies of a volume.

"Tough INT03 (Tetsuya Saruwatari) (2026) [Manga FR] [Digital-1900px] [NRC ALLIANCE].cbz"
carries three bracket tags: a language, the image resolution and the team
that made the file. When a volume is already in the library, the importer
looks at both criteria together: the team ranked higher in the preference
list and the higher image resolution, measured on the first pages of the
archive. The new copy replaces the old one only if it is better on one
criterion and not worse on the other. The file size is never a criterion.
"""
import io
import logging
import os
import re
from statistics import median
from zipfile import ZipFile

from i18n import _

logger = logging.getLogger(__name__)

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp', '.avif', '.jxl')

# Below this gap, two resolutions count as the same (1900 px vs 1920 px)
RESOLUTION_TOLERANCE = 0.05

# Number of pages measured by default: the first images of the archive
SAMPLE_PAGES = 5
MAX_SAMPLE_PAGES = 100

LANGUAGE_WORDS = {
    'fr', 'vf', 'french', 'francais', 'français', 'en', 'eng', 'english', 'vo', 'vostfr',
    'jp', 'jap', 'japanese', 'es', 'esp', 'spanish', 'de', 'ger', 'german', 'it', 'ita',
    'multi', 'us', 'uk',
}
DESCRIPTIVE_WORDS = {
    'manga', 'manhwa', 'manhua', 'comics', 'comic', 'bd', 'webtoon', 'digital', 'numerique',
    'numérique', 'scan', 'scans', 'webrip', 'web', 'epub', 'ebook', 'ebooks', 'officiel',
    'officiels', 'official', 'cbz', 'cbr', 'pdf', 'hd', 'hq', 'lq', 'sp', 'dp', 'papier',
    'améliorés', 'ameliores', 'color', 'couleur', 'couleurs', 'integrale', 'intégrale',
    'complete', 'complet', 'fixed', 'repack', 'proper', 'v2', 'v3', 'ocr', 'retail', 'c2c',
    'px', 'u', 'n&b', 'nb', 'intégral', 'integral', 'jpn', 'webp', 'oneshot', 'one', 'shot',
    'os', 'extra', 'artbook', 'notag', 'raw',
}

# Resolution glued to a team name: "PapriKa-Digital-1920", "Digital-1598-PapriKa"
GLUED_RESOLUTION_RE = re.compile(
    r'(?:digital|e-?book\s+officiel|officiel|scan\s*(?:sp|dp)?)[\s_-]*(\d{3,5})(?:px|u|\+)*',
    re.IGNORECASE)

# Scene naming: "Title.T05.FRENCH.CBZ.eBook-NEO.RIP-Club", the team after the
# hyphen that follows a format word
SCENE_TEAM_RE = re.compile(
    r'(?:^|[.\s_])(ebook|cbz|cbr|web|webrip|digital|scan|scans|french|vf|fr)-([A-Za-z0-9][^\s\[\]()]*)$',
    re.IGNORECASE)

BRACKET_RE = re.compile(r'\[([^\[\]]+)\]')
# A (...) group after the last [...] tag: "[Manga FR] (PapriKa+)"
TRAILING_PAREN_RE = re.compile(r'\]\s*\(([^()]+)\)\s*$')


def bracket_tags(filename):
    """Contents of the [...] groups, in order"""
    return [tag.strip() for tag in BRACKET_RE.findall(filename) if tag.strip()]


def _words(text):
    return [w for w in re.split(r'[\s_.\-+/]+', text.strip().lower()) if w]


def _is_descriptive(tag):
    """True for a language, format or quality tag ([Manga FR], [Scan DP], [FR])"""
    words = _words(tag)
    return bool(words) and all(w in LANGUAGE_WORDS or w in DESCRIPTIVE_WORDS for w in words)


def _is_year(number):
    return 1950 <= number <= 2039


def resolution_from_tag(tag):
    """Page width in pixels given by a tag, or None.

    Digital-1900px, Digital-1920u, Digital 1920+, eBook officiel 1920,
    Scan SP-1152, 1200, 1440x2048. A bare year ([2020]) is not one.
    """
    text = tag.strip().lower()
    dims = re.search(r'(\d{3,5})\s*[x×]\s*(\d{3,5})', text)
    if dims:
        return min(int(dims.group(1)), int(dims.group(2)))  # page width
    numbers = re.findall(r'(?<!\d)(\d{3,5})(?!\d)', text)
    if len(numbers) != 1 or not 300 <= int(numbers[0]) <= 10000:
        return None
    number = int(numbers[0])
    rest = re.sub(r'(?<!\d)\d{3,5}(?:p\b)?(?!\d)', ' ', text)
    if re.search(r'\d', rest) or not all(w in LANGUAGE_WORDS or w in DESCRIPTIVE_WORDS
                                         for w in _words(rest)):
        return None
    if not _words(rest):
        # Alone, 2020 is a year and 320p a page count
        if _is_year(number) or text.endswith('p'):
            return None
    return number


RELEASE_TYPES = ('digital', 'scan-sp', 'scan-dp', 'scan')
DIGITAL_WORDS = {'digital', 'numerique', 'numérique', 'ebook', 'ebooks', 'officiel', 'officiels',
                 'official', 'webrip', 'epub'}


def release_type(tag):
    """Type of copy given by a tag: digital, scan-sp, scan-dp, scan, or None.

    [Digital-1920], [eBook officiel] -> digital; [Scan SP-1152] -> scan-sp
    (single pages); [Scans papier DP] -> scan-dp (double pages);
    [Scan], [Scantrad] -> scan.
    """
    words = _words(re.sub(r'\d+', ' ', tag))
    if any(w in DIGITAL_WORDS or w.endswith('-digital') for w in words) or 'digital' in tag.lower():
        return 'digital'
    if any(w.startswith('scan') or w.endswith('scan') or w.endswith('scans') for w in words):
        if 'dp' in words:
            return 'scan-dp'
        if 'sp' in words:
            return 'scan-sp'
        return 'scan'
    return None


def parse_release(filename):
    """Release information of a file name.

    Returns {'tags', 'resolution' (pixels or None), 'team' (or None),
    'type' (see release_type, or None)}.
    The team is the (...) group following the last [...] tag, otherwise the
    last [...] tag that is neither a resolution nor a language or format tag.
    """
    base = os.path.splitext(filename)[0]
    tags = bracket_tags(base)
    resolution = None
    team = None
    kind = None
    for tag in tags:
        kind = kind or release_type(tag)
        px = resolution_from_tag(tag)
        if px:
            resolution = resolution or px
            continue
        glued = GLUED_RESOLUTION_RE.search(tag)
        if glued and 300 <= int(glued.group(1)) <= 10000:
            resolution = resolution or int(glued.group(1))
            tag = (tag[:glued.start()] + ' ' + tag[glued.end():]).strip(' -_')
            if not tag:
                continue
        # Page counts ([096p]), years, languages and formats are not teams
        if re.fullmatch(r'\d+\s*p?', tag, re.IGNORECASE) or _is_descriptive(tag):
            continue
        team = tag
    trailing = TRAILING_PAREN_RE.search(base)
    if trailing and not re.fullmatch(r'\d+', trailing.group(1).strip()) \
            and not _is_descriptive(trailing.group(1)):
        team = trailing.group(1).strip()
        tags.append(team)
    if not team:
        scene = SCENE_TEAM_RE.search(base)
        if scene and not _is_descriptive(scene.group(2)):
            team = scene.group(2)
            tags.append(team)
            if not kind and scene.group(1).lower() in DIGITAL_WORDS | {'web'}:
                kind = 'digital'
    return {'tags': tags, 'resolution': resolution, 'team': team, 'type': kind}


def normalize_team(name):
    return re.sub(r'\s+', ' ', str(name or '')).strip().casefold()


def clean_team_list(teams):
    """Ordered team list without blanks or duplicates"""
    if isinstance(teams, str):
        teams = teams.splitlines()
    result, seen = [], set()
    for team in teams or []:
        team = re.sub(r'\s+', ' ', str(team)).strip()
        if team and normalize_team(team) not in seen:
            seen.add(normalize_team(team))
            result.append(team[:100])
    return result[:200]


def team_rank(team, preferred_teams):
    """Position of the team in the preference list (0 = best), None if not listed"""
    wanted = normalize_team(team)
    if not wanted:
        return None
    for index, name in enumerate(preferred_teams or []):
        if normalize_team(name) == wanted:
            return index
    return None


# ---------- Measuring the images ----------

def _natural_key(name):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r'(\d+)', name)]


def _image_names(names):
    images = []
    for name in names:
        normalized = name.replace('\\', '/')
        if normalized.startswith('__MACOSX/') or '/__MACOSX/' in normalized:
            continue
        if normalized.rsplit('/', 1)[-1].startswith('.'):
            continue
        if normalized.lower().endswith(IMAGE_EXTENSIONS):
            images.append(name)
    return sorted(images, key=_natural_key)


def _page_width(data):
    """Width of a page: [Digital-1920] means pages 1920 px wide.

    A landscape image is a double page: half its width. Only the header
    of the image is decoded.
    """
    from PIL import Image
    with Image.open(io.BytesIO(data)) as image:
        width, height = image.size
    return width // 2 if width > height else width


def _read_7z(filepath, name):
    import subprocess
    from .scanner import SEVEN_ZIP
    if not SEVEN_ZIP:
        raise RuntimeError('7z')
    return subprocess.run([SEVEN_ZIP, 'e', '-so', '--', filepath, name],
                          capture_output=True, timeout=60, check=True).stdout


def measure_resolution_detailed(filepath, file_format=None, pages=SAMPLE_PAGES):
    """Width in pixels of the pages, measured on the first images of the archive.

    Width, as in the tags ([Digital-1920] = 1920 px wide pages): the height
    of a webtoon strip means nothing. The median of the first `pages`
    readable images, so that a cover of another size does not count.
    A page that cannot be read (damaged, an HTML error page saved as .jpg…)
    is set aside and the next one is looked at, up to `pages` more.

    Returns (width, error, damaged): width None with the reason when the
    file cannot be measured (PDF, EPUB, unreadable archive, no readable
    image); damaged lists the pages that could not be read.
    """
    file_format = (file_format or filepath.rsplit('.', 1)[-1]).lower()
    pages = max(1, min(int(pages or SAMPLE_PAGES), MAX_SAMPLE_PAGES))
    widths, damaged = [], []

    def measure_pages(names, read):
        for name in names[:pages * 2]:
            if len(widths) >= pages:
                break
            try:
                widths.append(_page_width(read(name)))
            except Exception as e:
                logger.info(f"Page illisible {name} dans {filepath} : {e}")
                damaged.append(name)

    try:
        if file_format in ('cbz', 'zip'):
            with ZipFile(filepath) as archive:
                measure_pages(_image_names(archive.namelist()), archive.read)
        elif file_format in ('cbr', 'rar'):
            import rarfile
            with rarfile.RarFile(filepath) as archive:
                measure_pages(_image_names(archive.namelist()), archive.read)
        elif file_format in ('cb7', '7z'):
            from .scanner import list_7z
            measure_pages(_image_names(list_7z(filepath)), lambda name: _read_7z(filepath, name))
        else:
            return None, _('Format non analysable ({format})', format=file_format), []
    except Exception as e:
        logger.info(f"Résolution illisible pour {filepath} : {e}")
        return None, (str(e) or type(e).__name__)[:300], damaged
    widths = [w for w in widths if w]
    if not widths:
        if damaged:
            return None, _('Aucune image lisible parmi les premières pages'), damaged
        return None, _("Aucune image dans l'archive"), []
    return int(median(widths)), None, damaged


def measure_resolution(filepath, file_format=None, pages=SAMPLE_PAGES):
    """Width in pixels of the pages (see measure_resolution_detailed), or None"""
    return measure_resolution_detailed(filepath, file_format, pages)[0]


def release_info(filepath, filename=None, pages=SAMPLE_PAGES, measured=None):
    """Release information of a file: team from the name, resolution measured.

    measured: page width already known (deep scan), otherwise measured now.
    The resolution tag of the name is only used when the pages cannot be
    measured (PDF, EPUB, unreadable archive).
    """
    info = parse_release(filename or os.path.basename(filepath))
    if measured is None:
        measured = measure_resolution(filepath, pages=pages)
    info['tag_resolution'] = info['resolution']
    info['measured'] = bool(measured)
    if measured:
        info['resolution'] = measured
    return info


# ---------- Choosing between two copies ----------

def compare_releases(new, old, preferred_teams=()):
    """Decides whether the new copy replaces the old one.

    Returns (replace: bool, reason: str). The two criteria are looked at
    together: the team (ranked in preferred_teams, a listed team beating an
    unlisted one) and the resolution (higher by more than 5 %). The new copy
    replaces the old one when it is better on one and not worse on the
    other. Better on one and worse on the other, or no better at all: the
    copy in place is kept.
    """
    team_new, team_old = new.get('team'), old.get('team')
    res_new, res_old = new.get('resolution'), old.get('resolution')

    team_cmp = 0
    rank_new, rank_old = team_rank(team_new, preferred_teams), team_rank(team_old, preferred_teams)
    if rank_new != rank_old:
        if rank_old is None or (rank_new is not None and rank_new < rank_old):
            team_cmp = 1
        else:
            team_cmp = -1

    res_cmp = 0
    if res_new and res_old:
        if res_new > res_old * (1 + RESOLUTION_TOLERANCE):
            res_cmp = 1
        elif res_old > res_new * (1 + RESOLUTION_TOLERANCE):
            res_cmp = -1

    unknown = _('inconnue')
    team_text = _('team {new} contre {old}', new=team_new or unknown, old=team_old or unknown)
    res_text = _('{new} px contre {old} px', new=res_new or '?', old=res_old or '?')

    if team_cmp >= 0 and res_cmp >= 0 and team_cmp + res_cmp > 0:
        if team_cmp and res_cmp:
            return True, _('Meilleure team et meilleure résolution ({team}, {resolution})',
                           team=team_text, resolution=res_text)
        if team_cmp:
            return True, _('Team préférée, résolution équivalente ({team}, {resolution})',
                           team=team_text, resolution=res_text)
        return True, _('Meilleure résolution, team équivalente ({resolution}, {team})',
                       team=team_text, resolution=res_text)
    if team_cmp > 0 and res_cmp < 0:
        return False, _('Team préférée mais résolution plus faible ({team}, {resolution})',
                        team=team_text, resolution=res_text)
    if team_cmp < 0 and res_cmp > 0:
        return False, _('Meilleure résolution mais team moins bien classée ({resolution}, {team})',
                        team=team_text, resolution=res_text)
    return False, _('Pas meilleur que le volume présent ({team}, {resolution})',
                    team=team_text, resolution=res_text)


# ---------- Summary of a series ----------

def summarize_series(volumes):
    """Teams, types and resolution of the files of a series.

    volumes: [(filename, measured page width or None), ...]
    Returns {'teams': [names, most files first], 'types': [...],
    'width_min', 'width_max'} (widths measured, else from the tags).
    """
    from collections import Counter
    teams, types, widths = Counter(), set(), []
    names = {}
    for filename, width in volumes:
        info = parse_release(filename or '')
        if info['team']:
            key = normalize_team(info['team'])
            names.setdefault(key, info['team'])
            teams[key] += 1
        if info['type']:
            types.add(info['type'])
        width = width or info['resolution']
        if width:
            widths.append(width)
    return {
        'teams': [names[key] for key, _count in teams.most_common()],
        'types': [kind for kind in RELEASE_TYPES if kind in types],
        'width_min': min(widths) if widths else None,
        'width_max': max(widths) if widths else None,
    }
