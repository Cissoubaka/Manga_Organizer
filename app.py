"""
Main entry point of the Manga Organizer application
"""
from flask import Flask, send_from_directory, request, jsonify, redirect, g
from dotenv import load_dotenv
from urllib.parse import quote
import logging
import mimetypes
import os
import time

# Load the environment variables from .env (in the app directory)
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
load_dotenv(env_path)

from config import config
from encryption import ensure_encryption_key
from app_logging import setup_logging
from i18n import _

logger = logging.getLogger(__name__)

# Installable application manifest (missing from the default types table)
mimetypes.add_type('application/manifest+json', '.webmanifest')

# Requests never logged, even in detailed mode: static files and
# periodic polling from the interface (they would flood the log)
_QUIET_ENDPOINTS = {'static', 'i18n_catalog', 'serve_cover', 'favicon', 'library.task_status', 'logs.logs_api'}


def _env_flag(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def create_app(config_name='default'):
    """Factory creating the Flask application"""

    setup_logging()
    from version import get_version
    logger.info(f"Démarrage de Manga Organizer {get_version()} (configuration {config_name})")

    # Initialise the encryption key
    ensure_encryption_key()

    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # Initialise the app (create the directories and the database, purge orphans)
    config[config_name].init_app(app)

    # 🔐 Behind a reverse proxy (nginx, Traefik, Caddy...), TRUST_PROXY=<number
    # of proxies> gives the real client IP (X-Forwarded-For).
    # Without it, every client shares the proxy IP: 10 failed
    # logins would lock everybody out. Do not enable it without a proxy (the header
    # could be forged by the client).
    trusted_proxies = int(os.environ.get('TRUST_PROXY', '0') or 0)
    if trusted_proxies > 0:
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=trusted_proxies, x_proto=trusted_proxies,
                                x_host=trusted_proxies)
        logger.info(f"Reverse proxy de confiance : {trusted_proxies}")

    # 🔐 CSRF protection: token checked on every modifying request
    # (the token is given to pages through <meta name="csrf-token"> and sent back
    # by static/js/csrf.js in the X-CSRFToken header)
    from flask_wtf.csrf import CSRFProtect, generate_csrf
    CSRFProtect(app)

    # Interface translation (English by default, French on request)
    import i18n
    i18n.init_app(app)

    @app.context_processor
    def inject_csrf_token():
        return {'csrf_token': generate_csrf, 'app_version': get_version()}

    @app.after_request
    def set_csrf_cookie(response):
        # The token is also exposed in a cookie readable by the page JS
        # (same origin only) for pages without the <meta> tag
        if request.endpoint != 'static':
            response.set_cookie('csrf_token', generate_csrf(), samesite='Strict',
                                secure=app.config.get('SESSION_COOKIE_SECURE', False))
        return response

    from flask_wtf.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        from audit_log import log_csrf_failure
        log_csrf_failure(error.description)
        return jsonify({'success': False, 'error': _('Jeton CSRF invalide ou expiré. Rechargez la page.')}), 400

    logger.debug("Protection CSRF activée")

    # 🔐 CORS: the interface is served from the same origin, so CORS is
    # disabled by default. CORS_ORIGINS="https://a,https://b" to open it.
    cors_origins = [o.strip() for o in os.environ.get('CORS_ORIGINS', '').split(',') if o.strip()]
    if cors_origins:
        from flask_cors import CORS
        CORS(app, origins=cors_origins, supports_credentials=True,
             methods=['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS'],
             allow_headers=['Content-Type', 'Authorization', 'X-CSRFToken'], max_age=3600)
        logger.info(f"CORS autorisé pour : {', '.join(cors_origins)}")

    # 🔐 SECURITY: add the HTTP security headers
    @app.after_request
    def set_security_headers(response):
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'same-origin'
        # 'unsafe-inline' is still needed while templates contain
        # inline scripts and onclick handlers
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
        # HSTS only if the application is served over HTTPS
        if app.config.get('SESSION_COOKIE_SECURE'):
            response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        return response

    logger.debug("En-têtes de sécurité HTTP activés")

    # Detailed mode: every request received, with its status and duration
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

    # 🔐 SECURITY: INITIALISE Flask-Login BEFORE the blueprints
    from auth import login_manager, auth_bp, _create_default_user, enforce_password_change
    login_manager.init_app(app)
    # Default or reset password: change required
    app.before_request(enforce_password_change)

    @login_manager.unauthorized_handler
    def unauthorized():
        """401 JSON for the API, redirect to the login page for pages"""
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'error': _('Authentification requise')}), 401
        # Relative path only (never an absolute URL in next)
        return redirect('/auth/login?next=' + quote(request.full_path.rstrip('?'), safe='/'))

    logger.debug("Authentification Flask-Login initialisée")

    # ⚡ Rate limiting
    from middleware import init_rate_limiter
    limiter = init_rate_limiter(app)

    # Covers (series images): reserved to logged-in users
    from flask_login import login_required

    @app.route('/favicon.ico')
    def favicon():
        return send_from_directory(os.path.join(app.root_path, 'static', 'icons'), 'favicon.ico',
                                   max_age=86400)

    @app.route('/covers/<path:filename>')
    @login_required
    def serve_cover(filename):
        return send_from_directory(app.config['COVERS_DIR'], filename, max_age=86400)

    # Register the blueprints AFTER login_manager is initialised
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
    from blueprints.komga import komga_bp
    from blueprints.kavita import kavita_bp
    from blueprints.ebdz import ebdz_bp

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
    app.register_blueprint(komga_bp, url_prefix='/api/komga')
    app.register_blueprint(kavita_bp, url_prefix='/api/kavita')
    app.register_blueprint(ebdz_bp)
    app.register_blueprint(auth_bp)

    # Background task tracking polls the server every 2 s:
    # do not count it in the global request limit
    limiter.exempt(app.view_functions['library.task_status'])
    # Same for the live follow of the Logs page
    limiter.exempt(app.view_functions['logs.logs_api'])
    # Login: dedicated limit, on top of IP blocking after 10 failures
    app.view_functions['auth.login'] = limiter.limit(
        os.environ.get('LOGIN_RATE_LIMIT', '10 per minute'))(app.view_functions['auth.login'])

    # Create the default user if it does not exist
    _create_default_user()

    from blueprints.missing_monitor.scheduler import missing_volume_scheduler
    from blueprints.library.scheduler import library_import_scheduler
    missing_volume_scheduler.init_app(app)
    library_import_scheduler.init_app(app)

    # Start the schedulers according to the saved settings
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
    # Development mode (python app.py). In production: python run.py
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
