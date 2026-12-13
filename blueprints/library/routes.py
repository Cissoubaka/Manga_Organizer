"""
Routes pour la gestion des bibliothèques
"""
from flask import render_template, request, jsonify, current_app
from flask_login import login_required
from auth import admin_required, admin_required_for
from . import library_bp
from .scanner import LibraryScanner
from . import importer
from paths import atomic_write_json
from security_utils import is_within, is_safe_component
import sqlite3
import database
import json
import os
import shutil

import tasks
from blueprints.mangabaka.client import NOT_FOUND_RETRY_DAYS
import logging

logger = logging.getLogger(__name__)


def busy_response(error):
    """Réponse 409 quand une autre tâche lourde est en cours"""
    return jsonify({'success': False, 'busy': True, 'error': str(error),
                    'task': tasks.status()}), 409


def get_db_connection():
    """Retourne une connexion à la base de données"""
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
    """Page d'accueil - Liste des bibliothèques"""
    return render_template('index.html')


@library_bp.route('/library/<int:library_id>')
@login_required
def library_detail(library_id):
    """Détails d'une bibliothèque"""
    return render_template('library.html', library_id=library_id)


@library_bp.route('/import')
@login_required
@admin_required
def import_page():
    """Page d'import de mangas"""
    return render_template('import.html')


@library_bp.route('/transfer')
@login_required
@admin_required
def transfer_page():
    """Page de transfert de séries entre bibliothèques"""
    return render_template('transfer.html')


@library_bp.route('/missing-monitor')
@login_required
def missing_monitor_page():
    """Page de surveillance des volumes manquants"""
    return render_template('missing-monitor.html')


# ========== API ==========

@library_bp.route('/api/libraries', methods=['GET', 'POST'])
@login_required
@admin_required_for('POST')
def libraries():
    """Liste ou crée des bibliothèques"""
    
    if request.method == 'GET':
        # Lister toutes les bibliothèques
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
        # Créer une nouvelle bibliothèque
        data = request.get_json()
        name = data.get('name')
        path = data.get('path')
        description = data.get('description', '')
        
        if not name or not path:
            return jsonify({'success': False, 'error': 'Nom et chemin requis'}), 400
        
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
            return jsonify({'success': False, 'error': 'Une bibliothèque avec ce nom existe déjà'}), 400
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500


@library_bp.route('/api/libraries/<int:library_id>', methods=['GET', 'DELETE'])
@login_required
@admin_required_for('DELETE')
def library_operations(library_id):
    """Récupère ou supprime une bibliothèque"""
    
    if request.method == 'GET':
        # Détails de la bibliothèque
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT * FROM libraries WHERE id = ?', (library_id,))
        library = cursor.fetchone()
        
        if not library:
            conn.close()
            return jsonify({'error': 'Bibliothèque non trouvée'}), 404
        
        # Récupérer les séries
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
    """Tâche de fond : scan d'une bibliothèque (résultat lu via /api/tasks/status)"""
    scanner = LibraryScanner(db_path)
    return {'series_count': scanner.scan_directory(library_id, library_path)}


@library_bp.route('/api/scan/<int:library_id>', methods=['POST'])
@login_required
def scan_library(library_id):
    """Lance le scan d'une bibliothèque en tâche de fond (202).

    Suivi et résultat ({'series_count': n}) via GET /api/tasks/status.
    """
    try:
        conn = get_db_connection()
        result = conn.execute('SELECT name, path FROM libraries WHERE id = ?', (library_id,)).fetchone()
        conn.close()

        if not result:
            return jsonify({'success': False, 'error': 'Bibliothèque non trouvée'}), 404

        library_name = result['name']
        library_path = result['path']

        if not os.path.isdir(library_path):
            return jsonify({
                'success': False,
                'error': f'Le dossier de la bibliothèque "{library_name}" n\'existe pas ou n\'est pas accessible.\nChemin: {library_path}'
            }), 400

        tasks.run_in_background('scan', f'Scan de la bibliothèque « {library_name} »',
                                _scan_library_task, current_app.config['DATABASE'],
                                library_id, library_path,
                                task_context={'library_id': library_id})
        return jsonify({'success': True, 'started': True}), 202

    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        logger.exception(f"Erreur lors du lancement du scan de la bibliothèque {library_id}: {e}")
        return jsonify({'success': False, 'error': f'Erreur lors du scan: {e}'}), 500


@library_bp.route('/api/scan/series/<int:series_id>', methods=['POST'])
@login_required
def scan_series(series_id):
    """Scanne une seule série (met à jour ses volumes)"""
    
    try:
        with tasks.exclusive('scan', f'Scan de la série #{series_id}'):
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
            'error': f'Erreur lors du scan: {error_msg}'
        }), 500


@library_bp.route('/api/library/<int:library_id>/enrich', methods=['POST'])
@login_required
def enrich_library(library_id):
    """Enrichit toutes les séries sans infos MangaBaka d'une bibliothèque.

    Les séries introuvables lors d'un passage de moins de NOT_FOUND_RETRY_DAYS
    jours sont ignorées (inutile de les rechercher à chaque fois), sauf avec
    le body {"retry_not_found": true}.
    """
    try:
        retry_not_found = bool((request.get_json(silent=True) or {}).get('retry_not_found'))
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Séries sans infos MangaBaka, en distinguant les introuvables récentes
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
                'message': 'Aucune série à enrichir',
                'enriched_count': 0,
                'skipped_not_found': skipped,
            })
        
        from blueprints.mangabaka.client import enrich_many

        # ~2 s par série (limite de l'API MangaBaka) : tâche de fond, suivie
        # via GET /api/tasks/status, plutôt qu'une requête HTTP de plusieurs minutes
        tasks.run_in_background(
            'enrich', f'Enrichissement MangaBaka ({len(series_list)} séries)',
            enrich_many, current_app.config['DATABASE'],
            [(row['id'], row['title']) for row in series_list],
            task_context={'library_id': library_id}
        )

        return jsonify({
            'success': True,
            'started': True,
            'total': len(series_list),
            'skipped_not_found': skipped,
            'message': f'Enrichissement lancé pour {len(series_list)} séries'
        }), 202

    except tasks.TaskBusy as e:
        return busy_response(e)
    except Exception as e:
        error_msg = str(e)
        logger.exception(f"Erreur enrichissement bibliothèque {library_id}: {error_msg}")
        return jsonify({
            'success': False,
            'error': f'Erreur lors de l\'enrichissement: {error_msg}'
        }), 500


@library_bp.route('/api/series/<int:series_id>/volumes', methods=['GET'])
@login_required
def get_series_volumes(series_id):
    """Récupère tous les volumes d'une série"""
    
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

@library_bp.route('/api/library/<int:library_id>/series')
@login_required
def get_library_series(library_id):
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Récupérer toutes les séries avec les données MangaBaka
        cursor.execute('''
            SELECT id, title, path, total_volumes, missing_volumes, has_parts, last_scanned,
                   mangabaka_status, mangabaka_total_volumes, mangabaka_url, mangabaka_cover_path,
                   mangabaka_not_found_at >= datetime('now', ?)
            FROM series
            WHERE library_id = ?
            ORDER BY title
        ''', (f'-{NOT_FOUND_RETRY_DAYS} days', library_id))

        series_list = []
        for row in cursor.fetchall():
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
                # Introuvable lors d'un enrichissement récent (non retentée en lot)
                'mangabaka_not_found': bool(row[11]),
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

        # Récupérer les infos de la série avec les données MangaBaka
        cursor.execute('''
            SELECT s.id, s.title, s.path, s.total_volumes, s.missing_volumes, s.has_parts,
                   l.id, l.name,
                   s.mangabaka_url, s.mangabaka_cover_path, s.mangabaka_total_volumes, s.mangabaka_id,
                   s.mangabaka_editor, s.mangabaka_status, s.mangabaka_mangaka,
                   s.mangabaka_year_start, s.mangabaka_year_end, s.mangabaka_updated_at, s.is_oneshot
            FROM series s
            JOIN libraries l ON s.library_id = l.id
            WHERE s.id = ?
        ''', (series_id,))

        series_row = cursor.fetchone()

        if not series_row:
            return jsonify({'error': 'Série introuvable'}), 404

        missing_volumes = json.loads(series_row[4]) if series_row[4] else []

        # Récupérer tous les volumes
        cursor.execute('''
            SELECT id, part_number, part_name, volume_number, filename, filepath,
                   author, year, resolution, file_size, page_count, format
            FROM volumes
            WHERE series_id = ?
            ORDER BY part_number, volume_number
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
                'format': vol[11]
            })

        conn.close()

        # Même liste que la Surveillance : trous + volumes annoncés par
        # MangaBaka après le dernier volume possédé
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
                'updated_at': series_row[17]
            },
            'volumes': volumes
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@library_bp.route('/api/series/<int:series_id>/toggle-oneshot', methods=['POST'])
@login_required
def toggle_series_oneshot(series_id):
    """Bascule le statut one-shot d'une série"""
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Récupérer le statut actuel
        cursor.execute('SELECT is_oneshot FROM series WHERE id = ?', (series_id,))
        result = cursor.fetchone()
        
        if not result:
            conn.close()
            return jsonify({'error': 'Série introuvable'}), 404

        current_oneshot = result[0] or 0
        new_oneshot = 1 - current_oneshot  # Basculer entre 0 et 1

        # Si on marque comme one-shot, vider les volumes manquants et les numéros de volume
        if new_oneshot == 1:
            cursor.execute(
                'UPDATE series SET is_oneshot = ?, missing_volumes = ? WHERE id = ?', 
                (new_oneshot, None, series_id)
            )
            # Vider aussi les numéros de volume pour les volumes existants
            cursor.execute('UPDATE volumes SET volume_number = NULL WHERE series_id = ?', (series_id,))
        else:
            # Si on démarque le one-shot, juste mettre à jour le statut
            cursor.execute('UPDATE series SET is_oneshot = ? WHERE id = ?', (new_oneshot, series_id))
        
        conn.commit()
        conn.close()

        return jsonify({
            'success': True,
            'is_oneshot': bool(new_oneshot),
            'message': 'One-shot marqué' if new_oneshot else 'One-shot démarqué'
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500

@library_bp.route('/api/library/<int:library_id>/stats')
@login_required
def get_library_stats_route(library_id):
    """Récupère les statistiques détaillées d'une bibliothèque"""
    try:
        conn = database.connect(current_app.config['DATABASE'])
        cursor = conn.cursor()

        # Nombre total de séries
        cursor.execute('''
            SELECT COUNT(*) FROM series WHERE library_id = ?
        ''', (library_id,))
        total_series = cursor.fetchone()[0]

        # Nombre total de volumes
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

        # Moyenne de pages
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
    """Scanne un répertoire pour trouver les fichiers à importer"""
    data = request.get_json(silent=True) or {}
    import_path = data.get('path', '')

    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': 'Chemin invalide ou inexistant'}), 400

    try:
        files_found = importer.list_import_files(import_path)
        return jsonify({'success': True, 'files': files_found, 'count': len(files_found)})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@library_bp.route('/api/import/execute', methods=['POST'])
@login_required
@admin_required
def execute_import():
    """Exécute l'import des fichiers (une seule tâche lourde à la fois)"""
    try:
        with tasks.exclusive('import', 'Import de fichiers'):
            return _execute_import_unlocked()
    except tasks.TaskBusy as e:
        return busy_response(e)


@library_bp.route('/api/tasks/status', methods=['GET'])
@login_required
def task_status():
    """État de la tâche lourde en cours (ou de la dernière terminée)"""
    return jsonify(tasks.status())


def _execute_import_unlocked():
    """Exécute l'import des fichiers vers leurs destinations"""
    data = request.get_json(silent=True) or {}
    files_to_import = data.get('files') or []
    import_base_path = data.get('import_path', '')

    if not isinstance(files_to_import, list) or not files_to_import:
        return jsonify({'error': 'Aucun fichier à importer'}), 400

    try:
        stats = importer.run_import(files_to_import, import_base_path, 'manual_import')
    except importer.ImportFailure as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

    return jsonify({'success': True, **stats})


# ========== ROUTES DE TRANSFERT DE SÉRIES ==========

@library_bp.route('/api/transfer/series/<int:library_id>', methods=['GET'])
@login_required
@admin_required
def get_transfer_series(library_id):
    """Récupère les séries d'une bibliothèque pour le transfert"""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('SELECT id, name FROM libraries WHERE id = ?', (library_id,))
    library = cursor.fetchone()
    
    if not library:
        conn.close()
        return jsonify({'error': 'Bibliothèque non trouvée'}), 404
    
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
        # Parsage des tags (JSON array stocké en texte)
        tags = []
        if row['tags']:
            try:
                tags = json.loads(row['tags'])
            except (json.JSONDecodeError, TypeError):
                tags = []
        
        # Parsage du missing_volumes (JSON array)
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
    """Transfère une série d'une bibliothèque à une autre (fichiers + BD)"""
    data = request.get_json(silent=True) or {}
    try:
        series_id = int(data.get('series_id'))
        from_library_id = int(data.get('from_library_id'))
        to_library_id = int(data.get('to_library_id'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Paramètres manquants ou invalides'}), 400

    if from_library_id == to_library_id:
        return jsonify({'error': 'Les bibliothèques doivent être différentes'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute('SELECT id, library_id, title, path FROM series WHERE id = ?', (series_id,))
        series = cursor.fetchone()
        if not series:
            return jsonify({'error': 'Série non trouvée'}), 404
        if series['library_id'] != from_library_id:
            return jsonify({'error': "La série n'appartient pas à cette bibliothèque"}), 400

        cursor.execute('SELECT id, path FROM libraries WHERE id IN (?, ?)', (from_library_id, to_library_id))
        libraries = {lib['id']: lib['path'] for lib in cursor.fetchall()}
        if len(libraries) != 2:
            return jsonify({'error': "Une ou plusieurs bibliothèques n'existent pas"}), 404

        from_lib_path = libraries[from_library_id]
        to_lib_path = libraries[to_library_id]
        if not is_safe_component(series['title']):
            return jsonify({'error': 'Nom de série invalide'}), 400

        old_series_path = series['path'] or os.path.join(from_lib_path, series['title'])
        old_series_path = os.path.normpath(old_series_path)
        new_series_path = os.path.normpath(os.path.join(to_lib_path, series['title']))

        if not is_within(old_series_path, from_lib_path) or old_series_path == os.path.normpath(from_lib_path):
            return jsonify({'error': "Le dossier de la série n'est pas dans sa bibliothèque"}), 400
        if not os.path.isdir(old_series_path):
            return jsonify({'error': f"Le dossier de la série n'existe pas: {old_series_path}"}), 400
        if not os.path.isdir(to_lib_path):
            return jsonify({'error': f"Le dossier de la bibliothèque destination n'existe pas: {to_lib_path}"}), 400
        if os.path.exists(new_series_path):
            return jsonify({'error': 'Une série avec ce nom existe déjà dans la destination'}), 400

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
            # La base n'a pas suivi : remettre les fichiers où la base les attend
            conn.rollback()
            shutil.move(new_series_path, old_series_path)
            raise

        return jsonify({
            'success': True,
            'message': f'Série transférée avec succès vers la bibliothèque {to_library_id}',
            'new_path': new_series_path
        })

    except Exception as e:
        logger.exception(f"Erreur transfert série: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Erreur lors du transfert : {e}'}), 500
    finally:
        conn.close()


@library_bp.route('/api/series/<int:series_id>/tags', methods=['GET', 'PUT'])
@login_required
def manage_series_tags(series_id):
    """Récupère ou met à jour les tags d'une série"""
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    if request.method == 'GET':
        # Récupérer les tags
        cursor.execute('SELECT tags FROM series WHERE id = ?', (series_id,))
        result = cursor.fetchone()
        conn.close()
        
        if not result:
            return jsonify({'error': 'Série non trouvée'}), 404
        
        tags = []
        if result['tags']:
            try:
                tags = json.loads(result['tags'])
            except (json.JSONDecodeError, TypeError):
                tags = []
        
        return jsonify({'tags': tags})
    
    elif request.method == 'PUT':
        # Mettre à jour les tags
        data = request.get_json()
        tags = data.get('tags', [])
        
        # Valider que c'est une liste de strings
        if not isinstance(tags, list):
            conn.close()
            return jsonify({'error': 'Les tags doivent être une liste'}), 400
        
        tags_list = [str(tag).strip() for tag in tags if tag]
        
        try:
            # Mettre à jour les tags comme JSON
            cursor.execute(
                'UPDATE series SET tags = ? WHERE id = ?',
                (json.dumps(tags_list), series_id)
            )
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'tags': tags_list,
                'message': 'Tags mis à jour avec succès'
            })
        
        except Exception as e:
            conn.close()
            return jsonify({'error': str(e)}), 500

def _allowed_cleanup_roots():
    """Répertoires où le nettoyage est permis : import configuré et bibliothèques"""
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
    """Nettoie les répertoires vides du répertoire d'import"""
    data = request.get_json(silent=True) or {}
    import_path = data.get('path', '')

    if not import_path or not os.path.isdir(import_path):
        return jsonify({'error': 'Chemin invalide ou inexistant'}), 400

    if not any(is_within(import_path, root) for root in _allowed_cleanup_roots()):
        return jsonify({'error': "Nettoyage limité au répertoire d'import configuré "
                                 "et aux bibliothèques"}), 403

    try:
        cleaned_count = importer.cleanup_empty_directories(import_path)
        return jsonify({'success': True, 'cleaned_directories': cleaned_count})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ========== RENOMMAGE DE FICHIERS ==========

def _rename_plan(series_id, pattern):
    """(série, plan) pour le renommage, ou (None, (réponse d'erreur, code))"""
    from rename_handler import RenamePattern, build_rename_plan

    if not pattern or not pattern.strip():
        return None, ({'error': 'Pattern vide'}, 400)
    is_valid, error = RenamePattern(pattern).validate()
    if not is_valid:
        return None, ({'error': error}, 400)

    conn = get_db_connection()
    try:
        series = conn.execute('SELECT id, title, path FROM series WHERE id = ?', (series_id,)).fetchone()
        if not series:
            return None, ({'error': 'Série introuvable'}, 404)
        rows = conn.execute('''
            SELECT filename, filepath, volume_number, part_number
            FROM volumes WHERE series_id = ?
            ORDER BY part_number, volume_number, filename
        ''', (series_id,)).fetchall()
    finally:
        conn.close()

    series_path = os.path.normpath(series['path']) if series['path'] else None
    # Seuls les fichiers directement dans le dossier de la série sont renommables
    volumes = [{
        'filename': row['filename'],
        'volume_number': row['volume_number'],
        'part_number': row['part_number'],
        'series_title': series['title'],
    } for row in rows
        if row['filename'] and series_path
        and os.path.dirname(os.path.normpath(row['filepath'] or '')) == series_path]

    if not volumes:
        return None, ({'error': 'Aucun volume trouvé'}, 404)
    return series, build_rename_plan(pattern, volumes)


@library_bp.route('/api/series/<int:series_id>/rename/preview', methods=['POST'])
@login_required
def preview_rename(series_id):
    """Génère un aperçu du renommage avant de l'effectuer"""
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
    """Effectue le renommage : exactement le plan montré par l'aperçu"""
    from rename_handler import FileRenamer

    data = request.get_json(silent=True) or {}
    try:
        series, plan = _rename_plan(series_id, data.get('pattern', ''))
        if series is None:
            body, code = plan
            return jsonify(body), code

        # Le client peut restreindre la liste (noms d'origine), jamais l'élargir
        requested = data.get('files')
        if isinstance(requested, list) and requested:
            wanted = {str(name) for name in requested}
            plan = [item for item in plan if item['old_name'] in wanted]

        if not series['path'] or not os.path.isdir(series['path']):
            return jsonify({'error': f"Le dossier de la série n'existe pas: {series['path']}"}), 400

        results = FileRenamer.execute_plan(series['path'], plan)
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

    # Remettre la base en accord avec les nouveaux noms
    try:
        LibraryScanner().scan_single_series(series_id)
    except Exception as e:
        logger.exception(f"Erreur lors du re-scan: {e}")

    return jsonify({'success': True, 'results': results})


@library_bp.route('/api/libraries/<int:library_id>/create-series', methods=['POST'])
@login_required
@admin_required
def create_series_directory(library_id):
    """Crée un répertoire pour une nouvelle série dans une bibliothèque"""
    try:
        data = request.get_json()
        series_name = data.get('series_name', '').strip()
        
        if not series_name:
            return jsonify({'error': 'Le nom de la série est requis'}), 400
        
        # 🔐 Le nom devient un nom de dossier : interdire les séparateurs de chemin
        if '/' in series_name or '\\' in series_name or series_name in ('.', '..'):
            return jsonify({'error': 'Le nom de la série ne peut pas contenir / ou \\'}), 400
        
        # Récupérer les infos de la bibliothèque
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute('SELECT path FROM libraries WHERE id = ?', (library_id,))
        library = cursor.fetchone()
        
        if not library:
            conn.close()
            return jsonify({'error': 'Bibliothèque non trouvée'}), 404
        
        library_path = library['path']
        
        # Vérifier si la série existe déjà dans la base de données
        cursor.execute('''
            SELECT id FROM series WHERE library_id = ? AND title = ?
        ''', (library_id, series_name))
        existing_series = cursor.fetchone()
        series_exists_in_db = existing_series is not None
        
        # Construire le chemin du répertoire de la série
        series_path = os.path.join(library_path, series_name)
        
        # Vérifier si le répertoire existe déjà
        directory_exists = os.path.exists(series_path)
        
        # Si TOUT existe déjà, retourner sans rien faire
        if series_exists_in_db and directory_exists:
            conn.close()
            return jsonify({
                'success': True,
                'path': series_path,
                'message': 'La série existe déjà',
                'series_id': existing_series['id'],
                'series_exists_in_db': True,
                'directory_exists': True,
                'exists': True
            })
        
        try:
            # Créer le répertoire s'il n'existe pas
            if not directory_exists:
                os.makedirs(series_path, exist_ok=True)
            
            # Ajouter la série à la base de données si elle n'existe pas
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
                'message': f'Répertoire créé et série ajoutée : {series_path}',
                'series_id': series_id,
                'series_exists_in_db': series_exists_in_db,
                'directory_exists': directory_exists,
                'exists': False
            })
        
        except PermissionError:
            conn.close()
            return jsonify({
                'error': f'Permission refusée pour créer le répertoire : {series_path}'
            }), 403
        
        except OSError as e:
            conn.close()
            return jsonify({'error': f'Erreur lors de la création du répertoire : {str(e)}'}), 500
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


# ========== FONCTIONS D'IMPORT AUTOMATIQUE ==========

def load_library_import_config():
    """Charge la configuration d'import automatique (valeurs par défaut complétées)"""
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
    """Sauvegarde la configuration d'import automatique (écriture atomique)"""
    try:
        atomic_write_json(current_app.config['LIBRARY_IMPORT_CONFIG_FILE'], config, indent=4)
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de la sauvegarde de la configuration d'import: {e}")
        return False


def can_auto_assign(parsed, config):
    """Détermine si un fichier peut être auto-assigné
    
    Args:
        parsed: Dictionnaire de données parsées du nom de fichier
        config: Configuration d'import
        
    Returns:
        True si le fichier peut être auto-assigné, False sinon
    """
    if not config.get('auto_assign_enabled', True):
        return False
    
    # Vérifier que les informations minimales sont disponibles
    # On doit avoir au moins le titre du manga et le numéro de volume
    if not parsed.get('title') or parsed.get('volume') is None:
        return False
    
    return True


def find_auto_assign_destination(parsed, config):
    """Trouve la destination automatique pour un fichier
    
    Args:
        parsed: Dictionnaire de données parsées du nom de fichier
        config: Configuration d'import
        
    Returns:
        Dictionnaire avec destination ou None
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        title = parsed.get('title', '').strip()
        
        # Rechercher une série existante avec un titre similaire
        # Faire une recherche case-insensitive et avec tolérance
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
        
        # Pas de série existante encontrée, et création auto désactivée
        return None
        
    except Exception as e:
        logger.exception(f"Erreur lors de la recherche de destination: {e}")
        return None


def execute_auto_import(files_to_import, import_base_path):
    """Exécute l'import automatique des fichiers.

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
    """Récupère ou met à jour la configuration d'import automatique"""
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
            return jsonify({'error': f"Répertoire d'import inexistant : {import_path}"}), 400
        config['import_path'] = import_path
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
        return jsonify({'error': "Indiquez un répertoire d'import pour activer l'import automatique"}), 400

    if not save_library_import_config(config):
        return jsonify({'error': 'Erreur lors de la sauvegarde'}), 500

    if config['auto_import_enabled']:
        library_import_scheduler.add_job(config['auto_import_interval'], config['auto_import_interval_unit'])
    else:
        library_import_scheduler.remove_job()

    return jsonify({'success': True, 'config': config})


# ========== ROUTES API D'HISTORIQUE D'IMPORT ==========

@library_bp.route('/api/import/history', methods=['GET'])
@login_required
@admin_required
def import_history():
    """Récupère l'historique des imports"""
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
    """Récupère les détails d'une opération d'import"""
    try:
        from .import_history import get_operation_details
        
        details = get_operation_details(operation_id)
        
        if not details:
            return jsonify({'error': 'Opération non trouvée'}), 404
        
        return jsonify({'success': True, 'details': details})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@library_bp.route('/api/import/history/<operation_id>/undo', methods=['POST'])
@login_required
@admin_required
def undo_import_operation(operation_id):
    """Annule une opération d'import (les fichiers retournent à leur place d'origine)"""
    from .import_history import undo_import_operation as do_undo
    try:
        with tasks.exclusive('import', "Annulation d'import"):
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
