"""
Routes pour l'intégration Prowlarr
"""
from flask import request, jsonify
from flask_login import login_required
from auth import admin_required
from . import prowlarr_bp
import requests

from .client import (load_prowlarr_config, save_prowlarr_config, get_connection,
                     build_base_url, raw_search, format_results)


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
        # Masquer la clé API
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

        # Ne change la clé API que si elle n'est pas masquée
        new_api_key = str(new_config.get('api_key', '') or '')
        if new_api_key and new_api_key != '****':
            config['api_key_decrypted'] = new_api_key

        if save_prowlarr_config(config):
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@prowlarr_bp.route('/test', methods=['POST', 'GET'])
@login_required
@admin_required
def test_prowlarr_connection():
    """Teste la connexion à Prowlarr"""
    try:
        config = load_prowlarr_config()
        if not config.get('enabled'):
            return jsonify({'success': False, 'error': 'Integration Prowlarr désactivée'}), 400

        base_url, api_key = get_connection(config)
        if not base_url:
            return jsonify({'success': False, 'error': 'URL ou clé API manquante'}), 400

        response = requests.get(f"{base_url}/api/v1/system/status",
                                headers={'X-Api-Key': api_key}, timeout=5)

        if response.status_code == 200:
            data = response.json()
            return jsonify({
                'success': True,
                'message': f"Connexion réussie à Prowlarr v{data.get('version', 'N/A')} ({base_url})"
            })
        return jsonify({
            'success': False,
            'error': f"Erreur HTTP {response.status_code} sur {base_url}: {response.text[:200]}"
        }), 502

    except requests.exceptions.Timeout:
        return jsonify({'success': False, 'error': 'Timeout: impossible de se connecter à Prowlarr'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'success': False, 'error': 'Impossible de se connecter à Prowlarr. Vérifiez l\'URL.'}), 502
    except Exception as e:
        return jsonify({'success': False, 'error': f"Erreur: {str(e)}"}), 500


@prowlarr_bp.route('/search', methods=['GET'])
@login_required
def search_prowlarr():
    """Recherche sur les indexeurs Prowlarr"""
    query = request.args.get('query', '').strip()
    volume = request.args.get('volume', '').strip()

    if not query:
        return jsonify({'error': 'Veuillez entrer au moins un titre'}), 400

    config = load_prowlarr_config()
    if not config.get('enabled'):
        return jsonify({
            'error': 'Prowlarr n\'est pas activé. Allez dans la configuration pour l\'activer.'
        }), 400

    search_title = f'{query} {volume}' if volume else query
    try:
        items = raw_search(search_title, timeout=30, config=config)
        return jsonify({'results': format_results(query, items)})
    except ValueError:
        return jsonify({'error': 'Configuration Prowlarr incomplète. Veuillez la compléter.'}), 400
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 502
    except requests.exceptions.Timeout:
        return jsonify({'error': 'Timeout: impossible de se connecter à Prowlarr'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'error': 'Impossible de se connecter à Prowlarr. Vérifiez l\'URL.'}), 502
    except Exception as e:
        return jsonify({'error': f'Erreur de recherche: {str(e)}'}), 500


def _flatten_categories(cats):
    """Aplatit les catégories et sous-catégories d'un indexeur"""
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
    """Gère la liste des indexeurs Prowlarr"""

    if request.method == 'POST':
        # Sauvegarder la sélection
        try:
            data = request.get_json(silent=True) or {}
            selected_indexers = data.get('selected_indexers', [])
            selected_categories = data.get('selected_categories', {})
            if not isinstance(selected_indexers, list) or not isinstance(selected_categories, dict):
                return jsonify({'success': False, 'error': 'Format de sélection invalide'}), 400

            config = load_prowlarr_config()
            config['selected_indexers'] = selected_indexers
            config['selected_categories'] = selected_categories

            if save_prowlarr_config(config):
                return jsonify({'success': True})
            return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    try:
        config = load_prowlarr_config()
        if not config.get('enabled'):
            return jsonify({'success': False, 'error': 'Prowlarr n\'est pas activé'}), 400

        base_url, api_key = get_connection(config)
        if not base_url:
            return jsonify({'success': False, 'error': 'Configuration Prowlarr incomplète'}), 400

        headers = {'X-Api-Key': api_key}
        response = requests.get(f"{base_url}/api/v1/indexer", headers=headers, timeout=10)
        if response.status_code != 200:
            return jsonify({
                'success': False,
                'error': f'Erreur Prowlarr ({response.status_code}) - Vérifie l\'URL et la clé API '
                         f'de Prowlarr. URL essayée: {base_url}/api/v1/indexer'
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
        return jsonify({'success': False, 'error': 'Timeout: impossible de se connecter à Prowlarr'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'success': False, 'error': 'Impossible de se connecter à Prowlarr'}), 502
    except Exception as e:
        return jsonify({'success': False, 'error': f'Erreur: {str(e)}'}), 500


# Compatibilité : d'autres modules importaient ces fonctions depuis routes
__all__ = ['load_prowlarr_config', 'save_prowlarr_config', 'build_base_url']
