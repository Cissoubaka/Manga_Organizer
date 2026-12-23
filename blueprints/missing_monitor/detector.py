"""
Missing volume detector
"""
import sqlite3
import database
import json
from flask import current_app
from typing import List, Dict
import logging

logger = logging.getLogger(__name__)


def volumes_to_search(missing_volumes, max_owned, mangabaka_total, is_oneshot=False):
    """Volumes to search for a monitored series.

    The gaps between owned volumes (missing_volumes, computed by the scan)
    plus the volumes beyond the last owned one up to the MangaBaka total:
    without this an empty series, or one missing its last volumes, would
    have nothing to search.
    """
    if isinstance(missing_volumes, str):
        try:
            missing_volumes = json.loads(missing_volumes) if missing_volumes else []
        except ValueError:
            missing_volumes = []
    wanted = set(missing_volumes or [])
    max_owned = int(max_owned or 0)
    try:
        total = int(mangabaka_total or 0)
    except (TypeError, ValueError):
        total = 0
    if total > max_owned and not (is_oneshot and max_owned):
        wanted.update(range(max_owned + 1, total + 1))
    return sorted(wanted)


class MissingVolumeDetector:
    """Detects the missing volumes in the monitored series"""
    
    def __init__(self, db_path=None):
        self.db_path = db_path or current_app.config['DATABASE']
    
    def get_monitored_series(self, include_complete=False) -> List[Dict]:
        """Gets every monitored series with missing volumes

        include_complete: also the series without any missing volume
        (search of better copies)
        """
        conn = database.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                s.id,
                s.title,
                s.path,
                s.total_volumes,
                s.missing_volumes,
                s.mangabaka_total_volumes,
                s.mangabaka_status,
                l.name as library_name,
                mm.id as monitor_id,
                mm.enabled,
                mm.last_checked,
                mm.search_sources,
                mm.auto_download_enabled,
                (SELECT MAX(v.volume_number) FROM volumes v WHERE v.series_id = s.id) AS max_volume,
                s.is_oneshot
            FROM series s
            JOIN libraries l ON s.library_id = l.id
            JOIN missing_volume_monitor mm ON s.id = mm.series_id
            WHERE mm.enabled = 1
            ORDER BY s.title
        ''')
        
        series_list = []
        for row in cursor.fetchall():
            missing_vols = volumes_to_search(row[4], row[13], row[5], bool(row[14]))
            
            if missing_vols or include_complete:
                series_list.append({
                    'series_id': row[0],
                    'title': row[1],
                    'path': row[2],
                    'total_volumes': row[3],
                    'missing_volumes': missing_vols,
                    'mangabaka_total_volumes': row[5],
                    'mangabaka_status': row[6],
                    'library_name': row[7],
                    'monitor_id': row[8],
                    'enabled': row[9] if row[9] is not None else True,
                    'last_checked': row[10],
                    'search_sources': json.loads(row[11]) if row[11] else ['prowlarr'],
                    'auto_download_enabled': row[12] if row[12] is not None else False
                })
        
        conn.close()
        return series_list
    
    def get_series_for_new_volume_check(self) -> List[Dict]:
        """Gets the monitored series to check for new volumes

        Returns:
            List of the series with their current info (not only the missing volumes)
        """
        conn = database.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Get ALL the monitored series (not only those with missing volumes)
        cursor.execute('''
            SELECT 
                s.id,
                s.title,
                s.total_volumes,
                s.mangabaka_total_volumes,
                s.mangabaka_status,
                l.name as library_name,
                mnm.id as monitor_id,
                mnm.enabled,
                s.mangabaka_id,
                (SELECT MAX(v.volume_number) FROM volumes v WHERE v.series_id = s.id) AS max_volume,
                s.is_oneshot
            FROM series s
            JOIN libraries l ON s.library_id = l.id
            JOIN missing_volume_monitor mnm ON s.id = mnm.series_id
            WHERE mnm.enabled = 1
            ORDER BY s.title
        ''')
        
        series_list = []
        for row in cursor.fetchall():
            series_list.append({
                'series_id': row[0],
                'title': row[1],
                'total_volumes': row[2],
                'mangabaka_total_volumes': row[3],
                'mangabaka_status': row[4],
                'library_name': row[5],
                'monitor_id': row[6],
                'enabled': row[7],
                'mangabaka_id': row[8],
                'max_volume': row[9] or 0,
                'is_oneshot': bool(row[10])
            })
        
        conn.close()
        return series_list
    
    def get_series_by_status(self, status: str) -> List[Dict]:
        """Gets the series filtered by status

        Args:
            status: 'incomplete', 'missing', 'incomplete_missing' or 'all'

        Returns:
            List of the matching series
        """
        series = self.get_monitored_series()
        
        if status == 'incomplete':
            # Incomplete series: missing volumes + not finished on MangaBaka
            return [s for s in series 
                   if s['mangabaka_status'] and 
                   not s['mangabaka_status'].lower().startswith('termin')]
        
        elif status == 'missing':
            # Series with "missing volumes": finished on MangaBaka + missing volumes
            return [s for s in series 
                   if s['mangabaka_status'] and 
                   s['mangabaka_status'].lower().startswith('termin')]
        
        elif status == 'incomplete_missing':
            # Both
            return series
        
        return series
    
    def get_search_queries(self, series: Dict) -> List[str]:
        """Generates the search queries for a series

        Args:
            series: Series data

        Returns:
            List of search queries (e.g. "Manga Title vol 1 scan")
        """
        queries = []
        title = series['title'].strip()
        
        for vol_num in series['missing_volumes']:
            # Format: "Manga Title vol 1"
            queries.append(f"{title} vol {vol_num}")
            queries.append(f"{title} volume {vol_num}")
            
            # Variantes courantes
            queries.append(f"{title} {vol_num}")
        
        return queries
    
    def create_monitor_entry(self, series_id: int, config_data: Dict = None) -> bool:
        """Creates a monitoring entry for a series

        Args:
            series_id: ID of the series
            config_data: Optional settings (sources, auto_download, etc.)

        Returns:
            True on success
        """
        if config_data is None:
            config_data = {}
        
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()
        
        try:
            # Check whether an entry already exists
            cursor.execute('SELECT id FROM missing_volume_monitor WHERE series_id = ?', (series_id,))
            if cursor.fetchone():
                conn.close()
                return True  # Already exists
            
            enabled = config_data.get('enabled', True)
            search_sources = json.dumps(config_data.get('search_sources', 
                                                       ['prowlarr']))
            auto_download = config_data.get('auto_download_enabled', False)
            
            cursor.execute('''
                INSERT INTO missing_volume_monitor 
                (series_id, enabled, search_sources, auto_download_enabled, created_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (series_id, enabled, search_sources, auto_download))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.exception(f"Erreur création monitor: {e}")
            conn.close()
            return False
    
    def update_last_checked(self, monitor_id: int) -> bool:
        """Updates the last check timestamp

        Args:
            monitor_id: ID of the monitor

        Returns:
            True on success
        """
        if not monitor_id:
            return False
        
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()
        
        try:
            cursor.execute('''
                UPDATE missing_volume_monitor
                SET last_checked = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (monitor_id,))
            
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.exception(f"Erreur update last_checked: {e}")
            conn.close()
            return False
    
    def get_monitored_series_count(self) -> int:
        """Counts the monitored series"""
        series = self.get_monitored_series()
        return len(series)
    
    def get_total_missing_volumes(self) -> int:
        """Counts the total number of missing volumes"""
        series = self.get_monitored_series()
        return sum(len(s['missing_volumes']) for s in series)
