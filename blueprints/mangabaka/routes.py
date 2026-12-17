"""
Routes for the MangaBaka integration (series metadata)
"""
import logging
import re
import sqlite3
import unicodedata
import database

from flask import request, jsonify, current_app
from flask_login import login_required

from . import mangabaka_bp
import tasks
from .client import (MangaBakaClient, MangaBakaError, enrich_many, refresh_ongoing,
                     series_to_refresh, enrich_series as enrich_series_in_db)
from i18n import _

logger = logging.getLogger(__name__)


def get_db_connection():
    conn = database.connect(current_app.config['DATABASE'], timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_id(value):
    """Accepts a numeric id or a URL https://mangabaka.org/manga/<id>/..."""
    value = str(value).strip()
    if value.isdigit():
        return int(value)
    match = re.search(r'mangabaka\.(?:org|dev)/(?:manga|series)/(\d+)', value)
    return int(match.group(1)) if match else None


def _public(info):
    """Removes the internal fields before sending to the browser"""
    return {k: v for k, v in info.items() if k != 'all_titles'} if info else info


def _is_latin(title):
    """True if every letter of the title is a Latin letter (usable as a folder name)"""
    letters = [c for c in title if c.isalpha()]
    return bool(letters) and all(unicodedata.name(c, '').startswith('LATIN') for c in letters)


def _with_name_choices(info, query):
    """Adds the names a new series can take: 'name' is the title typed when
    it is one of the series titles (e.g. the title of the French edition),
    else the main title; 'titles' lists the titles in Latin script"""
    titles = []
    for title in [info.get('title')] + list(info.get('all_titles') or []):
        title = ' '.join((title or '').split())
        if title and _is_latin(title) and title.casefold() not in {t.casefold() for t in titles}:
            titles.append(title)
    typed = ' '.join(query.split()).casefold()
    name = next((t for t in titles if t.casefold() == typed), info.get('title'))
    return {**_public(info), 'name': name, 'titles': titles}


def _resolve(client, search_by, value):
    if search_by in ('id', 'url'):
        mb_id = _parse_id(value)
        if mb_id is None:
            raise ValueError(_('Identifiant ou URL MangaBaka invalide'))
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
    """Searches a series on MangaBaka. Query: ?q=title"""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({'success': False, 'error': _('Paramètre q requis')}), 400
    try:
        results = MangaBakaClient().search(query)
        return jsonify({'success': True, 'query': query,
                        'results': [_with_name_choices(r, query) for r in results]})
    except (MangaBakaError, Exception) as e:
        logger.error(f"Erreur recherche MangaBaka: {e}")
        return jsonify({'success': False, 'error': _('Recherche MangaBaka impossible')}), 502


@mangabaka_bp.route('/info', methods=['GET'])
@login_required
def info():
    """Info of a series. Query: ?id=<MangaBaka id> | ?url=<url> | ?title=<title>"""
    value = request.args.get('id') or request.args.get('url')
    title = request.args.get('title', '').strip()
    if not value and not title:
        return jsonify({'success': False, 'error': _('Paramètre id, url ou title requis')}), 400
    try:
        client = MangaBakaClient()
        result = _resolve(client, 'id' if value else 'title', value or title)
        if not result:
            return jsonify({'success': False, 'error': _('Série introuvable sur MangaBaka')}), 404
        return jsonify({'success': True, 'info': _with_name_choices(result, '')})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        logger.error(f"Erreur infos MangaBaka: {e}")
        return jsonify({'success': False, 'error': _('Requête MangaBaka impossible')}), 502


@mangabaka_bp.route('/search-results/<int:series_id>', methods=['GET'])
@login_required
def search_results_for_series(series_id):
    """Search results for a library series (?title= to override)"""
    conn = get_db_connection()
    series = conn.execute('SELECT title FROM series WHERE id = ?', (series_id,)).fetchone()
    conn.close()
    if not series:
        return jsonify({'success': False, 'error': _('Série non trouvée')}), 404

    search_title = request.args.get('title', '').strip() or series['title']
    try:
        results = MangaBakaClient().search(search_title)
    except Exception as e:
        logger.error(f"Erreur recherche MangaBaka: {e}")
        return jsonify({'success': False, 'error': _('Recherche MangaBaka impossible')}), 502

    # The search already returns the full info: no request per result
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
    """Enriches a series. Body: {"search_by": "title"|"id"|"url", "value": "..."}"""
    data = request.get_json(silent=True) or {}
    search_by = str(data.get('search_by', 'title')).lower()
    value = str(data.get('value', '')).strip()

    if not value:
        return jsonify({'success': False, 'error': _('Paramètre value requis')}), 400
    if search_by not in ('title', 'id', 'url'):
        return jsonify({'success': False, 'error': _('search_by doit être "title", "id" ou "url"')}), 400

    conn = get_db_connection()
    series = conn.execute('SELECT title FROM series WHERE id = ?', (series_id,)).fetchone()
    conn.close()
    if not series:
        return jsonify({'success': False, 'error': _('Série non trouvée')}), 404

    try:
        client = MangaBakaClient()
        result = _resolve(client, search_by, value)
        if not result:
            return jsonify({'success': False, 'error': _('Série introuvable sur MangaBaka')}), 404
        if not enrich_series_in_db(current_app.config['DATABASE'], series_id, result, client):
            return jsonify({'success': False, 'error': _("Impossible d'enregistrer les infos")}), 500
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except MangaBakaError as e:
        # Expected error (network, rate limit): clear message, without a full traceback
        logger.error(f"Erreur enrichissement MangaBaka #{series_id}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 502
    except Exception as e:
        logger.error(f"Erreur enrichissement MangaBaka #{series_id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': _('Requête MangaBaka impossible')}), 502

    logger.info(f"Série #{series_id} enrichie depuis MangaBaka ({result.get('title')})")
    return jsonify({
        'success': True,
        'info': _public(result),
        'mangabaka_data': _series_payload(series_id),
        'message': _('Infos récupérées pour : {value}', value=result.get('title') or series['title']),
    })


@mangabaka_bp.route('/series/<int:series_id>', methods=['GET'])
@login_required
def series_info(series_id):
    """MangaBaka info saved for a series"""
    payload = _series_payload(series_id)
    if payload is None:
        return jsonify({'error': _('Série non trouvée')}), 404
    return jsonify(payload)


@mangabaka_bp.route('/batch-enrich', methods=['POST'])
@login_required
def batch_enrich():
    """Starts the enrichment of several series as a background task.

    Body: {"series_ids": [1, 2, ...]}. 202 response; progress and result
    through GET /api/tasks/status. 409 if another heavy task is running.
    """
    data = request.get_json(silent=True) or {}
    series_ids = data.get('series_ids')
    if not isinstance(series_ids, list):
        return jsonify({'success': False, 'error': _('series_ids doit être une liste')}), 400

    conn = get_db_connection()
    series = []
    for series_id in series_ids:
        row = conn.execute('SELECT id, title FROM series WHERE id = ?', (series_id,)).fetchone()
        if row:
            series.append((row['id'], row['title']))
    conn.close()

    if not series:
        return jsonify({'success': False, 'error': _('Aucune série trouvée')}), 404

    try:
        tasks.run_in_background('enrich', _('Enrichissement MangaBaka ({count} séries)', count=len(series)),
                                enrich_many, current_app.config['DATABASE'], series)
    except tasks.TaskBusy as e:
        return jsonify({'success': False, 'busy': True, 'error': str(e), 'task': tasks.status()}), 409

    return jsonify({'success': True, 'started': True, 'total': len(series)}), 202


@mangabaka_bp.route('/refresh', methods=['GET', 'POST'])
@login_required
def refresh():
    """Update of the ongoing series (also done every night).

    GET: number of series to update. POST: starts the update as a
    background task (202), followed through GET /api/tasks/status.
    """
    db_path = current_app.config['DATABASE']
    if request.method == 'GET':
        return jsonify({'success': True, 'pending': len(series_to_refresh(db_path))})
    try:
        tasks.run_in_background('refresh', _('Mise à jour MangaBaka des séries en cours'),
                                refresh_ongoing, db_path)
    except tasks.TaskBusy as e:
        return jsonify({'success': False, 'busy': True, 'error': str(e), 'task': tasks.status()}), 409
    return jsonify({'success': True, 'started': True}), 202
