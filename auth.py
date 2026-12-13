"""
Module d'authentification pour l'application
Implémente une authentification basique avec Flask-Login
"""
from flask import Blueprint, request, jsonify, render_template, redirect, url_for
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import os
import json
from audit_log import log_login, log_logout, read_audit_logs, get_user_activity, log_audit
from middleware import IPBlocker
from flask_limiter.util import get_remote_address
from paths import data_path, atomic_write_json
import logging

logger = logging.getLogger(__name__)

# Initialize LoginManager
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message = 'Authentification requise'

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# 🔒 Stockage simple des utilisateurs dans un fichier JSON
USERS_FILE = data_path('users.json')

# Mot de passe du compte admin créé au premier démarrage : public (README),
# donc à changer obligatoirement à la première connexion
DEFAULT_ADMIN_PASSWORD = 'admin123'

# Routes accessibles tant que le mot de passe n'a pas été changé
PASSWORD_CHANGE_ALLOWED_ENDPOINTS = {
    'auth.change_password_page', 'auth.change_password', 'auth.logout',
    'auth.get_current_user', 'auth.login_page', 'auth.login', 'static',
}


class User(UserMixin):
    """Modèle d'utilisateur pour Flask-Login"""
    
    def __init__(self, id, username, password_hash=None, is_admin=False, session_version=0,
                 must_change_password=False):
        self.id = id
        self.username = username
        self.password_hash = password_hash
        self.is_admin = bool(is_admin)
        self.session_version = int(session_version or 0)
        self.must_change_password = bool(must_change_password)
    
    def set_password(self, password):
        """Hache le mot de passe"""
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        """Vérifie le mot de passe"""
        return check_password_hash(self.password_hash, password) if self.password_hash else False
    
    def get_id(self):
        # La version de session est incluse dans l'identifiant stocké en session
        # et dans le cookie « se souvenir de moi » : l'incrémenter (changement
        # de mot de passe) invalide toutes les sessions existantes.
        return f"{self.id}|{self.session_version}"


def _user_from_data(user_id, user_data):
    return User(user_id, user_data['username'], user_data.get('password_hash'),
                is_admin=user_data.get('is_admin', False),
                session_version=user_data.get('session_version', 0),
                must_change_password=user_data.get('must_change_password', False))


def _load_users():
    """Charge les utilisateurs depuis le fichier JSON.

    En cas de fichier illisible, retourne {} (personne ne peut se connecter)
    mais ne le recrée jamais : voir _create_default_user().
    """
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, 'r') as f:
                return json.load(f)
        except Exception as e:
            logger.exception(f"{USERS_FILE} illisible ({e}). Aucune connexion possible tant qu'il n'est pas réparé.")
            return {}
    return {}


def _save_users(users):
    """Sauvegarde les utilisateurs dans le fichier JSON"""
    try:
        atomic_write_json(USERS_FILE, users, indent=4)
        logger.debug(f"Utilisateurs sauvegardés dans {USERS_FILE}")
        return True
    except Exception as e:
        logger.exception(f"Sauvegarde des utilisateurs impossible ({USERS_FILE}) : {e}")
        return False


def _create_default_user():
    """Crée l'utilisateur administrateur par défaut si le fichier n'existe pas"""
    # Ne jamais écraser un fichier existant (même vide ou corrompu) :
    # cela réinitialiserait l'accès avec le mot de passe par défaut.
    if os.path.exists(USERS_FILE):
        users = _load_users()
        # L'admin principal (id 1) était admin de fait avant l'introduction de
        # is_admin : garantir le flag pour ne jamais perdre l'accès admin.
        changed = False
        if '1' in users and not users['1'].get('is_admin'):
            users['1']['is_admin'] = True
            changed = True
            logger.info("Flag is_admin restauré pour l'admin principal (id 1)")
        # Comptes encore sur le mot de passe par défaut (installations
        # antérieures au changement obligatoire) : l'imposer aussi
        for user_data in users.values():
            if (not user_data.get('must_change_password')
                    and check_password_hash(user_data.get('password_hash', ''), DEFAULT_ADMIN_PASSWORD)):
                user_data['must_change_password'] = True
                changed = True
                logger.warning(f"{user_data.get('username')} utilise le mot de passe par défaut : "
                      "changement obligatoire à la prochaine connexion")
        if changed:
            _save_users(users)
        return users
    
    logger.warning("Aucun utilisateur trouvé. Création de l'utilisateur admin par défaut...")
    
    # Créer un user admin avec un mot de passe par défaut
    admin_user = {
        'id': '1',
        'username': 'admin',
        'password_hash': generate_password_hash(DEFAULT_ADMIN_PASSWORD),
        'is_admin': True,
        'must_change_password': True,
    }
    
    users = {'1': admin_user}
    if not _save_users(users):
        logger.error("Impossible de sauvegarder l'utilisateur admin par défaut!")
        return {}
    
    logger.warning(f"Utilisateur admin créé (identifiant : admin, mot de passe : {DEFAULT_ADMIN_PASSWORD}) : "
                   "changement de mot de passe demandé à la première connexion")
    
    return users


@login_manager.user_loader
def user_loader(session_id):
    """Charge un utilisateur depuis le fichier (refusé si sa session est périmée)"""
    user_id, _, version = str(session_id).partition('|')
    users = _load_users()
    user_data = users.get(user_id)
    if not user_data:
        return None
    try:
        version = int(version or 0)
    except ValueError:
        return None
    if version != int(user_data.get('session_version', 0) or 0):
        return None  # mot de passe changé depuis : reconnexion obligatoire
    return _user_from_data(user_id, user_data)


def admin_required(f):
    """Restreint une route aux utilisateurs ayant is_admin=True.

    À placer sous @login_required. Le flag est relu à chaque requête via
    user_loader, donc un retrait des droits prend effet immédiatement.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return login_manager.unauthorized()
        if not getattr(current_user, 'is_admin', False):
            log_audit('USER', f'Accès admin refusé: {request.method} {request.path}',
                      username=current_user.username)
            return jsonify({'success': False, 'error': 'Accès refusé (admin requis)'}), 403
        return f(*args, **kwargs)
    return decorated


def admin_required_for(*methods):
    """Comme admin_required, mais seulement pour les méthodes HTTP données.

    Ex. @admin_required_for('POST', 'DELETE') : lecture ouverte à tous les
    utilisateurs connectés, modification réservée aux admins.
    """
    methods = {m.upper() for m in methods}

    def decorator(f):
        protected = admin_required(f)

        @wraps(f)
        def decorated(*args, **kwargs):
            if request.method in methods:
                return protected(*args, **kwargs)
            return f(*args, **kwargs)
        return decorated
    return decorator


def enforce_password_change():
    """before_request : tant que l'utilisateur connecté doit changer son mot
    de passe, seules la page de changement et la déconnexion sont accessibles"""
    if not current_user.is_authenticated or not getattr(current_user, 'must_change_password', False):
        return None
    if request.endpoint in PASSWORD_CHANGE_ALLOWED_ENDPOINTS:
        return None
    if request.method == 'GET' and not request.path.startswith('/api/'):
        return redirect(url_for('auth.change_password_page'))
    return jsonify({'success': False, 'password_change_required': True,
                    'error': 'Changez votre mot de passe avant de continuer'}), 403


@auth_bp.route('/login', methods=['GET'])
def login_page():
    """Affiche la page de connexion"""
    return render_template('auth.html', mode='login')


@auth_bp.route('/change-password', methods=['GET'])
@login_required
def change_password_page():
    """Page de changement du mot de passe (obligatoire après réinitialisation)"""
    return render_template('auth.html', mode='change',
                           required=current_user.must_change_password,
                           username=current_user.username)


@auth_bp.route('/login', methods=['POST'])
def login():
    """Route de connexion (API JSON)"""
    try:
        # 🔐 SÉCURITÉ: Vérifier si l'IP est bloquée
        ip_address = get_remote_address()
        if IPBlocker.is_ip_blocked(ip_address):
            status = IPBlocker.get_block_status(ip_address)
            return jsonify({
                'success': False,
                'error': 'Trop de tentatives échouées. Réessayez plus tard.',
                'details': {
                    'blocked': True,
                    'minutes_remaining': status.get('minutes_remaining', 30)
                }
            }), 429
        
        data = request.get_json(silent=True) or {}
        username = data.get('username', '').strip()
        password = data.get('password', '')
        
        if not username or not password:
            return jsonify({'success': False, 'error': 'Username et password requis'}), 400
        
        # Charger les utilisateurs
        users = _load_users()
        
        # Chercher l'utilisateur
        user_data = None
        user_id = None
        for uid, u in users.items():
            if u.get('username') == username:
                user_data = u
                user_id = uid
                break
        
        if not user_data or not check_password_hash(user_data.get('password_hash', ''), password):
            logger.warning(f"Tentative de connexion échouée pour: {username}")
            # 🔐 SÉCURITÉ: Enregistrer la tentative échouée
            attempt_count = IPBlocker.record_failed_attempt(ip_address)
            log_login(username, success=False, ip_address=ip_address, attempt_count=attempt_count)
            return jsonify({'success': False, 'error': 'Identifiant ou mot de passe incorrect'}), 401
        
        # Créer l'objet User et enregistrer la session
        user = _user_from_data(user_id, user_data)
        login_user(user, remember=True)
        
        # 🔐 SÉCURITÉ: Nettoyer les tentatives échouées après succès
        IPBlocker.record_successful_attempt(ip_address)
        
        logger.info(f"Connexion réussie: {username}")
        log_login(username, success=True, ip_address=ip_address)
        
        return jsonify({
            'success': True,
            'message': f'Bienvenue {username}',
            'user': {
                'id': user.id,
                'username': user.username,
                'is_admin': user_data.get('is_admin', False),
                'must_change_password': user.must_change_password,
            }
        })

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/logout', methods=['POST'])
@login_required
def logout():
    """Route de déconnexion"""
    username = current_user.username
    logout_user()
    logger.info(f"Déconnexion: {username}")
    log_logout(username)
    return jsonify({'success': True, 'message': 'Déconnecté avec succès'})


@auth_bp.route('/current-user', methods=['GET'])
def get_current_user():
    """Retourne l'utilisateur actuellement connecté"""
    if current_user.is_authenticated:
        return jsonify({
            'success': True,
            'user': {
                'id': current_user.id,
                'username': current_user.username,
                'is_admin': current_user.is_admin
            }
        })
    else:
        return jsonify({'success': False, 'error': 'Non authentifié'}), 401


@auth_bp.route('/change-password', methods=['POST'])
@login_required
def change_password():
    """Change le mot de passe de l'utilisateur connecté"""
    try:
        data = request.get_json(silent=True) or {}
        old_password = data.get('old_password', '')
        new_password = data.get('new_password', '')
        
        if not data.get('old_password') or not new_password:
            return jsonify({'success': False, 'error': 'Ancien et nouveau password requis'}), 400
        
        valid, msg = _validate_password(new_password)
        if not valid:
            return jsonify({'success': False, 'error': msg}), 400
        
        # Charger les utilisateurs
        users = _load_users()
        user_data = users.get(current_user.id, {})
        
        # Vérifier l'ancien mot de passe
        if not check_password_hash(user_data.get('password_hash', ''), old_password):
            return jsonify({'success': False, 'error': 'Ancien mot de passe incorrect'}), 401
        if new_password == old_password:
            return jsonify({'success': False, 'error': "Le nouveau mot de passe doit être différent de l'ancien"}), 400
        if new_password == DEFAULT_ADMIN_PASSWORD:
            return jsonify({'success': False, 'error': 'Ce mot de passe par défaut est public : choisissez-en un autre'}), 400
        
        # Changer le mot de passe et invalider les autres sessions
        user_data['password_hash'] = generate_password_hash(new_password)
        user_data.pop('must_change_password', None)
        user_data['session_version'] = int(user_data.get('session_version', 0) or 0) + 1
        users[current_user.id] = user_data
        
        # Sauvegarder ET vérifier le résultat
        if not _save_users(users):
            logger.error(f"Erreur lors de la sauvegarde du mot de passe pour {current_user.username}")
            return jsonify({'success': False, 'error': 'Erreur lors de la sauvegarde du mot de passe'}), 500
        
        # Garder la session courante active avec la nouvelle version
        login_user(_user_from_data(current_user.id, user_data), remember=True)
        
        logger.info(f"Mot de passe changé pour: {current_user.username}")
        
        # 🔐 SÉCURITÉ: Enregistrer l'action en audit
        log_audit('AUTH', f'Mot de passe changé pour {current_user.username}', level='INFO')
        
        return jsonify({'success': True, 'message': 'Mot de passe changé avec succès'})
    
    except Exception as e:
        logger.exception(f"Erreur change_password: {e}")
        return jsonify({'success': False, 'error': f'Erreur: {str(e)}'}), 500


@auth_bp.route('/audit-logs', methods=['GET'])
@login_required
@admin_required
def get_audit_logs():
    """Retourne les logs d'audit (admin only)"""
    try:
        limit = request.args.get('limit', 100, type=int)
        action_filter = request.args.get('action', None, type=str)
        
        # Récupérer les logs
        logs = read_audit_logs(limit=limit, action_filter=action_filter)
        
        return jsonify({
            'success': True,
            'count': len(logs),
            'logs': logs
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/user-activity/<username>', methods=['GET'])
@login_required
@admin_required
def get_user_audit(username):
    """Retourne l'activité d'un utilisateur spécifique (admin only)"""
    try:
        limit = request.args.get('limit', 50, type=int)
        
        # Récupérer l'activité
        activity = get_user_activity(username, limit=limit)
        
        return jsonify({
            'success': True,
            'username': username,
            'count': len(activity),
            'activity': activity
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# PHASE 3 - USER MANAGEMENT (CRUD Operations)
# ============================================================================

def _generate_user_id(users):
    """Génère un nouvel ID utilisateur unique"""
    if not users:
        return "2"
    existing_ids = [int(uid) for uid in users.keys() if uid.isdigit()]
    return str(max(existing_ids) + 1) if existing_ids else "2"


def _validate_username(username):
    """Valide le format du username"""
    if not username or len(username) < 3:
        return False, "Username doit avoir au moins 3 caractères"
    if len(username) > 32:
        return False, "Username doit avoir au maximum 32 caractères"
    if not username.islower():
        return False, "Username doit être en minuscules"
    if not all(c.isalnum() or c == '_' for c in username):
        return False, "Username ne peut contenir que des lettres, chiffres et _"
    return True, ""


def _validate_password(password):
    """Valide la force du mot de passe"""
    if not password or len(password) < 8:
        return False, "Mot de passe doit avoir au moins 8 caractères"
    if len(password) > 128:
        return False, "Mot de passe doit avoir au maximum 128 caractères"
    return True, ""


@auth_bp.route('/users', methods=['POST'])
@login_required
@admin_required
def create_user():
    """Crée un nouvel utilisateur (admin only)"""
    try:
        data = request.get_json(silent=True) or {}
        username = data.get('username', '').strip().lower()
        password = data.get('password', '')
        is_admin = data.get('is_admin', False)
        
        # Valider username
        valid, msg = _validate_username(username)
        if not valid:
            return jsonify({'success': False, 'error': msg}), 400
        
        # Valider password
        valid, msg = _validate_password(password)
        if not valid:
            return jsonify({'success': False, 'error': msg}), 400
        
        # Charger les utilisateurs
        users = _load_users()
        
        # Vérifier que le username n'existe pas
        for u in users.values():
            if u.get('username') == username:
                log_audit('USER', f'Tentative création utilisateur dupliqué: {username}',
                         admin=current_user.username)
                return jsonify({'success': False, 'error': 'Username déjà utilisé'}), 409
        
        # Créer le nouvel utilisateur
        user_id = _generate_user_id(users)
        new_user = {
            'id': user_id,
            'username': username,
            'password_hash': generate_password_hash(password),
            'is_admin': bool(is_admin)
        }
        
        users[user_id] = new_user
        if not _save_users(users):
            return jsonify({'success': False, 'error': 'Erreur lors de la sauvegarde de l\'utilisateur'}), 500
        
        # Log audit
        log_audit('USER', f'Utilisateur créé: {username}',
                 admin=current_user.username, new_user_id=user_id)
        
        logger.info(f"Utilisateur créé: {username} (ID: {user_id})")
        
        return jsonify({
            'success': True,
            'message': f'Utilisateur {username} créé',
            'user': {
                'id': user_id,
                'username': username,
                'is_admin': bool(is_admin)
            }
        }), 201
    
    except Exception as e:
        log_audit('USER', f'Erreur création utilisateur: {str(e)}', level='ERROR')
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/users', methods=['GET'])
@login_required
@admin_required
def list_users():
    """Liste tous les utilisateurs (admin only)"""
    try:
        users = _load_users()
        
        # Préparer la liste sans les password hashes
        users_list = []
        for uid, user_data in users.items():
            users_list.append({
                'id': uid,
                'username': user_data.get('username'),
                'is_admin': user_data.get('is_admin', False)
            })
        
        log_audit('USER', 'Liste utilisateurs consultée',
                 admin=current_user.username, count=len(users_list))
        
        return jsonify({
            'success': True,
            'count': len(users_list),
            'users': users_list
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/users/<user_id>', methods=['GET'])
@login_required
@admin_required
def get_user(user_id):
    """Récupère les détails d'un utilisateur (admin only)"""
    try:
        users = _load_users()
        
        if user_id not in users:
            return jsonify({'success': False, 'error': 'Utilisateur non trouvé'}), 404
        
        user_data = users[user_id]
        
        return jsonify({
            'success': True,
            'user': {
                'id': user_id,
                'username': user_data.get('username'),
                'is_admin': user_data.get('is_admin', False)
            }
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/users/<user_id>', methods=['PUT'])
@login_required
@admin_required
def update_user(user_id):
    """Modifie un utilisateur (admin only)"""
    try:
        data = request.get_json(silent=True) or {}
        users = _load_users()
        
        if user_id not in users:
            return jsonify({'success': False, 'error': 'Utilisateur non trouvé'}), 404
        
        user_data = users[user_id]
        old_data = user_data.copy()
        
        # Mettre à jour is_admin si fourni
        if 'is_admin' in data:
            # Empêcher de modifier l'admin principal
            if user_id == '1' and not data.get('is_admin'):
                return jsonify({'success': False, 'error': 'Cannot remove admin status from main admin'}), 400
            user_data['is_admin'] = bool(data.get('is_admin'))
        
        users[user_id] = user_data
        if not _save_users(users):
            return jsonify({'success': False, 'error': 'Erreur lors de la sauvegarde des modifications'}), 500
        
        # Log audit
        log_audit('USER', f'Utilisateur modifié: {user_data["username"]}',
                 admin=current_user.username, user_id=user_id, 
                 changes={'is_admin': old_data.get('is_admin') != user_data.get('is_admin')})
        
        logger.info(f"Utilisateur modifié: {user_data['username']}")
        
        return jsonify({
            'success': True,
            'message': f'Utilisateur {user_data["username"]} modifié',
            'user': {
                'id': user_id,
                'username': user_data.get('username'),
                'is_admin': user_data.get('is_admin', False)
            }
        })
    
    except Exception as e:
        log_audit('USER', f'Erreur modification utilisateur {user_id}: {str(e)}',
                 admin=current_user.username, level='ERROR')
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/users/<user_id>', methods=['DELETE'])
@login_required
@admin_required
def delete_user(user_id):
    """Supprime un utilisateur (admin only)"""
    try:
        # Empêcher la suppression de l'admin principal
        if user_id == '1':
            return jsonify({'success': False, 'error': 'Cannot delete main admin user'}), 400
        
        users = _load_users()
        
        if user_id not in users:
            return jsonify({'success': False, 'error': 'Utilisateur non trouvé'}), 404
        
        username = users[user_id].get('username', 'unknown')
        del users[user_id]
        if not _save_users(users):
            return jsonify({'success': False, 'error': 'Erreur lors de la suppression de l\'utilisateur'}), 500
        
        # Log audit
        log_audit('USER', f'Utilisateur supprimé: {username}',
                 admin=current_user.username, deleted_user_id=user_id)
        
        logger.info(f"Utilisateur supprimé: {username}")
        
        return jsonify({
            'success': True,
            'message': f'Utilisateur {username} supprimé'
        })
    
    except Exception as e:
        log_audit('USER', f'Erreur suppression utilisateur {user_id}: {str(e)}',
                 admin=current_user.username, level='ERROR')
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/users/<user_id>/reset-password', methods=['POST'])
@login_required
@admin_required
def reset_user_password(user_id):
    """Réinitialise le mot de passe d'un utilisateur (admin only)"""
    try:
        data = request.get_json(silent=True) or {}
        new_password = data.get('password', '')
        
        # Valider password
        valid, msg = _validate_password(new_password)
        if not valid:
            return jsonify({'success': False, 'error': msg}), 400
        
        users = _load_users()
        
        if user_id not in users:
            return jsonify({'success': False, 'error': 'Utilisateur non trouvé'}), 404
        
        user_data = users[user_id]
        username = user_data.get('username')
        
        # Changer le mot de passe et déconnecter l'utilisateur partout ;
        # il devra choisir le sien à la prochaine connexion
        user_data['password_hash'] = generate_password_hash(new_password)
        user_data['must_change_password'] = True
        user_data['session_version'] = int(user_data.get('session_version', 0) or 0) + 1
        users[user_id] = user_data
        if not _save_users(users):
            return jsonify({'success': False, 'error': 'Erreur lors de la sauvegarde du mot de passe'}), 500
        
        # Log audit
        log_audit('USER', f'Mot de passe réinitialisé: {username}',
                 admin=current_user.username, user_id=user_id)
        
        logger.info(f"Mot de passe changé pour: {username}")
        
        return jsonify({
            'success': True,
            'message': f'Mot de passe de {username} réinitialisé'
        })
    
    except Exception as e:
        log_audit('USER', f'Erreur reset password utilisateur {user_id}: {str(e)}',
                 admin=current_user.username, level='ERROR')
        return jsonify({'success': False, 'error': str(e)}), 500


@auth_bp.route('/performance-stats', methods=['GET'])
@login_required
@admin_required
def get_performance_stats():
    """Retourne les statistiques de performance (admin only)"""
    try:
        # Statistiques de blocage d'IP (tentatives de connexion échouées)
        blocked_ips = {}
        for ip in IPBlocker._load_attempts():
            status = IPBlocker.get_block_status(ip)
            if status and status.get('blocked'):
                blocked_ips[ip] = {
                    'attempts': status.get('attempts'),
                    'blocked_until': status.get('blocked_until'),
                    'minutes_remaining': status.get('minutes_remaining', 0)
                }
        
        return jsonify({
            'success': True,
            'performance': {
                'rate_limiting': {
                    'blocked_ips': len(blocked_ips),
                    'blocked_ips_details': blocked_ips
                }
            }
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
