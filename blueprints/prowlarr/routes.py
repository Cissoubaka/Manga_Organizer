"""
Routes for the Prowlarr integration
"""
from flask import request, jsonify
from flask_login import login_required
from auth import admin_required
from . import prowlarr_bp
import requests

from .client import (load_prowlarr_config, save_prowlarr_config, get_connection,
                     build_base_url, raw_search, format_results)
from i18n import _


def _int_or(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@prowlarr_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required
def prowlarr_config():
    """Configuration Prowlarr"""

    if request.method == 'GET':
        config = load_prowlarr_config()
        # Mask the API key
        return jsonify({
            'enabled': config.get('enabled', False),
            'url': config.get('url', ''),
            'port': config.get('port', 9696),
            'api_key': '****' if config.get('api_key') else ''
        })

    try:
        new_config = request.get_json(silent=True) or {}
        config = load_prowlarr_config()

        config['enabled'] = bool(new_config.get('enabled', False))
        config['url'] = str(new_config.get('url', '')).strip()
        config['port'] = _int_or(new_config.get('port'), 9696)

        # Only change the API key if it is not masked
        new_api_key = str(new_config.get('api_key', '') or '')
        if new_api_key and new_api_key != '****':
            config['api_key_decrypted'] = new_api_key

        if save_prowlarr_config(config):
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': _('Erreur de sauvegarde')}), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@prowlarr_bp.route('/test', methods=['POST', 'GET'])
@login_required
@admin_required
def test_prowlarr_connection():
    """Tests the connection to Prowlarr"""
    try:
        config = load_prowlarr_config()
        if not config.get('enabled'):
            return jsonify({'success': False, 'error': _('Integration Prowlarr désactivée')}), 400

        base_url, api_key = get_connection(config)
        if not base_url:
            return jsonify({'success': False, 'error': _('URL ou clé API manquante')}), 400

        response = requests.get(f"{base_url}/api/v1/system/status",
                                headers={'X-Api-Key': api_key}, timeout=5)

        if response.status_code == 200:
            data = response.json()
            return jsonify({
                'success': True,
                'message': _('Connexion réussie à Prowlarr v{version} ({base_url})', version=data.get('version', 'N/A'), base_url=base_url)
            })
        return jsonify({
            'success': False,
            'error': _('Erreur HTTP {status_code} sur {base_url}: {value}', status_code=response.status_code, base_url=base_url, value=response.text[:200])
        }), 502

    except requests.exceptions.Timeout:
        return jsonify({'success': False, 'error': _('Timeout: impossible de se connecter à Prowlarr')}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'success': False, 'error': _("Impossible de se connecter à Prowlarr. Vérifiez l'URL.")}), 502
    except Exception as e:
        return jsonify({'success': False, 'error': _('Erreur: {error}', error=str(e))}), 500


@prowlarr_bp.route('/search', methods=['GET'])
@login_required
def search_prowlarr():
    """Searches the Prowlarr indexers"""
    query = request.args.get('query', '').strip()
    volume = request.args.get('volume', '').strip()

    if not query:
        return jsonify({'error': _('Veuillez entrer au moins un titre')}), 400

    config = load_prowlarr_config()
    if not config.get('enabled'):
        return jsonify({
            'error': _("Prowlarr n'est pas activé. Allez dans la configuration pour l'activer.")
        }), 400

    search_title = f'{query} {volume}' if volume else query
    try:
        items = raw_search(search_title, timeout=30, config=config)
        return jsonify({'results': format_results(query, items)})
    except ValueError:
        return jsonify({'error': _('Configuration Prowlarr incomplète. Veuillez la compléter.')}), 400
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 502
    except requests.exceptions.Timeout:
        return jsonify({'error': _('Timeout: impossible de se connecter à Prowlarr')}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'error': _("Impossible de se connecter à Prowlarr. Vérifiez l'URL.")}), 502
    except Exception as e:
        return jsonify({'error': _('Erreur de recherche: {error}', error=str(e))}), 500


def _flatten_categories(cats):
    """Flattens the categories and subcategories of an indexer"""
    result = []
    for cat in cats or []:
        result.append({'id': cat.get('id'), 'name': cat.get('name', 'Catégorie')})
        for subcat in cat.get('subCategories', []) or []:
            result.append({'id': subcat.get('id'),
                           'name': f"  ↳ {subcat.get('name', 'Sous-catégorie')}"})
    return result


@prowlarr_bp.route('/indexers', methods=['GET', 'POST'])
@login_required
@admin_required
def prowlarr_indexers():
    """Manages the list of Prowlarr indexers"""

    if request.method == 'POST':
        # Save the selection
        try:
            data = request.get_json(silent=True) or {}
            selected_indexers = data.get('selected_indexers', [])
            selected_categories = data.get('selected_categories', {})
            if not isinstance(selected_indexers, list) or not isinstance(selected_categories, dict):
                return jsonify({'success': False, 'error': _('Format de sélection invalide')}), 400

            config = load_prowlarr_config()
            config['selected_indexers'] = selected_indexers
            config['selected_categories'] = selected_categories

            if save_prowlarr_config(config):
                return jsonify({'success': True})
            return jsonify({'success': False, 'error': _('Erreur de sauvegarde')}), 500
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    try:
        config = load_prowlarr_config()
        if not config.get('enabled'):
            return jsonify({'success': False, 'error': _("Prowlarr n'est pas activé")}), 400

        base_url, api_key = get_connection(config)
        if not base_url:
            return jsonify({'success': False, 'error': _('Configuration Prowlarr incomplète')}), 400

        headers = {'X-Api-Key': api_key}
        response = requests.get(f"{base_url}/api/v1/indexer", headers=headers, timeout=10)
        if response.status_code != 200:
            return jsonify({
                'success': False,
                'error': _("Erreur Prowlarr ({status_code}) - Vérifie l'URL et la clé API de Prowlarr. URL essayée: {base_url}/api/v1/indexer", status_code=response.status_code, base_url=base_url)
            }), 502

        indexers_data = response.json()
        if isinstance(indexers_data, dict):
            indexers_data = indexers_data.get('indexers', [])
        if not isinstance(indexers_data, list):
            indexers_data = []

        selected_ids = config.get('selected_indexers', [])
        selected_categories = config.get('selected_categories', {})

        indexers = []
        for indexer in indexers_data:
            indexer_id = indexer.get('id')
            selected_cats = selected_categories.get(str(indexer_id), [])
            capabilities = indexer.get('capabilities') or {}
            categories = _flatten_categories(capabilities.get('categories', [])) \
                if isinstance(capabilities, dict) else []

            indexers.append({
                'id': indexer_id,
                'name': indexer.get('name', 'Indexeur'),
                'language': indexer.get('language'),
                'selected': indexer_id in selected_ids,
                'categories': [
                    {'id': cat['id'], 'name': cat['name'], 'selected': cat['id'] in selected_cats}
                    for cat in categories
                ]
            })

        return jsonify({'success': True, 'indexers': indexers})

    except requests.exceptions.Timeout:
        return jsonify({'success': False, 'error': _('Timeout: impossible de se connecter à Prowlarr')}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'success': False, 'error': _('Impossible de se connecter à Prowlarr')}), 502
    except Exception as e:
        return jsonify({'success': False, 'error': _('Erreur: {error}', error=str(e))}), 500


# Compatibility: other modules imported these functions from routes
__all__ = ['load_prowlarr_config', 'save_prowlarr_config', 'build_base_url']
