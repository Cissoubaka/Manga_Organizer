"""
Connexions SQLite de l'application.

Toujours passer par connect() : SQLite n'applique les clés étrangères (et donc
les ON DELETE CASCADE) que si PRAGMA foreign_keys est activé sur CHAQUE
connexion. Sans cela, supprimer une bibliothèque laisse ses séries orphelines.
"""
import sqlite3


def connect(db_path, timeout=30.0, row_factory=False, **kwargs):
    """Ouvre une connexion avec les clés étrangères activées"""
    kwargs.setdefault('check_same_thread', False)
    conn = sqlite3.connect(db_path, timeout=timeout, **kwargs)
    conn.execute('PRAGMA foreign_keys = ON')
    if row_factory:
        conn.row_factory = sqlite3.Row
    return conn


def purge_orphans(conn):
    """Supprime les lignes orphelines laissées quand les cascades ne marchaient pas.

    Retourne {table: nombre de lignes supprimées}.
    """
    statements = {
        'series': 'DELETE FROM series WHERE library_id IS NULL '
                  'OR library_id NOT IN (SELECT id FROM libraries)',
        'volumes': 'DELETE FROM volumes WHERE series_id IS NULL '
                   'OR series_id NOT IN (SELECT id FROM series)',
        'missing_volume_monitor': 'DELETE FROM missing_volume_monitor '
                                  'WHERE series_id NOT IN (SELECT id FROM series)',
        'missing_volume_library': 'DELETE FROM missing_volume_library '
                                  'WHERE library_id NOT IN (SELECT id FROM libraries)',
    }
    removed = {}
    for table, sql in statements.items():
        try:
            removed[table] = conn.execute(sql).rowcount
        except sqlite3.OperationalError:
            removed[table] = 0  # table absente (ancienne base)
    conn.commit()
    return removed
