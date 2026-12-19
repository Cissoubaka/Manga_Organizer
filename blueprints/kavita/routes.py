"""
Routes for the Kavita integration
"""
import logging

import requests
from flask import current_app, jsonify, request
from flask_login import login_required

import database
from audit_log import log_audit
from auth import admin_required
from i18n import _
from . import kavita_bp
from . import client

logger = logging.getLogger(__name__)


@kavita_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required
def kavita_config():
    """Kavita settings (the API key is never sent back)"""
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
    log_audit('USER', f"Kavita : {'activé' if data.get('enabled') else 'désactivé'}")
    return jsonify({'success': True})


@kavita_bp.route('/test', methods=['POST'])
@login_required
@admin_required
def kavita_test():
    """Tests the address and key of the form (saved ones if left empty or masked)"""
    data = request.get_json(silent=True) or {}
    api_key = str(data.get('api_key') or '').strip()
    success, message = client.test_connection(data.get('url'), None if api_key in ('', '****') else api_key)
    return jsonify({'success': success, 'message' if success else 'error': message}), (200 if success else 400)


@kavita_bp.route('/series/<int:series_id>')
@login_required
def kavita_series_link(series_id):
    """Link to read a series in Kavita: {enabled, url}. url is null if not found."""
    config = client.load_config()
    if not config['enabled']:
        return jsonify({'enabled': False, 'url': None})
    conn = database.connect(current_app.config['DATABASE'])
    try:
        row = conn.execute('SELECT title, path, mangabaka_id FROM series WHERE id = ?', (series_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return jsonify({'error': _('Série introuvable')}), 404
    try:
        return jsonify({'enabled': True, 'url': client.series_link(series_id, row[0], row[1], row[2])})
    except PermissionError as e:
        return jsonify({'enabled': True, 'url': None, 'error': str(e)})
    except (requests.RequestException, ValueError) as e:
        logger.warning(f"Kavita injoignable : {type(e).__name__}")
        return jsonify({'enabled': True, 'url': None, 'error': _('Kavita injoignable')})
