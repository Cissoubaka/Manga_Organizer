"""Merge of duplicate series: the files of one or more series go to the folder
of the series kept.

For a volume present on both sides, the best copy stays (the import rule: team
and resolution, never the size; a file in good condition wins over a damaged
one) and the other one goes to the _old_files folder of the import folder.
Two files count as copies of one volume only when nothing contradicts it: one
file for that number on each side, same other numbers in the name, about the
same number of pages, and no series title that is the other one with more words
("Tough" / "New Tough", "Dragon Ball" / "Dragon Ball Full Color"). Otherwise both are kept in the folder. Nothing is ever
deleted.
"""
import json
import logging
import os
import re
import shutil

import database
import tasks
from i18n import _
from .quality import file_quality, name_signature
from .release_tags import compare_releases
from .scanner import LibraryScanner, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)

# Two copies of a volume have about the same number of pages; two editions
# (Perfect, double...) or a chapter and a volume do not
PAGE_TOLERANCE = 0.15


class MergeError(Exception):
    """The merge is not possible (message shown to the user)"""


def _title_words(title):
    from blueprints.mangabaka.client import _BRACKETS_RE, _words
    return frozenset(_words(re.sub(_BRACKETS_RE, '', title)))


def _load_series(cursor, series_id):
    row = cursor.execute('''
        SELECT s.id, s.title, s.path, s.is_oneshot, l.path
        FROM series s JOIN libraries l ON l.id = s.library_id WHERE s.id = ?''', (series_id,)).fetchone()
    if not row:
        raise MergeError(_('Série introuvable'))
    series = {'id': row[0], 'title': row[1], 'path': row[2], 'oneshot': bool(row[3])}
    # Without a folder (disk not mounted, folder deleted), nothing can be said
    if not series['path'] or not os.path.isdir(series['path']):
        raise MergeError(_('Le dossier de « {title} » est introuvable : lancez un scan de sa bibliothèque',
                           title=series['title']))
    series['own_folder'] = os.path.realpath(series['path']) != os.path.realpath(row[4])
    series['files'] = []
    title_words = _title_words(series['title'])
    for (volume_id, part, number, filename, filepath, pages, width, error, damaged) in cursor.execute('''
            SELECT v.id, v.part_number, v.volume_number, v.filename, v.filepath, v.page_count,
                   m.page_width, m.error, m.damaged_pages
            FROM volumes v LEFT JOIN file_measurements m ON m.filepath = v.filepath
            WHERE v.series_id = ? ORDER BY v.part_number, v.volume_number, v.filename''', (series_id,)).fetchall():
        if not filepath or not os.path.isfile(filepath):
            continue  # recorded but gone from the disk: not a copy
        series['files'].append({
            'id': volume_id, 'key': (part, number), 'filename': filename, 'filepath': filepath,
            'title_words': title_words, 'pages': pages, 'quality': file_quality(filename, width),
            'damaged': bool(error) or damaged not in (None, '', '[]')})
    return series


def _numbers(filename, titles):
    """Different numbers of a file name, without those of the series titles
    ("3x3 Eyes"); "Title 1 - Volume 1" has only the number 1"""
    numbers = list(name_signature(filename)[1])
    for title in titles:
        in_title = list(name_signature(title + '.x')[1])
        if in_title and all(numbers.count(n) >= in_title.count(n) for n in in_title):
            for number in in_title:
                numbers.remove(number)
            break
    return set(numbers)


def _copy_of(item, files, target_files, titles):
    """(file of the series kept that is a copy of item or None, True if a file
    has the same number but does not look like a copy)"""
    same = [f for f in target_files if f['key'] == item['key']]
    if item['key'][1] is None:
        # Not numbered: only comparable when each series is a single file
        if len(files) != 1 or len(target_files) != 1 or not same:
            return None, False
    elif not same:
        return None, False
    if len(same) != 1 or sum(1 for f in files if f['key'] == item['key']) != 1:
        return None, True
    other = same[0]
    # One title is the other with more words: maybe another work or edition
    if item['title_words'] < other['title_words'] or other['title_words'] < item['title_words']:
        return None, True
    if _numbers(item['filename'], titles) != _numbers(other['filename'], titles):
        return None, True
    if not item['pages'] or not other['pages'] \
            or abs(item['pages'] - other['pages']) > PAGE_TOLERANCE * max(item['pages'], other['pages']):
        return None, True
    return other, False


def plan_merge(cursor, target_id, source_ids, teams):
    """What the merge will do, without touching anything.

    Returns {'target', 'sources', 'actions': [{'action', 'source_id', 'file',
    'other', 'reason'}]}; action:
    - move: the file goes to the folder of the series kept;
    - keep_both: same, next to another file with the same number;
    - replace: better than the copy of the series kept, which is set aside;
    - set_aside: not better, goes to _old_files.
    """
    target = _load_series(cursor, target_id)
    if not target['own_folder']:
        raise MergeError(_("« {title} » n'a pas de dossier à elle : choisissez une autre série à garder",
                           title=target['title']))
    sources = [_load_series(cursor, source_id) for source_id in source_ids]
    folders = [os.path.realpath(s['path']) for s in [target, *sources] if s['own_folder']]
    if len(set(folders)) != len(folders):
        raise MergeError(_('Ces séries partagent le même dossier : lancez un scan de la bibliothèque'))

    titles = sorted((s['title'] for s in [target, *sources]), key=len, reverse=True)
    present = list(target['files'])
    actions = []
    for source in sources:
        before = list(present)  # the files of one source are not compared with each other
        for item in source['files']:
            other, doubtful = _copy_of(item, source['files'], before, titles)
            action = {'source_id': source['id'], 'file': item, 'other': other, 'reason': ''}
            if other:
                better, reason = compare_releases(item['quality'], other['quality'], teams)
                if item['damaged'] != other['damaged']:
                    better = other['damaged']
                    reason = _("L'autre fichier est abîmé ou illisible")
                action.update(action='replace' if better else 'set_aside', reason=reason)
            elif doubtful:
                action.update(action='keep_both',
                              reason=_('Même numéro mais contenu peut-être différent : les deux sont gardés'))
            else:
                action['action'] = 'move'
            if action['action'] == 'replace':
                present = [f for f in present if f is not other]
            if action['action'] != 'set_aside':
                present.append(item)
            actions.append(action)
    return {'target': target, 'sources': sources, 'actions': actions}


def public_plan(plan):
    """Plan for the interface (server paths stay on the server)"""
    def public(item):
        return item and {'filename': item['filename'], 'part_number': item['key'][0],
                         'volume_number': item['key'][1], 'quality': item['quality'],
                         'damaged': item['damaged']}
    return {
        'target': {'id': plan['target']['id'], 'title': plan['target']['title']},
        'sources': [{'id': s['id'], 'title': s['title']} for s in plan['sources']],
        'actions': [{'action': a['action'], 'source_id': a['source_id'], 'reason': a['reason'],
                     'file': public(a['file']), 'other': public(a['other'])} for a in plan['actions']],
    }


def _apply(conn, action, target, source, old_dir):
    """One file of the plan: the moves are undone if the database does not follow"""
    from .importer import unique_path
    moves = []
    cursor = conn.cursor()

    def move(path, directory):
        os.makedirs(directory, exist_ok=True)
        destination = unique_path(directory, os.path.basename(path))
        shutil.move(path, destination)
        moves.append((path, destination))
        return destination

    def set_aside(item):
        move(item['filepath'], old_dir)
        cursor.execute('DELETE FROM volumes WHERE id = ?', (item['id'],))
        cursor.execute('DELETE FROM file_measurements WHERE filepath = ?', (item['filepath'],))

    item = action['file']
    try:
        if action['action'] == 'set_aside':
            set_aside(item)
        else:
            if action['action'] == 'replace':
                set_aside(action['other'])
            path = move(item['filepath'], target['path'])
            number = item['key'][1]
            if target['oneshot']:
                number = None
            elif source['oneshot']:  # its numbers were ignored
                number = LibraryScanner.parse_filename(item['filename'])['volume']
            cursor.execute('UPDATE volumes SET series_id = ?, volume_number = ?, filename = ?, filepath = ? '
                           'WHERE id = ?', (target['id'], number, os.path.basename(path), path, item['id']))
            cursor.execute('DELETE FROM file_measurements WHERE filepath = ?', (path,))
            cursor.execute('UPDATE file_measurements SET filepath = ? WHERE filepath = ?', (path, item['filepath']))
            # A later series may be compared with this file
            item['filepath'], item['filename'] = path, os.path.basename(path)
        conn.commit()
    except Exception:
        conn.rollback()
        for origin, destination in reversed(moves):
            try:
                shutil.move(destination, origin)
            except OSError as e:
                logger.error(f"Impossible de remettre {destination} à sa place ({origin}) : {e}")
        raise
    for origin, destination in moves:
        logger.info(f"Fusion de séries : {origin} → {destination}")


def _hand_over(conn, target, source):
    """What the merged series knew and the series kept does not: MangaBaka
    match, tags, ebdz link, monitoring, volumes already sent for download"""
    cursor = conn.cursor()
    columns = [row[1] for row in cursor.execute('PRAGMA table_info(series)')]

    def values(series_id, names):
        return cursor.execute(f"SELECT {', '.join(names)} FROM series WHERE id = ?", (series_id,)).fetchone()

    def json_list(value):
        try:
            result = json.loads(value) if value else []
        except ValueError:
            return []
        return result if isinstance(result, list) else []

    mangabaka = [c for c in columns if c.startswith('mangabaka_')]
    target_id, target_tags, target_ebdz = values(target['id'], ['mangabaka_id', 'tags', 'ebdz_url'])
    source_id, source_tags, source_ebdz = values(source['id'], ['mangabaka_id', 'tags', 'ebdz_url'])
    if source_id and not target_id:
        cursor.execute(f"UPDATE series SET {', '.join(c + ' = ?' for c in mangabaka)} WHERE id = ?",
                       (*values(source['id'], mangabaka), target['id']))
    tags = json_list(target_tags)
    extra = [tag for tag in json_list(source_tags) if tag not in tags]
    if extra:
        cursor.execute('UPDATE series SET tags = ? WHERE id = ?',
                       (json.dumps(tags + extra, ensure_ascii=False), target['id']))
    if source_ebdz and not target_ebdz:
        cursor.execute('UPDATE series SET ebdz_url = ? WHERE id = ?', (source_ebdz, target['id']))
    if not cursor.execute('SELECT 1 FROM missing_volume_monitor WHERE series_id = ?', (target['id'],)).fetchone():
        cursor.execute('UPDATE missing_volume_monitor SET series_id = ? WHERE series_id = ?',
                       (target['id'], source['id']))
    if not cursor.execute('SELECT 1 FROM series WHERE title = ? AND id != ?',
                          (source['title'], source['id'])).fetchone():
        cursor.execute('UPDATE missing_volume_downloads SET title = ? WHERE title = ?',
                       (target['title'], source['title']))


def _remove_folder(series, old_dir):
    """Removes the emptied folder of a merged series. What is left in it
    (cover, notes...) goes to _old_files; False if it still holds volumes."""
    from .importer import unique_path
    if not series['own_folder']:
        return True
    left = False
    for _root, _dirs, names in os.walk(series['path']):
        left = left or bool(names)
        if any(os.path.splitext(name)[1].lower() in SUPPORTED_EXTENSIONS for name in names):
            return False
    if left:
        os.makedirs(old_dir, exist_ok=True)
        destination = unique_path(old_dir, os.path.basename(os.path.normpath(series['path'])))
        shutil.move(series['path'], destination)
        logger.info(f"Fusion de séries : {series['path']} → {destination}")
    else:
        shutil.rmtree(series['path'])  # only empty folders inside
    return True


def run_merge(db_path, target_id, source_ids, teams, old_dir):
    """Merges the series source_ids into target_id (background task).

    A series with a file that could not be moved keeps its record and its
    folder. Returns {'moved', 'set_aside', 'merged': [titles], 'errors': [...]}.
    """
    result = {'moved': 0, 'set_aside': 0, 'merged': [], 'errors': []}
    scanner = LibraryScanner(db_path)
    conn = database.connect(db_path, timeout=120.0)
    try:
        plan = plan_merge(conn.cursor(), target_id, source_ids, teams)
        target, total, done = plan['target'], len(plan['actions']), 0
        tasks.progress(0, total)
        for source in plan['sources']:
            failed = False
            for action in (a for a in plan['actions'] if a['source_id'] == source['id']):
                tasks.progress(done, total, action['file']['filename'])
                try:
                    _apply(conn, action, target, source, old_dir)
                    result['moved'] += action['action'] != 'set_aside'
                    result['set_aside'] += action['action'] in ('set_aside', 'replace')
                except Exception as e:
                    logger.exception(f"Fusion de séries : {action['file']['filepath']} non déplacé")
                    result['errors'].append(f"{action['file']['filename']} : {e}")
                    failed = True
                done += 1
            try:
                if not failed and _remove_folder(source, old_dir):
                    _hand_over(conn, target, source)
                    conn.execute('DELETE FROM series WHERE id = ?', (source['id'],))
                    result['merged'].append(source['title'])
                else:
                    if not failed:
                        result['errors'].append(_(
                            'Le dossier de « {title} » contient encore des volumes que la bibliothèque ne connaît pas : il est laissé en place',
                            title=source['title']))
                    scanner.update_series_stats(source['id'], conn)
                conn.commit()
            except Exception as e:
                conn.rollback()
                logger.exception(f"Fusion de séries : fiche « {source['title']} » non retirée")
                result['errors'].append(f"{source['title']} : {e}")
        scanner.update_series_stats(target['id'], conn)
        conn.commit()
        tasks.progress(total, total)
    except MergeError as e:
        result['errors'].append(str(e))
    finally:
        conn.close()
    return result
