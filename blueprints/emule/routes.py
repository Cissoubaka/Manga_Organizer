"""
Routes for the eMule/aMule integration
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
from i18n import _

logger = logging.getLogger(__name__)


def load_emule_config():
    """Loads the eMule settings (decrypted password in password_decrypted)"""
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
    """Saves the eMule settings (password encrypted only once)"""
    config_file = current_app.config['CONFIG_FILE']
    try:
        config_to_save = dict(config)
        new_password = config_to_save.pop('password_decrypted', None)
        if new_password:
            config_to_save['password'] = encrypt(new_password)
        # Otherwise 'password' keeps the already encrypted value read from the file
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
    """Adds an ED2K link to aMule. Returns (success, message).

    Used by the /api/emule/add route and by the missing volume monitor.
    """
    config = config or load_emule_config()
    if not config.get('enabled'):
        return False, _('aMule non activé')

    link = (link or '').strip()
    # An ed2k link contains neither control whitespace nor line breaks:
    # reject anything that could slip in another amulecmd command
    if not link.lower().startswith('ed2k://') or any(c in link for c in '\r\n\t'):
        return False, _('Lien ED2K invalide')

    try:
        result = _amulecmd(config, f'add {link}')
    except FileNotFoundError:
        return False, 'amulecmd introuvable'
    except subprocess.TimeoutExpired:
        return False, _('Timeout de connexion à aMule')

    if result.returncode == 0:
        return True, _('Lien ajouté à aMule')
    return False, (result.stderr or result.stdout or _('Erreur aMule')).strip()[:300]


@emule_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required_for('POST')
def emule_config():
    """eMule settings (full read and changes reserved to admins)"""

    if request.method == 'GET':
        config = load_emule_config()
        if not current_user.is_admin:
            # The search page only needs to know whether aMule is enabled
            return jsonify({'enabled': config.get('enabled', False)})
        # Mask the password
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
            return jsonify({'success': False, 'error': _('Port EC invalide')}), 400

        # Only change the password if it is not masked
        new_password = new_config.get('password', '')
        if new_password and new_password != '****':
            config['password_decrypted'] = new_password

        if save_emule_config(config):
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': _('Erreur de sauvegarde')}), 500

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@emule_bp.route('/add', methods=['POST'])
@login_required
def add_to_emule():
    """Adds an ED2K link to eMule"""
    data = request.get_json(silent=True) or {}
    link = data.get('link')
    if not link:
        return jsonify({'success': False, 'error': _('Lien manquant')}), 400

    success, message = add_ed2k_link(link)
    if success:
        return jsonify({'success': True, 'message': message})
    return jsonify({'success': False, 'error': message}), 400


@emule_bp.route('/test', methods=['GET'])
@login_required
def test_connection():
    """Tests the connection to eMule"""
    config = load_emule_config()
    if not config.get('enabled'):
        return jsonify({'success': False, 'error': _('aMule non activé')}), 400

    try:
        result = _amulecmd(config, 'status')
    except FileNotFoundError:
        return jsonify({'success': False, 'error': 'amulecmd introuvable'}), 500
    except subprocess.TimeoutExpired:
        return jsonify({'success': False, 'error': _('Timeout de connexion à aMule')}), 504

    if result.returncode == 0:
        return jsonify({'success': True, 'message': _('Connexion réussie')})
    return jsonify({'success': False, 'error': (result.stderr or 'Erreur aMule')[:300]}), 502
