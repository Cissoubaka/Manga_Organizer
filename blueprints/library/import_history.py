"""
Historique des imports de fichiers
"""
import os
import shutil
import sqlite3

import database
from flask import current_app
import logging

logger = logging.getLogger(__name__)


def init_import_history_table():
    """Initialise la table d'historique des imports"""
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS import_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                operation_id TEXT UNIQUE,
                operation_type TEXT,
                status TEXT,
                import_path TEXT,
                files_processed INTEGER DEFAULT 0,
                files_imported INTEGER DEFAULT 0,
                files_replaced INTEGER DEFAULT 0,
                files_skipped INTEGER DEFAULT 0,
                files_failed INTEGER DEFAULT 0,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS import_history_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                operation_id TEXT,
                filename TEXT,
                source_path TEXT,
                destination_path TEXT,
                series_id INTEGER,
                series_title TEXT,
                action TEXT,
                status TEXT,
                message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (operation_id) REFERENCES import_history(operation_id),
                FOREIGN KEY (series_id) REFERENCES series(id) ON DELETE SET NULL
            )
        ''')
        
        # Colonnes ajoutées après coup : chemins de l'ancien fichier en cas de remplacement
        cursor.execute('PRAGMA table_info(import_history_files)')
        existing = {row[1] for row in cursor.fetchall()}
        for column in ('previous_path', 'previous_moved_to'):
            if column not in existing:
                cursor.execute(f'ALTER TABLE import_history_files ADD COLUMN {column} TEXT')

        conn.commit()
        conn.close()
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de la création de la table d'historique: {e}")
        return False


def log_import_operation(operation_id, operation_type, import_path, status='started', details=None):
    """Enregistre une opération d'import"""
    conn = None
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO import_history 
            (operation_id, operation_type, import_path, status, details)
            VALUES (?, ?, ?, ?, ?)
        ''', (operation_id, operation_type, import_path, status, details))
        
        conn.commit()
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de l'enregistrement de l'opération: {e}")
        return False
    finally:
        if conn:
            conn.close()


def log_import_file(operation_id, filename, source_path, destination_path, series_title, action, status,
                    message='', series_id=None, previous_path=None, previous_moved_to=None):
    """Enregistre l'import d'un fichier"""
    conn = None
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        conn.execute('''
            INSERT INTO import_history_files
            (operation_id, filename, source_path, destination_path, series_id, series_title,
             action, status, message, previous_path, previous_moved_to)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (operation_id, filename, source_path, destination_path, series_id, series_title,
              action, status, message, previous_path, previous_moved_to))
        conn.commit()
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de l'enregistrement du fichier: {e}")
        return False
    finally:
        if conn:
            conn.close()


def update_import_operation(operation_id, status, imported_count, replaced_count, skipped_count, failed_count):
    """Met à jour le statut d'une opération d'import"""
    conn = None
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE import_history 
            SET status = ?, files_imported = ?, files_replaced = ?, 
                files_skipped = ?, files_failed = ?, completed_at = CURRENT_TIMESTAMP
            WHERE operation_id = ?
        ''', (status, imported_count, replaced_count, skipped_count, failed_count, operation_id))
        
        conn.commit()
        return True
    except Exception as e:
        logger.exception(f"Erreur lors de la mise à jour de l'opération: {e}")
        return False
    finally:
        if conn:
            conn.close()


def get_import_history(limit=50):
    """Récupère l'historique des imports"""
    conn = None
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT * FROM import_history 
            ORDER BY created_at DESC 
            LIMIT ?
        ''', (limit,))
        
        history = [dict(row) for row in cursor.fetchall()]
        return history
    except Exception as e:
        logger.exception(f"Erreur lors de la récupération de l'historique: {e}")
        return []
    finally:
        if conn:
            conn.close()


def get_operation_details(operation_id):
    """Récupère les détails d'une opération"""
    conn = None
    try:
        conn = database.connect(current_app.config['DATABASE'], timeout=120.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Récupérer l'opération
        cursor.execute('SELECT * FROM import_history WHERE operation_id = ?', (operation_id,))
        row = cursor.fetchone()
        operation = dict(row) if row else None
        
        # Récupérer les fichiers de cette opération
        cursor.execute('''
            SELECT * FROM import_history_files 
            WHERE operation_id = ? 
            ORDER BY created_at
        ''', (operation_id,))
        
        files = [dict(row) for row in cursor.fetchall()]
        
        return {'operation': operation, 'files': files}
    except Exception as e:
        logger.exception(f"Erreur lors de la récupération des détails: {e}")
        return None
    finally:
        if conn:
            conn.close()


def _move_back(current_path, original_path):
    """Remet un fichier à son emplacement d'origine (sans jamais écraser)"""
    if not current_path or not os.path.exists(current_path):
        raise FileNotFoundError(f"fichier introuvable : {current_path}")
    if not original_path:
        raise ValueError("emplacement d'origine inconnu")
    if os.path.exists(original_path):
        raise FileExistsError(f"un fichier existe déjà à {original_path}")
    os.makedirs(os.path.dirname(original_path), exist_ok=True)
    shutil.move(current_path, original_path)


def _undo_file(record):
    """Annule l'action sur un fichier. Retourne un avertissement éventuel."""
    action = record['action']
    if action in ('imported', 'skipped'):
        # Importé : retour depuis la bibliothèque ; ignoré : retour depuis _doublons
        _move_back(record['destination_path'], record['source_path'])
        return None

    if action == 'replaced':
        _move_back(record['destination_path'], record['source_path'])
        previous_path = record.get('previous_path')
        previous_moved_to = record.get('previous_moved_to')
        if previous_path and previous_moved_to:
            _move_back(previous_moved_to, previous_path)
            return None
        return "ancien fichier non restauré automatiquement (voir le dossier _old_files)"

    return None


UNDOABLE_ACTIONS = ('imported', 'replaced', 'skipped')


def undo_import_operation(operation_id):
    """Annule une opération d'import : chaque fichier retourne dans le répertoire
    d'import, les fichiers remplacés reviennent dans la bibliothèque, puis les
    séries concernées sont rescannées.

    Retourne (succès, message, erreurs).
    """
    operation_details = get_operation_details(operation_id)
    if not operation_details or not operation_details['operation']:
        return False, "Opération non trouvée", []

    operation = operation_details['operation']
    if operation['status'] not in ('completed', 'partially_undone'):
        return False, "Seules les opérations terminées peuvent être annulées", []

    undone, warnings, errors = 0, [], []
    series_ids = set()
    db_path = current_app.config['DATABASE']

    for record in operation_details['files']:
        if record['status'] != 'success' or record['action'] not in UNDOABLE_ACTIONS:
            continue
        try:
            warning = _undo_file(record)
        except Exception as e:
            errors.append(f"{record['filename']} : {e}")
            continue

        undone += 1
        if warning:
            warnings.append(f"{record['filename']} : {warning}")
        if record.get('series_id'):
            series_ids.add(record['series_id'])

        conn = database.connect(db_path, timeout=120.0)
        try:
            conn.execute("UPDATE import_history_files SET status = 'undone' WHERE id = ?", (record['id'],))
            if record['action'] != 'skipped':
                conn.execute('DELETE FROM volumes WHERE filepath = ?', (record['destination_path'],))
            conn.commit()
        finally:
            conn.close()

    # Remettre la base en accord avec le disque
    from .scanner import LibraryScanner
    scanner = LibraryScanner(db_path)
    for series_id in series_ids:
        try:
            scanner.scan_single_series(series_id)
        except Exception as e:
            warnings.append(f"rescan de la série {series_id} : {e}")

    new_status = 'partially_undone' if errors else 'undone'
    conn = database.connect(db_path, timeout=120.0)
    try:
        conn.execute('UPDATE import_history SET status = ? WHERE operation_id = ?', (new_status, operation_id))
        conn.commit()
    finally:
        conn.close()

    message = f"Annulation : {undone} fichier(s) remis à leur emplacement d'origine"
    if errors:
        message += f" ({len(errors)} erreur(s), relancez l'annulation après correction)"
    return True, message, errors + warnings
