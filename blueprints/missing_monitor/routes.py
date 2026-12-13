"""
Routes API pour la surveillance des volumes manquants
"""
from flask import request, jsonify, current_app
from flask_login import login_required
from auth import admin_required, admin_required_for
from . import missing_monitor_bp
import sqlite3
import database
import json
from .detector import MissingVolumeDetector, volumes_to_search
from .searcher import MissingVolumeSearcher
from .downloader import MissingVolumeDownloader
from .scheduler import missing_volume_scheduler, monitor_manager
from paths import atomic_write_json
import tasks
import logging

logger = logging.getLogger(__name__)


def get_db_connection():
    """Retourne une connexion à la base de données"""
    conn = database.connect(current_app.config['DATABASE'], timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def get_detector():
    """Crée une instance du détecteur"""
    return MissingVolumeDetector()


def get_searcher():
    """Crée une instance du chercheur"""
    return MissingVolumeSearcher()


def get_downloader():
    """Crée une instance du downloader"""
    return MissingVolumeDownloader()


def load_monitor_config():
    """Charge la configuration de surveillance"""
    config_file = current_app.config.get('MISSING_MONITOR_CONFIG_FILE')
    
    if not config_file:
        return get_default_monitor_config()
    
    try:
        with open(config_file, 'r') as f:
            return _migrate_monitor_config(json.load(f))
    except FileNotFoundError:
        return get_default_monitor_config()
    except (OSError, ValueError) as e:
        logger.warning(f"Configuration de surveillance illisible ({e}) : valeurs par défaut utilisées")
        return get_default_monitor_config()


def _migrate_monitor_config(config):
    """Adapte une configuration enregistrée avant le retrait d'EBDZ et de Nautiljon"""
    def clean_sources(sources):
        cleaned = [s for s in (sources or []) if s not in ('ebdz', 'nautiljon')]
        return cleaned or ['prowlarr']

    if 'search_sources' in config:
        config['search_sources'] = clean_sources(config['search_sources'])
    for key in ('monitor_missing_volumes', 'monitor_new_volumes'):
        section = config.get(key)
        if isinstance(section, dict):
            if 'search_sources' in section:
                section['search_sources'] = clean_sources(section['search_sources'])
            if 'check_nautiljon_updates' in section:
                section.setdefault('check_mangabaka_updates', section.pop('check_nautiljon_updates'))
    return config


def get_default_monitor_config():
    """Configuration par défaut"""
    return {
        'enabled': False,
        'auto_check_enabled': False,
        'auto_check_interval': 60,
        'auto_check_interval_unit': 'minutes',
        'monitor_missing_volumes': {
            'enabled': True,
            'search_enabled': True,
            'auto_download_enabled': False,
            'search_sources': ['prowlarr'],
            'check_interval': 12,  # Par défaut 12 heures
            'check_interval_unit': 'hours'  # Par défaut en heures
        },
        'monitor_new_volumes': {
            'enabled': False,
            'search_enabled': True,
            'auto_download_enabled': False,
            'check_mangabaka_updates': True,
            'search_sources': ['prowlarr'],
            'check_interval': 6,  # Par défaut 6 heures
            'check_interval_unit': 'hours'  # Par défaut en heures
        },
        'search_sources': ['prowlarr'],
        'auto_download_enabled': False,
        'preferred_client': 'qbittorrent'
    }


def save_monitor_config(config):
    """Sauvegarde la configuration (écriture atomique)"""
    config_file = current_app.config.get('MISSING_MONITOR_CONFIG_FILE')
    if not config_file:
        return False
    try:
        atomic_write_json(config_file, config, indent=4)
        return True
    except Exception as e:
        logger.exception(f"Erreur sauvegarde config: {e}")
        return False


# ========== ROUTES ==========

# ========== ROUTES BIBLIOTHEQUES ==========

@missing_monitor_bp.route('/libraries', methods=['GET'])
@login_required
def get_libraries():
    """Liste les bibliothèques avec leur statut de surveillance"""
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Récupérer toutes les bibliothèques
        cursor.execute('''
            SELECT 
                l.id, 
                l.name, 
                COUNT(s.id) as total_series,
                COALESCE(mvl.enabled, 0) as monitored
            FROM libraries l
            LEFT JOIN series s ON l.id = s.library_id
            LEFT JOIN missing_volume_library mvl ON l.id = mvl.library_id
            GROUP BY l.id
            ORDER BY l.name
        ''')
        
        libraries = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        return jsonify({
            'success': True,
            'count': len(libraries),
            'libraries': libraries
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/libraries/<int:library_id>/monitor', methods=['POST'])
@login_required
@admin_required
def configure_library_monitor(library_id):
    """Configure la surveillance pour une bibliothèque"""
    
    try:
        data = request.get_json()
        enabled = data.get('enabled', True)
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Vérifier que la bibliothèque existe
        cursor.execute('SELECT id FROM libraries WHERE id = ?', (library_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'error': 'Bibliothèque introuvable'}), 404
        
        # Vérifier si un monitor existe déjà
        cursor.execute('SELECT id FROM missing_volume_library WHERE library_id = ?', (library_id,))
        existing = cursor.fetchone()
        
        if existing:
            # Mettre à jour
            cursor.execute('''
                UPDATE missing_volume_library
                SET enabled = ?
                WHERE library_id = ?
            ''', (1 if enabled else 0, library_id))
        else:
            # Créer
            cursor.execute('''
                INSERT INTO missing_volume_library (library_id, enabled, created_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
            ''', (library_id, 1 if enabled else 0))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True})
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/libraries/<int:library_id>/series', methods=['GET'])
@login_required
def get_library_series(library_id):
    """Récupère les séries d'une bibliothèque"""
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Vérifier que la bibliothèque existe
        cursor.execute('SELECT id FROM libraries WHERE id = ?', (library_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'error': 'Bibliothèque introuvable'}), 404
        
        # Récupérer les séries de cette bibliothèque
        cursor.execute('''
            SELECT 
                s.id,
                s.library_id,
                s.title,
                s.total_volumes as total_local,
                s.missing_volumes,
                s.tags,
                COALESCE(s.mangabaka_status, 'Inconnu') as mangabaka_status,
                COALESCE(mm.enabled, 0) as enabled,
                mm.search_sources,
                COALESCE(s.mangabaka_total_volumes, 0) as mangabaka_total_volumes,
                (SELECT MAX(v.volume_number) FROM volumes v WHERE v.series_id = s.id) AS max_volume,
                s.is_oneshot
            FROM series s
            LEFT JOIN missing_volume_monitor mm ON s.id = mm.series_id
            WHERE s.library_id = ?
            ORDER BY s.title
        ''', (library_id,))
        
        series = []
        for row in cursor.fetchall():
            item = dict(row)
            item['missing_volumes'] = volumes_to_search(
                item['missing_volumes'], item.pop('max_volume'),
                item['mangabaka_total_volumes'], bool(item.pop('is_oneshot')))
            series.append(item)
        conn.close()
        
        return jsonify({
            'success': True,
            'count': len(series),
            'series': series
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/config', methods=['GET', 'POST'])
@login_required
@admin_required_for('POST')
def monitor_config():
    """Configuration générale de la surveillance"""
    
    if request.method == 'GET':
        config = load_monitor_config()
        return jsonify(config)
    
    else:  # POST
        try:
            data = request.get_json()
            config = load_monitor_config()
            
            # Mettre à jour les paramètres généraux
            config['enabled'] = data.get('enabled', False)
            config['auto_check_enabled'] = data.get('auto_check_enabled', False)
            config['auto_check_interval'] = int(data.get('auto_check_interval', 60))
            config['auto_check_interval_unit'] = data.get('auto_check_interval_unit', 'minutes')
            config['search_sources'] = data.get('search_sources', ['prowlarr'])
            config['preferred_client'] = data.get('preferred_client', 'qbittorrent')
            
            # Mettre à jour la configuration des volumes manquants
            missing_config = data.get('monitor_missing_volumes', {})
            config['monitor_missing_volumes'] = {
                'enabled': missing_config.get('enabled', True),
                'search_enabled': missing_config.get('search_enabled', True),
                'auto_download_enabled': missing_config.get('auto_download_enabled', False),
                'search_sources': missing_config.get('search_sources', ['prowlarr']),
                'check_interval': int(missing_config.get('check_interval', 12)),
                'check_interval_unit': missing_config.get('check_interval_unit', 'hours')
            }
            
            # Mettre à jour la configuration des nouveaux volumes
            new_config = data.get('monitor_new_volumes', {})
            config['monitor_new_volumes'] = {
                'enabled': new_config.get('enabled', False),
                'search_enabled': new_config.get('search_enabled', True),
                'auto_download_enabled': new_config.get('auto_download_enabled', False),
                'check_mangabaka_updates': new_config.get('check_mangabaka_updates', True),
                'search_sources': new_config.get('search_sources', ['prowlarr']),
                'check_interval': int(new_config.get('check_interval', 6)),
                'check_interval_unit': new_config.get('check_interval_unit', 'hours')
            }
            
            # Valider les intervalles AVANT d'enregistrer
            try:
                missing_volume_scheduler.apply_config(config)
            except ValueError as e:
                return jsonify({'success': False, 'error': str(e)}), 400

            if save_monitor_config(config):
                return jsonify({'success': True})
            return jsonify({'success': False, 'error': 'Erreur sauvegarde'}), 500
        
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/series', methods=['GET'])
@login_required
def get_monitored_series():
    """Liste les séries en surveillance"""
    
    try:
        status = request.args.get('status', 'all')  # 'all', 'incomplete', 'missing'
        
        detector = get_detector()
        series = detector.get_series_by_status(status)
        
        return jsonify({
            'success': True,
            'count': len(series),
            'series': series
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/series/<int:series_id>/monitor', methods=['POST'])
@login_required
@admin_required
def configure_series_monitor(series_id):
    """Configure la surveillance pour une série spécifique"""
    
    try:
        data = request.get_json()
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Vérifier que la série existe
        cursor.execute('SELECT id FROM series WHERE id = ?', (series_id,))
        if not cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'error': 'Série introuvable'}), 404
        
        # Vérifier si un monitor existe déjà
        cursor.execute('SELECT id FROM missing_volume_monitor WHERE series_id = ?', (series_id,))
        existing = cursor.fetchone()
        
        enabled = data.get('enabled', True)
        search_sources = json.dumps(data.get('search_sources', 
                                            ['prowlarr']))
        auto_download = data.get('auto_download_enabled', False)
        
        if existing:
            # Mettre à jour
            cursor.execute('''
                UPDATE missing_volume_monitor
                SET enabled = ?, search_sources = ?, auto_download_enabled = ?
                WHERE series_id = ?
            ''', (enabled, search_sources, auto_download, series_id))
        else:
            # Créer
            cursor.execute('''
                INSERT INTO missing_volume_monitor
                (series_id, enabled, search_sources, auto_download_enabled, created_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (series_id, enabled, search_sources, auto_download))
        
        conn.commit()
        conn.close()
        
        return jsonify({'success': True})
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/search', methods=['POST'])
@login_required
def search_volume():
    """Recherche un volume spécifique"""
    
    try:
        data = request.get_json()
        title = data.get('title', '').strip()
        volume_num = int(data.get('volume_num', 0))
        sources = data.get('sources')  # None = tous
        
        if not title or volume_num <= 0:
            return jsonify({'success': False, 'error': 'Paramètres invalides'}), 400
        
        searcher = get_searcher()
        results = searcher.search_for_volume(title, volume_num, sources)
        
        return jsonify({
            'success': True,
            'query': f"{title} Vol {volume_num}",
            'results_count': len(results),
            'results': results[:20]  # Limiter à 20 résultats
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/download', methods=['POST'])
@login_required
def trigger_download():
    """Envoie un téléchargement au client"""
    
    try:
        data = request.get_json()
        link = data.get('link', '').strip()
        title = data.get('title', '').strip()
        volume_num = int(data.get('volume_num', 0))
        client = data.get('client')  # None = auto-détection
        
        if not link or not title or volume_num <= 0:
            return jsonify({'success': False, 'error': 'Paramètres invalides'}), 400
        
        downloader = get_downloader()
        success, message = downloader.send_torrent_download(
            link, title, volume_num, client
        )
        
        return jsonify({
            'success': success,
            'message': message,
            'title': title,
            'volume': volume_num
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


def _start_check(name, label, func, **kwargs):
    """Lance une vérification en tâche de fond (suivi via GET /api/tasks/status)"""
    app = current_app._get_current_object()

    def run():
        with app.app_context():
            return func(**kwargs)

    try:
        tasks.run_in_background(name, label, run)
    except tasks.TaskBusy as e:
        return jsonify({'success': False, 'busy': True, 'error': str(e),
                        'task': tasks.status()}), 409
    return jsonify({'success': True, 'started': True}), 202


def _checked(func):
    """Ajoute au journal le bilan d'une vérification lancée à la main"""
    from .scheduler import log_stats

    def run(**kwargs):
        stats = func(**kwargs)
        log_stats(stats)
        return stats
    return run


@missing_monitor_bp.route('/run-check', methods=['POST'])
@login_required
def run_monitor_check():
    """Lance une vérification manuelle des volumes manquants (tâche de fond).

    Sans précision dans la requête, l'envoi automatique suit la configuration
    (comme la vérification programmée) : réglage global ET réglage de la série.
    """
    data = request.get_json(silent=True) or {}
    missing = load_monitor_config().get('monitor_missing_volumes', {})
    return _start_check('monitor', 'Vérification des volumes manquants',
                        _checked(monitor_manager.run_missing_volume_check),
                        search_enabled=bool(data.get('search_enabled', missing.get('search_enabled', True))),
                        download_enabled=bool(data.get('auto_download',
                                                       missing.get('auto_download_enabled', False))))


@missing_monitor_bp.route('/run-check-new-volumes', methods=['POST'])
@login_required
def run_new_volume_check():
    """Lance une vérification manuelle des nouveaux volumes (tâche de fond)"""
    data = request.get_json(silent=True) or {}
    new = load_monitor_config().get('monitor_new_volumes', {})
    return _start_check('monitor', 'Vérification des nouveaux volumes',
                        _checked(monitor_manager.run_new_volume_check),
                        auto_download_enabled=bool(data.get('auto_download',
                                                            new.get('auto_download_enabled', False))))


@missing_monitor_bp.route('/stats', methods=['GET'])
@login_required
def get_monitor_stats():
    """Récupère les statistiques de surveillance"""
    
    try:
        detector = get_detector()
        downloader = get_downloader()
        total_series = detector.get_monitored_series_count()
        total_missing = detector.get_total_missing_volumes()
        downloads = downloader.get_download_history(limit=10)
        
        return jsonify({
            'success': True,
            'monitored_series': total_series,
            'total_missing_volumes': total_missing,
            'recent_downloads': downloads
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/performance', methods=['GET'])
@login_required
def get_performance_stats():
    """Récupère les statistiques de performance du monitoring"""
    
    try:
        searcher = get_searcher()
        
        # Récupérer les stats du cache et du throttler
        cache_stats = searcher._cache.stats() if hasattr(searcher, '_cache') else {}
        
        # Info sur le throttler
        throttler_info = {
            'requests_per_minute': searcher._throttler.requests_per_minute if hasattr(searcher, '_throttler') else 30,
            'min_interval_seconds': searcher._throttler.min_interval if hasattr(searcher, '_throttler') else 2.0
        }
        
        return jsonify({
            'success': True,
            'cache': cache_stats,
            'throttler': throttler_info,
            'description': {
                'cache': 'Les résultats de recherche sont mis en cache pour éviter les requêtes répétées',
                'throttler': 'La fréquence des requêtes Prowlarr est limitée pour éviter les surcharges'
            }
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@missing_monitor_bp.route('/history', methods=['GET'])
@login_required
def get_download_history():
    """Récupère l'historique des téléchargements"""
    
    try:
        limit = request.args.get('limit', 50, type=int)
        
        downloader = get_downloader()
        history = downloader.get_download_history(limit=limit)
        
        return jsonify({
            'success': True,
            'count': len(history),
            'history': history
        })
    
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
