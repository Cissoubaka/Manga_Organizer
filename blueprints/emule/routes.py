"""
Routes pour l'intégration eMule/aMule
"""
from flask import request, jsonify, current_app
from flask_login import login_required, current_user
from auth import admin_required_for
from . import emule_bp
import json
import logging
import os
import subprocess

from encryption import encrypt, decrypt
from paths import atomic_write_json

logger = logging.getLogger(__name__)


def load_emule_config():
    """Charge la configuration eMule (mot de passe déchiffré dans password_decrypted)"""
    config_file = current_app.config['CONFIG_FILE']
    cfg = current_app.config['EMULE_CONFIG'].copy()

    if os.path.exists(config_file):
        try:
            with open(config_file, 'r') as f:
                cfg.update(json.load(f))
        except (OSError, ValueError) as e:
            logger.error(f"Configuration eMule illisible ({e}) : valeurs par défaut utilisées")

    pwd = cfg.get('password', '')
    if pwd:
        decrypted = decrypt(pwd)
        if decrypted:
            cfg['password_decrypted'] = decrypted

    return cfg


def save_emule_config(config):
    """Sauvegarde la configuration eMule (mot de passe chiffré une seule fois)"""
    config_file = current_app.config['CONFIG_FILE']
    try:
        config_to_save = dict(config)
        new_password = config_to_save.pop('password_decrypted', None)
        if new_password:
            config_to_save['password'] = encrypt(new_password)
        # Sinon 'password' reste la valeur déjà chiffrée lue dans le fichier
        atomic_write_json(config_file, config_to_save, indent=4)
        return True
    except Exception as e:
        logger.error(f"Erreur sauvegarde config eMule : {e}")
        return False


def _amulecmd(config, command):
    cmd = [
        'amulecmd',
        '-h', str(config['host']),
        '-P', config.get('password_decrypted', ''),
        '-p', str(config['ec_port']),
        '-c', command,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10)


def add_ed2k_link(link, config=None):
    """Ajoute un lien ED2K à aMule. Retourne (succès, message).

    Utilisé par la route /api/emule/add et par le moniteur de volumes manquants.
    """
    config = config or load_emule_config()
    if not config.get('enabled'):
        return False, 'aMule non activé'

    link = (link or '').strip()
    # Un lien ed2k ne contient ni espace de contrôle ni retour à la ligne :
    # on refuse tout ce qui pourrait glisser une autre commande amulecmd
    if not link.lower().startswith('ed2k://') or any(c in link for c in '\r\n\t'):
        return False, 'Lien ED2K invalide'

    try:
        result = _amulecmd(config, f'add {link}')
    except FileNotFoundError:
        return False, 'amulecmd introuvable'
    except subprocess.TimeoutExpired:
        return False, 'Timeout de connexion à aMule'

    if result.returncode == 0:
        return True, 'Lien ajouté à aMule'
    return False, (result.stderr or result.stdout or 'Erreur aMule').strip()[:300]


@emule_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required_for('POST')
def emule_config():
    """Configuration eMule (lecture complète et modification réservées aux admins)"""

    if request.method == 'GET':
        config = load_emule_config()
        if not current_user.is_admin:
            # La page de recherche a seulement besoin de savoir si aMule est actif
            return jsonify({'enabled': config.get('enabled', False)})
        # Masquer le mot de passe
        return jsonify({
            'enabled': config.get('enabled', False),
            'type': config.get('type', 'amule'),
            'host': config.get('host', ''),
            'ec_port': config.get('ec_port', 4712),
            'password': '****' if config.get('password') else ''
        })

    try:
        new_config = request.get_json(silent=True) or {}
        config = load_emule_config()

        config['enabled'] = bool(new_config.get('enabled', False))
        config['type'] = new_config.get('type', 'amule')
        config['host'] = str(new_config.get('host', '127.0.0.1')).strip()
        try:
            config['ec_port'] = int(new_config.get('ec_port', 4712))
        except (TypeError, ValueError):
            return jsonify({'success': False, 'error': 'Port EC invalide'}), 400

        # Ne change le mot de passe que s'il n'est pas masqué
        new_password = new_config.get('password', '')
        if new_password and new_password != '****':
            config['password_decrypted'] = new_password

        if save_emule_config(config):
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@emule_bp.route('/add', methods=['POST'])
@login_required
def add_to_emule():
    """Ajoute un lien ED2K à eMule"""
    data = request.get_json(silent=True) or {}
    link = data.get('link')
    if not link:
        return jsonify({'success': False, 'error': 'Lien manquant'}), 400

    success, message = add_ed2k_link(link)
    if success:
        return jsonify({'success': True, 'message': message})
    return jsonify({'success': False, 'error': message}), 400


@emule_bp.route('/test', methods=['GET'])
@login_required
def test_connection():
    """Test la connexion à eMule"""
    config = load_emule_config()
    if not config.get('enabled'):
        return jsonify({'success': False, 'error': 'aMule non activé'}), 400

    try:
        result = _amulecmd(config, 'status')
    except FileNotFoundError:
        return jsonify({'success': False, 'error': 'amulecmd introuvable'}), 500
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'error': 'Timeout de connexion à aMule'}), 504

    if result.returncode == 0:
        return jsonify({'success': True, 'message': 'Connexion réussie'})
    return jsonify({'success': False, 'error': (result.stderr or 'Erreur aMule')[:300]}), 502
