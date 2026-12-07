"""
Envoi automatique des téléchargements aux clients (qBittorrent, aMule)
"""
import logging
from typing import Dict, List, Tuple

from flask import current_app

import database

logger = logging.getLogger(__name__)

# Un volume envoyé avec succès n'est pas renvoyé pendant ce délai
# (le temps qu'il soit téléchargé, importé puis détecté par un scan)
RESEND_AFTER_DAYS = 7


class MissingVolumeDownloader:
    """Envoie les téléchargements aux clients configurés"""

    def __init__(self):
        self.clients = {
            'qbittorrent': self._download_to_qbittorrent,
            'amule': self._download_to_amule
        }

    def send_torrent_download(self, torrent_link: str, title: str, volume_num: int,
                              client: str = None, category: str = None) -> Tuple[bool, str]:
        """Envoie un torrent (magnet, URL .torrent) ou un lien ED2K au bon client.

        Returns:
            Tuple (succès, message)
        """
        if not torrent_link:
            return False, "Lien vide"

        if not client:
            client = 'amule' if torrent_link.startswith('ed2k://') else 'qbittorrent'

        if client not in self.clients:
            return False, f"Client inconnu: {client}"

        try:
            success, message = self.clients[client](torrent_link, category)
        except Exception as e:
            success, message = False, f"Erreur {client}: {e}"

        if success:
            message = f"✅ {title} Vol {volume_num} envoyé à {client}"
        else:
            message = f"Erreur {client}: {message}"
        self._log_download(title, volume_num, client, success, message)
        return success, message

    def was_recently_sent(self, title: str, volume_num: int, days: int = RESEND_AFTER_DAYS) -> bool:
        """True si ce volume a déjà été envoyé avec succès récemment"""
        try:
            conn = database.connect(current_app.config['DATABASE'])
            try:
                row = conn.execute('''
                    SELECT 1 FROM missing_volume_downloads
                    WHERE title = ? AND volume_number = ? AND success = 1
                      AND created_at >= datetime('now', ?)
                    LIMIT 1
                ''', (title, volume_num, f'-{int(days)} days')).fetchone()
                return row is not None
            finally:
                conn.close()
        except Exception as e:
            logger.error(f"Erreur lecture historique de téléchargement: {e}")
            return False

    @staticmethod
    def _download_to_qbittorrent(torrent_link: str, category: str = None) -> Tuple[bool, str]:
        """Appel direct de l'intégration qBittorrent (pas de requête HTTP interne)"""
        from blueprints.qbittorrent.routes import add_torrent_to_qbittorrent
        return add_torrent_to_qbittorrent(torrent_link, category=category)

    @staticmethod
    def _download_to_amule(torrent_link: str, category: str = None) -> Tuple[bool, str]:
        """Appel direct de l'intégration aMule (aMule n'a pas de catégories)"""
        from blueprints.emule.routes import add_ed2k_link
        return add_ed2k_link(torrent_link)

    def _log_download(self, title: str, volume_num: int, client: str,
                      success: bool, message: str) -> bool:
        """Enregistre un événement de téléchargement dans la base de données"""
        try:
            conn = database.connect(current_app.config['DATABASE'])
            try:
                conn.execute('''
                    INSERT INTO missing_volume_downloads
                    (title, volume_number, client, success, message, created_at)
                    VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ''', (title, volume_num, client, 1 if success else 0, message))
                conn.commit()
            finally:
                conn.close()
            return True
        except Exception as e:
            logger.error(f"Erreur log download: {e}")
            return False

    def get_download_history(self, limit: int = 50) -> List[Dict]:
        """Récupère l'historique des téléchargements"""
        try:
            conn = database.connect(current_app.config['DATABASE'], row_factory=True)
            try:
                rows = conn.execute('''
                    SELECT id, title, volume_number, client, success, message, created_at
                    FROM missing_volume_downloads
                    ORDER BY created_at DESC
                    LIMIT ?
                ''', (limit,)).fetchall()
            finally:
                conn.close()
            return [{
                'id': row['id'],
                'title': row['title'],
                'volume_number': row['volume_number'],
                'client': row['client'],
                'success': bool(row['success']),
                'message': row['message'],
                'created_at': row['created_at']
            } for row in rows]
        except Exception as e:
            logger.error(f"Erreur récupération historique: {e}")
            return []
