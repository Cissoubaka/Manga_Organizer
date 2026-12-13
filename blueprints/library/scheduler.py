"""
Gestionnaire du scraping automatique pour l'importation de fichiers
"""
import os

from apscheduler.schedulers.background import BackgroundScheduler

import tasks
import logging

logger = logging.getLogger(__name__)

# Âge minimal d'un fichier (secondes depuis sa dernière modification) avant import auto
MIN_FILE_AGE_SECONDS = 120


class LibraryImportScheduler:
    """Gestionnaire de l'import automatique de fichiers"""
    
    def __init__(self, app=None):
        self.scheduler = None
        self.app = app
        self.job_id = 'library_auto_import'
        
    def init_app(self, app):
        """Initialiser le scheduler avec l'app Flask"""
        self.app = app
        
    def start(self):
        """Démarrer le scheduler"""
        if self.scheduler is None:
            self.scheduler = BackgroundScheduler(daemon=True)
            self.scheduler.start()
            logger.info("Scheduler d'import automatique démarré")
        
    def stop(self):
        """Arrêter le scheduler"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None
            logger.info("Scheduler d'import automatique arrêté")
    
    def add_job(self, interval_value, interval_unit):
        """Programme l'import automatique (ValueError si l'intervalle est invalide)"""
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
        """Supprimer la tâche d'import automatique"""
        if self.scheduler and self.scheduler.get_job(self.job_id):
            self.scheduler.remove_job(self.job_id)
            logger.info("Tâche d'import automatique supprimée")
    
    def _auto_import(self):
        """Fonction appelée par le scheduler pour importer automatiquement les fichiers"""
        if not self.app:
            logger.error("Erreur: App Flask non initialisée")
            return
        
        with self.app.app_context():
            try:
                logger.info("Import automatique en cours...")
                
                # Import local pour éviter les boucles circulaires
                from . import routes
                from .importer import list_import_files
                
                # Charger la configuration d'import
                config = routes.load_library_import_config()
                
                if not config.get('auto_import_enabled', False):
                    logger.warning("Import automatique désactivé")
                    return
                
                import_path = config.get('import_path', '')
                if not import_path or not os.path.exists(import_path):
                    logger.warning(f"Chemin d'import invalide ou inexistant: {import_path}")
                    return
                
                # Fichiers modifiés il y a moins de MIN_FILE_AGE secondes ignorés :
                # téléchargement probablement encore en cours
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
                
                # Exécuter l'import (une seule tâche lourde à la fois)
                with tasks.exclusive('import', 'Import automatique'):
                    success, stats = routes.execute_auto_import(files_to_import, import_path)

                if success:
                    logger.info(f"Import automatique complété: {stats['imported_count']} importés")
                else:
                    logger.error("Erreur lors de l'import automatique")

            except tasks.TaskBusy as e:
                # Pas grave : le prochain passage du scheduler s'en chargera
                logger.info(f"Import automatique reporté : {e}")
            except Exception as e:
                logger.exception(f"Erreur lors de l'import automatique: {e}")
                import traceback
                traceback.print_exc()


# Instance globale du scheduler
library_import_scheduler = LibraryImportScheduler()
