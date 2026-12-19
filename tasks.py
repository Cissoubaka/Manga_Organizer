"""
Runs the heavy tasks, one at a time.

Library scans, MangaBaka enrichment and automatic import put a heavy load
on the disk and the SQLite database. Run in parallel on a Raspberry Pi,
they block each other on the write lock and can overload the
machine. This module makes sure only one heavy task runs at any given time,
and exposes its progress to the interface.

Limit: the state is in memory, so it holds for a single server process
(Flask server, waitress, or gunicorn with a single worker).
"""
import logging
import threading
import time
import i18n
import notifications
from i18n import _

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_state_lock = threading.Lock()
_state = {
    'running': False,
    'name': None,
    'label': None,
    'started_at': None,
    'finished_at': None,
    'done': 0,
    'total': None,
    'message': None,
    'result': None,
    'error': None,
    'context': None,
    'cancel_requested': False,
}


class TaskBusy(Exception):
    """Another heavy task is already running"""

    def __init__(self, label):
        super().__init__(_('Une tâche est déjà en cours : {label}. Réessayez quand elle sera terminée.', label=label))
        self.label = label


def status():
    """Copy of the current state (or of the last finished task)"""
    with _state_lock:
        return dict(_state)


def progress(done=None, total=None, message=None):
    """Updates the progress of the running task"""
    with _state_lock:
        if done is not None:
            _state['done'] = done
        if total is not None:
            _state['total'] = total
        if message is not None:
            _state['message'] = message


def request_cancel(name=None):
    """Asks the running task to stop (if it is name). The task checks cancelled()."""
    with _state_lock:
        if not _state['running'] or (name and _state['name'] != name):
            return False
        _state['cancel_requested'] = True
        return True


def cancelled():
    """True when a stop of the running task was asked"""
    with _state_lock:
        return _state['cancel_requested']


def _begin(name, label, context=None):
    if not _lock.acquire(blocking=False):
        raise TaskBusy(status().get('label') or _('tâche inconnue'))
    with _state_lock:
        _state.update({
            'running': True, 'name': name, 'label': label,
            'started_at': time.time(), 'finished_at': None,
            'done': 0, 'total': None, 'message': None,
            'result': None, 'error': None,
            'context': context, 'cancel_requested': False,
        })
    logger.info(f"Tâche démarrée : {label}")


def _end(result=None, error=None):
    with _state_lock:
        _state.update({'running': False, 'finished_at': time.time(),
                       'result': result, 'error': error})
        label = _state['label']
        duration = _state['finished_at'] - (_state['started_at'] or _state['finished_at'])
    _lock.release()
    if error:
        logger.error(f"Tâche en échec après {duration:.1f} s : {label} ({error})")
        notifications.task_failed(label, error)
    else:
        logger.info(f"Tâche terminée en {duration:.1f} s : {label}")


class exclusive:
    """Synchronous context: `with exclusive('scan', 'Scan X'):` (raises TaskBusy)"""

    def __init__(self, name, label, context=None):
        self.name, self.label, self.context = name, label, context

    def __enter__(self):
        _begin(self.name, self.label, self.context)
        return self

    def __exit__(self, exc_type, exc, tb):
        _end(error=str(exc) if exc else None)
        return False


def run_in_background(name, label, func, *args, task_context=None, **kwargs):
    """Runs func in a thread if no task is running (raises TaskBusy otherwise).

    The value returned by func becomes status()['result'].
    task_context (e.g. {'library_id': 3}) is exposed in status()['context']:
    a reloaded page can thus find the task that concerns it.
    """
    _begin(name, label, task_context)
    # Task messages in the language of the user who started it
    language = i18n.get_language()

    def runner():
        i18n.set_thread_language(language)
        try:
            result = func(*args, **kwargs)
        except Exception as e:
            logger.exception(f"Erreur pendant la tâche « {label} »")
            _end(error=str(e))
        else:
            _end(result=result)

    thread = threading.Thread(target=runner, name=f'task-{name}', daemon=True)
    try:
        thread.start()
    except Exception:
        _end(error=_('Impossible de démarrer la tâche'))
        raise
