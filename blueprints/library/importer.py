"""
Import of files into the libraries (manual and automatic).

A single implementation shared by /api/import/execute and by the
automatic import scheduler. Everything touching the disk is validated
on the server side: the client only provides the source file and the
target series, destination paths are rebuilt from the database.
"""
import os
import shutil
import time
import uuid
from datetime import datetime

from flask import current_app

import database
from security_utils import is_within, is_safe_component
from .scanner import LibraryScanner, SUPPORTED_EXTENSIONS
from .release_tags import release_info, compare_releases, parse_release, measure_resolution
from . import deep_scan
import logging
from i18n import _

logger = logging.getLogger(__name__)


OLD_FILES_DIR = '_old_files'
DOUBLONS_DIR = '_doublons'
UNDO_DIR_PREFIX = '_undo_'


def is_special_dir(name):
    """Service folders of the import folder (never scanned or cleaned)"""
    return name in (OLD_FILES_DIR, DOUBLONS_DIR) or name.startswith(UNDO_DIR_PREFIX)


def list_import_files(import_path, min_age_seconds=0, measure=False, pages=5):
    """Lists the importable files of an import folder.

    min_age_seconds: skips files modified too recently
    (download probably still in progress).
    measure: measures the resolution of the pages (shown before importing).
    """
    now = time.time()
    files_found = []
    for root, dirs, files in os.walk(import_path):
        dirs[:] = [d for d in dirs if not is_special_dir(d)]
        for filename in files:
            if os.path.splitext(filename)[1].lower() not in SUPPORTED_EXTENSIONS:
                continue
            filepath = os.path.join(root, filename)
            try:
                stat = os.stat(filepath)
            except OSError:
                continue
            if min_age_seconds and now - stat.st_mtime < min_age_seconds:
                continue
            files_found.append({
                'filename': filename,
                'filepath': filepath,
                'relative_path': os.path.relpath(filepath, import_path),
                'file_size': stat.st_size,
                'parsed': LibraryScanner.parse_filename(filename),
                'release': release_info(filepath, pages=pages) if measure else parse_release(filename),
            })
    return files_found


def cleanup_empty_directories(base_path):
    """Deletes the empty folders under base_path (except service folders).

    Returns the number of deleted folders.
    """
    if not os.path.isdir(base_path):
        return 0

    deleted_count = 0
    base_real = os.path.realpath(base_path)
    for root, dirs, files in os.walk(base_path, topdown=False):
        if os.path.realpath(root) == base_real:
            continue
        relative_parts = os.path.relpath(root, base_path).split(os.sep)
        if any(is_special_dir(part) for part in relative_parts):
            continue
        try:
            if not os.listdir(root):
                os.rmdir(root)
                deleted_count += 1
        except OSError as e:
            logger.warning(f"Impossible de supprimer {root}: {e}")
    return deleted_count


def unique_path(directory, filename):
    """Free path in directory for filename (timestamp/number suffix if needed)"""
    target = os.path.join(directory, filename)
    if not os.path.exists(target):
        return target
    base, ext = os.path.splitext(filename)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    target = os.path.join(directory, f"{base}_{stamp}{ext}")
    counter = 1
    while os.path.exists(target):
        target = os.path.join(directory, f"{base}_{stamp}_{counter}{ext}")
        counter += 1
    return target


class ImportFailure(Exception):
    """Validation error of a file to import (message shown to the user)"""


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolve_destination(cursor, destination):
    """Validates the destination sent and rebuilds it from the database.

    Returns (series_id or None, series_title, library_id, target_dir).
    series_id is None if the series must be created.
    """
    if not isinstance(destination, dict):
        raise ImportFailure(_('Pas de destination définie'))

    library_id = _as_int(destination.get('library_id'))
    cursor.execute('SELECT path FROM libraries WHERE id = ?', (library_id,))
    row = cursor.fetchone()
    if not row or not row[0]:
        raise ImportFailure(_('Bibliothèque introuvable'))
    library_path = row[0]

    series_id = _as_int(destination.get('series_id'))
    if series_id and not destination.get('is_new_series'):
        cursor.execute('SELECT library_id, title FROM series WHERE id = ?', (series_id,))
        row = cursor.fetchone()
        if not row:
            raise ImportFailure(_('Série introuvable'))
        if row[0] != library_id:
            raise ImportFailure(_("La série n'appartient pas à cette bibliothèque"))
        series_title = row[1]
    else:
        series_title = (destination.get('series_title') or '').strip()
        if not is_safe_component(series_title):
            raise ImportFailure(_('Nom de série invalide'))
        # Several files of the same new series: create a single row only
        cursor.execute('SELECT id, title FROM series WHERE library_id = ? AND title = ?',
                       (library_id, series_title))
        row = cursor.fetchone()
        series_id = row[0] if row else None

    if not is_safe_component(series_title):
        raise ImportFailure(_('Nom de série invalide'))
    target_dir = os.path.join(library_path, series_title)
    if not is_within(target_dir, library_path):
        raise ImportFailure(_('Destination hors de la bibliothèque'))

    return series_id, series_title, library_id, target_dir


def _find_existing_volume(cursor, series_id, parsed):
    """Volume already present for the same number (and the same part)"""
    if series_id is None or parsed.get('volume') is None:
        return None
    cursor.execute('''
        SELECT id, filepath, file_size FROM volumes
        WHERE series_id = ? AND volume_number = ? AND part_number IS ?
        ORDER BY id DESC LIMIT 1
    ''', (series_id, parsed['volume'], parsed.get('part_number')))
    row = cursor.fetchone()
    if not row or not row[1] or not os.path.exists(row[1]):
        return None
    size = row[2]
    if size is None:
        try:
            size = os.path.getsize(row[1])
        except OSError:
            size = 0
    return {'id': row[0], 'filepath': row[1], 'file_size': size}


def _insert_volume(cursor, series_id, parsed, target_path, file_size, page_count):
    cursor.execute('''
        INSERT INTO volumes
        (series_id, part_number, part_name, volume_number, filename, filepath,
         author, year, resolution, file_size, page_count, format)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        series_id, parsed.get('part_number'), parsed.get('part_name'), parsed.get('volume'),
        os.path.basename(target_path), target_path, parsed.get('author'), parsed.get('year'),
        parsed.get('resolution'), file_size, page_count, parsed.get('format')
    ))


def _import_one(db_path, scanner, file_data, import_base, old_files_dir, doublons_dir,
                quality=None):
    """Imports a file. Returns the history record.

    Moves already done are rolled back if a later step fails,
    so that a moved file never ends up without a database row.
    quality: {'preferred_teams': [...], 'pages': images measured per file},
    used to choose between this file and a copy already in the library.
    """
    quality = quality or {}
    if not isinstance(file_data, dict):
        raise ImportFailure(_('Entrée invalide'))

    source_path = file_data.get('filepath') or ''
    if not is_within(source_path, import_base) or not os.path.isfile(source_path):
        raise ImportFailure(_("Fichier source introuvable dans le répertoire d'import"))
    filename = os.path.basename(source_path)
    if os.path.splitext(filename)[1].lower() not in SUPPORTED_EXTENSIONS:
        raise ImportFailure(_('Extension non supportée'))

    # Metadata recomputed on the server side (the client is not trusted)
    parsed = LibraryScanner.parse_filename(filename)
    source_size = os.path.getsize(source_path)

    moves = []  # (from, to) already done, to roll back on failure

    def move(src, dst):
        shutil.move(src, dst)
        moves.append((src, dst))

    conn = database.connect(db_path, timeout=120.0)
    try:
        cursor = conn.cursor()
        series_id, series_title, library_id, target_dir = _resolve_destination(
            cursor, file_data.get('destination'))

        record = {
            'filename': filename,
            'source_path': source_path,
            'series_title': series_title,
            'status': 'success',
            'message': '',
            'previous_path': None,
            'previous_moved_to': None,
        }

        existing = _find_existing_volume(cursor, series_id, parsed)

        reason = ''
        pages = quality.get('pages') or 5
        source_width = None
        if existing:
            source_width = measure_resolution(source_path, pages=pages)
            old_width = deep_scan.page_width(cursor, existing['filepath'], pages)
            replace, reason = compare_releases(
                release_info(source_path, measured=source_width or 0),
                release_info(existing['filepath'], measured=old_width or 0),
                quality.get('preferred_teams') or [])
            if not replace:
                # Not better than the copy in the library: set aside
                doublon_path = unique_path(doublons_dir, filename)
                move(source_path, doublon_path)
                record.update(action='skipped', destination_path=doublon_path, series_id=series_id,
                              message=_('Volume déjà présent : {reason}', reason=reason))
                return record

        os.makedirs(target_dir, exist_ok=True)
        if series_id is None:
            cursor.execute('''
                INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, has_parts)
                VALUES (?, ?, ?, 0, '[]', 0)
            ''', (library_id, series_title, target_dir))
            series_id = cursor.lastrowid
        else:
            cursor.execute('UPDATE series SET path = ? WHERE id = ?', (target_dir, series_id))

        if existing:
            old_dest = unique_path(old_files_dir, os.path.basename(existing['filepath']))
            move(existing['filepath'], old_dest)
            cursor.execute('DELETE FROM volumes WHERE id = ?', (existing['id'],))
            record.update(action='replaced', previous_path=existing['filepath'],
                          previous_moved_to=old_dest, message=reason)
        else:
            record['action'] = 'imported'

        target_path = unique_path(target_dir, filename)
        move(source_path, target_path)
        page_count = scanner.get_page_count(target_path, parsed['format'])
        _insert_volume(cursor, series_id, parsed, target_path, source_size, page_count)
        if source_width:
            deep_scan.store_width(cursor, target_path, source_width, pages)
        conn.commit()

        record.update(destination_path=target_path, series_id=series_id)
        return record
    except Exception:
        conn.rollback()
        for src, dst in reversed(moves):
            try:
                shutil.move(dst, src)
            except OSError as e:
                logger.warning(f"Impossible de remettre {dst} à sa place ({src}): {e}")
        raise
    finally:
        conn.close()


def quality_settings():
    """Team preferences from the import settings"""
    from .routes import load_library_import_config
    config = load_library_import_config()
    return {'preferred_teams': config.get('preferred_teams') or [],
            'pages': config.get('measure_pages') or 5}


def run_import(files_to_import, import_base_path, operation_type='manual_import'):
    """Imports a list of files and logs the operation.

    files_to_import: [{'filepath': ..., 'destination': {library_id, series_id?,
    series_title, is_new_series}}, ...]
    """
    from .import_history import log_import_operation, log_import_file, update_import_operation

    if not import_base_path or not os.path.isdir(import_base_path):
        raise ImportFailure(_("Répertoire d'import invalide ou inexistant"))

    db_path = current_app.config['DATABASE']
    scanner = LibraryScanner(db_path)
    quality = quality_settings()
    operation_id = str(uuid.uuid4())
    log_import_operation(operation_id, operation_type, import_base_path, 'started')

    old_files_dir = os.path.join(import_base_path, OLD_FILES_DIR)
    doublons_dir = os.path.join(import_base_path, DOUBLONS_DIR)
    os.makedirs(old_files_dir, exist_ok=True)
    os.makedirs(doublons_dir, exist_ok=True)

    counts = {'imported': 0, 'replaced': 0, 'skipped': 0, 'failed': 0}
    failures = []
    records = []
    touched_series = set()

    for file_data in files_to_import:
        try:
            record = _import_one(db_path, scanner, file_data, import_base_path,
                                 old_files_dir, doublons_dir, quality)
            counts[record['action']] += 1
            if record.get('series_id'):
                touched_series.add(record['series_id'])
        except Exception as e:
            if not isinstance(e, ImportFailure):
                import traceback
                traceback.print_exc()
            source = file_data.get('filepath', '') if isinstance(file_data, dict) else ''
            filename = os.path.basename(str(source or ''))
            counts['failed'] += 1
            failures.append({'file': filename, 'error': str(e)})
            record = {
                'filename': filename,
                'source_path': str(source or ''),
                'destination_path': '', 'series_title': '', 'series_id': None,
                'action': 'failed', 'status': 'error', 'message': str(e),
            }
        records.append(record)

    for record in records:
        log_import_file(operation_id, record['filename'], record['source_path'],
                        record.get('destination_path', ''), record['series_title'],
                        record['action'], record['status'], record.get('message', ''),
                        series_id=record.get('series_id'),
                        previous_path=record.get('previous_path'),
                        previous_moved_to=record.get('previous_moved_to'))

    if touched_series:
        conn = database.connect(db_path, timeout=120.0)
        try:
            for series_id in touched_series:
                scanner.update_series_stats(series_id, conn)
            conn.commit()
        finally:
            conn.close()

    cleaned = cleanup_empty_directories(import_base_path)
    update_import_operation(operation_id, 'completed', counts['imported'], counts['replaced'],
                            counts['skipped'], counts['failed'])

    logger.info(f"Import ({operation_type}) : {counts['imported']} importé(s), "
          f"{counts['replaced']} remplacé(s), {counts['skipped']} ignoré(s), "
          f"{counts['failed']} erreur(s)")

    return {
        'operation_id': operation_id,
        'imported_count': counts['imported'],
        'replaced_count': counts['replaced'],
        'skipped_count': counts['skipped'],
        'failed_count': counts['failed'],
        'failures': failures,
        'imported_files': [{'filename': r['filename'], 'series_title': r.get('series_title', ''),
                            'action': r['action']}
                           for r in records if r['action'] in ('imported', 'replaced')],
        'cleaned_directories': cleaned,
    }
