"""
Configuration centralisée de l'application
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
    """SECRET_KEY : variable d'environnement, sinon clé générée et conservée.

    - une valeur d'exemple (docker-compose, .env.example) est refusée ;
    - sans variable, une clé aléatoire est générée une fois dans
      DATA_DIR/.secret_key (droits 600) : les sessions survivent aux redémarrages.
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
    """Configuration de base"""
    
    # 🔐 SÉCURITÉ: SECRET_KEY générée ou récupérée depuis l'env
    SECRET_KEY = _get_secret_key()
    
    # 🔐 SÉCURITÉ: DEBUG configurable, sensible à FLASK_ENV
    DEBUG = os.environ.get('DEBUG', 'False').lower() in ['true', '1', 'yes']
    
    # 🔐 SÉCURITÉ: Session cookies sécurisés
    # Cookies « Secure » (envoyés uniquement en HTTPS) : à activer quand
    # l'application est servie en HTTPS (directement ou via un reverse proxy).
    # Activé en HTTP simple, le navigateur n'enverrait jamais le cookie et la
    # connexion serait impossible.
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() in ['true', '1', 'yes']
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_DURATION = 86400 * 30  # 30 jours
    SESSION_COOKIE_HTTPONLY = True  # Pas d'accès via JavaScript
    SESSION_COOKIE_SAMESITE = 'Lax'  # Protection CSRF
    SESSION_COOKIE_NAME = 'manga_organizer_session'
    PERMANENT_SESSION_LIFETIME = 86400 * 7  # 7 jours
    
    # 🔐 SÉCURITÉ: CSRF Protection sur toutes les requêtes modifiantes
    # (jeton envoyé par static/js/csrf.js dans l'en-tête X-CSRFToken)
    WTF_CSRF_CHECK_DEFAULT = True
    WTF_CSRF_TIME_LIMIT = None  # valable toute la session (pages laissées ouvertes)
    
    # Chemins
    BASE_DIR = paths.BASE_DIR
    DATA_DIR = paths.DATA_DIR
    COVERS_DIR = paths.COVERS_DIR
    
    # Bases de données
    DATABASE = os.path.join(DATA_DIR, 'manga_library.db')
    
    # Fichiers de configuration
    CONFIG_FILE = os.path.join(DATA_DIR, 'emule_config.json')
    PROWLARR_CONFIG_FILE = os.path.join(DATA_DIR, 'prowlarr_config.json')
    MISSING_MONITOR_CONFIG_FILE = os.path.join(DATA_DIR, 'missing_monitor_config.json')
    LIBRARY_IMPORT_CONFIG_FILE = os.path.join(DATA_DIR, 'library_import_config.json')
    
    # eMule/aMule par défaut
    # Pour Docker: utiliser AMULE_HOST pour configurer l'adresse
    AMULE_HOST = os.environ.get('AMULE_HOST', '127.0.0.1')
    EMULE_CONFIG = {
        'enabled': False,
        'type': 'amule',
        'host': AMULE_HOST,
        'port': 4711,
        'ec_port': 4712,
        'password': ''
    }
    
    # Prowlarr par défaut
    PROWLARR_CONFIG = {
        'enabled': False,
        'url': 'http://127.0.0.1',
        'port': 9696,
        'api_key': '',
        'selected_indexers': []
    }
    
    # qBittorrent par défaut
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
        'auto_assign_rules': [],  # Liste des règles d'auto-assignation
        'auto_import_interval': 60,  # en minutes
        'auto_import_interval_unit': 'minutes'  # 'minutes', 'hours', 'days'
    }
    
    @staticmethod
    def init_app(app):
        """Initialise les répertoires et la base de données"""
        os.makedirs(Config.DATA_DIR, exist_ok=True)
        os.makedirs(Config.COVERS_DIR, exist_ok=True)
        
        # Initialiser la base de données si elle n'existe pas
        Config._init_database(Config.DATABASE)
    
    @staticmethod
    def _init_database(db_path):
        """Initialise les tables de la base de données SQLite"""
        
        conn = database.connect(db_path, timeout=30.0)
        cursor = conn.cursor()
        
        # Activer le mode WAL (Write-Ahead Logging) pour de meilleures performances concurrentes
        cursor.execute('PRAGMA journal_mode=WAL')
        
        # Table des bibliothèques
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
        
        # Table des séries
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
        
        # Table des volumes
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
        
        conn.commit()
        
        # Colonnes de métadonnées MangaBaka (migre les anciennes colonnes Nautiljon)
        Config._add_metadata_columns(conn)
        
        # Ajouter les tables de surveillance des volumes manquants
        Config._add_missing_monitor_tables(conn, db_path)
        
        # Les cascades ON DELETE n'étaient pas actives avant l'activation de
        # PRAGMA foreign_keys : nettoyer les lignes orphelines accumulées
        removed = database.purge_orphans(conn)
        if any(removed.values()):
            details = ', '.join(f'{n} {t}' for t, n in removed.items() if n)
            logger.info(f"Lignes orphelines supprimées : {details}")
        
        conn.close()

    # Colonnes de métadonnées de la table series (source : API MangaBaka)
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
        # Dernière recherche par titre sans résultat : l'enrichissement de la
        # bibliothèque ne la retente qu'après NOT_FOUND_RETRY_DAYS
        ('mangabaka_not_found_at', 'TIMESTAMP'),
        ('tags', 'TEXT'),  # JSON array de tags
        ('is_oneshot', 'INTEGER DEFAULT 0')  # 1 = one-shot (pas de volumes)
    ]

    # Anciennes colonnes Nautiljon reprises telles quelles par MangaBaka
    LEGACY_NAUTILJON_COLUMNS = [
        'url', 'cover_path', 'total_volumes', 'editor', 'status',
        'mangaka', 'year_start', 'year_end', 'updated_at'
    ]

    @staticmethod
    def _add_metadata_columns(conn):
        """Crée les colonnes de métadonnées, en migrant les données Nautiljon existantes"""
        cursor = conn.cursor()
        
        cursor.execute("PRAGMA table_info(series)")
        existing_columns = {row[1] for row in cursor.fetchall()}
        
        # Migration unique : renommer nautiljon_* en mangabaka_* pour conserver
        # statut, nombre de volumes, couverture... (badges et moniteur)
        if 'nautiljon_status' in existing_columns and 'mangabaka_status' not in existing_columns:
            for name in Config.LEGACY_NAUTILJON_COLUMNS:
                if f'nautiljon_{name}' in existing_columns:
                    cursor.execute(f"ALTER TABLE series RENAME COLUMN nautiljon_{name} TO mangabaka_{name}")
                    existing_columns.discard(f'nautiljon_{name}')
                    existing_columns.add(f'mangabaka_{name}')
            # Les URL Nautiljon ne sont pas des URL MangaBaka : sans mangabaka_id,
            # ces séries restent « à enrichir » et seront mises à jour par MangaBaka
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
        """Crée les tables de surveillance des volumes manquants si elles n'existent pas"""
        cursor = conn.cursor()
        
        # Table de surveillance des bibliothèques
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS missing_volume_library (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                library_id INTEGER UNIQUE,
                enabled INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (library_id) REFERENCES libraries(id) ON DELETE CASCADE
            )
        ''')
        
        # Table de surveillance des séries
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
        
        # Table d'historique des téléchargements automatiques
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
    """Configuration de développement"""
    DEBUG = True


class ProductionConfig(Config):
    """Configuration de production (cookies Secure : voir SESSION_COOKIE_SECURE)"""
    DEBUG = False
    TESTING = False


config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
