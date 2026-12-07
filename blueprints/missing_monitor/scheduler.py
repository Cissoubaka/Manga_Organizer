"""
Scheduleur pour surveillance automatique des volumes manquants
"""
import logging
from datetime import datetime
from typing import Dict

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

import tasks

logger = logging.getLogger(__name__)

VALID_UNITS = ('minutes', 'hours', 'days')


def make_trigger(interval_value, interval_unit):
    """IntervalTrigger validé : lève ValueError si l'intervalle est invalide"""
    if interval_unit not in VALID_UNITS:
        raise ValueError(f"Unité d'intervalle invalide : {interval_unit!r}")
    try:
        value = int(interval_value)
    except (TypeError, ValueError):
        raise ValueError(f"Intervalle invalide : {interval_value!r}") from None
    if value < 1:
        raise ValueError("L'intervalle doit être d'au moins 1")
    return IntervalTrigger(**{interval_unit: value})


class MissingVolumeScheduler:
    """Gère la surveillance automatique des volumes manquants.

    Une seule instance (missing_volume_scheduler, plus bas) : elle est
    initialisée avec l'app au démarrage et reconfigurée à chaque sauvegarde de
    la configuration via apply_config().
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
        """Initialiser le scheduler avec l'app Flask"""
        self.app = app

    def start(self):
        """Démarrer le scheduler"""
        if self.scheduler is None:
            self.scheduler = BackgroundScheduler(daemon=True)
            self.scheduler.start()
            logger.info("Scheduler de surveillance des volumes manquants démarré")

    def stop(self):
        """Arrêter le scheduler"""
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
        """(Re)programme les trois tâches selon la configuration de surveillance.

        Lève ValueError si un intervalle est invalide (rien n'est modifié dans ce cas).
        """
        missing = config.get('monitor_missing_volumes', {}) or {}
        new = config.get('monitor_new_volumes', {}) or {}

        plan = [
            ('missing_monitor_missing_volumes', bool(missing.get('enabled', False)),
             missing.get('check_interval', 12), missing.get('check_interval_unit', 'hours')),
            ('missing_monitor_new_volumes', bool(new.get('enabled', False)),
             new.get('check_interval', 6), new.get('check_interval_unit', 'hours')),
            # Ancien réglage global (compatibilité)
            ('missing_monitor_auto_check', bool(config.get('auto_check_enabled', False)),
             config.get('auto_check_interval', 60), config.get('auto_check_interval_unit', 'minutes')),
        ]
        # Valider tout avant de toucher aux tâches existantes
        for _, enabled, value, unit in plan:
            if enabled:
                make_trigger(value, unit)
        for job_id, enabled, value, unit in plan:
            self._set_job(job_id, enabled, value, unit)

    # ------------------------------------------------------------ Exécutions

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
                    download_enabled=missing.get('auto_download_enabled', False)))
            new = config.get('monitor_new_volumes', {})
            if new.get('enabled', False):
                log_stats(monitor_manager.run_new_volume_check(
                    auto_download_enabled=new.get('auto_download_enabled', False)))
        self._run_in_context('Surveillance des volumes', run)

    def _run_missing_volume_monitor(self):
        def run():
            from blueprints.missing_monitor.routes import load_monitor_config
            missing = load_monitor_config().get('monitor_missing_volumes', {})
            if missing.get('enabled', False):
                log_stats(monitor_manager.run_missing_volume_check(
                    search_enabled=missing.get('search_enabled', True),
                    download_enabled=missing.get('auto_download_enabled', False)))
        self._run_in_context('Surveillance des volumes manquants', run)

    def _run_new_volume_monitor(self):
        def run():
            from blueprints.missing_monitor.routes import load_monitor_config
            new = load_monitor_config().get('monitor_new_volumes', {})
            if new.get('enabled', False):
                log_stats(monitor_manager.run_new_volume_check(
                    auto_download_enabled=new.get('auto_download_enabled', False)))
        self._run_in_context('Surveillance des nouveaux volumes', run)


def log_stats(stats):
    logger.info(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] Surveillance {stats.get('check_type')} : "
                f"{stats.get('total_series')} séries, {stats.get('searches_performed')} recherches, "
                f"{stats.get('downloads_sent')} téléchargements, {len(stats.get('errors', []))} erreurs")
    print(f"✓ Surveillance {stats.get('check_type')} : {stats.get('searches_performed')} recherches, "
          f"{stats.get('downloads_sent')} téléchargements")


class MonitorManager:
    """Gestionnaire central de la surveillance"""

    def __init__(self):
        self.detector = None
        self.searcher = None
        self.downloader = None

    def initialize(self):
        """Initialise tous les composants"""
        from .detector import MissingVolumeDetector
        from .searcher import MissingVolumeSearcher
        from .downloader import MissingVolumeDownloader

        self.detector = MissingVolumeDetector()
        self.searcher = MissingVolumeSearcher()
        self.downloader = MissingVolumeDownloader()

    def _try_download(self, results, title, vol_num, stats):
        """Envoie le meilleur résultat correspondant EXACTEMENT au volume.

        Rien n'est envoyé si aucun résultat ne porte ce numéro de volume, ou si
        ce volume a déjà été envoyé récemment (évite les doublons à chaque passage).
        """
        exact = [r for r in results if r.get('volume_match') and r.get('link')]
        if not exact:
            return
        if self.downloader.was_recently_sent(title, vol_num):
            stats['skipped_already_sent'] = stats.get('skipped_already_sent', 0) + 1
            return
        success, msg = self.downloader.send_torrent_download(exact[0]['link'], title, vol_num)
        if success:
            stats['downloads_sent'] += 1
        else:
            stats['errors'].append(msg)
        print(msg)

    def run_missing_volume_check(self, search_enabled: bool = True,
                                 download_enabled: bool = False) -> Dict:
        """Recherche les volumes manquants des séries surveillées.

        Un téléchargement n'est envoyé que si l'envoi automatique est activé
        globalement (download_enabled) ET pour la série.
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
            'errors': [],
            'duration_seconds': 0,
            'cache_stats': {},
        }

        try:
            series_list = [s for s in self.detector.get_monitored_series() if s['enabled']]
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
                            msg = f"Erreur recherche {title} vol {vol_num}: {e}"
                            stats['errors'].append(msg)
                            logger.error(msg)
                            continue

                        stats['searches_performed'] += 1
                        stats['results_found'] += len(results)

                        if download_enabled and series['auto_download_enabled'] and results:
                            self._try_download(results, title, vol_num, stats)

                if series['monitor_id']:
                    self.detector.update_last_checked(series['monitor_id'])

        except Exception as e:
            msg = f"Erreur exécution surveillance: {e}"
            stats['errors'].append(msg)
            logger.error(msg, exc_info=True)

        stats['duration_seconds'] = (datetime.now() - check_start).total_seconds()
        stats['cache_stats'] = self.searcher._cache.stats() if self.searcher else {}
        return stats

    def run_new_volume_check(self, auto_download_enabled: bool = False) -> Dict:
        """Détecte les nouveaux volumes via MangaBaka, puis cherche sur Prowlarr.

        Le prochain volume attendu est le plus grand numéro possédé + 1 (et non
        le nombre de fichiers, faux dès qu'il manque des volumes).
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
                    print(f"✨ Nouveau volume détecté: {title} Vol {new_volume_num} (MangaBaka: {new_total})")
                    stats['new_volumes_found'] += 1

                    results = self.searcher.search_for_new_volumes(title, new_volume_num)
                    stats['searches_performed'] += 1
                    stats['results_found'] += len(results)

                    if auto_download_enabled and results:
                        self._try_download(results, title, new_volume_num, stats)

                except Exception as e:
                    msg = f"Erreur vérification {title}: {e}"
                    stats['errors'].append(msg)
                    logger.error(msg)

        except Exception as e:
            msg = f"Erreur exécution surveillance nouveaux volumes: {e}"
            stats['errors'].append(msg)
            logger.error(msg, exc_info=True)

        stats['duration_seconds'] = (datetime.now() - check_start).total_seconds()
        return stats


# Instances globales
monitor_manager = MonitorManager()
missing_volume_scheduler = MissingVolumeScheduler()
