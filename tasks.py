"""
Exécution des tâches lourdes, une seule à la fois.

Scan de bibliothèque, enrichissement MangaBaka et import automatique sollicitent
fortement le disque et la base SQLite. Lancés en parallèle sur un Raspberry Pi,
ils se bloquent mutuellement sur le verrou d'écriture et peuvent saturer la
machine. Ce module garantit qu'une seule tâche lourde tourne à un instant donné,
et expose sa progression pour l'interface.

Limite : l'état est en mémoire, donc valable pour un seul processus serveur
(serveur Flask, waitress, ou gunicorn avec un seul worker).
"""
import logging
import threading
import time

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
}


class TaskBusy(Exception):
    """Une autre tâche lourde est déjà en cours"""

    def __init__(self, label):
        super().__init__(f"Une tâche est déjà en cours : {label}. Réessayez quand elle sera terminée.")
        self.label = label


def status():
    """Copie de l'état courant (ou de la dernière tâche terminée)"""
    with _state_lock:
        return dict(_state)


def progress(done=None, total=None, message=None):
    """Met à jour la progression de la tâche en cours"""
    with _state_lock:
        if done is not None:
            _state['done'] = done
        if total is not None:
            _state['total'] = total
        if message is not None:
            _state['message'] = message


def _begin(name, label, context=None):
    if not _lock.acquire(blocking=False):
        raise TaskBusy(status().get('label') or 'tâche inconnue')
    with _state_lock:
        _state.update({
            'running': True, 'name': name, 'label': label,
            'started_at': time.time(), 'finished_at': None,
            'done': 0, 'total': None, 'message': None,
            'result': None, 'error': None,
            'context': context,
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
    else:
        logger.info(f"Tâche terminée en {duration:.1f} s : {label}")


class exclusive:
    """Contexte synchrone : `with exclusive('scan', 'Scan de X'):` (lève TaskBusy)"""

    def __init__(self, name, label, context=None):
        self.name, self.label, self.context = name, label, context

    def __enter__(self):
        _begin(self.name, self.label, self.context)
        return self

    def __exit__(self, exc_type, exc, tb):
        _end(error=str(exc) if exc else None)
        return False


def run_in_background(name, label, func, *args, task_context=None, **kwargs):
    """Lance func dans un thread si aucune tâche ne tourne (lève TaskBusy sinon).

    La valeur retournée par func devient status()['result'].
    task_context (ex. {'library_id': 3}) est exposé dans status()['context'] :
    une page rechargée retrouve ainsi la tâche qui la concerne.
    """
    _begin(name, label, task_context)

    def runner():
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
        _end(error='Impossible de démarrer la tâche')
        raise
