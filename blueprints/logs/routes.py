"""
Routes du journal technique : page /logs, lecture filtrée, téléchargement et
réglage du niveau de détail
"""
from flask import Response, jsonify, render_template, request
from flask_login import login_required

import app_logging
from audit_log import log_audit
from auth import admin_required
from . import logs_bp

MAX_LIMIT = 2000


@logs_bp.route('/logs')
@login_required
@admin_required
def logs_page():
    return render_template('logs.html')


@logs_bp.route('/api/logs')
@login_required
@admin_required
def logs_api():
    """Dernières entrées. Filtres : level (liste, ex. WARNING,ERROR), logger
    (préfixe de module), q (texte), since (horodatage, suivi en direct), limit."""
    levels = [lvl for lvl in request.args.get('level', '').split(',') if lvl.strip()]
    try:
        limit = max(1, min(int(request.args.get('limit', 500)), MAX_LIMIT))
    except ValueError:
        limit = 500
    entries = app_logging.read_entries(
        levels=levels or None,
        logger_prefix=request.args.get('logger', '').strip() or None,
        query=request.args.get('q', ''),
        since=request.args.get('since', '').strip() or None,
        limit=limit,
    )
    payload = {'success': True, 'entries': entries, 'level': app_logging.current_level()}
    if request.args.get('meta'):
        payload['loggers'] = app_logging.known_loggers()
        payload['size'] = app_logging.total_size()
    return jsonify(payload)


@logs_bp.route('/api/logs/download')
@login_required
@admin_required
def logs_download():
    log_audit('USER', 'Journal technique téléchargé')
    return Response(app_logging.iter_download(), mimetype='text/plain; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{app_logging.download_name()}"'})


@logs_bp.route('/api/logs/level', methods=['GET', 'POST'])
@login_required
@admin_required
def logs_level():
    if request.method == 'GET':
        return jsonify({'success': True, 'level': app_logging.current_level(),
                        'levels': list(app_logging.LEVELS)})
    data = request.get_json(silent=True) or {}
    try:
        level = app_logging.set_level(data.get('level'))
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    log_audit('USER', f'Niveau du journal technique : {level}')
    return jsonify({'success': True, 'level': level})
