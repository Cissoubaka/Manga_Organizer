"""Deep scan: measures the page width of every file of the libraries.

The width comes from the first images of each archive (see
release_tags.measure_resolution). It is kept in file_measurements, by
path, with the size and modification time of the file: a file that has
not changed is not measured again, unless the number of images looked at
changed or a new measure is asked for.
"""
import json
import logging
import os

import database
import tasks
from i18n import _
from .release_tags import measure_resolution_detailed, SAMPLE_PAGES, MAX_SAMPLE_PAGES

logger = logging.getLogger(__name__)

MEASURABLE_FORMATS = ('cbz', 'zip', 'cbr', 'rar', 'cb7', '7z')
COMMIT_EVERY = 50


def clean_pages(value):
    """Number of images to look at, between 1 and MAX_SAMPLE_PAGES"""
    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValueError(_("Nombre d'images invalide"))
    if not 1 <= value <= MAX_SAMPLE_PAGES:
        raise ValueError(_("Le nombre d'images doit être entre 1 et {max}", max=MAX_SAMPLE_PAGES))
    return value


def _file_state(filepath):
    try:
        stat = os.stat(filepath)
    except OSError:
        return None
    return stat.st_size, stat.st_mtime


def known_width(cursor, filepath, pages):
    """Width already measured for this file as it is now, with as many images, or None"""
    state = _file_state(filepath)
    if not state:
        return None
    cursor.execute('SELECT file_size, mtime, page_width, sample_pages FROM file_measurements '
                   'WHERE filepath = ?', (filepath,))
    row = cursor.fetchone()
    if row and row[0] == state[0] and row[1] == state[1] and row[3] == pages and row[2]:
        return row[2]
    return None


def store_width(cursor, filepath, width, pages, error=None, damaged=None):
    """Keeps the width measured for a file (None: unreadable, with the reason)
    and the pages that could not be read"""
    state = _file_state(filepath)
    if not state:
        return
    cursor.execute('''
        INSERT INTO file_measurements (filepath, file_size, mtime, page_width, sample_pages,
                                       measured_at, error, damaged_pages)
        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?)
        ON CONFLICT(filepath) DO UPDATE SET file_size = excluded.file_size, mtime = excluded.mtime,
            page_width = excluded.page_width, sample_pages = excluded.sample_pages,
            measured_at = excluded.measured_at, error = excluded.error,
            damaged_pages = excluded.damaged_pages
    ''', (filepath, state[0], state[1], width, pages, None if width else error,
          # An unreadable file always gets its list (possibly empty): NULL with
          # an error means measured before the damaged pages were listed
          json.dumps(damaged or []) if damaged or (error and not width) else None))


def page_width(cursor, filepath, pages=SAMPLE_PAGES):
    """Width of the pages of a file: the one already measured, otherwise measured and kept"""
    width = known_width(cursor, filepath, pages)
    if width is None:
        width, error, damaged = measure_resolution_detailed(filepath, pages=pages)
        store_width(cursor, filepath, width, pages, error, damaged)
    return width


def _is_done(cursor, filepath, pages):
    """Measured already (unreadable included) for this file as it is now"""
    state = _file_state(filepath)
    if not state:
        return False
    cursor.execute('SELECT file_size, mtime, sample_pages, error, damaged_pages FROM file_measurements '
                   'WHERE filepath = ?', (filepath,))
    row = cursor.fetchone()
    if row and row[3] and row[4] is None:
        # Unreadable before 0.4.0: the readable pages were not tried
        return False
    return bool(row) and row[0] == state[0] and row[1] == state[1] and row[2] == pages


def run_deep_scan(db_path, library_id=None, pages=SAMPLE_PAGES, force=False, series_id=None):
    """Measures the files of one series, one library or all of them.
    Runs as a background task."""
    conn = database.connect(db_path, timeout=120.0)
    try:
        cursor = conn.cursor()
        where, params = '', ()
        if series_id:
            where, params = 'WHERE s.id = ?', (series_id,)
        elif library_id:
            where, params = 'WHERE s.library_id = ?', (library_id,)
        cursor.execute(f'''
            SELECT v.filepath, v.format FROM volumes v JOIN series s ON v.series_id = s.id
            {where} ORDER BY s.library_id, s.title, v.volume_number
        ''', params)
        files = [(row[0], (row[1] or '').lower()) for row in cursor.fetchall() if row[0]]
        total = len(files)
        counts = {'total': total, 'measured': 0, 'already': 0, 'unreadable': 0,
                  'damaged': 0, 'skipped': 0, 'missing': 0, 'cancelled': False}
        tasks.progress(done=0, total=total)

        for index, (filepath, file_format) in enumerate(files, 1):
            if tasks.cancelled():
                counts['cancelled'] = True
                break
            if not os.path.isfile(filepath):
                counts['missing'] += 1
            elif file_format not in MEASURABLE_FORMATS:
                counts['skipped'] += 1
            elif not force and _is_done(cursor, filepath, pages):
                counts['already'] += 1
            else:
                width, error, damaged = measure_resolution_detailed(filepath, file_format, pages)
                store_width(cursor, filepath, width, pages, error, damaged)
                counts['measured' if width else 'unreadable'] += 1
                if width and damaged:
                    counts['damaged'] += 1
            if index % COMMIT_EVERY == 0:
                conn.commit()
            tasks.progress(done=index, message=os.path.basename(filepath))

        # Measures of files no longer in any library
        if not library_id and not counts['cancelled']:
            cursor.execute('DELETE FROM file_measurements WHERE filepath NOT IN '
                           '(SELECT filepath FROM volumes WHERE filepath IS NOT NULL)')
        conn.commit()
        logger.info(f"Scan approfondi : {counts}")
        return counts
    finally:
        conn.close()


def library_stats(db_path):
    """Per library: number of files, files measured, and the spread of widths"""
    conn = database.connect(db_path, timeout=30.0)
    try:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT l.id, l.name, COUNT(v.id), COUNT(m.page_width),
                   MIN(m.page_width), MAX(m.page_width),
                   SUM(CASE WHEN m.page_width < 1000 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN m.page_width >= 1000 AND m.page_width < 1500 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN m.page_width >= 1500 THEN 1 ELSE 0 END)
            FROM libraries l
            LEFT JOIN series s ON s.library_id = l.id
            LEFT JOIN volumes v ON v.series_id = s.id
            LEFT JOIN file_measurements m ON m.filepath = v.filepath
            GROUP BY l.id ORDER BY l.name
        ''')
        return [{'id': r[0], 'name': r[1], 'files': r[2], 'measured': r[3],
                 'min_width': r[4], 'max_width': r[5],
                 'under_1000': r[6] or 0, 'from_1000': r[7] or 0, 'from_1500': r[8] or 0}
                for r in cursor.fetchall()]
    finally:
        conn.close()


REPORT_LIMIT = 500


def _json_list(text):
    try:
        value = json.loads(text) if text else []
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def report(db_path, library_id=None):
    """Results of the deep scan: counts by format and the files not measured.

    formats: [{format, files, measured, unreadable, not_measurable, pending}]
    unreadable: files opened without a width, with the reason;
    damaged: files measured but with pages that could not be read;
    not_measurable: PDF, EPUB... (no image archive to open);
    pending: archives not analysed yet. Lists limited to REPORT_LIMIT.
    """
    conn = database.connect(db_path, timeout=30.0)
    try:
        cursor = conn.cursor()
        where, params = '', ()
        if library_id:
            where, params = 'WHERE s.library_id = ?', (library_id,)
        cursor.execute(f'''
            SELECT v.filepath, v.filename, LOWER(COALESCE(v.format, '')), s.id, s.title, l.name,
                   m.filepath IS NOT NULL, m.page_width, m.error, m.damaged_pages, v.volume_number,
                   s.library_id
            FROM volumes v JOIN series s ON v.series_id = s.id JOIN libraries l ON l.id = s.library_id
            LEFT JOIN file_measurements m ON m.filepath = v.filepath
            {where} ORDER BY l.name, s.title, v.volume_number, v.filename
        ''', params)
        formats = {}
        lists = {'unreadable': [], 'damaged': [], 'not_measurable': [], 'pending': []}
        totals = {'unreadable': 0, 'damaged': 0, 'not_measurable': 0, 'pending': 0}
        for (filepath, filename, fmt, series_id, title, library, done, width, error,
             damaged, volume_number, library_id) in cursor.fetchall():
            row = formats.setdefault(fmt or '?', {'format': fmt or '?', 'files': 0, 'measured': 0,
                                                  'unreadable': 0, 'damaged': 0,
                                                  'not_measurable': 0, 'pending': 0})
            row['files'] += 1
            damaged = _json_list(damaged)
            if fmt not in MEASURABLE_FORMATS:
                kind = 'not_measurable'
            elif not done:
                kind = 'pending'
            elif width:
                row['measured'] += 1
                if not damaged:
                    continue
                kind = 'damaged'
            else:
                kind = 'unreadable'
            row[kind] += 1
            totals[kind] += 1
            if len(lists[kind]) < REPORT_LIMIT:
                lists[kind].append({'filename': filename, 'filepath': filepath, 'format': fmt,
                                    'series_id': series_id, 'series_title': title,
                                    'volume_number': volume_number, 'library': library,
                                    'library_id': library_id,
                                    'error': error, 'damaged_pages': damaged})
        return {
            'formats': sorted(formats.values(), key=lambda r: -r['files']),
            'totals': totals,
            'limit': REPORT_LIMIT,
            **lists,
        }
    finally:
        conn.close()
