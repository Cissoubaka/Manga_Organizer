"""Quality of the files already in the library.

- Volumes to improve: below the quality cutoff of the import settings
  (minimum page width, preferred team required). Monitoring can look for
  better copies of them on Prowlarr.
- Duplicates: several files for the same volume of a series, with the copy
  to keep chosen by the import rule (team and resolution, never the size).
- Duplicate series: the same work in several folders under different names
  (French title, Japanese title, dots instead of spaces...).
"""
import logging
import os
import re
import shutil
import unicodedata
from itertools import combinations

from i18n import _
from .release_tags import compare_releases, parse_release, summarize_series, team_rank

logger = logging.getLogger(__name__)


# ---------------------------------------------------------- Quality cutoff
def load_cutoff(config=None):
    """{'min_width', 'preferred_team', 'teams'} of the import settings, or
    None when no cutoff is set"""
    if config is None:
        from .routes import load_library_import_config
        config = load_library_import_config()
    try:
        min_width = max(0, int(config.get('upgrade_min_width') or 0))
    except (TypeError, ValueError):
        min_width = 0
    teams = config.get('preferred_teams') or []
    preferred_team = bool(config.get('upgrade_preferred_team')) and bool(teams)
    if not (min_width or preferred_team):
        return None
    return {'min_width': min_width, 'preferred_team': preferred_team, 'teams': teams}


def file_quality(filename, width=None):
    """Team, type and resolution of a file (measured width, else the tag)"""
    info = parse_release(filename or '')
    return {'team': info['team'], 'type': info['type'],
            'resolution': width or info['resolution'], 'measured': bool(width)}


def upgrade_reasons(quality, cutoff):
    """Why a file is below the cutoff: [] when it is good enough.

    A file whose resolution is unknown (PDF, not measured, no tag) is not
    flagged for its resolution.
    """
    if not cutoff:
        return []
    reasons = []
    width = quality.get('resolution')
    if cutoff['min_width'] and width and width < cutoff['min_width']:
        reasons.append(_('{width} px, moins de {min} px', width=width, min=cutoff['min_width']))
    if cutoff['preferred_team'] and team_rank(quality.get('team'), cutoff['teams']) is None:
        reasons.append(_('team {team} hors des teams préférées', team=quality['team'])
                       if quality.get('team') else _('team inconnue'))
    return reasons


def is_upgrade(candidate, current, teams):
    """True when the candidate (quality read in a result title) would
    replace the current file at import"""
    return compare_releases(candidate, current, teams)[0]


def volumes_to_upgrade(cursor, series_id, cutoff):
    """Volumes of a series below the cutoff:
    [{'volume_number', 'filename', 'quality', 'reasons'}], one per number"""
    if not cutoff:
        return []
    cursor.execute('''
        SELECT v.volume_number, v.filename, m.page_width
        FROM volumes v LEFT JOIN file_measurements m ON m.filepath = v.filepath
        WHERE v.series_id = ? AND v.volume_number IS NOT NULL
        ORDER BY v.volume_number
    ''', (series_id,))
    return files_to_upgrade(cursor.fetchall(), cutoff)


def files_to_upgrade(files, cutoff):
    """Same as volumes_to_upgrade, from [(volume_number, filename, width)]"""
    if not cutoff:
        return []
    by_number = {}
    for number, filename, width in files:
        if number is not None:
            by_number.setdefault(number, []).append((filename, width))
    result = []
    for number, files in by_number.items():
        qualities = [(filename, file_quality(filename, width)) for filename, width in files]
        # Several copies (duplicates): only when none of them is good enough
        if any(not upgrade_reasons(q, cutoff) for _f, q in qualities):
            continue
        filename, quality = qualities[0]
        result.append({'volume_number': number, 'filename': filename, 'quality': quality,
                       'reasons': upgrade_reasons(quality, cutoff)})
    return result


# ---------------------------------------------------------- Duplicates
# Words that only say "volume" in a file name (T03, Tome 3, Vol.03, INT03…)
VOLUME_WORDS = {'t', 'tome', 'tomes', 'vol', 'volume', 'volumes', 'v', 'int', 'integrale',
                'n', 'no', 'num', 'numero', 'part', 'partie'}
_TAGS_RE = re.compile(r'\[[^\]]*\]|\([^)]*\)|\{[^}]*\}')


def name_signature(filename):
    """What identifies the content of a file in its name: the words and the
    numbers once the tags ([...] and (...)), the extension, the years and the
    volume markers are removed.

    "Capeta v01 (2023) (Digital).cbz" and "Capeta - T01.cbz" have the same
    signature; "Vol.01 Ch.0003" and "Vol.01 Ch.0005" (chapters), "T06" and
    "T06.5", "Bakuman T01" and "Bakuman - Character Guide T01" do not.
    """
    name = os.path.splitext(filename or '')[0]
    name = _TAGS_RE.sub(' ', name)
    name = unicodedata.normalize('NFKD', name.casefold())
    name = ''.join(c for c in name if not unicodedata.combining(c))
    words, numbers = set(), []
    for token in re.findall(r'[a-z]+|\d+', name):
        if token.isdigit():
            value = int(token)
            if not (len(token) == 4 and 1900 <= value <= 2099):
                numbers.append(value)
        elif token not in VOLUME_WORDS:
            words.add(token)
    return frozenset(words), tuple(numbers)


def _best(files, teams):
    """Index of the copy to keep: the import rule, the oldest one when
    no copy is better"""
    best = 0
    for index in range(1, len(files)):
        if compare_releases(files[index]['quality'], files[best]['quality'], teams)[0]:
            best = index
    return best


def find_duplicates(cursor, library_id, teams):
    """Volumes present in several files in the series of a library.

    Returns [{series_id, series_title, volume_number, part_number,
    files: [{id, filename, filepath, file_size, format, quality, keep, reason}]}];
    'keep' marks the suggested copy, 'decided' is False when no copy is
    better than the others (the oldest one is then suggested).
    """
    cursor.execute('''
        SELECT v.id, v.series_id, s.title, v.part_number, v.volume_number,
               v.filename, v.filepath, v.file_size, v.format, m.page_width
        FROM volumes v JOIN series s ON s.id = v.series_id
        LEFT JOIN file_measurements m ON m.filepath = v.filepath
        WHERE s.library_id = ? AND v.volume_number IS NOT NULL
          AND COALESCE(s.is_oneshot, 0) = 0
        ORDER BY s.title COLLATE NOCASE, v.part_number, v.volume_number, v.id
    ''', (library_id,))
    groups = {}
    for (volume_id, series_id, title, part, number, filename, filepath,
         size, fmt, width) in cursor.fetchall():
        # Same number but another content (chapters, spin-off, bonus): not a copy
        key = (series_id, part, number, name_signature(filename))
        group = groups.setdefault(key, {
            'series_id': series_id, 'series_title': title, 'part_number': part,
            'volume_number': number, 'files': []})
        group['files'].append({'id': volume_id, 'filename': filename, 'filepath': filepath,
                               'file_size': size, 'format': fmt,
                               'quality': file_quality(filename, width)})
    result = []
    for group in groups.values():
        files = group['files']
        if len(files) < 2:
            continue
        best = _best(files, teams)
        group['decided'] = False
        for index, item in enumerate(files):
            item['keep'] = index == best
            item['reason'] = ''
            if index != best:
                better, reason = compare_releases(files[best]['quality'], item['quality'], teams)
                item['reason'] = reason
                group['decided'] = group['decided'] or better
        result.append(group)
    return result


def _title_key(title):
    """Comparable form of a series title: without case, accents, punctuation,
    leading article, text in brackets or edition mention"""
    from blueprints.mangabaka.client import MIN_VARIANT_LENGTH, _simplify, title_variants
    variants = title_variants(title or '')
    key = _simplify(variants[-1]) if variants else ''
    # Too short to be compared that way ("And (&)"): the title as it is
    return key if len(key) >= MIN_VARIANT_LENGTH else ' '.join((title or '').casefold().split())


def _volume_ranges(numbers):
    """[1, 2, 3, 5] -> "1-3, 5\""""
    ranges = []
    for number in sorted(numbers):
        if ranges and number == ranges[-1][1] + 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in ranges)


def find_duplicate_series(cursor, library_id):
    """Series of the library that are the same work as another series, of this
    library or of another one.

    Two series are the same work when they were matched with the same
    MangaBaka series, whatever their folder names. A series without a
    MangaBaka match is compared by its title. Two series matched with
    different MangaBaka series are never grouped, even with the same title.

    A group is 'ignored' when the user said that its series are not
    duplicates; a series added to the group later brings it back.

    Returns {'groups': [{'ignored', 'same_mangabaka', 'mangabaka_url', 'common_volumes',
    'series': [{id, title, library_id, library_name, matched, files, volumes,
    size, release}]}], 'unmatched': series of the library without a match}.
    """
    cursor.execute('''
        SELECT s.id, s.title, s.path, s.library_id, l.name, s.mangabaka_id, s.mangabaka_url
        FROM series s JOIN libraries l ON l.id = s.library_id
        ORDER BY s.id
    ''')
    rows, seen, unmatched = [], set(), 0
    for row in cursor.fetchall():
        # Two records of one folder are not two copies of the work
        folder = (row[3], row[2], row[1])
        if folder in seen:
            continue
        seen.add(folder)
        rows.append(row)
        unmatched += row[3] == library_id and not row[5]

    groups, by_title = {}, {}
    for row in rows:
        if row[5]:
            groups.setdefault(('id', row[5]), []).append(row)
            by_title.setdefault(_title_key(row[1]), ('id', row[5]))
    for row in rows:
        if not row[5]:
            title_key = _title_key(row[1])
            groups.setdefault(by_title.get(title_key, ('title', title_key)), []).append(row)
    groups = [g for g in groups.values() if len(g) > 1 and any(row[3] == library_id for row in g)]

    not_duplicates = set(cursor.execute('SELECT series_a, series_b FROM series_not_duplicates').fetchall())

    result = []
    for group in groups:
        items, counts = [], {}
        for series_id, title, _path, lib_id, lib_name, mangabaka_id, _url in group:
            files = cursor.execute('''
                SELECT v.filename, m.page_width, v.volume_number, v.part_number, v.file_size
                FROM volumes v LEFT JOIN file_measurements m ON m.filepath = v.filepath
                WHERE v.series_id = ?''', (series_id,)).fetchall()
            for volume in {(f[3], f[2]) for f in files if f[2] is not None}:
                counts[volume] = counts.get(volume, 0) + 1
            items.append({
                'id': series_id, 'title': title, 'library_id': lib_id, 'library_name': lib_name,
                'matched': bool(mangabaka_id), 'files': len(files),
                'volumes': _volume_ranges({f[2] for f in files if f[2] is not None}),
                'size': sum(f[4] or 0 for f in files),
                'release': summarize_series([(f[0], f[1]) for f in files]),
            })
        items.sort(key=lambda item: (-item['files'], item['title'].casefold()))
        result.append({
            'ignored': all(pair in not_duplicates
                           for pair in combinations(sorted(row[0] for row in group), 2)),
            'same_mangabaka': all(item['matched'] for item in items),
            'mangabaka_url': next((row[6] for row in group if row[6]), None),
            'common_volumes': sum(1 for n in counts.values() if n > 1),
            'series': items,
        })
    result.sort(key=lambda g: g['series'][0]['title'].casefold())
    return {'groups': result, 'unmatched': unmatched}


def remove_duplicates(db_path, keep_ids, old_files_dir):
    """Keeps the given volumes and moves the other copies of the same
    volume to old_files_dir (never deleted).

    Returns {'moved': [(from, to)], 'errors': [...]}.
    """
    import database
    from .importer import unique_path
    moved, errors = [], []
    conn = database.connect(db_path, timeout=60.0)
    try:
        cursor = conn.cursor()
        touched = set()
        for keep_id in keep_ids:
            row = cursor.execute('SELECT series_id, part_number, volume_number FROM volumes WHERE id = ?',
                                 (keep_id,)).fetchone()
            if not row or row[2] is None:
                continue
            others = cursor.execute('''
                SELECT id, filepath FROM volumes
                WHERE series_id = ? AND part_number IS ? AND volume_number = ? AND id != ?
            ''', (row[0], row[1], row[2], keep_id)).fetchall()
            for volume_id, filepath in others:
                try:
                    if os.path.exists(filepath):
                        os.makedirs(old_files_dir, exist_ok=True)
                        target = unique_path(old_files_dir, os.path.basename(filepath))
                        shutil.move(filepath, target)
                        moved.append((filepath, target))
                    cursor.execute('DELETE FROM volumes WHERE id = ?', (volume_id,))
                    cursor.execute('DELETE FROM file_measurements WHERE filepath = ?', (filepath,))
                    conn.commit()
                    touched.add(row[0])
                except OSError as e:
                    conn.rollback()
                    logger.warning(f"Doublon non déplacé {filepath} : {e}")
                    errors.append(f'{os.path.basename(filepath)} : {e}')
        from .scanner import LibraryScanner
        scanner = LibraryScanner(db_path)
        for series_id in touched:
            scanner.update_series_stats(series_id, conn)
        conn.commit()
    finally:
        conn.close()
    return {'moved': moved, 'errors': errors}
