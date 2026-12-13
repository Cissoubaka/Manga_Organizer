"""
Routes pour la recherche de volumes (Prowlarr)
"""
import requests
from flask import render_template, request, jsonify
from flask_login import login_required

from . import search_bp
from blueprints.prowlarr.client import raw_search, format_results
from blueprints.missing_monitor.searcher import clean_series_name
import logging

logger = logging.getLogger(__name__)


def search_prowlarr(query, volume=None):
    """Recherche sur les indexeurs Prowlarr.

    Retourne les résultats formatés, triés par pertinence. Lève ValueError si
    Prowlarr n'est pas configuré, RuntimeError / requests.RequestException si
    Prowlarr est injoignable ou répond en erreur.
    """
    search_title = clean_series_name(query)
    if volume:
        search_title += f' {volume}'
    items = raw_search(search_title, timeout=15)
    return format_results(query, items, source='prowlarr')


def _search_error(error):
    """Code HTTP et message pour une erreur de recherche"""
    if isinstance(error, ValueError):
        return 400, str(error)
    if isinstance(error, requests.Timeout):
        return 504, 'Prowlarr ne répond pas (délai dépassé)'
    if isinstance(error, requests.RequestException):
        return 502, f'Prowlarr injoignable : {error}'
    return 502, str(error)


@search_bp.route('/search')
@login_required
def search_page():
    """Page de recherche Prowlarr"""
    return render_template('search.html')


@search_bp.route('/discover')
@login_required
def discover_page():
    """Page de découverte et ajout de séries"""
    return render_template('discover.html')


@search_bp.route('/api/search')
@login_required
def search_api():
    """Recherche de volumes sur Prowlarr"""
    query = request.args.get('query', '').strip()
    volume = request.args.get('volume', '').strip()

    if not query:
        return jsonify({'results': []})

    try:
        return jsonify({'results': search_prowlarr(query, volume)})
    except Exception as e:
        logger.exception(f"Erreur recherche Prowlarr: {e}")
        code, message = _search_error(e)
        return jsonify({'error': message, 'results': []}), code


@search_bp.route('/api/search/prowlarr')
@login_required
def search_prowlarr_api():
    """API pour rechercher dans Prowlarr (pour la page discover)"""
    query = request.args.get('q', '').strip()
    volume = request.args.get('volume', '').strip()

    if not query:
        return jsonify({'success': False, 'error': 'Paramètre q requis'}), 400

    try:
        return jsonify({'success': True, 'results': search_prowlarr(query, volume)})
    except Exception as e:
        logger.exception(f"Erreur recherche Prowlarr: {e}")
        code, message = _search_error(e)
        return jsonify({'success': False, 'error': message, 'results': []}), code
