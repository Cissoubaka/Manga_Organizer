"""
Routes for the volume search (Prowlarr)
"""
import requests
from flask import render_template, request, jsonify
from flask_login import login_required

from . import search_bp
from blueprints.prowlarr.client import raw_search, format_results
from blueprints.missing_monitor.searcher import clean_series_name
import logging
from i18n import _

logger = logging.getLogger(__name__)


def search_prowlarr(query, volume=None):
    """Searches the Prowlarr indexers.

    Returns the formatted results, sorted by relevance. Raises ValueError if
    Prowlarr is not configured, RuntimeError / requests.RequestException if
    Prowlarr is unreachable or answers with an error.
    """
    search_title = clean_series_name(query)
    if volume:
        search_title += f' {volume}'
    items = raw_search(search_title, timeout=15)
    return format_results(query, items, source='prowlarr')


def _search_error(error):
    """HTTP code and message for a search error"""
    if isinstance(error, ValueError):
        return 400, str(error)
    if isinstance(error, requests.Timeout):
        return 504, _('Prowlarr ne répond pas (délai dépassé)')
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
    """Page for discovering and adding series"""
    return render_template('discover.html')


@search_bp.route('/api/search')
@login_required
def search_api():
    """Volume search on Prowlarr"""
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
    """API to search Prowlarr (for the discover page)"""
    query = request.args.get('q', '').strip()
    volume = request.args.get('volume', '').strip()

    if not query:
        return jsonify({'success': False, 'error': _('Paramètre q requis')}), 400

    try:
        return jsonify({'success': True, 'results': search_prowlarr(query, volume)})
    except Exception as e:
        logger.exception(f"Erreur recherche Prowlarr: {e}")
        code, message = _search_error(e)
        return jsonify({'success': False, 'error': message, 'results': []}), code
