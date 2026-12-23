"""
Scheduler for the automatic monitoring of missing volumes
"""
import logging
from datetime import datetime
from typing import Dict

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

import database
import notifications
import tasks
from i18n import _

logger = logging.getLogger(__name__)

VALID_UNITS = ('minutes', 'hours', 'days')


def make_trigger(interval_value, interval_unit):
    """Validated IntervalTrigger: raises ValueError if the interval is invalid"""
    if interval_unit not in VALID_UNITS:
        raise ValueError(_("Unité d'intervalle invalide : {interval_unit}", interval_unit=repr(interval_unit)))
    try:
        value = int(interval_value)
    except (TypeError, ValueError):
        raise ValueError(_('Intervalle invalide : {interval_value}', interval_value=repr(interval_value))) from None
    if value < 1:
        raise ValueError(_("L'intervalle doit être d'au moins 1"))
    return IntervalTrigger(**{interval_unit: value})


class MissingVolumeScheduler:
    """Runs the automatic monitoring of missing volumes.

    A single instance (missing_volume_scheduler, below): it is
    initialised with the app at startup and reconfigured each time
    the settings are saved, through apply_config().
    """

    JOBS = {
        'missing_monitor_auto_check': ('_run_monitor', 'Missing Volume Monitor'),
        'missing_monitor_missing_volumes': ('_run_missing_volume_monitor', 'Missing Volumes Monitor'),
        'missing_monitor_new_volumes': ('_run_new_volume_monitor', 'New Volumes Monitor'),
    }

    def __init__(self, app=None):
        self.scheduler = None
        self.app = app

    def init_app(self, app):
        """Initialises the scheduler with the Flask app"""
        self.app = app

    def start(self):
        """Starts the scheduler"""
        if self.scheduler is None:
            self.scheduler = BackgroundScheduler(daemon=True)
            self.scheduler.start()
            logger.info("Scheduler de surveillance des volumes manquants démarré")

    def stop(self):
        """Stops the scheduler"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None

    def _set_job(self, job_id, enabled, interval_value=None, interval_unit=None):
        if not enabled:
            if self.scheduler and self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            return
        trigger = make_trigger(interval_value, interval_unit)
        self.start()
        method, name = self.JOBS[job_id]
        self.scheduler.add_job(func=getattr(self, method), trigger=trigger, id=job_id,
                               name=name, replace_existing=True, max_instances=1,
                               coalesce=True)
        logger.info(f"Tâche « {name} » programmée : tous les {interval_value} {interval_unit}")

    def apply_config(self, config):
        """(Re)schedules the three jobs from the monitoring settings.

        Raises ValueError if an interval is invalid (nothing is changed in that case).
        """
        missing = config.get('monitor_missing_volumes', {}) or {}
        new = config.get('monitor_new_volumes', {}) or {}

        plan = [
            ('missing_monitor_missing_volumes', bool(missing.get('enabled', False)),
             missing.get('check_interval', 12), missing.get('check_interval_unit', 'hours')),
            ('missing_monitor_new_volumes', bool(new.get('enabled', False)),
             new.get('check_interval', 6), new.get('check_interval_unit', 'hours')),
            # Old global setting (compatibility)
            ('missing_monitor_auto_check', bool(config.get('auto_check_enabled', False)),
             config.get('auto_check_interval', 60), config.get('auto_check_interval_unit', 'minutes')),
        ]
        # Validate everything before touching the existing jobs
        for _job, enabled, value, unit in plan:
            if enabled:
                make_trigger(value, unit)
        for job_id, enabled, value, unit in plan:
            self._set_job(job_id, enabled, value, unit)

    # ------------------------------------------------------------ Runs

    def _run_in_context(self, label, func):
        if not self.app:
            logger.error("App Flask non initialisée : surveillance ignorée")
            return
        with self.app.app_context():
            try:
                with tasks.exclusive('monitor', label):
                    func()
            except tasks.TaskBusy as e:
                logger.info(f"Surveillance reportée : {e}")
            except Exception as e:
                logger.error(f"Erreur surveillance volumes: {e}", exc_info=True)

    def _run_monitor(self):
        def run():
            from blueprints.missing_monitor.routes import load_monitor_config
            config = load_monitor_config()
            missing = config.get('monitor_missing_volumes', {})
            if missing.get('enabled', True):
                log_stats(monitor_manager.run_missing_volume_check(
                    search_enabled=missing.get('search_enabled', True),
                    download_enabled=missing.get('auto_download_enabled', False),
                    upgrade_enabled=missing.get('upgrade_enabled', False)))
            new = config.get('monitor_new_volumes', {})
            if new.get('enabled', False):
                log_stats(monitor_manager.run_new_volume_check(
                    auto_download_enabled=new.get('auto_download_enabled', False)))
        self._run_in_context(_('Surveillance des volumes'), run)

    def _run_missing_volume_monitor(self):
        def run():
            from blueprints.missing_monitor.routes import load_monitor_config
            missing = load_monitor_config().get('monitor_missing_volumes', {})
            if missing.get('enabled', False):
                log_stats(monitor_manager.run_missing_volume_check(
                    search_enabled=missing.get('search_enabled', True),
                    download_enabled=missing.get('auto_download_enabled', False)))
        self._run_in_context(_('Surveillance des volumes manquants'), run)

    def _run_new_volume_monitor(self):
        def run():
            from blueprints.missing_monitor.routes import load_monitor_config
            new = load_monitor_config().get('monitor_new_volumes', {})
            if new.get('enabled', False):
                log_stats(monitor_manager.run_new_volume_check(
                    auto_download_enabled=new.get('auto_download_enabled', False)))
        self._run_in_context(_('Surveillance des nouveaux volumes'), run)


def log_stats(stats):
    logger.info(f"Surveillance {stats.get('check_type')} : "
                f"{stats.get('total_series')} séries, {stats.get('searches_performed')} recherches, "
                f"{stats.get('downloads_sent')} téléchargements, {len(stats.get('errors', []))} erreurs")


class MonitorManager:
    """Central monitoring manager"""

    def __init__(self):
        self.detector = None
        self.searcher = None
        self.downloader = None

    def initialize(self):
        """Initialises every component"""
        from .detector import MissingVolumeDetector
        from .searcher import MissingVolumeSearcher
        from .downloader import MissingVolumeDownloader

        self.detector = MissingVolumeDetector()
        self.searcher = MissingVolumeSearcher()
        self.downloader = MissingVolumeDownloader()

    def _try_download(self, results, title, vol_num, stats):
        """Sends the best result matching the volume EXACTLY.

        Nothing is sent if no result carries this volume number, or if
        this volume was already sent recently (avoids duplicates on each run).
        """
        exact = [r for r in results if r.get('volume_match') and r.get('link')]
        if not exact:
            return
        if self.downloader.was_recently_sent(title, vol_num):
            stats['skipped_already_sent'] = stats.get('skipped_already_sent', 0) + 1
            return
        link = exact[0]['link']
        success, msg = self.downloader.send_torrent_download(link, title, vol_num)
        if success:
            stats['downloads_sent'] += 1
            client = 'aMule' if link.startswith('ed2k://') else 'qBittorrent'
            stats.setdefault('sent', []).append((title, vol_num, client))
            logger.info(f"{title} vol. {vol_num} : {msg}")
        else:
            stats['errors'].append(msg)
            stats.setdefault('failed_downloads', []).append((title, vol_num, msg))
            logger.warning(f"{title} vol. {vol_num} : {msg}")

    def _search_upgrades(self, series, cutoff, download_enabled, stats):
        """Better copies of the volumes of a series below the cutoff"""
        from blueprints.library import quality
        title = series['title']
        conn = database.connect(self.detector.db_path, timeout=30.0)
        try:
            volumes = quality.volumes_to_upgrade(conn.cursor(), series['series_id'], cutoff)
        finally:
            conn.close()
        for volume in volumes:
            vol_num = volume['volume_number']
            try:
                results = self.searcher.search_for_volume(title, vol_num, series['search_sources'])
            except Exception as e:
                msg = _('Erreur recherche {title} vol {vol_num}: {error}', title=title, vol_num=vol_num, error=e)
                stats['errors'].append(msg)
                logger.error(msg)
                continue
            stats['upgrades_searched'] += 1
            better = [r for r in results if r.get('volume_match') and r.get('link')
                      and quality.is_upgrade(r.get('quality') or {}, volume['quality'], cutoff['teams'])]
            if not better:
                continue
            stats['upgrades_found'] += 1
            logger.info(f"Meilleure version trouvée : {title} vol. {vol_num} ({better[0]['title']})")
            if download_enabled and series['auto_download_enabled']:
                self._try_download(better, title, vol_num, stats)

    @staticmethod
    def _notify(stats):
        """One Discord summary per run (volumes sent, failures, new volumes)"""
        notifications.new_volumes(stats.get('new_items', []))
        notifications.downloads_sent(stats.get('sent', []))
        notifications.downloads_failed(stats.get('failed_downloads', []))

    def run_missing_volume_check(self, search_enabled: bool = True,
                                 download_enabled: bool = False,
                                 upgrade_enabled: bool = False) -> Dict:
        """Searches the missing volumes of the monitored series.

        A download is sent only if automatic sending is enabled
        globally (download_enabled) AND for the series.
        upgrade_enabled: also searches better copies of the volumes below
        the quality cutoff (import settings); only the results that the
        import would take in place of the file are kept.
        """
        self.initialize()
        check_start = datetime.now()

        stats = {
            'check_type': 'missing_volumes',
            'total_series': 0,
            'total_missing': 0,
            'searches_performed': 0,
            'results_found': 0,
            'downloads_sent': 0,
            'upgrades_searched': 0,
            'upgrades_found': 0,
            'errors': [],
            'duration_seconds': 0,
            'cache_stats': {},
        }

        from blueprints.library import quality
        cutoff = quality.load_cutoff() if upgrade_enabled and search_enabled else None

        try:
            series_list = [s for s in self.detector.get_monitored_series(include_complete=bool(cutoff))
                           if s['enabled']]
            stats['total_series'] = len(series_list)
            stats['total_missing'] = sum(len(s['missing_volumes']) for s in series_list)

            for index, series in enumerate(series_list, start=1):
                tasks.progress(done=index - 1, total=len(series_list), message=series['title'])
                title = series['title']
                sources = series['search_sources']

                if search_enabled and sources:
                    for vol_num in series['missing_volumes']:
                        try:
                            results = self.searcher.search_for_volume(title, vol_num, sources)
                        except Exception as e:
                            msg = _('Erreur recherche {title} vol {vol_num}: {error}', title=title, vol_num=vol_num, error=e)
                            stats['errors'].append(msg)
                            logger.error(msg)
                            continue

                        stats['searches_performed'] += 1
                        stats['results_found'] += len(results)

                        if download_enabled and series['auto_download_enabled'] and results:
                            self._try_download(results, title, vol_num, stats)

                if cutoff and sources:
                    self._search_upgrades(series, cutoff, download_enabled, stats)

                if series['monitor_id']:
                    self.detector.update_last_checked(series['monitor_id'])

        except Exception as e:
            msg = _('Erreur exécution surveillance: {error}', error=e)
            stats['errors'].append(msg)
            logger.error(msg, exc_info=True)

        stats['duration_seconds'] = (datetime.now() - check_start).total_seconds()
        stats['cache_stats'] = self.searcher._cache.stats() if self.searcher else {}
        self._notify(stats)
        return stats

    def run_new_volume_check(self, auto_download_enabled: bool = False) -> Dict:
        """Detects the new volumes through MangaBaka, then searches Prowlarr.

        The next expected volume is the highest owned number + 1 (and not
        the number of files, wrong as soon as volumes are missing).
        """
        self.initialize()
        check_start = datetime.now()

        stats = {
            'check_type': 'new_volumes',
            'total_series': 0,
            'mangabaka_checks': 0,
            'new_volumes_found': 0,
            'searches_performed': 0,
            'results_found': 0,
            'downloads_sent': 0,
            'errors': [],
            'duration_seconds': 0
        }

        try:
            series_list = [s for s in self.detector.get_series_for_new_volume_check()
                           if s['enabled'] and not s.get('is_oneshot')]
            stats['total_series'] = len(series_list)

            for index, series in enumerate(series_list, start=1):
                tasks.progress(done=index - 1, total=len(series_list), message=series['title'])
                title = series['title']
                current_max = series.get('max_volume') or 0

                try:
                    has_new_volume, new_total = self.searcher.check_new_volume_on_mangabaka(
                        title, current_max, series.get('mangabaka_id'))
                    stats['mangabaka_checks'] += 1
                    if not has_new_volume:
                        continue

                    new_volume_num = current_max + 1
                    logger.info(f"Nouveau volume détecté: {title} Vol {new_volume_num} (MangaBaka: {new_total})")
                    stats['new_volumes_found'] += 1
                    stats.setdefault('new_items', []).append((title, new_volume_num, new_total))

                    results = self.searcher.search_for_new_volumes(title, new_volume_num)
                    stats['searches_performed'] += 1
                    stats['results_found'] += len(results)

                    if auto_download_enabled and results:
                        self._try_download(results, title, new_volume_num, stats)

                except Exception as e:
                    msg = _('Erreur vérification {title}: {error}', title=title, error=e)
                    stats['errors'].append(msg)
                    logger.error(msg)

        except Exception as e:
            msg = _('Erreur exécution surveillance nouveaux volumes: {error}', error=e)
            stats['errors'].append(msg)
            logger.error(msg, exc_info=True)

        stats['duration_seconds'] = (datetime.now() - check_start).total_seconds()
        self._notify(stats)
        return stats


# Global instances
monitor_manager = MonitorManager()
missing_volume_scheduler = MissingVolumeScheduler()
