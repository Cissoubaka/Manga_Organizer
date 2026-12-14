"""
Daily update of the ongoing series from MangaBaka
(status, volume count, cover...)
"""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

import notifications
import tasks
from .client import refresh_ongoing
from i18n import _

logger = logging.getLogger(__name__)

# Time of the daily update (at night: machine mostly idle)
REFRESH_HOUR, REFRESH_MINUTE = 4, 30
# If another heavy task is running at that time, retry after this delay
RETRY_DELAY_MINUTES = 30


class RefreshScheduler:
    def __init__(self):
        self.scheduler = None
        self.db_path = None

    def start(self, db_path):
        if self.scheduler is not None:
            return
        self.db_path = db_path
        self.scheduler = BackgroundScheduler(daemon=True)
        self.scheduler.add_job(self.run, 'cron', hour=REFRESH_HOUR, minute=REFRESH_MINUTE,
                               id='mangabaka_refresh', max_instances=1, coalesce=True)
        self.scheduler.start()
        logger.info(f"Mise à jour MangaBaka des séries en cours programmée chaque jour à "
              f"{REFRESH_HOUR:02d}:{REFRESH_MINUTE:02d}")

    def run(self):
        try:
            with tasks.exclusive('refresh', _('Mise à jour MangaBaka des séries en cours')):
                result = refresh_ongoing(self.db_path)
            notifications.mangabaka_changes(result['changes'])
            logger.info(f"Mise à jour MangaBaka : {result['refreshed_count']}/{result['total']} "
                        f"séries, {len(result['changes'])} changement(s), {len(result['errors'])} erreur(s)")
        except tasks.TaskBusy as e:
            logger.info(f"Mise à jour MangaBaka reportée de {RETRY_DELAY_MINUTES} min : {e}")
            self.scheduler.add_job(self.run, 'date', id='mangabaka_refresh_retry', replace_existing=True,
                                   run_date=datetime.now() + timedelta(minutes=RETRY_DELAY_MINUTES))
        except Exception as e:
            logger.error(f"Erreur mise à jour MangaBaka : {e}", exc_info=True)


refresh_scheduler = RefreshScheduler()
