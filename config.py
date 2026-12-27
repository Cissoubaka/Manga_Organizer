"""
Centralised application configuration
"""
import os
import sqlite3
import database
import sys
import logging

import paths

logger = logging.getLogger(__name__)

PLACEHOLDER_SECRET_KEYS = {
    'your-secret-key-change-this', 'your-secure-secret-key-here', 'changeme', 'secret',
}


def _get_secret_key():
    """SECRET_KEY: environment variable, otherwise a generated and kept key.

    - an example value (docker-compose, .env.example) is rejected;
    - without the variable, a random key is generated once in
      DATA_DIR/.secret_key (mode 600): sessions survive restarts.
    """
    secret_key = os.environ.get('SECRET_KEY', '').strip()

    if secret_key in PLACEHOLDER_SECRET_KEYS:
        print("🔴 ERREUR: SECRET_KEY vaut une valeur d'exemple. Générez-en une : "
              "python3 -c 'import secrets; print(secrets.token_hex(32))'", file=sys.stderr)
        raise ValueError("SECRET_KEY is a placeholder value")
    if secret_key:
        return secret_key

    key_file = paths.data_path('.secret_key')
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    if os.path.exists(key_file):
        with open(key_file) as f:
            secret_key = f.read().strip()
    if not secret_key:
        secret_key = os.urandom(32).hex()
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            f.write(secret_key)
        print(f"🔑 SECRET_KEY générée et enregistrée dans {key_file}")
    return secret_key


class Config:
    """Base configuration"""
    
    # 🔐 SECURITY: SECRET_KEY generated or read from the environment
    SECRET_KEY = _get_secret_key()
    
    # 🔐 SECURITY: configurable DEBUG, follows FLASK_ENV
    DEBUG = os.environ.get('DEBUG', 'False').lower() in ['true', '1', 'yes']
    
    # 🔐 SECURITY: secure session cookies
    # "Secure" cookies (sent over HTTPS only): enable them when
    # the application is served over HTTPS (directly or through a reverse proxy).
    # Enabled over plain HTTP, the browser would never send the cookie and
    # login would be impossible.
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() in ['true', '1', 'yes']
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_DURATION = 86400 * 30  # 30 jours
    SESSION_COOKIE_HTTPONLY = True  # No access from JavaScript
    SESSION_COOKIE_SAMESITE = 'Lax'  # Protection CSRF
    SESSION_COOKIE_NAME = 'manga_organizer_session'
    PERMANENT_SESSION_LIFETIME = 86400 * 7  # 7 jours
    
    # 🔐 SECURITY: CSRF protection on every modifying request
    # (token sent by static/js/csrf.js in the X-CSRFToken header)
    WTF_CSRF_CHECK_DEFAULT = True
    WTF_CSRF_TIME_LIMIT = None  # valid for the whole session (pages left open)
    
    # Chemins
    BASE_DIR = paths.BASE_DIR
    DATA_DIR = paths.DATA_DIR
    COVERS_DIR = paths.COVERS_DIR
    
    # Databases
    DATABASE = os.path.join(DATA_DIR, 'manga_library.db')
    
    # Configuration files
    CONFIG_FILE = os.path.join(DATA_DIR, 'emule_config.json')
    PROWLARR_CONFIG_FILE = os.path.join(DATA_DIR, 'prowlarr_config.json')
    MISSING_MONITOR_CONFIG_FILE = os.path.join(DATA_DIR, 'missing_monitor_config.json')
    LIBRARY_IMPORT_CONFIG_FILE = os.path.join(DATA_DIR, 'library_import_config.json')
    
    # Default eMule/aMule
    # For Docker: use AMULE_HOST to set the address
    AMULE_HOST = os.environ.get('AMULE_HOST', '127.0.0.1')
    EMULE_CONFIG = {
        'enabled': False,
        'type': 'amule',
        'host': AMULE_HOST,
        'port': 4711,
        'ec_port': 4712,
        'password': ''
    }
    
    # Default Prowlarr
    PROWLARR_CONFIG = {
        'enabled': False,
        'url': 'http://127.0.0.1',
        'port': 9696,
        'api_key': '',
        'selected_indexers': []
    }
    
    # Default qBittorrent
    QBITTORRENT_CONFIG_FILE = os.path.join(DATA_DIR, 'qbittorrent_config.json')
    QBITTORRENT_CONFIG = {
        'enabled': False,
        'url': 'http://127.0.0.1',
        'port': 8080,
        'username': '',
        'password': ''
    }
    
    # Configuration d'import automatique
    LIBRARY_IMPORT_CONFIG = {
        'auto_import_enabled': False,
        'import_path': '',
        'auto_assign_enabled': True,
        'auto_assign_rules': [],  # List of the auto-assignment rules
        'auto_import_interval': 60,  # in minutes
        'auto_import_interval_unit': 'minutes',  # 'minutes', 'hours', 'days'
        # When a volume is already there: ordered team list (best first)
        'preferred_teams': [],
        # Quality cutoff: volumes below it are "to improve" (0 / False = off)
        'upgrade_min_width': 0,
        'upgrade_preferred_team': False,
        # Images measured per file for the resolution (import and deep scan)
        'measure_pages': 5,
        # LanguageISO written in ComicInfo.xml ('' = not written)
        'comicinfo_language': '',
    }
    
    @staticmethod
    def init_app(app):
        """Initialises the folders and the database"""
        os.makedirs(Config.DATA_DIR, exist_ok=True)
        os.makedirs(Config.COVERS_DIR, exist_ok=True)
        
        # Initialise the database if it does not exist
        Config._init_database(Config.DATABASE)
    
    @staticmethod
    def _init_database(db_path):
        """Initialises the tables of the SQLite database"""
        
        conn = database.connect(db_path, timeout=30.0)
        cursor = conn.cursor()
        
        # Enable WAL mode (Write-Ahead Logging) for better concurrency
        cursor.execute('PRAGMA journal_mode=WAL')
        
        # Libraries table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS libraries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                path TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_scanned TIMESTAMP
            )
        ''')
        
        # Series table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS series (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                library_id INTEGER,
                title TEXT NOT NULL,
                path TEXT,
                total_volumes INTEGER,
                missing_volumes TEXT,
                has_parts INTEGER DEFAULT 0,
                last_scanned TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (library_id) REFERENCES libraries(id) ON DELETE CASCADE
            )
        ''')
        
        # Volumes table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS volumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                series_id INTEGER,
                part_number INTEGER,
                part_name TEXT,
                volume_number INTEGER,
                filename TEXT,
                filepath TEXT,
                author TEXT,
                year INTEGER,
                resolution TEXT,
                file_size INTEGER,
                page_count INTEGER,
                format TEXT,
                FOREIGN KEY (series_id) REFERENCES series(id) ON DELETE CASCADE
            )
        ''')
        
        # Page width measured in the files (deep scan, import), by path.
        # Apart from volumes, whose rows a scan rebuilds; size and mtime
        # tell whether the file changed since.
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS file_measurements (
                filepath TEXT PRIMARY KEY,
                file_size INTEGER,
                mtime REAL,
                page_width INTEGER,
                sample_pages INTEGER,
                measured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Reason why a file could not be measured, and its damaged pages
        # (JSON list), both added after the table
        for column in ('error TEXT', 'damaged_pages TEXT'):
            try:
                cursor.execute(f'ALTER TABLE file_measurements ADD COLUMN {column}')
            except sqlite3.OperationalError:
                pass

        # Pairs of series the user said are not duplicates (series_a < series_b)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS series_not_duplicates (
                series_a INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
                series_b INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
                PRIMARY KEY (series_a, series_b)
            )
        ''')

        conn.commit()
        
        # MangaBaka metadata columns (migrates the old Nautiljon columns)
        Config._add_metadata_columns(conn)
        
        # Add the missing volume monitoring tables
        Config._add_missing_monitor_tables(conn, db_path)
        
        # ON DELETE cascades were not active before PRAGMA foreign_keys
        # was enabled: clean up the orphan rows that piled up
        removed = database.purge_orphans(conn)
        if any(removed.values()):
            details = ', '.join(f'{n} {t}' for t, n in removed.items() if n)
            logger.info(f"Lignes orphelines supprimées : {details}")
        
        conn.close()

    # Metadata columns of the series table (source: MangaBaka API)
    METADATA_COLUMNS = [
        ('mangabaka_id', 'INTEGER'),
        ('mangabaka_url', 'TEXT'),
        ('mangabaka_cover_path', 'TEXT'),
        ('mangabaka_total_volumes', 'INTEGER'),
        ('mangabaka_editor', 'TEXT'),
        ('mangabaka_status', 'TEXT'),
        ('mangabaka_mangaka', 'TEXT'),
        ('mangabaka_year_start', 'INTEGER'),
        ('mangabaka_year_end', 'INTEGER'),
        ('mangabaka_updated_at', 'TIMESTAMP'),
        # Last title search without a result: the library enrichment
        # only retries it after NOT_FOUND_RETRY_DAYS
        ('mangabaka_not_found_at', 'TIMESTAMP'),
        # Genres and themes (JSON arrays), audience, type, anime, rating:
        # mangabaka_details_at stays NULL until they are fetched
        ('mangabaka_genres', 'TEXT'),
        ('mangabaka_demographic', 'TEXT'),
        ('mangabaka_themes', 'TEXT'),
        ('mangabaka_type', 'TEXT'),
        ('mangabaka_has_anime', 'INTEGER'),
        ('mangabaka_rating', 'INTEGER'),
        ('mangabaka_content_rating', 'TEXT'),
        ('mangabaka_details_at', 'TIMESTAMP'),
        ('ebdz_url', 'TEXT'),  # ebdz forum topic, pasted by the user
        ('tags', 'TEXT'),  # JSON array of tags
        ('is_oneshot', 'INTEGER DEFAULT 0')  # 1 = one-shot (no volumes)
    ]

    # Old Nautiljon columns taken over as is by MangaBaka
    LEGACY_NAUTILJON_COLUMNS = [
        'url', 'cover_path', 'total_volumes', 'editor', 'status',
        'mangaka', 'year_start', 'year_end', 'updated_at'
    ]

    @staticmethod
    def _add_metadata_columns(conn):
        """Creates the metadata columns, migrating the existing Nautiljon data"""
        cursor = conn.cursor()
        
        cursor.execute("PRAGMA table_info(series)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        
        # One-time migration: rename nautiljon_* to mangabaka_* to keep
        # status, volume count, cover... (badges and monitor)
        if 'nautiljon_status' in existing_columns and 'mangabaka_status' not in existing_columns:
            for name in Config.LEGACY_NAUTILJON_COLUMNS:
                if f'nautiljon_{name}' in existing_columns:
                    cursor.execute(f"ALTER TABLE series RENAME COLUMN nautiljon_{name} TO mangabaka_{name}")
                    existing_columns.discard(f'nautiljon_{name}')
                    existing_columns.add(f'mangabaka_{name}')
            # Nautiljon URLs are not MangaBaka URLs: without mangabaka_id,
            # these series stay "to enrich" and will be updated by MangaBaka
            cursor.execute("UPDATE series SET mangabaka_url = NULL WHERE mangabaka_url LIKE '%nautiljon%'")
            logger.info("Colonnes Nautiljon migrées vers MangaBaka (données conservées)")
        
        for col_name, col_type in Config.METADATA_COLUMNS:
            if col_name not in existing_columns:
                try:
                    cursor.execute(f"ALTER TABLE series ADD COLUMN {col_name} {col_type}")
                except sqlite3.OperationalError as e:
                    if 'already exists' not in str(e):
                        logger.warning(f"Impossible d'ajouter {col_name}: {e}")
        
        conn.commit()

    @staticmethod
    def _add_missing_monitor_tables(conn, db_path):
        """Creates the missing volume monitoring tables if they do not exist"""
        cursor = conn.cursor()
        
        # Library monitoring table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missing_volume_library (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                library_id INTEGER UNIQUE,
                enabled INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (library_id) REFERENCES libraries(id) ON DELETE CASCADE
            )
        ''')
        
        # Series monitoring table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missing_volume_monitor (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                series_id INTEGER UNIQUE,
                enabled INTEGER DEFAULT 1,
                search_sources TEXT DEFAULT '["prowlarr"]',
                auto_download_enabled INTEGER DEFAULT 0,
                last_checked TIMESTAMP,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (series_id) REFERENCES series(id) ON DELETE CASCADE
            )
        ''')
        
        # Automatic download history table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missing_volume_downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                volume_number INTEGER,
                client TEXT,
                success INTEGER,
                message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        conn.commit()


class DevelopmentConfig(Config):
    """Development configuration"""
    DEBUG = True


class ProductionConfig(Config):
    """Production configuration (Secure cookies: see SESSION_COOKIE_SECURE)"""
    DEBUG = False
    TESTING = False


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
