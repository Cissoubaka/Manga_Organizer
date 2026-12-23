"""
Routes for the Komga integration
"""
import logging

import requests
from flask import current_app, jsonify, request
from flask_login import login_required

import database
from audit_log import log_audit
from auth import admin_required
from i18n import _
from . import komga_bp
from . import client

logger = logging.getLogger(__name__)


@komga_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required
def komga_config():
    """Komga settings (the API key is never sent back)"""
    if request.method == 'GET':
        config = client.load_config()
        return jsonify({'success': True, 'enabled': config['enabled'], 'url': config['url'],
                        'api_key': '****' if config['api_key'] else ''})
    data = request.get_json(silent=True) or {}
    api_key = str(data.get('api_key') or '').strip()
    try:
        client.save_config(bool(data.get('enabled')), data.get('url'),
                           None if api_key in ('', '****') else api_key)
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    log_audit('USER', f"Komga : {'activé' if data.get('enabled') else 'désactivé'}")
    return jsonify({'success': True})


@komga_bp.route('/test', methods=['POST'])
@login_required
@admin_required
def komga_test():
    """Tests the address and key of the form (saved ones if left empty or masked)"""
    data = request.get_json(silent=True) or {}
    api_key = str(data.get('api_key') or '').strip()
    success, message = client.test_connection(data.get('url'), None if api_key in ('', '****') else api_key)
    return jsonify({'success': success, 'message' if success else 'error': message}), (200 if success else 400)


@komga_bp.route('/series/<int:series_id>')
@login_required
def komga_series_link(series_id):
    """Link to read a series in Komga: {enabled, url, progress, books}.

    url is null if not found; progress and books give the reading progress
    of the Komga user owning the API key (books: by file name).
    """
    config = client.load_config()
    if not config['enabled']:
        return jsonify({'enabled': False, 'url': None})
    conn = database.connect(current_app.config['DATABASE'])
    try:
        row = conn.execute('SELECT title, path FROM series WHERE id = ?', (series_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return jsonify({'error': _('Série introuvable')}), 404
    try:
        details = client.series_details(series_id, row[0], row[1]) or {}
        return jsonify({'enabled': True, 'url': details.get('url'),
                        'progress': details.get('progress'), 'books': details.get('books') or {}})
    except PermissionError as e:
        return jsonify({'enabled': True, 'url': None, 'error': str(e)})
    except (requests.RequestException, ValueError) as e:
        logger.warning(f"Komga injoignable : {type(e).__name__}")
        return jsonify({'enabled': True, 'url': None, 'error': _('Komga injoignable')})



@komga_bp.route('/progress')
@login_required
def komga_progress():
    """Reading progress of the series of a library: {enabled, progress: {id: ...}}"""
    library_id = request.args.get('library_id', type=int)
    conn = database.connect(current_app.config['DATABASE'])
    try:
        rows = conn.execute('SELECT id, title, path FROM series WHERE library_id = ?',
                            (library_id,)).fetchall()
    finally:
        conn.close()
    try:
        progress = client.progress_by_series(rows)
    except PermissionError as e:
        return jsonify({'enabled': True, 'progress': {}, 'error': str(e)})
    except (requests.RequestException, ValueError) as e:
        logger.warning(f"Komga injoignable : {type(e).__name__}")
        return jsonify({'enabled': True, 'progress': {}, 'error': _('Komga injoignable')})
    if progress is None:
        return jsonify({'enabled': False, 'progress': {}})
    return jsonify({'enabled': True, 'progress': {str(k): v for k, v in progress.items()}})
