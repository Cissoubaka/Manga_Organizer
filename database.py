"""
SQLite connections of the application.

Always go through connect(): SQLite only enforces foreign keys (and therefore
ON DELETE CASCADE) if PRAGMA foreign_keys is enabled on EACH
connection. Without it, deleting a library leaves its series orphaned.
"""
import sqlite3


def connect(db_path, timeout=30.0, row_factory=False, **kwargs):
    """Opens a connection with foreign keys enabled"""
    kwargs.setdefault('check_same_thread', False)
    conn = sqlite3.connect(db_path, timeout=timeout, **kwargs)
    conn.execute('PRAGMA foreign_keys = ON')
    if row_factory:
        conn.row_factory = sqlite3.Row
    return conn


def purge_orphans(conn):
    """Deletes the orphan rows left when the cascades did not work.

    Returns {table: number of deleted rows}.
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
