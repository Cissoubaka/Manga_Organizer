"""
Routes pour l'intégration MangaBaka (métadonnées des séries)
"""
import logging
import re
import sqlite3
import database

from flask import request, jsonify, current_app
from flask_login import login_required

from . import mangabaka_bp
import tasks
from .client import (MangaBakaClient, MangaBakaError, enrich_many, refresh_ongoing,
                     series_to_refresh, enrich_series as enrich_series_in_db)

logger = logging.getLogger(__name__)


def get_db_connection():
    conn = database.connect(current_app.config['DATABASE'], timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_id(value):
    """Accepte un id numérique ou une URL https://mangabaka.org/manga/<id>/..."""
    value = str(value).strip()
    if value.isdigit():
        return int(value)
    match = re.search(r'mangabaka\.(?:org|dev)/(?:manga|series)/(\d+)', value)
    return int(match.group(1)) if match else None


def _public(info):
    """Retire les champs internes avant envoi au navigateur"""
    return {k: v for k, v in info.items() if k != 'all_titles'} if info else info


def _resolve(client, search_by, value):
    if search_by in ('id', 'url'):
        mb_id = _parse_id(value)
        if mb_id is None:
            raise ValueError('Identifiant ou URL MangaBaka invalide')
        return client.get_series(mb_id)
    return client.search_best_match(value, exact=False)


def _series_payload(series_id):
    conn = get_db_connection()
    row = conn.execute('''
        SELECT mangabaka_id, mangabaka_url, mangabaka_cover_path, mangabaka_total_volumes,
               mangabaka_editor, mangabaka_status, mangabaka_mangaka,
               mangabaka_year_start, mangabaka_year_end, mangabaka_updated_at
        FROM series WHERE id = ?
    ''', (series_id,)).fetchone()
    conn.close()
    if not row:
        return None
    return {
        'id': row['mangabaka_id'],
        'url': row['mangabaka_url'],
        'cover_path': row['mangabaka_cover_path'],
        'total_volumes': row['mangabaka_total_volumes'],
        'editor': row['mangabaka_editor'],
        'status': row['mangabaka_status'],
        'mangaka': row['mangabaka_mangaka'],
        'year_start': row['mangabaka_year_start'],
        'year_end': row['mangabaka_year_end'],
        'updated_at': row['mangabaka_updated_at'],
    }


@mangabaka_bp.route('/search', methods=['GET'])
@login_required
def search():
    """Recherche une série sur MangaBaka. Query: ?q=titre"""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({'success': False, 'error': 'Paramètre q requis'}), 400
    try:
        results = MangaBakaClient().search(query)
        return jsonify({'success': True, 'query': query, 'results': [_public(r) for r in results]})
    except (MangaBakaError, Exception) as e:
        logger.error(f"Erreur recherche MangaBaka: {e}")
        return jsonify({'success': False, 'error': 'Recherche MangaBaka impossible'}), 502


@mangabaka_bp.route('/info', methods=['GET'])
@login_required
def info():
    """Infos d'une série. Query: ?id=<id MangaBaka> | ?url=<url> | ?title=<titre>"""
    value = request.args.get('id') or request.args.get('url')
    title = request.args.get('title', '').strip()
    if not value and not title:
        return jsonify({'success': False, 'error': 'Paramètre id, url ou title requis'}), 400
    try:
        client = MangaBakaClient()
        result = _resolve(client, 'id' if value else 'title', value or title)
        if not result:
            return jsonify({'success': False, 'error': 'Série introuvable sur MangaBaka'}), 404
        return jsonify({'success': True, 'info': _public(result)})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        logger.error(f"Erreur infos MangaBaka: {e}")
        return jsonify({'success': False, 'error': 'Requête MangaBaka impossible'}), 502


@mangabaka_bp.route('/search-results/<int:series_id>', methods=['GET'])
@login_required
def search_results_for_series(series_id):
    """Résultats de recherche pour une série de la bibliothèque (?title= pour surcharger)"""
    conn = get_db_connection()
    series = conn.execute('SELECT title FROM series WHERE id = ?', (series_id,)).fetchone()
    conn.close()
    if not series:
        return jsonify({'success': False, 'error': 'Série non trouvée'}), 404

    search_title = request.args.get('title', '').strip() or series['title']
    try:
        results = MangaBakaClient().search(search_title)
    except Exception as e:
        logger.error(f"Erreur recherche MangaBaka: {e}")
        return jsonify({'success': False, 'error': 'Recherche MangaBaka impossible'}), 502

    # La recherche renvoie déjà les infos complètes : pas de requête par résultat
    for r in results:
        r['preview'] = {k: r.get(k) for k in
                        ('total_volumes', 'editor', 'mangaka', 'status', 'year_start', 'year_end')}

    return jsonify({
        'success': True,
        'series_id': series_id,
        'series_title': series['title'],
        'search_query': search_title,
        'results': [_public(r) for r in results],
    })


@mangabaka_bp.route('/enrich/<int:series_id>', methods=['POST'])
@login_required
def enrich(series_id):
    """Enrichit une série. Body: {"search_by": "title"|"id"|"url", "value": "..."}"""
    data = request.get_json(silent=True) or {}
    search_by = str(data.get('search_by', 'title')).lower()
    value = str(data.get('value', '')).strip()

    if not value:
        return jsonify({'success': False, 'error': 'Paramètre value requis'}), 400
    if search_by not in ('title', 'id', 'url'):
        return jsonify({'success': False, 'error': 'search_by doit être "title", "id" ou "url"'}), 400

    conn = get_db_connection()
    series = conn.execute('SELECT title FROM series WHERE id = ?', (series_id,)).fetchone()
    conn.close()
    if not series:
        return jsonify({'success': False, 'error': 'Série non trouvée'}), 404

    try:
        client = MangaBakaClient()
        result = _resolve(client, search_by, value)
        if not result:
            return jsonify({'success': False, 'error': 'Série introuvable sur MangaBaka'}), 404
        if not enrich_series_in_db(current_app.config['DATABASE'], series_id, result, client):
            return jsonify({'success': False, 'error': 'Impossible d\'enregistrer les infos'}), 500
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except MangaBakaError as e:
        # Erreur attendue (réseau, limite de requêtes) : message clair, sans trace complète
        logger.error(f"Erreur enrichissement MangaBaka #{series_id}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 502
    except Exception as e:
        logger.error(f"Erreur enrichissement MangaBaka #{series_id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Requête MangaBaka impossible'}), 502

    logger.info(f"Série #{series_id} enrichie depuis MangaBaka ({result.get('title')})")
    return jsonify({
        'success': True,
        'info': _public(result),
        'mangabaka_data': _series_payload(series_id),
        'message': f"Infos récupérées pour : {result.get('title') or series['title']}",
    })


@mangabaka_bp.route('/series/<int:series_id>', methods=['GET'])
@login_required
def series_info(series_id):
    """Infos MangaBaka enregistrées pour une série"""
    payload = _series_payload(series_id)
    if payload is None:
        return jsonify({'error': 'Série non trouvée'}), 404
    return jsonify(payload)


@mangabaka_bp.route('/batch-enrich', methods=['POST'])
@login_required
def batch_enrich():
    """Lance l'enrichissement de plusieurs séries en tâche de fond.

    Body: {"series_ids": [1, 2, ...]}. Réponse 202 ; progression et résultat
    via GET /api/tasks/status. 409 si une autre tâche lourde est en cours.
    """
    data = request.get_json(silent=True) or {}
    series_ids = data.get('series_ids')
    if not isinstance(series_ids, list):
        return jsonify({'success': False, 'error': 'series_ids doit être une liste'}), 400

    conn = get_db_connection()
    series = []
    for series_id in series_ids:
        row = conn.execute('SELECT id, title FROM series WHERE id = ?', (series_id,)).fetchone()
        if row:
            series.append((row['id'], row['title']))
    conn.close()

    if not series:
        return jsonify({'success': False, 'error': 'Aucune série trouvée'}), 404

    try:
        tasks.run_in_background('enrich', f'Enrichissement MangaBaka ({len(series)} séries)',
                                enrich_many, current_app.config['DATABASE'], series)
    except tasks.TaskBusy as e:
        return jsonify({'success': False, 'busy': True, 'error': str(e), 'task': tasks.status()}), 409

    return jsonify({'success': True, 'started': True, 'total': len(series)}), 202


@mangabaka_bp.route('/refresh', methods=['GET', 'POST'])
@login_required
def refresh():
    """Mise à jour des séries en cours (faite aussi chaque nuit).

    GET : nombre de séries à mettre à jour. POST : lance la mise à jour en
    tâche de fond (202), suivie via GET /api/tasks/status.
    """
    db_path = current_app.config['DATABASE']
    if request.method == 'GET':
        return jsonify({'success': True, 'pending': len(series_to_refresh(db_path))})
    try:
        tasks.run_in_background('refresh', 'Mise à jour MangaBaka des séries en cours',
                                refresh_ongoing, db_path)
    except tasks.TaskBusy as e:
        return jsonify({'success': False, 'busy': True, 'error': str(e), 'task': tasks.status()}), 409
    return jsonify({'success': True, 'started': True}), 202
