"""
Scheduler for the automatic import of files
"""
import os

from apscheduler.schedulers.background import BackgroundScheduler

import notifications
import tasks
import logging
from i18n import _

logger = logging.getLogger(__name__)

# Minimum age of a file (seconds since its last change) before automatic import
MIN_FILE_AGE_SECONDS = 120


class LibraryImportScheduler:
    """Manager of the automatic file import"""
    
    def __init__(self, app=None):
        self.scheduler = None
        self.app = app
        self.job_id = 'library_auto_import'
        
    def init_app(self, app):
        """Initialises the scheduler with the Flask app"""
        self.app = app
        
    def start(self):
        """Starts the scheduler"""
        if self.scheduler is None:
            self.scheduler = BackgroundScheduler(daemon=True)
            self.scheduler.start()
            logger.info("Scheduler d'import automatique démarré")
        
    def stop(self):
        """Stops the scheduler"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None
            logger.info("Scheduler d'import automatique arrêté")
    
    def add_job(self, interval_value, interval_unit):
        """Schedules the automatic import (ValueError if the interval is invalid)"""
        from blueprints.missing_monitor.scheduler import make_trigger
        trigger = make_trigger(interval_value, interval_unit)
        self.start()
        self.scheduler.add_job(
            func=self._auto_import,
            trigger=trigger,
            id=self.job_id,
            name='Library Auto Import',
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        logger.info(f"Tâche d'import automatique programmée: tous les {interval_value} {interval_unit}")

    def remove_job(self):
        """Removes the automatic import job"""
        if self.scheduler and self.scheduler.get_job(self.job_id):
            self.scheduler.remove_job(self.job_id)
            logger.info("Tâche d'import automatique supprimée")
    
    def _auto_import(self):
        """Called by the scheduler to import the files automatically"""
        if not self.app:
            logger.error("Erreur: App Flask non initialisée")
            return
        
        with self.app.app_context():
            try:
                logger.info("Import automatique en cours...")
                
                # Local import to avoid circular imports
                from . import routes
                from .importer import list_import_files
                
                # Load the import settings
                config = routes.load_library_import_config()
                
                if not config.get('auto_import_enabled', False):
                    logger.warning("Import automatique désactivé")
                    return
                
                import_path = config.get('import_path', '')
                if not import_path or not os.path.exists(import_path):
                    logger.warning(f"Chemin d'import invalide ou inexistant: {import_path}")
                    return
                
                # Files changed less than MIN_FILE_AGE seconds ago are skipped:
                # download probably still in progress
                files_to_import = []
                for file_info in list_import_files(import_path, min_age_seconds=MIN_FILE_AGE_SECONDS):
                    parsed = file_info['parsed']
                    if not routes.can_auto_assign(parsed, config):
                        continue
                    destination = routes.find_auto_assign_destination(parsed, config)
                    if destination:
                        file_info['destination'] = destination
                        files_to_import.append(file_info)

                if not files_to_import:
                    logger.debug("Aucun fichier à auto-importer trouvé")
                    return
                
                logger.info(f"{len(files_to_import)} fichier(s) trouvé(s) pour import automatique")
                
                # Run the import (one heavy task at a time)
                with tasks.exclusive('import', _('Import automatique')):
                    success, stats = routes.execute_auto_import(files_to_import, import_path)

                if success:
                    logger.info(f"Import automatique complété: {stats['imported_count']} importés")
                    notifications.import_finished(stats)
                else:
                    logger.error("Erreur lors de l'import automatique")

            except tasks.TaskBusy as e:
                # No problem: the next scheduler run will handle it
                logger.info(f"Import automatique reporté : {e}")
            except Exception as e:
                logger.exception(f"Erreur lors de l'import automatique: {e}")
                import traceback
                traceback.print_exc()


# Global scheduler instance
library_import_scheduler = LibraryImportScheduler()
