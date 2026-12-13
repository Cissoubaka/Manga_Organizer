"""
Routes pour l'intégration qBittorrent
"""
from flask import request, jsonify, current_app
from flask_login import login_required
from auth import admin_required
from . import qbittorrent_bp
import json
import logging
import os
import requests
import urllib3

from encryption import encrypt, decrypt
from paths import atomic_write_json
from security_utils import is_allowed_download_url

logger = logging.getLogger(__name__)

# qBittorrent est souvent en https auto-signé sur le réseau local : la
# vérification de certificat est désactivée pour CE client uniquement.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

MAX_TORRENT_SIZE = 10 * 1024 * 1024  # 10 Mo


def load_qbittorrent_config():
    """Charge la configuration qBittorrent (mot de passe déchiffré dans password_decrypted)"""
    config_file = current_app.config['QBITTORRENT_CONFIG_FILE']
    cfg = current_app.config['QBITTORRENT_CONFIG'].copy()

    if os.path.exists(config_file):
        try:
            with open(config_file, 'r') as f:
                cfg.update(json.load(f))
        except (OSError, ValueError) as e:
            logger.error(f"Configuration qBittorrent illisible ({e}) : valeurs par défaut utilisées")

    password = cfg.get('password', '')
    if password:
        decrypted = decrypt(password)
        if decrypted:
            cfg['password_decrypted'] = decrypted

    return cfg


def save_qbittorrent_config(config):
    """Sauvegarde la configuration qBittorrent (mot de passe chiffré)"""
    config_file = current_app.config['QBITTORRENT_CONFIG_FILE']
    try:
        config_to_save = dict(config)
        new_password = config_to_save.pop('password_decrypted', None)
        if new_password:
            config_to_save['password'] = encrypt(new_password)
        atomic_write_json(config_file, config_to_save, indent=4)
        return True
    except Exception as e:
        logger.error(f"Erreur sauvegarde config qBittorrent : {e}")
        return False


def build_base_url(config):
    """URL de base de qBittorrent (port ajouté s'il n'est pas dans l'URL)"""
    url = str(config.get('url', '')).strip().rstrip('/')
    if not url:
        return ''
    if not url.startswith(('http://', 'https://')):
        url = 'http://' + url
    host_part = url.split('://', 1)[1].split('/', 1)[0]
    if ':' not in host_part and config.get('port'):
        scheme, rest = url.split('://', 1)
        host, _, path = rest.partition('/')
        url = f"{scheme}://{host}:{config.get('port')}" + (f'/{path}' if path else '')
    return url


def create_qbittorrent_session(config):
    """Crée une session authentifiée.

    Returns:
        Tuple (session, base_url, error_message). error_message est renseigné si
        l'URL manque ou si qBittorrent refuse les identifiants.
    """
    base_url = build_base_url(config)
    if not base_url:
        return None, None, 'URL manquante'

    session = requests.Session()
    session.verify = False

    username = str(config.get('username', '') or '').strip()
    password = config.get('password_decrypted') or ''

    if username and password:
        response = session.post(f"{base_url}/api/v2/auth/login",
                                data={'username': username, 'password': password},
                                headers={'Referer': base_url}, timeout=5)
        # qBittorrent répond 200 avec le corps « Fails. » si les identifiants sont faux
        logger.debug(f"qBittorrent connexion : HTTP {response.status_code} « {response.text.strip()[:50]} »")
        if response.status_code != 200 or response.text.strip() != 'Ok.':
            logger.warning(f"qBittorrent a refusé les identifiants (HTTP {response.status_code})")
            return None, base_url, 'Identifiants qBittorrent refusés'

    return session, base_url, None


def add_torrent_to_qbittorrent(torrent_url, category=None, tags=None, config=None):
    """Ajoute un torrent (magnet ou URL de .torrent) à qBittorrent.

    Utilisé par la route /api/qbittorrent/add et par le moniteur de volumes
    manquants (appel direct, sans passer par HTTP).

    Returns:
        Tuple (succès: bool, message: str)
    """
    config = config or load_qbittorrent_config()
    if not config.get('enabled', False):
        return False, "qBittorrent n'est pas activé"
    if not torrent_url:
        return False, 'URL du torrent manquante'

    payload = {'paused': 'false', 'stopped': 'false'}
    category = (category or config.get('default_category') or '').strip()
    if category:
        payload['category'] = category
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(',') if t.strip()]
    if tags:
        payload['tags'] = ','.join(tags)

    logger.debug(f"Envoi vers qBittorrent ({'magnet' if torrent_url.startswith('magnet:') else 'fichier .torrent'}), "
                 f"catégorie « {category or 'aucune'} », tags « {payload.get('tags', '')} »")
    files = None
    if torrent_url.startswith('magnet:'):
        payload['urls'] = torrent_url
    else:
        # URL de .torrent : téléchargée ici (Prowlarr est souvent inaccessible
        # depuis qBittorrent). Interdit de viser le réseau local, sauf Prowlarr.
        from blueprints.prowlarr.client import prowlarr_host
        if not is_allowed_download_url(torrent_url, trusted_hosts=[prowlarr_host()]):
            return False, 'URL de torrent refusée (réseau local ou schéma non autorisé)'
        try:
            with requests.get(torrent_url, timeout=30, stream=True,
                              allow_redirects=False) as response:
                if response.is_redirect:
                    location = response.headers.get('Location', '')
                    if location.startswith('magnet:'):
                        payload['urls'] = location
                    else:
                        return False, 'Redirection inattendue lors du téléchargement du torrent'
                else:
                    response.raise_for_status()
                    content = b''
                    for chunk in response.iter_content(64 * 1024):
                        content += chunk
                        if len(content) > MAX_TORRENT_SIZE:
                            return False, 'Fichier torrent trop volumineux'
                    files = {'torrents': ('torrent.torrent', content, 'application/x-bittorrent')}
                    logger.debug(f"Fichier .torrent téléchargé ({len(content)} octets)")
        except requests.exceptions.Timeout:
            logger.warning("Timeout lors du téléchargement du fichier .torrent")
            return False, 'Timeout lors du téléchargement du torrent'
        except requests.exceptions.RequestException as e:
            logger.warning(f"Téléchargement du fichier .torrent impossible : {e}")
            return False, f'Impossible de télécharger le torrent : {e}'

    try:
        session, base_url, error = create_qbittorrent_session(config)
        if error:
            return False, error
        response = session.post(f"{base_url}/api/v2/torrents/add", data=payload,
                                files=files, headers={'Referer': base_url}, timeout=15)
    except requests.exceptions.Timeout:
        logger.warning("Timeout : qBittorrent ne répond pas")
        return False, 'Timeout: impossible de se connecter à qBittorrent'
    except requests.exceptions.RequestException as e:
        logger.warning(f"Connexion à qBittorrent impossible : {e}")
        return False, 'Impossible de se connecter à qBittorrent'

    logger.debug(f"qBittorrent torrents/add : HTTP {response.status_code} « {response.text.strip()[:300]} »")
    success, message = _interpret_add_response(response)
    if success:
        logger.info(f"Torrent envoyé à qBittorrent (catégorie « {category or 'aucune'} »)")
    else:
        logger.warning(f"Envoi à qBittorrent refusé : {message}")
    return success, message


def _interpret_add_response(response):
    """Réponse de /api/v2/torrents/add, ancienne et nouvelle API.

    Avant la WebAPI 2.14 : 200 avec « Ok. » ou « Fails. ».
    Depuis la 2.14 (qBittorrent 5.x) : JSON avec success_count, pending_count,
    failure_count ; 202 quand un torrent est encore en attente (magnet en cours
    de résolution), 409 quand rien n'a été ajouté.
    """
    body = response.text.strip()
    if response.status_code in (401, 403):
        return False, 'Accès refusé - Vérifiez les identifiants'
    if response.status_code == 409 or body == 'Fails.':
        return False, 'qBittorrent a refusé le torrent (invalide ou déjà présent)'
    if response.status_code in (200, 202):
        try:
            result = response.json()
        except ValueError:
            result = None
        if isinstance(result, dict):
            if result.get('success_count', 0) or result.get('pending_count', 0):
                return True, 'Torrent ajouté à qBittorrent'
            if result.get('failure_count', 0):
                return False, 'qBittorrent a refusé le torrent (invalide ou déjà présent)'
        return True, 'Torrent ajouté à qBittorrent'
    return False, f"Erreur qBittorrent ({response.status_code}): {body[:200] or 'Pas de détail'}"


@qbittorrent_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required
def qbittorrent_config():
    """Configuration qBittorrent"""

    if request.method == 'GET':
        config = load_qbittorrent_config()
        # Ne jamais renvoyer le mot de passe : '****' indique qu'il est défini
        return jsonify({
            'enabled': config.get('enabled', False),
            'url': config.get('url', ''),
            'port': config.get('port', 8080),
            'username': config.get('username', ''),
            'password': '****' if config.get('password') else '',
            'default_category': config.get('default_category', '')
        })

    try:
        new_config = request.get_json(silent=True) or {}
        config = load_qbittorrent_config()

        config['enabled'] = bool(new_config.get('enabled', False))
        config['url'] = str(new_config.get('url', '')).strip()
        config['port'] = new_config.get('port', 8080)
        config['username'] = str(new_config.get('username', '')).strip()
        config['default_category'] = str(new_config.get('default_category', '')).strip()

        new_password = new_config.get('password', '')
        if new_password and new_password != '****':
            config['password_decrypted'] = new_password

        if save_qbittorrent_config(config):
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@qbittorrent_bp.route('/test', methods=['POST', 'GET'])
@login_required
@admin_required
def test_qbittorrent_connection():
    """Teste la connexion à qBittorrent (config du formulaire si fournie)"""
    saved = load_qbittorrent_config()
    form = request.get_json(silent=True) if request.method == 'POST' else None

    if form:
        config = dict(saved)
        for key in ('url', 'port', 'username'):
            if key in form:
                config[key] = form[key]
        # Mot de passe du formulaire, sauf s'il est masqué ou vide (→ celui enregistré)
        form_password = form.get('password_decrypted') or form.get('password')
        if form_password and form_password != '****':
            config['password_decrypted'] = form_password
        elif not str(form.get('username', '')).strip():
            config.pop('password_decrypted', None)
    else:
        config = saved
        if not config.get('enabled', False):
            return jsonify({'success': False, 'error': 'Intégration qBittorrent désactivée'}), 400

    if not str(config.get('url', '')).strip():
        return jsonify({'success': False, 'error': 'URL manquante'}), 400

    try:
        session, base_url, error = create_qbittorrent_session(config)
        if error:
            return jsonify({'success': False, 'error': f'❌ {error}'}), 400

        response = session.get(f"{base_url}/api/v2/app/version", timeout=5)
        if response.status_code == 200:
            return jsonify({
                'success': True,
                'message': f"✅ Connexion réussie à qBittorrent {response.text.strip()}"
            })
        if response.status_code in (401, 403):
            return jsonify({
                'success': False,
                'error': "❌ Accès refusé - qBittorrent demande une authentification. "
                         "Vérifiez le nom d'utilisateur et le mot de passe."
            }), 400
        return jsonify({
            'success': False,
            'error': f"Erreur HTTP {response.status_code}: {response.text[:300] or 'Pas de détail'}"
        }), 502

    except requests.exceptions.Timeout:
        return jsonify({
            'success': False,
            'error': "⏱️ Timeout - Impossible de se connecter à qBittorrent.\n\nVérifiez:\n"
                     "- L'URL et le port\n- qBittorrent est démarré et le Web UI activé"
        }), 504
    except requests.exceptions.ConnectionError as ce:
        return jsonify({
            'success': False,
            'error': f"🔌 Impossible de se connecter à qBittorrent ({config.get('url')}:"
                     f"{config.get('port')}).\n\nErreur: {str(ce)[:80]}"
        }), 502
    except Exception as e:
        return jsonify({'success': False, 'error': f"Erreur: {str(e)}"}), 500


@qbittorrent_bp.route('/categories_and_tags', methods=['GET'])
@login_required
def get_categories_and_tags():
    """Récupère les catégories et tags disponibles dans qBittorrent"""
    empty = {'categories': [], 'tags': []}
    config = load_qbittorrent_config()
    if not config.get('enabled', False):
        return jsonify({'success': False, 'error': "qBittorrent n'est pas activé", **empty}), 400

    try:
        session, base_url, error = create_qbittorrent_session(config)
        if error:
            return jsonify({'success': False, 'error': error, **empty}), 502

        categories, tags = [], []
        cat_response = session.get(f"{base_url}/api/v2/torrents/categories", timeout=5)
        if cat_response.status_code == 200 and isinstance(cat_response.json(), dict):
            categories = list(cat_response.json().keys())

        tag_response = session.get(f"{base_url}/api/v2/torrents/tags", timeout=5)
        if tag_response.status_code == 200 and isinstance(tag_response.json(), list):
            tags = tag_response.json()

        return jsonify({'success': True, 'categories': categories, 'tags': tags})

    except Exception as e:
        logger.error(f"qBittorrent catégories/tags : {e}")
        return jsonify({'success': False, 'error': f"Erreur: {str(e)}", **empty}), 502


@qbittorrent_bp.route('/add', methods=['POST'])
@login_required
def add_torrent():
    """Ajoute un torrent à qBittorrent (magnet ou URL de .torrent)"""
    data = request.get_json(silent=True) or {}
    torrent_url = (data.get('torrent_url') or data.get('url') or '').strip()
    if not torrent_url:
        return jsonify({'success': False, 'error': 'URL du torrent manquante'}), 400

    success, message = add_torrent_to_qbittorrent(
        torrent_url, category=data.get('category'), tags=data.get('tags'))
    if success:
        return jsonify({'success': True, 'message': message})
    return jsonify({'success': False, 'error': message}), 400
