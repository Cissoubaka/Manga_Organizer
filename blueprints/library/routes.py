"""
Routes for managing the libraries
"""
from flask import render_template, request, jsonify, current_app
from flask_login import login_required
from auth import admin_required, admin_required_for
from blueprints.ebdz.client import links as ebdz_links
from . import library_bp
from .scanner import LibraryScanner
from . import importer
from . import deep_scan
from . import comicinfo
from . import quality
from . import series_merge
from .release_tags import clean_team_list, parse_release, summarize_series
from paths import atomic_write_json
from security_utils import is_within, is_safe_component
import sqlite3
import database
import json
import os
import re
import shutil
from collections import Counter
from itertools import combinations

import tasks
from blueprints.mangabaka.client import NOT_FOUND_RETRY_DAYS
import logging
from i18n import _
from audit_log import log_audit

logger = logging.getLogger(__name__)


def busy_response(error):
    """409 response when another heavy task is running"""
    return jsonify({'success': False, 'busy': True, 'error': str(error),
                    'task': tasks.status()}), 409


def get_db_connection():
    """Returns a database connection"""
    conn = database.connect(current_app.config['DATABASE'], timeout=120.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


# ========== ROUTES HTML ==========

@library_bp.route('/mangabaka')
@login_required
def mangabaka_page():
    """Page d'enrichissement MangaBaka"""
    return render_template('mangabaka.html')


@library_bp.route('/')
@login_required
def index():
    """Home page - list of libraries"""
    return render_template('index.html')


@library_bp.route('/library/<int:library_id>')
@login_required
def library_detail(library_id):
    """Details of a library"""
    return render_template('library.html', library_id=library_id)


@library_bp.route('/import')
@login_required
@admin_required
def import_page():
    """Manga import page"""
    return render_template('import.html')


@library_bp.route('/transfer')
@login_required
@admin_required
def transfer_page():
    """Page for transferring series between libraries"""
    return render_template('transfer.html')


@library_bp.route('/missing-monitor')
@login_required
def missing_monitor_page():
    """Missing volume monitoring page"""
    return render_template('missing-monitor.html')


# ========== API ==========

@library_bp.route('/api/libraries', methods=['GET', 'POST'])
@login_required
@admin_required_for('POST')
def libraries():
    """Lists or creates libraries"""
    
    if request.method == 'GET':
        # List every library
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                l.id,
                l.name,
                l.path,
                l.description,
                l.created_at,
                l.last_scanned,
                COUNT(DISTINCT s.id) as series_count,
                COUNT(v.id) as volumes_count
            FROM libraries l
            LEFT JOIN series s ON s.library_id = l.id
            LEFT JOIN volumes v ON v.series_id = s.id
            GROUP BY l.id
            ORDER BY l.name
        ''')
        
        libraries = []
        for row in cursor.fetchall():
            libraries.append({
                'id': row['id'],
                'name': row['name'],
                'path': row['path'],
                'description': row['description'],
                'created_at': row['created_at'],
                'last_scanned': row['last_scanned'],
                'series_count': row['series_count'],
                'volumes_count': row['volumes_count']
            })
        
        conn.close()
        return jsonify(libraries)
    
    else:  # POST
        # Create a new library
        data = request.get_json()
        name = data.get('name')
        path = data.get('path')
        description = data.get('description', '')
        
        if not name or not path:
            return jsonify({'success': False, 'error': _('Nom et chemin requis')}), 400
        
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO libraries (name, path, description)
                VALUES (?, ?, ?)
            ''', (name, path, description))
            
            library_id = cursor.lastrowid
            conn.commit()
            conn.close()
            
            return jsonify({'success': True, 'id': library_id})
        
        except sqlite3.IntegrityError:
            return jsonify({'success': False, 'error': _('Une bibliothèque avec ce nom existe déjà')}), 400
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500


@library_bp.route('/api/libraries/<int:library_id>', methods=['GET', 'DELETE'])
@login_required
@admin_required_for('DELETE')
def library_operations(library_id):
    """Gets or deletes a library"""
    
    if request.method == 'GET':
        # Library details
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM libraries WHERE id = ?', (library_id,))
        library = cursor.fetchone()
        
        if not library:
            conn.close()
            return jsonify({'error': _('Bibliothèque non trouvée')}), 404
        
        # Get the series
        cursor.execute('''
            SELECT * FROM series WHERE library_id = ?
            ORDER BY title
        ''', (library_id,))
        
        series_list = []
        for row in cursor.fetchall():
            series_list.append(dict(row))
        
        conn.close()
        
        return jsonify({
            'id': library['id'],
            'name': library['name'],
            'path': library['path'],
            'description': library['description'],
            'series': series_list
        })
    
    else:  # DELETE
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            cursor.execute('DELETE FROM libraries WHERE id = ?', (library_id,))
            
            conn.commit()
            conn.close()
            
            return jsonify({'success': True})
        
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500


def _scan_library_task(db_path, library_id, library_path):
    """Background task: scan of a library (result read through /api/tasks/status)"""
    scanner = LibraryScanner(db_path)
    return {'series_count': scanner.scan_directory(library_id, library_path)}


@library_bp.route('/api/scan/<int:library_id>', methods=['POST'])
@login_required
def scan_library(library_id):
    """Starts the scan of a library as a background task (202).

    Progress and result ({'series_count': n}) through GET /api/tasks/status.
    """
    try:
        conn = get_db_connection()
        result = conn.execute('SELECT name, path FROM libraries WHERE id = ?', (library_id,)).fetchone()
        conn.close()

        if not result:
            return jsonify({'success': False, 'error': _('Bibliothèque non trouvée')}), 404

        library_name = result['name']
        library_path = result['path']

        if not os.path.isdir(library_path):
            return jsonify({
                'success': False,
                'error': _('Le dossier de la bibliothèque "{library_name}" n\'existe pas ou n\'est pas accessible.\nChemin: {library_path}', library_name=library_name, library_path=library_path)
            }), 400

        tasks.run_in_background('scan', _('Scan de la bibliothèque « {library_name} »', library_name=library_name),
                                _scan_library_task, current_app.config['DATABASE'],
                                library_id, library_path,
                                task_context={'library_id': library_id})
        return jsonify({'success': True, 'started': True}), 202

    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        logger.exception(f"Erreur lors du lancement du scan de la bibliothèque {library_id}: {e}")
        return jsonify({'success': False, 'error': _('Erreur lors du scan: {error}', error=e)}), 500


@library_bp.route('/api/scan/series/<int:series_id>', methods=['POST'])
@login_required
def scan_series(series_id):
    """Scans a single series (updates its volumes)"""
    
    try:
        with tasks.exclusive('scan', _('Scan de la série #{series_id}', series_id=series_id)):
            scanner = LibraryScanner()
            volumes_count = scanner.scan_single_series(series_id)

        return jsonify({'success': True, 'volumes_count': volumes_count})

    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        error_msg = str(e)
        logger.exception(f"Erreur lors du scan de la série {series_id}: {error_msg}")
        return jsonify({
            'success': False, 
            'error': _('Erreur lors du scan: {error_msg}', error_msg=error_msg)
        }), 500


@library_bp.route('/api/library/<int:library_id>/enrich', methods=['POST'])
@login_required
def enrich_library(library_id):
    """Enriches every series of a library without MangaBaka info.

    Series not found during a pass less than NOT_FOUND_RETRY_DAYS days old
    are skipped (no point searching them every time), unless the
    body is {"retry_not_found": true}.
    """
    try:
        retry_not_found = bool((request.get_json(silent=True) or {}).get('retry_not_found'))
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Series without MangaBaka info, telling apart the ones recently not found
        cursor.execute('''
            SELECT id, title,
                   mangabaka_not_found_at IS NOT NULL
                   AND mangabaka_not_found_at >= datetime('now', ?) AS recently_not_found
            FROM series
            WHERE library_id = ? AND mangabaka_id IS NULL
            ORDER BY title
        ''', (f'-{NOT_FOUND_RETRY_DAYS} days', library_id))
        rows = cursor.fetchall()
        conn.close()

        series_list = [row for row in rows if retry_not_found or not row['recently_not_found']]
        skipped = len(rows) - len(series_list)
        
        if not series_list:
            return jsonify({
                'success': True,
                'message': _('Aucune série à enrichir'),
                'enriched_count': 0,
                'skipped_not_found': skipped,
            })
        
        from blueprints.mangabaka.client import enrich_many

        # ~2 s per series (MangaBaka API limit): background task, followed
        # through GET /api/tasks/status, rather than an HTTP request lasting minutes
        tasks.run_in_background(
            'enrich', _('Enrichissement MangaBaka ({count} séries)', count=len(series_list)),
            enrich_many, current_app.config['DATABASE'],
            [(row['id'], row['title']) for row in series_list],
            task_context={'library_id': library_id}
        )

        return jsonify({
            'success': True,
            'started': True,
            'total': len(series_list),
            'skipped_not_found': skipped,
            'message': _('Enrichissement lancé pour {count} séries', count=len(series_list))
        }), 202

    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        error_msg = str(e)
        logger.exception(f"Erreur enrichissement bibliothèque {library_id}: {error_msg}")
        return jsonify({
            'success': False,
            'error': _("Erreur lors de l'enrichissement: {error_msg}", error_msg=error_msg)
        }), 500


@library_bp.route('/api/series/<int:series_id>/volumes', methods=['GET'])
@login_required
def get_series_volumes(series_id):
    """Gets every volume of a series"""
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT * FROM volumes
        WHERE series_id = ?
        ORDER BY part_number, volume_number
    ''', (series_id,))
    
    volumes = []
    for row in cursor.fetchall():
        volumes.append(dict(row))
    
    conn.close()
    
    return jsonify(volumes)

def _json_list(value):
    """JSON array stored as text (None or unreadable: empty list)"""
    try:
        result = json.loads(value) if value else []
    except ValueError:
        return []
    return result if isinstance(result, list) else []


def _series_authors(mangabaka_authors, file_authors):
    """{'authors': shown, 'author_aliases': only searched}. MangaBaka is the
    reference; the names read in the file names ("Itô-Dazai") are often spelled
    another way, or are not names at all ("Les", "Perfect Edition")."""
    names = [a for a in file_authors if len(a) > 1 and not re.search(
        r'^(?:les?|la|the)$|\d|\b(?:[ée]dition|int[ée]grale|digital|scans?|tome|vol)\b', a, re.IGNORECASE)]
    if mangabaka_authors:
        return {'authors': mangabaka_authors, 'author_aliases': names}
    return {'authors': names[0] if names else '', 'author_aliases': names[1:]}


@library_bp.route('/api/library/<int:library_id>/series')
@login_required
def get_library_series(library_id):
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Get every series with the MangaBaka data
        cursor.execute('''
            SELECT id, title, path, total_volumes, missing_volumes, has_parts, last_scanned,
                   mangabaka_status, mangabaka_total_volumes, mangabaka_url, mangabaka_cover_path,
                   mangabaka_not_found_at >= datetime('now', ?),
                   mangabaka_genres, mangabaka_demographic, mangabaka_type, mangabaka_mangaka,
                   mangabaka_themes, mangabaka_editor, mangabaka_year_start, mangabaka_has_anime,
                   mangabaka_content_rating, tags
            FROM series
            WHERE library_id = ?
            ORDER BY title
        ''', (f'-{NOT_FOUND_RETRY_DAYS} days', library_id))

        series_rows = cursor.fetchall()

        # Teams, types and resolution, from the file names and the measures
        cursor.execute('''
            SELECT v.series_id, v.filename, m.page_width, v.volume_number
            FROM volumes v JOIN series s ON v.series_id = s.id
            LEFT JOIN file_measurements m ON m.filepath = v.filepath
            WHERE s.library_id = ?
        ''', (library_id,))
        files_by_series, numbered_by_series = {}, {}
        for series_id, filename, width, number in cursor.fetchall():
            files_by_series.setdefault(series_id, []).append((filename, width))
            numbered_by_series.setdefault(series_id, []).append((number, filename, width))
        cutoff = quality.load_cutoff()

        # Authors read in the file names, most frequent first
        cursor.execute('''
            SELECT v.series_id, TRIM(v.author) FROM volumes v JOIN series s ON v.series_id = s.id
            WHERE s.library_id = ? AND TRIM(COALESCE(v.author, '')) != ''
            GROUP BY v.series_id, TRIM(v.author) ORDER BY COUNT(*) DESC, TRIM(v.author)
        ''', (library_id,))
        authors_by_series = {}
        for series_id, author in cursor.fetchall():
            authors_by_series.setdefault(series_id, []).append(author)

        series_list = []
        for row in series_rows:
            missing_volumes = json.loads(row[4]) if row[4] else []

            series_list.append({
                'id': row[0],
                'title': row[1],
                'path': row[2],
                'total_volumes': row[3],
                'missing_volumes': missing_volumes,
                'has_parts': bool(row[5]),
                'last_scanned': row[6],
                'mangabaka_status': row[7],
                'mangabaka_total_volumes': row[8],
                'mangabaka_url': row[9],
                'mangabaka_cover_path': row[10],
                # Not found during a recent enrichment (not retried in batch)
                'mangabaka_not_found': bool(row[11]),
                'mangabaka_genres': _json_list(row[12]),
                'mangabaka_demographic': row[13],
                'mangabaka_type': row[14],
                **_series_authors(row[15], authors_by_series.get(row[0], [])),
                'mangabaka_themes': _json_list(row[16]),
                'mangabaka_editor': row[17],
                'mangabaka_year_start': row[18],
                'mangabaka_has_anime': bool(row[19]),
                'mangabaka_content_rating': row[20],
                'tags': _json_list(row[21]),
                'release': summarize_series(files_by_series.get(row[0], [])),
                'upgrade_count': len(quality.files_to_upgrade(numbered_by_series.get(row[0], []), cutoff)),
            })

        conn.close()
        return jsonify(series_list)

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@library_bp.route('/api/series/<int:series_id>')
@login_required
def get_series_details(series_id):
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Get the series info with the MangaBaka data
        cursor.execute('''
            SELECT s.id, s.title, s.path, s.total_volumes, s.missing_volumes, s.has_parts,
                   l.id, l.name,
                   s.mangabaka_url, s.mangabaka_cover_path, s.mangabaka_total_volumes, s.mangabaka_id,
                   s.mangabaka_editor, s.mangabaka_status, s.mangabaka_mangaka,
                   s.mangabaka_year_start, s.mangabaka_year_end, s.mangabaka_updated_at, s.is_oneshot,
                   s.mangabaka_genres, s.mangabaka_demographic, s.mangabaka_themes, s.mangabaka_type,
                   s.mangabaka_has_anime, s.mangabaka_rating, s.mangabaka_content_rating,
                   s.ebdz_url
            FROM series s
            JOIN libraries l ON s.library_id = l.id
            WHERE s.id = ?
        ''', (series_id,))

        series_row = cursor.fetchone()

        if not series_row:
            return jsonify({'error': _('Série introuvable')}), 404

        missing_volumes = json.loads(series_row[4]) if series_row[4] else []

        # Get every volume
        cursor.execute('''
            SELECT v.id, v.part_number, v.part_name, v.volume_number, v.filename, v.filepath,
                   v.author, v.year, v.resolution, v.file_size, v.page_count, v.format,
                   m.page_width, m.filepath IS NOT NULL, m.error, m.damaged_pages
            FROM volumes v LEFT JOIN file_measurements m ON m.filepath = v.filepath
            WHERE v.series_id = ?
            ORDER BY v.part_number, v.volume_number
        ''', (series_id,))

        volumes = []
        for vol in cursor.fetchall():
            volumes.append({
                'id': vol[0],
                'part_number': vol[1],
                'part_name': vol[2],
                'volume_number': vol[3],
                'filename': vol[4],
                'filepath': vol[5],
                'author': vol[6],
                'year': vol[7],
                'resolution': vol[8],
                'file_size': vol[9],
                'page_count': vol[10],
                'format': vol[11],
                'page_width': vol[12],
                # Deep scan: archive opened without any readable page, or some
                # pages that could not be read
                'unreadable': bool(vol[13]) and not vol[12]
                              and (vol[11] or '').lower() in deep_scan.MEASURABLE_FORMATS,
                'read_error': vol[14],
                'damaged_pages': deep_scan._json_list(vol[15]),
            })
        release = summarize_series([(v['filename'], v['page_width']) for v in volumes])
        author_counts = Counter(v['author'].strip() for v in volumes if (v['author'] or '').strip())
        file_authors = sorted(author_counts, key=lambda a: (-author_counts[a], a))  # most frequent first
        # Below the quality cutoff (import settings): reasons per file
        cutoff = quality.load_cutoff()
        to_upgrade = {item['volume_number'] for item in quality.volumes_to_upgrade(cursor, series_id, cutoff)}
        for v in volumes:
            v['upgrade'] = (quality.upgrade_reasons(quality.file_quality(v['filename'], v['page_width']), cutoff)
                            if v['volume_number'] in to_upgrade else [])

        conn.close()

        # Same list as Monitoring: gaps + volumes announced by
        # MangaBaka after the last owned volume
        from blueprints.missing_monitor.detector import volumes_to_search
        owned = [v['volume_number'] for v in volumes if v['volume_number']]
        missing_volumes = volumes_to_search(missing_volumes, max(owned, default=0),
                                            series_row[10], bool(series_row[18]))

        return jsonify({
            'id': series_row[0],
            'title': series_row[1],
            'path': series_row[2],
            'total_volumes': series_row[3],
            'missing_volumes': missing_volumes,
            'has_parts': bool(series_row[5]),
            'is_oneshot': bool(series_row[18]),
            'library': {
                'id': series_row[6],
                'name': series_row[7]
            },
            'mangabaka': {
                'url': series_row[8],
                'cover_path': series_row[9],
                'total_volumes': series_row[10],
                'id': series_row[11],
                'editor': series_row[12],
                'status': series_row[13],
                'mangaka': series_row[14],
                'year_start': series_row[15],
                'year_end': series_row[16],
                'updated_at': series_row[17],
                'genres': _json_list(series_row[19]),
                'demographic': series_row[20],
                'themes': _json_list(series_row[21]),
                'type': series_row[22],
                'has_anime': bool(series_row[23]),
                'rating': series_row[24],
                'content_rating': series_row[25],
            },
            'ebdz': ebdz_links(series_row[1], series_row[26]),
            'volumes': volumes,
            **_series_authors(series_row[14], file_authors),
            'release': release,
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@library_bp.route('/api/series/<int:series_id>/toggle-oneshot', methods=['POST'])
@login_required
def toggle_series_oneshot(series_id):
    """Toggles the one-shot status of a series"""
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Get the current status
        cursor.execute('SELECT is_oneshot FROM series WHERE id = ?', (series_id,))
        result = cursor.fetchone()
        
        if not result:
            conn.close()
            return jsonify({'error': _('Série introuvable')}), 404

        current_oneshot = result[0] or 0
        new_oneshot = 1 - current_oneshot  # Toggle between 0 and 1

        # When marking as one-shot, clear the missing volumes and the volume numbers
        if new_oneshot == 1:
            cursor.execute(
                'UPDATE series SET is_oneshot = ?, missing_volumes = ? WHERE id = ?', 
                (new_oneshot, None, series_id)
            )
            # Also clear the volume numbers of the existing volumes
            cursor.execute('UPDATE volumes SET volume_number = NULL WHERE series_id = ?', (series_id,))
        else:
            # When unmarking the one-shot, just update the status
            cursor.execute('UPDATE series SET is_oneshot = ? WHERE id = ?', (new_oneshot, series_id))
        
        conn.commit()
        conn.close()

        return jsonify({
            'success': True,
            'is_oneshot': bool(new_oneshot),
            'message': _('One-shot marqué') if new_oneshot else _('One-shot démarqué')
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@library_bp.route('/api/library/<int:library_id>/stats')
@login_required
def get_library_stats_route(library_id):
    """Gets the detailed statistics of a library"""
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Total number of series
        cursor.execute('''
            SELECT COUNT(*) FROM series WHERE library_id = ?
        ''', (library_id,))
        total_series = cursor.fetchone()[0]

        # Total number of volumes
        cursor.execute('''
            SELECT COUNT(*) 
            FROM volumes v
            JOIN series s ON v.series_id = s.id
            WHERE s.library_id = ?
        ''', (library_id,))
        total_volumes = cursor.fetchone()[0]

        # Taille totale
        cursor.execute('''
            SELECT COALESCE(SUM(v.file_size), 0)
            FROM volumes v
            JOIN series s ON v.series_id = s.id
            WHERE s.library_id = ?
        ''', (library_id,))
        total_size = cursor.fetchone()[0]

        # Average number of pages
        cursor.execute('''
            SELECT COALESCE(AVG(v.page_count), 0)
            FROM volumes v
            JOIN series s ON v.series_id = s.id
            WHERE s.library_id = ? AND v.page_count > 0
        ''', (library_id,))
        avg_pages = int(cursor.fetchone()[0])

        conn.close()

        return jsonify({
            'total_series': total_series,
            'total_volumes': total_volumes,
            'total_size': total_size,
            'avg_pages': avg_pages
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

###### ROUTE IMPORT ########

@library_bp.route('/api/import/scan', methods=['POST'])
@login_required
@admin_required
def scan_import_directory():
    """Scans a folder to find the files to import"""
    data = request.get_json(silent=True) or {}
    import_path = data.get('path', '')

    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': _('Chemin invalide ou inexistant')}), 400

    try:
        files_found = importer.list_import_files(
            import_path, measure=True, pages=load_library_import_config().get('measure_pages') or 5)
        return jsonify({'success': True, 'files': files_found, 'count': len(files_found)})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@library_bp.route('/api/import/execute', methods=['POST'])
@login_required
@admin_required
def execute_import():
    """Runs the file import (one heavy task at a time)"""
    try:
        with tasks.exclusive('import', _('Import de fichiers')):
            return _execute_import_unlocked()
    except tasks.TaskBusy as e:
        return busy_response(e)


@library_bp.route('/api/tasks/status', methods=['GET'])
@login_required
def task_status():
    """State of the running heavy task (or of the last finished one)"""
    return jsonify(tasks.status())


def _execute_import_unlocked():
    """Imports the files to their destinations"""
    data = request.get_json(silent=True) or {}
    files_to_import = data.get('files') or []
    import_base_path = data.get('import_path', '')

    if not isinstance(files_to_import, list) or not files_to_import:
        return jsonify({'error': _('Aucun fichier à importer')}), 400

    try:
        stats = importer.run_import(files_to_import, import_base_path, 'manual_import')
    except importer.ImportFailure as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

    return jsonify({'success': True, **stats})


# ========== SERIES TRANSFER ROUTES ==========

@library_bp.route('/api/transfer/series/<int:library_id>', methods=['GET'])
@login_required
@admin_required
def get_transfer_series(library_id):
    """Gets the series of a library for the transfer"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id, name FROM libraries WHERE id = ?', (library_id,))
    library = cursor.fetchone()
    
    if not library:
        conn.close()
        return jsonify({'error': _('Bibliothèque non trouvée')}), 404
    
    cursor.execute('''
        SELECT 
            id, 
            title, 
            total_volumes,
            missing_volumes,
            tags,
            mangabaka_total_volumes,
            mangabaka_status
        FROM series 
        WHERE library_id = ?
        ORDER BY title
    ''', (library_id,))
    
    series_list = []
    for row in cursor.fetchall():
        # Parse the tags (JSON array stored as text)
        tags = []
        if row['tags']:
            try:
                tags = json.loads(row['tags'])
            except (json.JSONDecodeError, TypeError):
                tags = []
        
        # Parse missing_volumes (JSON array)
        missing_volumes = []
        if row['missing_volumes']:
            try:
                missing_volumes = json.loads(row['missing_volumes'])
            except (json.JSONDecodeError, TypeError):
                missing_volumes = []
        
        series_list.append({
            'id': row['id'],
            'title': row['title'],
            'total_volumes': row['total_volumes'],
            'missing_volumes': missing_volumes,
            'tags': tags,
            'mangabaka_total_volumes': row['mangabaka_total_volumes'],
            'mangabaka_status': row['mangabaka_status']
        })
    
    conn.close()
    
    return jsonify({
        'library_id': library_id,
        'library_name': library['name'],
        'series': series_list
    })


@library_bp.route('/api/transfer/move', methods=['POST'])
@login_required
@admin_required
def move_series():
    """Transfers a series from one library to another (files + database)"""
    data = request.get_json(silent=True) or {}
    try:
        series_id = int(data.get('series_id'))
        from_library_id = int(data.get('from_library_id'))
        to_library_id = int(data.get('to_library_id'))
    except (TypeError, ValueError):
        return jsonify({'error': _('Paramètres manquants ou invalides')}), 400

    if from_library_id == to_library_id:
        return jsonify({'error': _('Les bibliothèques doivent être différentes')}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute('SELECT id, library_id, title, path FROM series WHERE id = ?', (series_id,))
        series = cursor.fetchone()
        if not series:
            return jsonify({'error': _('Série non trouvée')}), 404
        if series['library_id'] != from_library_id:
            return jsonify({'error': _("La série n'appartient pas à cette bibliothèque")}), 400

        cursor.execute('SELECT id, path FROM libraries WHERE id IN (?, ?)', (from_library_id, to_library_id))
        libraries = {lib['id']: lib['path'] for lib in cursor.fetchall()}
        if len(libraries) != 2:
            return jsonify({'error': _("Une ou plusieurs bibliothèques n'existent pas")}), 404

        from_lib_path = libraries[from_library_id]
        to_lib_path = libraries[to_library_id]
        if not is_safe_component(series['title']):
            return jsonify({'error': _('Nom de série invalide')}), 400

        old_series_path = series['path'] or os.path.join(from_lib_path, series['title'])
        old_series_path = os.path.normpath(old_series_path)
        new_series_path = os.path.normpath(os.path.join(to_lib_path, series['title']))

        if not is_within(old_series_path, from_lib_path) or old_series_path == os.path.normpath(from_lib_path):
            return jsonify({'error': _("Le dossier de la série n'est pas dans sa bibliothèque")}), 400
        if not os.path.isdir(old_series_path):
            return jsonify({'error': _("Le dossier de la série n'existe pas: {old_series_path}", old_series_path=old_series_path)}), 400
        if not os.path.isdir(to_lib_path):
            return jsonify({'error': _("Le dossier de la bibliothèque destination n'existe pas: {to_lib_path}", to_lib_path=to_lib_path)}), 400
        if os.path.exists(new_series_path):
            return jsonify({'error': _('Une série avec ce nom existe déjà dans la destination')}), 400

        shutil.move(old_series_path, new_series_path)
        try:
            cursor.execute('UPDATE series SET library_id = ?, path = ? WHERE id = ?',
                           (to_library_id, new_series_path, series_id))
            cursor.execute('SELECT id, filepath FROM volumes WHERE series_id = ?', (series_id,))
            prefix = old_series_path.rstrip(os.sep) + os.sep
            for volume in cursor.fetchall():
                old_volume_path = volume['filepath'] or ''
                if old_volume_path.startswith(prefix):
                    new_volume_path = os.path.join(new_series_path, old_volume_path[len(prefix):])
                    cursor.execute('UPDATE volumes SET filepath = ? WHERE id = ?',
                                   (new_volume_path, volume['id']))
            conn.commit()
        except Exception:
            # The database did not follow: put the files back where the database expects them
            conn.rollback()
            shutil.move(new_series_path, old_series_path)
            raise

        return jsonify({
            'success': True,
            'message': _('Série transférée avec succès vers la bibliothèque {to_library_id}', to_library_id=to_library_id),
            'new_path': new_series_path
        })

    except Exception as e:
        logger.exception(f"Erreur transfert série: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': _('Erreur lors du transfert : {error}', error=e)}), 500
    finally:
        conn.close()


@library_bp.route('/api/series/<int:series_id>/tags', methods=['GET', 'PUT'])
@login_required
def manage_series_tags(series_id):
    """Gets or updates the tags of a series"""
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if request.method == 'GET':
        # Get the tags
        cursor.execute('SELECT tags FROM series WHERE id = ?', (series_id,))
        result = cursor.fetchone()
        conn.close()
        
        if not result:
            return jsonify({'error': _('Série non trouvée')}), 404
        
        tags = []
        if result['tags']:
            try:
                tags = json.loads(result['tags'])
            except (json.JSONDecodeError, TypeError):
                tags = []
        
        return jsonify({'tags': tags})
    
    elif request.method == 'PUT':
        # Update the tags
        data = request.get_json()
        tags = data.get('tags', [])
        
        # Check that it is a list of strings
        if not isinstance(tags, list):
            conn.close()
            return jsonify({'error': _('Les tags doivent être une liste')}), 400
        
        tags_list = [str(tag).strip() for tag in tags if tag]
        
        try:
            # Update the tags as JSON
            cursor.execute(
                'UPDATE series SET tags = ? WHERE id = ?',
                (json.dumps(tags_list), series_id)
            )
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'tags': tags_list,
                'message': _('Tags mis à jour avec succès')
            })
        
        except Exception as e:
            conn.close()
            return jsonify({'error': str(e)}), 500

def _allowed_cleanup_roots():
    """Folders where cleanup is allowed: configured import folder and libraries"""
    roots = []
    import_path = load_library_import_config().get('import_path')
    if import_path:
        roots.append(import_path)
    conn = get_db_connection()
    try:
        roots.extend(row['path'] for row in conn.execute('SELECT path FROM libraries') if row['path'])
    finally:
        conn.close()
    return roots


@library_bp.route('/api/import/cleanup', methods=['POST'])
@login_required
@admin_required
def cleanup_import_directory():
    """Cleans the empty folders of the import folder"""
    data = request.get_json(silent=True) or {}
    import_path = data.get('path', '')

    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': _('Chemin invalide ou inexistant')}), 400

    if not any(is_within(import_path, root) for root in _allowed_cleanup_roots()):
        return jsonify({'error': _("Nettoyage limité au répertoire d'import configuré et aux bibliothèques")}), 403

    try:
        cleaned_count = importer.cleanup_empty_directories(import_path)
        return jsonify({'success': True, 'cleaned_directories': cleaned_count})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ========== FILE RENAMING ==========

def _rename_plan(series_id, pattern):
    """(series, plan) for renaming, or (None, (error response, code))"""
    from rename_handler import RenamePattern, build_rename_plan

    if not pattern or not pattern.strip():
        return None, ({'error': _('Pattern vide')}, 400)
    is_valid, error = RenamePattern(pattern).validate()
    if not is_valid:
        return None, ({'error': error}, 400)

    conn = get_db_connection()
    try:
        series = conn.execute('SELECT id, title, path FROM series WHERE id = ?', (series_id,)).fetchone()
        if not series:
            return None, ({'error': _('Série introuvable')}, 404)
        rows = conn.execute('''
            SELECT filename, filepath, volume_number, part_number
            FROM volumes WHERE series_id = ?
            ORDER BY part_number, volume_number, filename
        ''', (series_id,)).fetchall()
    finally:
        conn.close()

    series_path = os.path.normpath(series['path']) if series['path'] else None
    # Only files directly in the series folder can be renamed
    volumes = [{
        'filename': row['filename'],
        'volume_number': row['volume_number'],
        'part_number': row['part_number'],
        'series_title': series['title'],
    } for row in rows
        if row['filename'] and series_path
        and os.path.dirname(os.path.normpath(row['filepath'] or '')) == series_path]

    if not volumes:
        return None, ({'error': _('Aucun volume trouvé')}, 404)
    return series, build_rename_plan(pattern, volumes)


@library_bp.route('/api/series/<int:series_id>/rename/preview', methods=['POST'])
@login_required
def preview_rename(series_id):
    """Generates a preview of the renaming before applying it"""
    data = request.get_json(silent=True) or {}
    try:
        series, plan = _rename_plan(series_id, data.get('pattern', ''))
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500
    if series is None:
        body, code = plan
        return jsonify(body), code

    return jsonify({
        'success': True,
        'series_title': series['title'],
        'series_path': series['path'],
        'preview': plan
    })


@library_bp.route('/api/series/<int:series_id>/rename/execute', methods=['POST'])
@login_required
@admin_required
def execute_rename(series_id):
    """Applies the renaming: exactly the plan shown by the preview"""
    from rename_handler import FileRenamer

    data = request.get_json(silent=True) or {}
    try:
        series, plan = _rename_plan(series_id, data.get('pattern', ''))
        if series is None:
            body, code = plan
            return jsonify(body), code

        # The client can narrow the list (original names), never widen it
        requested = data.get('files')
        if isinstance(requested, list) and requested:
            wanted = {str(name) for name in requested}
            plan = [item for item in plan if item['old_name'] in wanted]

        if not series['path'] or not os.path.isdir(series['path']):
            return jsonify({'error': _("Le dossier de la série n'existe pas: {path}", path=series['path'])}), 400

        results = FileRenamer.execute_plan(series['path'], plan)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

    # Bring the database back in line with the new names
    try:
        LibraryScanner().scan_single_series(series_id)
    except Exception as e:
        logger.exception(f"Erreur lors du re-scan: {e}")

    return jsonify({'success': True, 'results': results})


FORBIDDEN_NAME_CHARS = set('/\\:*?"<>|')


@library_bp.route('/api/series/<int:series_id>/title', methods=['POST'])
@login_required
@admin_required
def rename_series(series_id):
    """Renames a series: its folder on disk, then the database (title, paths,
    download history). The folder name IS the series name for the scans."""
    new_title = ' '.join(str((request.get_json(silent=True) or {}).get('title') or '').split())
    if not new_title or new_title in ('.', '..') or len(new_title) > 200:
        return jsonify({'error': _('Le nom de la série est requis')}), 400
    if FORBIDDEN_NAME_CHARS & set(new_title):
        return jsonify({'error': _('Le nom de la série ne peut pas contenir {chars}', chars='/ \\ : * ? " < > |')}), 400

    conn = get_db_connection()
    try:
        row = conn.execute('SELECT s.title, s.path, s.library_id, l.path AS library_path FROM series s '
                           'JOIN libraries l ON s.library_id = l.id WHERE s.id = ?', (series_id,)).fetchone()
        if not row:
            return jsonify({'error': _('Série introuvable')}), 404
        old_title, old_path = row['title'], row['path']
        if new_title == old_title:
            return jsonify({'success': True, 'title': old_title, 'path': old_path})

        if (not old_path or not os.path.isdir(old_path)
                or os.path.normpath(old_path) == os.path.normpath(row['library_path'])
                or os.path.basename(os.path.normpath(old_path)) != old_title):
            return jsonify({'error': _("Cette série n'a pas de dossier à elle : rangez ses fichiers dans un dossier pour pouvoir la renommer")}), 400

        duplicate = conn.execute('SELECT 1 FROM series WHERE library_id = ? AND title = ? AND id != ?',
                                 (row['library_id'], new_title, series_id)).fetchone()
        new_path = os.path.join(os.path.dirname(os.path.normpath(old_path)), new_title)
        same_folder = os.path.exists(new_path) and os.path.samefile(old_path, new_path)  # case change only
        if duplicate or (os.path.exists(new_path) and not same_folder):
            return jsonify({'error': _('Une série ou un dossier « {title} » existe déjà', title=new_title)}), 409

        try:
            os.rename(old_path, new_path)
        except OSError as e:
            logger.error(f"Renommage du dossier de la série {series_id} impossible : {e}")
            return jsonify({'error': _('Impossible de renommer le dossier : {error}', error=e.strerror or str(e))}), 500

        old_prefix = os.path.normpath(old_path) + os.sep
        conn.execute('UPDATE series SET title = ?, path = ? WHERE id = ?', (new_title, new_path, series_id))
        for volume_id, filepath in conn.execute('SELECT id, filepath FROM volumes WHERE series_id = ?',
                                                (series_id,)).fetchall():
            if filepath and filepath.startswith(old_prefix):
                conn.execute('UPDATE volumes SET filepath = ? WHERE id = ?',
                             (os.path.join(new_path, filepath[len(old_prefix):]), volume_id))
        # Download history: a volume already sent must not be sent again
        conn.execute('UPDATE missing_volume_downloads SET title = ? WHERE title = ?', (new_title, old_title))
        conn.commit()
    finally:
        conn.close()

    log_audit('USER', f"Série renommée : « {old_title} » → « {new_title} »")
    logger.info(f"Série {series_id} renommée : « {old_title} » → « {new_title} »")
    return jsonify({'success': True, 'title': new_title, 'path': new_path})


@library_bp.route('/api/series/<int:series_id>', methods=['DELETE'])
@login_required
@admin_required
def delete_series(series_id):
    """Deletes a series from the database. ?files=1 also deletes its files:
    its folder, or for a series at the root of the library its volume files.
    Without files=1, a series still on disk comes back at the next scan."""
    with_files = request.args.get('files') in ('1', 'true')
    conn = get_db_connection()
    try:
        row = conn.execute('SELECT s.title, s.path, s.mangabaka_cover_path, l.path AS library_path '
                           'FROM series s JOIN libraries l ON s.library_id = l.id WHERE s.id = ?',
                           (series_id,)).fetchone()
        if not row:
            return jsonify({'error': _('Série introuvable')}), 404
        files = [r[0] for r in conn.execute('SELECT filepath FROM volumes WHERE series_id = ?', (series_id,))
                 if r[0]]
    finally:
        conn.close()

    title, series_path, library_path = row['title'], row['path'], row['library_path']
    deleted_files = 0
    if with_files:
        own_folder = (series_path and os.path.isdir(series_path)
                      and is_within(series_path, library_path)
                      and os.path.normpath(series_path) != os.path.normpath(library_path))
        try:
            if own_folder:
                deleted_files = sum(len(names) for _root, _dirs, names in os.walk(series_path))
                shutil.rmtree(series_path)
            else:
                # Files at the root of the library: only the volumes of this series
                for filepath in files:
                    if os.path.isfile(filepath) and is_within(filepath, library_path):
                        os.remove(filepath)
                        deleted_files += 1
        except OSError as e:
            logger.error(f"Suppression des fichiers de la série {series_id} impossible : {e}")
            return jsonify({'error': _('Impossible de supprimer les fichiers : {error}',
                                       error=e.strerror or str(e))}), 500

    conn = get_db_connection()
    try:
        conn.execute('DELETE FROM series WHERE id = ?', (series_id,))  # volumes and monitoring in cascade
        cover = row['mangabaka_cover_path']
        cover_shared = cover and conn.execute('SELECT 1 FROM series WHERE mangabaka_cover_path = ?',
                                              (cover,)).fetchone()
        conn.commit()
    finally:
        conn.close()

    # Cover downloaded from MangaBaka, unless another series uses it too
    if cover and not cover_shared and is_safe_component(os.path.basename(cover)):
        cover_file = os.path.join(current_app.config['COVERS_DIR'], os.path.basename(cover))
        try:
            if os.path.isfile(cover_file):
                os.remove(cover_file)
        except OSError as e:
            logger.warning(f"Couverture {cover_file} non supprimée : {e}")

    what = f'avec {deleted_files} fichier(s)' if with_files else 'fiche seulement, fichiers conservés'
    log_audit('USER', f"Série supprimée : « {title} » ({what})")
    logger.info(f"Série {series_id} « {title} » supprimée ({what})")
    return jsonify({'success': True, 'deleted_files': deleted_files})


@library_bp.route('/api/libraries/<int:library_id>/create-series', methods=['POST'])
@login_required
@admin_required
def create_series_directory(library_id):
    """Creates a folder for a new series in a library"""
    try:
        data = request.get_json()
        series_name = data.get('series_name', '').strip()
        
        if not series_name:
            return jsonify({'error': _('Le nom de la série est requis')}), 400
        
        # 🔐 The name becomes a folder name: forbid path separators
        if '/' in series_name or '\\' in series_name or series_name in ('.', '..'):
            return jsonify({'error': _('Le nom de la série ne peut pas contenir / ou \\')}), 400
        
        # Get the library info
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT path FROM libraries WHERE id = ?', (library_id,))
        library = cursor.fetchone()
        
        if not library:
            conn.close()
            return jsonify({'error': _('Bibliothèque non trouvée')}), 404
        
        library_path = library['path']
        
        # Check whether the series already exists in the database
        cursor.execute('''
            SELECT id FROM series WHERE library_id = ? AND title = ?
        ''', (library_id, series_name))
        existing_series = cursor.fetchone()
        series_exists_in_db = existing_series is not None
        
        # Build the series folder path
        series_path = os.path.join(library_path, series_name)
        
        # Check whether the folder already exists
        directory_exists = os.path.exists(series_path)
        
        # If EVERYTHING already exists, return without doing anything
        if series_exists_in_db and directory_exists:
            conn.close()
            return jsonify({
                'success': True,
                'path': series_path,
                'message': _('La série existe déjà'),
                'series_id': existing_series['id'],
                'series_exists_in_db': True,
                'directory_exists': True,
                'exists': True
            })
        
        try:
            # Create the folder if it does not exist
            if not directory_exists:
                os.makedirs(series_path, exist_ok=True)
            
            # Add the series to the database if it does not exist
            if not series_exists_in_db:
                cursor.execute('''
                    INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, has_parts)
                    VALUES (?, ?, ?, 0, '[]', 0)
                ''', (library_id, series_name, series_path))
                series_id = cursor.lastrowid
            else:
                series_id = existing_series['id']
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'path': series_path,
                'message': _('Répertoire créé et série ajoutée : {series_path}', series_path=series_path),
                'series_id': series_id,
                'series_exists_in_db': series_exists_in_db,
                'directory_exists': directory_exists,
                'exists': False
            })
        
        except PermissionError:
            conn.close()
            return jsonify({
                'error': _('Permission refusée pour créer le répertoire : {series_path}', series_path=series_path)
            }), 403
        
        except OSError as e:
            conn.close()
            return jsonify({'error': _('Erreur lors de la création du répertoire : {error}', error=str(e))}), 500
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ========== AUTOMATIC IMPORT FUNCTIONS ==========

def load_library_import_config():
    """Loads the automatic import settings (missing defaults filled in)"""
    config = current_app.config['LIBRARY_IMPORT_CONFIG'].copy()
    config_file = current_app.config['LIBRARY_IMPORT_CONFIG_FILE']
    if os.path.exists(config_file):
        try:
            with open(config_file, 'r') as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                config.update(saved)
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"Configuration d'import illisible ({config_file}) : {e} — valeurs par défaut utilisées")
    return config


def save_library_import_config(config):
    """Saves the automatic import settings (atomic write)"""
    try:
        atomic_write_json(current_app.config['LIBRARY_IMPORT_CONFIG_FILE'], config, indent=4)
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de la sauvegarde de la configuration d'import: {e}")
        return False


def can_auto_assign(parsed, config):
    """Tells whether a file can be assigned automatically

    Args:
        parsed: Data parsed from the file name
        config: Import settings

    Returns:
        True if the file can be assigned automatically, False otherwise
    """
    if not config.get('auto_assign_enabled', True):
        return False
    
    # Check that the minimal information is available
    # We need at least the manga title and the volume number
    if not parsed.get('title') or parsed.get('volume') is None:
        return False
    
    return True


def find_auto_assign_destination(parsed, config):
    """Finds the automatic destination of a file

    Args:
        parsed: Data parsed from the file name
        config: Import settings

    Returns:
        Dictionary with the destination, or None
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        title = parsed.get('title', '').strip()
        
        # Look for an existing series with a similar title
        # Case-insensitive search, with some tolerance
        cursor.execute('''
            SELECT s.id, s.library_id, l.path, s.title
            FROM series s
            JOIN libraries l ON s.library_id = l.id
            WHERE LOWER(s.title) = LOWER(?)
            LIMIT 1
        ''', (title,))
        
        result = cursor.fetchone()
        conn.close()
        
        if result:
            series_id, library_id, library_path, series_title = result
            return {
                'series_id': series_id,
                'library_id': library_id,
                'library_path': library_path,
                'series_title': series_title,
                'is_new_series': False
            }
        
        # No existing series found, and automatic creation disabled
        return None
        
    except Exception as e:
        logger.exception(f"Erreur lors de la recherche de destination: {e}")
        return None


def execute_auto_import(files_to_import, import_base_path):
    """Runs the automatic import of the files.

    Returns:
        Tuple (success: bool, stats: dict)
    """
    try:
        return True, importer.run_import(files_to_import, import_base_path, 'auto_import')
    except Exception as e:
        logger.exception(f"Erreur lors de l'import automatique: {e}")
        import traceback
        traceback.print_exc()
        return False, {'operation_id': None, 'imported_count': 0, 'replaced_count': 0,
                       'skipped_count': 0, 'failed_count': 0}


# ========== ROUTES API D'IMPORT AUTOMATIQUE ==========

@library_bp.route('/api/import/config', methods=['GET', 'POST'])
@login_required
@admin_required
def import_config():
    """Gets or updates the automatic import settings"""
    from .scheduler import library_import_scheduler
    from blueprints.missing_monitor.scheduler import make_trigger

    if request.method == 'GET':
        return jsonify(load_library_import_config())

    data = request.get_json(silent=True) or {}
    config = load_library_import_config()

    for key in ('auto_import_enabled', 'auto_assign_enabled'):
        if key in data:
            config[key] = bool(data[key])
    if 'import_path' in data:
        import_path = str(data['import_path'] or '').strip()
        if import_path and not os.path.isdir(import_path):
            return jsonify({'error': _("Répertoire d'import inexistant : {import_path}", import_path=import_path)}), 400
        config['import_path'] = import_path
    if 'preferred_teams' in data:
        config['preferred_teams'] = clean_team_list(data['preferred_teams'])
    if 'upgrade_min_width' in data:
        try:
            width = int(data['upgrade_min_width'] or 0)
        except (TypeError, ValueError):
            width = -1
        if not 0 <= width <= 20000:
            return jsonify({'error': _('Largeur minimale invalide (0 à 20000 px)')}), 400
        config['upgrade_min_width'] = width
    if 'upgrade_preferred_team' in data:
        config['upgrade_preferred_team'] = bool(data['upgrade_preferred_team'])
    if 'auto_import_interval' in data:
        config['auto_import_interval'] = data['auto_import_interval']
    if 'auto_import_interval_unit' in data:
        config['auto_import_interval_unit'] = data['auto_import_interval_unit']

    try:
        make_trigger(config.get('auto_import_interval'), config.get('auto_import_interval_unit'))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    config['auto_import_interval'] = int(config['auto_import_interval'])

    if config['auto_import_enabled'] and not config.get('import_path'):
        return jsonify({'error': _("Indiquez un répertoire d'import pour activer l'import automatique")}), 400

    if not save_library_import_config(config):
        return jsonify({'error': _('Erreur lors de la sauvegarde')}), 500

    if config['auto_import_enabled']:
        library_import_scheduler.add_job(config['auto_import_interval'], config['auto_import_interval_unit'])
    else:
        library_import_scheduler.remove_job()

    return jsonify({'success': True, 'config': config})


# ========== IMPORT HISTORY API ROUTES ==========

@library_bp.route('/api/import/history', methods=['GET'])
@login_required
@admin_required
def import_history():
    """Gets the import history"""
    try:
        from .import_history import get_import_history
        
        limit = request.args.get('limit', 50, type=int)
        history = get_import_history(limit)
        
        return jsonify({'success': True, 'history': history})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@library_bp.route('/api/import/history/<operation_id>', methods=['GET'])
@login_required
@admin_required
def import_operation_details(operation_id):
    """Gets the details of an import operation"""
    try:
        from .import_history import get_operation_details
        
        details = get_operation_details(operation_id)
        
        if not details:
            return jsonify({'error': _('Opération non trouvée')}), 404
        
        return jsonify({'success': True, 'details': details})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@library_bp.route('/api/import/history/<operation_id>/undo', methods=['POST'])
@login_required
@admin_required
def undo_import_operation(operation_id):
    """Undoes an import operation (the files go back to their original location)"""
    from .import_history import undo_import_operation as do_undo
    try:
        with tasks.exclusive('import', _("Annulation d'import")):
            success, message, errors = do_undo(operation_id)
    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

    if success:
        return jsonify({'success': True, 'message': message, 'errors': errors})
    return jsonify({'error': message, 'errors': errors}), 400


# ========== DEEP SCAN ==========

@library_bp.route('/api/deep-scan/config', methods=['GET', 'POST'])
@login_required
@admin_required
def deep_scan_config():
    """Number of images measured per file (deep scan and import)"""
    config = load_library_import_config()
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        try:
            config['measure_pages'] = deep_scan.clean_pages(data.get('measure_pages'))
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        if not save_library_import_config(config):
            return jsonify({'success': False, 'error': _('Erreur lors de la sauvegarde')}), 500
    return jsonify({'success': True, 'measure_pages': config.get('measure_pages') or 5,
                    'max_pages': deep_scan.MAX_SAMPLE_PAGES})


@library_bp.route('/api/deep-scan/stats', methods=['GET'])
@login_required
@admin_required
def deep_scan_stats():
    return jsonify({'success': True, 'libraries': deep_scan.library_stats(current_app.config['DATABASE'])})


@library_bp.route('/api/deep-scan/report', methods=['GET'])
@login_required
@admin_required
def deep_scan_report():
    """Counts by format and files not measured (library_id: one library)"""
    library_id = request.args.get('library_id', type=int)
    return jsonify({'success': True,
                    **deep_scan.report(current_app.config['DATABASE'], library_id)})


@library_bp.route('/api/deep-scan/start', methods=['POST'])
@login_required
@admin_required
def deep_scan_start():
    """Starts the deep scan of one series (series_id), one library
    (library_id) or all of them. A series is measured again entirely."""
    data = request.get_json(silent=True) or {}
    library_id = data.get('library_id') or None
    series_id = data.get('series_id') or None
    force = bool(data.get('force'))
    label = _('Scan approfondi de toutes les bibliothèques')
    if series_id is not None:
        try:
            series_id = int(series_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'error': _('Série introuvable')}), 404
        conn = get_db_connection()
        row = conn.execute('SELECT title FROM series WHERE id = ?', (series_id,)).fetchone()
        conn.close()
        if not row:
            return jsonify({'success': False, 'error': _('Série introuvable')}), 404
        label = _('Scan approfondi de « {title} »', title=row[0])
        library_id = None
        force = bool(data.get('force', True))
    elif library_id is not None:
        try:
            library_id = int(library_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'error': _('Bibliothèque non trouvée')}), 404
        conn = get_db_connection()
        row = conn.execute('SELECT name FROM libraries WHERE id = ?', (library_id,)).fetchone()
        conn.close()
        if not row:
            return jsonify({'success': False, 'error': _('Bibliothèque non trouvée')}), 404
        label = _('Scan approfondi de la bibliothèque « {library_name} »', library_name=row[0])
    pages = load_library_import_config().get('measure_pages') or 5
    try:
        tasks.run_in_background('deep_scan', label, deep_scan.run_deep_scan,
                                current_app.config['DATABASE'], library_id, pages, force, series_id,
                                task_context={'library_id': library_id, 'series_id': series_id,
                                              'deep_scan': True})
    except tasks.TaskBusy as e:
        return busy_response(e)
    log_audit('USER', f'Scan approfondi lancé ({label})')
    return jsonify({'success': True, 'started': True}), 202


@library_bp.route('/api/deep-scan/cancel', methods=['POST'])
@login_required
@admin_required
def deep_scan_cancel():
    if not tasks.request_cancel('deep_scan'):
        return jsonify({'success': False, 'error': _('Aucun scan approfondi en cours')}), 409
    return jsonify({'success': True})


# ========== COMICINFO.XML ==========

@library_bp.route('/api/comicinfo/config', methods=['GET', 'POST'])
@login_required
@admin_required
def comicinfo_config():
    """Language written in the ComicInfo.xml files"""
    config = load_library_import_config()
    if request.method == 'POST':
        data = request.get_json(silent=True) or {}
        language = str(data.get('language') or '').strip().lower()
        if language and not re.fullmatch(r'[a-z]{2,3}(-[a-z0-9]{2,8})?', language):
            return jsonify({'success': False, 'error': _('Code de langue invalide (exemple : fr)')}), 400
        config['comicinfo_language'] = language
        if not save_library_import_config(config):
            return jsonify({'success': False, 'error': _('Erreur lors de la sauvegarde')}), 500
    return jsonify({'success': True, 'language': config.get('comicinfo_language') or ''})


@library_bp.route('/api/comicinfo/start', methods=['POST'])
@login_required
@admin_required
def comicinfo_start():
    """Writes ComicInfo.xml in the CBZ of a series (series_id), a library
    (library_id) or every library, as a background task"""
    data = request.get_json(silent=True) or {}
    series_id = data.get('series_id') or None
    library_id = data.get('library_id') or None
    conn = get_db_connection()
    try:
        if series_id:
            row = conn.execute('SELECT title, library_id FROM series WHERE id = ?', (int(series_id),)).fetchone()
            if not row:
                return jsonify({'success': False, 'error': _('Série introuvable')}), 404
            label = _('Métadonnées ComicInfo de « {title} »', title=row[0])
            context = {'series_id': int(series_id), 'library_id': row[1]}
        elif library_id:
            row = conn.execute('SELECT name FROM libraries WHERE id = ?', (int(library_id),)).fetchone()
            if not row:
                return jsonify({'success': False, 'error': _('Bibliothèque non trouvée')}), 404
            label = _('Métadonnées ComicInfo de la bibliothèque « {library_name} »', library_name=row[0])
            context = {'library_id': int(library_id)}
        else:
            label = _('Métadonnées ComicInfo de toutes les bibliothèques')
            context = {'library_id': None}
    except (TypeError, ValueError):
        return jsonify({'success': False, 'error': _('Requête invalide')}), 400
    finally:
        conn.close()
    language = load_library_import_config().get('comicinfo_language') or ''
    try:
        tasks.run_in_background('comicinfo', label, comicinfo.run_comicinfo,
                                current_app.config['DATABASE'],
                                context.get('library_id') if not series_id else None,
                                context.get('series_id'), language,
                                task_context={**context, 'comicinfo': True})
    except tasks.TaskBusy as e:
        return busy_response(e)
    log_audit('USER', f'Écriture des ComicInfo.xml lancée ({label})')
    return jsonify({'success': True, 'started': True}), 202


@library_bp.route('/api/comicinfo/cancel', methods=['POST'])
@login_required
@admin_required
def comicinfo_cancel():
    if not tasks.request_cancel('comicinfo'):
        return jsonify({'success': False, 'error': _('Aucune écriture de ComicInfo en cours')}), 409
    return jsonify({'success': True})


# ========== DUPLICATES IN A LIBRARY ==========

@library_bp.route('/api/library/<int:library_id>/duplicates')
@login_required
def library_duplicates(library_id):
    """Volumes present in several files, with the copy to keep suggested"""
    conn = database.connect(current_app.config['DATABASE'])
    try:
        cursor = conn.cursor()
        if not cursor.execute('SELECT 1 FROM libraries WHERE id = ?', (library_id,)).fetchone():
            return jsonify({'error': _('Bibliothèque introuvable')}), 404
        teams = load_library_import_config().get('preferred_teams') or []
        groups = quality.find_duplicates(cursor, library_id, teams)
    finally:
        conn.close()
    for group in groups:
        for item in group['files']:
            item.pop('filepath', None)  # server paths stay on the server
    return jsonify({'groups': groups, 'import_path_set': bool(load_library_import_config().get('import_path'))})


@library_bp.route('/api/library/<int:library_id>/duplicate-series')
@login_required
def library_duplicate_series(library_id):
    """Series present several times under different names (same MangaBaka series)"""
    conn = database.connect(current_app.config['DATABASE'])
    try:
        cursor = conn.cursor()
        if not cursor.execute('SELECT 1 FROM libraries WHERE id = ?', (library_id,)).fetchone():
            return jsonify({'error': _('Bibliothèque introuvable')}), 404
        result = quality.find_duplicate_series(cursor, library_id)
    finally:
        conn.close()
    import_path = load_library_import_config().get('import_path')
    return jsonify({**result, 'import_path_set': bool(import_path)})


def _duplicate_series_ids(cursor, library_id, values):
    """Series ids sent by the client: at least two series of one group of
    duplicates. Returns None otherwise."""
    if not isinstance(values, list) or not 2 <= len(values) <= 100:
        return None
    try:
        ids = [int(value) for value in values]
    except (TypeError, ValueError):
        return None
    groups = quality.find_duplicate_series(cursor, library_id)['groups']
    known = any(set(ids) <= {s['id'] for s in group['series']} for group in groups)
    return ids if known and len(set(ids)) == len(ids) else None


@library_bp.route('/api/library/<int:library_id>/duplicate-series/ignore', methods=['POST'])
@login_required
@admin_required
def ignore_duplicate_series(library_id):
    """Says that series are not duplicates ({series: [ids]}), or with
    {ignored: false} brings the group back"""
    data = request.get_json(silent=True) or {}
    conn = database.connect(current_app.config['DATABASE'])
    try:
        ids = _duplicate_series_ids(conn.cursor(), library_id, data.get('series'))
        if not ids:
            return jsonify({'error': _('Ces séries ne sont plus en double : rechargez la liste')}), 400
        pairs = list(combinations(sorted(ids), 2))
        if data.get('ignored', True):
            conn.executemany('INSERT OR IGNORE INTO series_not_duplicates (series_a, series_b) VALUES (?, ?)', pairs)
        else:
            conn.executemany('DELETE FROM series_not_duplicates WHERE series_a = ? AND series_b = ?', pairs)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@library_bp.route('/api/library/<int:library_id>/duplicate-series/merge', methods=['POST'])
@login_required
@admin_required
def merge_duplicate_series(library_id):
    """Merges series of a group into the one kept ({keep: id, series: [ids]}).
    With {preview: true}, only returns what would be done."""
    data = request.get_json(silent=True) or {}
    config = load_library_import_config()
    import_path = config.get('import_path')
    teams = config.get('preferred_teams') or []
    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': _("Indiquez d'abord un répertoire d'import (page Import) : les fichiers retirés vont dans son dossier _old_files")}), 400
    conn = database.connect(current_app.config['DATABASE'])
    try:
        cursor = conn.cursor()
        ids = _duplicate_series_ids(cursor, library_id, data.get('series'))
        if not ids:
            return jsonify({'error': _('Ces séries ne sont plus en double : rechargez la liste')}), 400
        keep = data.get('keep')
        if keep not in ids:
            return jsonify({'error': _('Requête invalide')}), 400
        sources = [series_id for series_id in ids if series_id != keep]
        try:
            plan = series_merge.plan_merge(cursor, keep, sources, teams)
        except series_merge.MergeError as e:
            return jsonify({'error': str(e)}), 400
    finally:
        conn.close()
    if data.get('preview'):
        return jsonify(series_merge.public_plan(plan))

    title = plan['target']['title']
    try:
        tasks.run_in_background('series_merge', _('Fusion de séries dans « {title} »', title=title),
                                series_merge.run_merge, current_app.config['DATABASE'], keep, sources, teams,
                                os.path.join(import_path, importer.OLD_FILES_DIR),
                                task_context={'library_id': library_id, 'series_id': keep})
    except tasks.TaskBusy as e:
        return busy_response(e)
    names = ', '.join(f"« {s['title']} »" for s in plan['sources'])
    log_audit('USER', f"Fusion de séries : {names} dans « {title} »")
    return jsonify({'success': True, 'started': True}), 202


@library_bp.route('/api/library/<int:library_id>/duplicates/resolve', methods=['POST'])
@login_required
@admin_required
def resolve_library_duplicates(library_id):
    """Keeps the chosen copies ({keep: [volume ids]}); the other copies of
    the same volumes go to the _old_files folder of the import folder"""
    data = request.get_json(silent=True) or {}
    keep = data.get('keep')
    if not isinstance(keep, list) or not keep or len(keep) > 10000:
        return jsonify({'error': _('Requête invalide')}), 400
    try:
        keep_ids = [int(value) for value in keep]
    except (TypeError, ValueError):
        return jsonify({'error': _('Requête invalide')}), 400
    import_path = load_library_import_config().get('import_path')
    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': _("Indiquez d'abord un répertoire d'import (page Import) : les fichiers retirés vont dans son dossier _old_files")}), 400

    conn = database.connect(current_app.config['DATABASE'])
    try:
        placeholders = ','.join('?' * len(keep_ids))
        allowed = {row[0] for row in conn.execute(f'''
            SELECT v.id FROM volumes v JOIN series s ON s.id = v.series_id
            WHERE s.library_id = ? AND v.id IN ({placeholders})''', (library_id, *keep_ids))}
    finally:
        conn.close()
    if len(allowed) != len(set(keep_ids)):
        return jsonify({'error': _('Volume introuvable dans cette bibliothèque')}), 404

    result = quality.remove_duplicates(current_app.config['DATABASE'], keep_ids,
                                       os.path.join(import_path, importer.OLD_FILES_DIR))
    moved = result['moved']
    for source, target in moved:
        logger.info(f"Doublon retiré : {source} → {target}")
    if moved:
        log_audit('USER', f'Doublons retirés de la bibliothèque {library_id} : {len(moved)} fichier(s)')
    return jsonify({'success': not result['errors'], 'moved': len(moved), 'errors': result['errors'],
                    'folder': os.path.join(import_path, importer.OLD_FILES_DIR)})
