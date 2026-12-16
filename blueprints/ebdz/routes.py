"""
Routes for the links to the ebdz forum (no request is ever sent to the forum)
"""
from flask import Response, current_app, jsonify, render_template, request
from flask_login import login_required

import database
from audit_log import log_audit
from auth import admin_required
from i18n import _
from . import ebdz_bp
from . import client


@ebdz_bp.route('/api/ebdz/config', methods=['GET', 'POST'])
@login_required
@admin_required
def ebdz_config():
    """Settings: links on or off, address of the forum search"""
    if request.method == 'GET':
        config = client.load_config()
        return jsonify({'success': True, 'default_search_url': client.DEFAULT_SEARCH_URL, **config})
    data = request.get_json(silent=True) or {}
    try:
        client.save_config(bool(data.get('enabled')), data.get('search_url'))
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    log_audit('USER', f"Liens ebdz : {'activés' if data.get('enabled') else 'désactivés'}")
    return jsonify({'success': True})


@ebdz_bp.route('/api/ebdz/series/<int:series_id>', methods=['POST'])
@login_required
def set_topic(series_id):
    """Saves the ebdz topic of a series. Body: {"url": "..."} ('' removes it)"""
    config = client.load_config()
    if not config['enabled']:
        return jsonify({'success': False, 'error': _('Les liens ebdz sont désactivés')}), 400
    try:
        url = client.clean_topic_url((request.get_json(silent=True) or {}).get('url'), config)
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    conn = database.connect(current_app.config['DATABASE'])
    try:
        cursor = conn.execute('UPDATE series SET ebdz_url = ? WHERE id = ?', (url or None, series_id))
        conn.commit()
    finally:
        conn.close()
    if not cursor.rowcount:
        return jsonify({'success': False, 'error': _('Série introuvable')}), 404
    return jsonify({'success': True, 'url': url or None})


@ebdz_bp.route('/api/ebdz/candidates')
@login_required
def topic_candidates():
    """Series of the library matching a topic title. ?title=...&last=<series id>"""
    last = request.args.get('last', type=int)
    conn = database.connect(current_app.config['DATABASE'])
    try:
        series = client.candidates(conn, request.args.get('title', '')[:300], last)
    finally:
        conn.close()
    return jsonify({'series': series})


@ebdz_bp.route('/ebdz/link')
@login_required
def link_page():
    """Page opened by the forum button: choice of the series to link the topic to"""
    config = client.load_config()
    url, error = request.args.get('url', ''), None
    try:
        url = client.clean_topic_url(url, config)
    except ValueError as e:
        error = str(e)
    if not config['enabled']:
        error = _('Les liens ebdz sont désactivés')
    elif not url and not error:
        error = _('Aucun sujet ebdz indiqué')
    return render_template('ebdz_link.html', topic_url=url, error=error,
                           topic_title=request.args.get('title', '')[:300])


@ebdz_bp.route('/ebdz/manga-organizer.user.js')
def userscript():
    """User script to install in Tampermonkey: it holds nothing but the
    address of this application and of the forum, hence no login needed"""
    return Response(client.userscript(request.host_url), mimetype='text/javascript',
                    headers={'Cache-Control': 'no-store'})
