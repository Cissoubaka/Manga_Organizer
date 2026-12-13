"""
Point d'entrée principal de l'application Manga Manager
"""
from flask import Flask, send_from_directory, request, jsonify, redirect, g
from dotenv import load_dotenv
from urllib.parse import quote
import logging
import mimetypes
import os
import time

# Charger les variables d'environnement depuis .env (dans le répertoire de l'app)
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
load_dotenv(env_path)

from config import config
from encryption import ensure_encryption_key
from app_logging import setup_logging

logger = logging.getLogger(__name__)

# Manifeste de l'application installable (absent de la table des types par défaut)
mimetypes.add_type('application/manifest+json', '.webmanifest')

# Requêtes non journalisées même en mode détaillé : fichiers statiques et
# interrogations périodiques de l'interface (elles noieraient le journal)
_QUIET_ENDPOINTS = {'static', 'serve_cover', 'favicon', 'library.task_status', 'logs.logs_api'}


def _env_flag(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def create_app(config_name='default'):
    """Factory pour créer l'application Flask"""

    setup_logging()
    from version import get_version
    logger.info(f"Démarrage de Manga Organizer {get_version()} (configuration {config_name})")

    # Initialiser la clé de chiffrement
    ensure_encryption_key()

    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # Initialiser l'app (créer les répertoires, la base, purger les orphelins)
    config[config_name].init_app(app)

    # 🔐 Derrière un reverse proxy (nginx, Traefik, Caddy...), TRUST_PROXY=<nombre
    # de proxys> permet de récupérer la vraie IP du client (X-Forwarded-For).
    # Sans cela, tous les clients partagent l'IP du proxy : 10 échecs de
    # connexion bloqueraient tout le monde. Ne pas l'activer sans proxy (l'en-tête
    # serait falsifiable par le client).
    trusted_proxies = int(os.environ.get('TRUST_PROXY', '0') or 0)
    if trusted_proxies > 0:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=trusted_proxies, x_proto=trusted_proxies,
                                x_host=trusted_proxies)
        logger.info(f"Reverse proxy de confiance : {trusted_proxies}")

    # 🔐 Protection CSRF : jeton vérifié sur toutes les requêtes modifiantes
    # (le jeton est fourni aux pages via <meta name="csrf-token"> et renvoyé
    # par static/js/csrf.js dans l'en-tête X-CSRFToken)
    from flask_wtf.csrf import CSRFProtect, generate_csrf
    CSRFProtect(app)

    @app.context_processor
    def inject_csrf_token():
        return {'csrf_token': generate_csrf, 'app_version': get_version()}

    @app.after_request
    def set_csrf_cookie(response):
        # Le jeton est aussi exposé en cookie lisible par le JS de la page
        # (même origine uniquement) pour les pages sans balise <meta>
        if request.endpoint != 'static':
            response.set_cookie('csrf_token', generate_csrf(), samesite='Strict',
                                secure=app.config.get('SESSION_COOKIE_SECURE', False))
        return response

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        from audit_log import log_csrf_failure
        log_csrf_failure(error.description)
        return jsonify({'success': False, 'error': 'Jeton CSRF invalide ou expiré. Rechargez la page.'}), 400

    logger.debug("Protection CSRF activée")

    # 🔐 CORS : l'interface est servie par la même origine, CORS est donc
    # désactivé par défaut. CORS_ORIGINS="https://a,https://b" pour l'ouvrir.
    cors_origins = [o.strip() for o in os.environ.get('CORS_ORIGINS', '').split(',') if o.strip()]
    if cors_origins:
        from flask_cors import CORS
        CORS(app, origins=cors_origins, supports_credentials=True,
             methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
             allow_headers=['Content-Type', 'Authorization', 'X-CSRFToken'], max_age=3600)
        logger.info(f"CORS autorisé pour : {', '.join(cors_origins)}")

    # 🔐 SÉCURITÉ: Ajouter les en-têtes HTTP de sécurité
    @app.after_request
    def set_security_headers(response):
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        # 'unsafe-inline' reste nécessaire tant que les templates contiennent
        # des scripts et gestionnaires onclick en ligne
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: https:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "frame-ancestors 'self'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        # HSTS uniquement si l'application est servie en HTTPS
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        return response

    logger.debug("En-têtes de sécurité HTTP activés")

    # Mode détaillé : chaque requête reçue, avec son statut et sa durée
    request_logger = logging.getLogger('http.access')

    @app.before_request
    def start_request_timer():
        g.request_started = time.monotonic()

    @app.after_request
    def log_request(response):
        if request_logger.isEnabledFor(logging.DEBUG) and request.endpoint not in _QUIET_ENDPOINTS:
            from flask_login import current_user
            user = current_user.username if current_user and current_user.is_authenticated else '-'
            elapsed = (time.monotonic() - g.get('request_started', time.monotonic())) * 1000
            request_logger.debug(f"{request.method} {request.full_path.rstrip('?')} → {response.status_code} "
                                 f"({elapsed:.0f} ms, {user})")
        return response

    # 🔐 SÉCURITÉ: INITIALISER Flask-Login AVANT les blueprints
    from auth import login_manager, auth_bp, _create_default_user, enforce_password_change
    login_manager.init_app(app)
    # Mot de passe par défaut ou réinitialisé : changement obligatoire
    app.before_request(enforce_password_change)

    @login_manager.unauthorized_handler
    def unauthorized():
        """401 JSON pour l'API, redirection vers la connexion pour les pages"""
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'error': 'Authentification requise'}), 401
        # Chemin relatif uniquement (jamais d'URL absolue dans next)
        return redirect('/auth/login?next=' + quote(request.full_path.rstrip('?'), safe='/'))

    logger.debug("Authentification Flask-Login initialisée")

    # ⚡ Rate limiting
    from middleware import init_rate_limiter
    limiter = init_rate_limiter(app)

    # Couvertures (images des séries) : réservées aux utilisateurs connectés
    from flask_login import login_required

    @app.route('/favicon.ico')
    def favicon():
        return send_from_directory(os.path.join(app.root_path, 'static', 'icons'), 'favicon.ico',
                                   max_age=86400)

    @app.route('/covers/<path:filename>')
    @login_required
    def serve_cover(filename):
        return send_from_directory(app.config['COVERS_DIR'], filename, max_age=86400)

    # Enregistrer les blueprints APRÈS que login_manager soit initialisé
    from blueprints.library import library_bp
    from blueprints.search import search_bp
    from blueprints.emule import emule_bp
    from blueprints.prowlarr import prowlarr_bp
    from blueprints.mangabaka import mangabaka_bp
    from blueprints.settings import settings_bp
    from blueprints.qbittorrent import qbittorrent_bp
    from blueprints.missing_monitor import missing_monitor_bp
    from blueprints.audit import audit_bp
    from blueprints.logs import logs_bp

    app.register_blueprint(library_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(emule_bp, url_prefix='/api/emule')
    app.register_blueprint(prowlarr_bp, url_prefix='/api/prowlarr')
    app.register_blueprint(mangabaka_bp, url_prefix='/api/mangabaka')
    app.register_blueprint(qbittorrent_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(missing_monitor_bp, url_prefix='/api/missing-monitor')
    app.register_blueprint(audit_bp)
    app.register_blueprint(logs_bp)
    app.register_blueprint(auth_bp)

    # Le suivi des tâches de fond interroge le serveur toutes les 2 s :
    # ne pas le compter dans la limite globale de requêtes
    limiter.exempt(app.view_functions['library.task_status'])
    # Idem pour le suivi en direct de la page Logs
    limiter.exempt(app.view_functions['logs.logs_api'])
    # Connexion : limite dédiée, en plus du blocage d'IP après 10 échecs
    app.view_functions['auth.login'] = limiter.limit(
        os.environ.get('LOGIN_RATE_LIMIT', '10 per minute'))(app.view_functions['auth.login'])

    # Créer l'utilisateur par défaut s'il n'existe pas
    _create_default_user()

    from blueprints.missing_monitor.scheduler import missing_volume_scheduler
    from blueprints.library.scheduler import library_import_scheduler
    missing_volume_scheduler.init_app(app)
    library_import_scheduler.init_app(app)

    # Démarrer les schedulers selon les configurations enregistrées
    with app.app_context():
        from blueprints.library.import_history import init_import_history_table
        init_import_history_table()

        from blueprints.library.routes import load_library_import_config
        import_config = load_library_import_config()
        if import_config.get('auto_import_enabled', False):
            try:
                library_import_scheduler.add_job(import_config.get('auto_import_interval', 60),
                                                 import_config.get('auto_import_interval_unit', 'minutes'))
            except ValueError as e:
                logger.warning(f"Import automatique non programmé : {e}")

        from blueprints.missing_monitor.routes import load_monitor_config
        try:
            missing_volume_scheduler.apply_config(load_monitor_config())
        except ValueError as e:
            logger.warning(f"Surveillance des volumes non programmée : {e}")

    from blueprints.mangabaka.scheduler import refresh_scheduler
    refresh_scheduler.start(app.config['DATABASE'])

    return app


if __name__ == '__main__':
    # Mode développement (python app.py). En production : python run.py
    config_name = os.getenv('FLASK_ENV', 'development')
    app = create_app(config_name)
    port = int(os.environ.get('PORT', 5000))

    print("=" * 60)
    print("Gestionnaire Multi-Bibliothèques Manga")
    print("=" * 60)
    print(f"Mode: {config_name.upper()}")
    print(f"Accédez à http://localhost:{port}")
    print("=" * 60)

    app.run(debug=config_name == 'development', host='0.0.0.0', port=port, use_reloader=False)
