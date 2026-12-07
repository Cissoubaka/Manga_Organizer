"""
Configuration commune des tests.

Les tests tournent sur un dossier de données temporaire (DATA_DIR), jamais sur
data/. MangaBaka est simulé (fixture fake_mangabaka) : aucun appel réseau.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

import pytest

# DATA_DIR est lu à l'import de paths.py : à définir avant d'importer l'application
DATA_DIR = tempfile.mkdtemp(prefix='manga-organizer-tests-')
os.environ['DATA_DIR'] = DATA_DIR
# Les tests se connectent souvent : pas de limite de requêtes
os.environ['LOGIN_RATE_LIMIT'] = '10000 per minute'
os.environ['RATE_LIMIT_DEFAULT'] = '100000 per hour'

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

ADMIN = ('admin', 'TestAdmin!2026')
READER = ('reader', 'TestReader!2026')

with open(os.path.join(DATA_DIR, 'users.json'), 'w') as f:
    json.dump({
        '1': {'id': '1', 'username': ADMIN[0], 'password_hash': generate_password_hash(ADMIN[1]),
              'is_admin': True},
        '2': {'id': '2', 'username': READER[0], 'password_hash': generate_password_hash(READER[1]),
              'is_admin': False},
    }, f)


@pytest.fixture(scope='session')
def app():
    from app import create_app
    application = create_app('development')
    application.config['TESTING'] = True
    assert application.config['DATABASE'].startswith(DATA_DIR)
    yield application

    from blueprints.library.scheduler import library_import_scheduler
    from blueprints.missing_monitor.scheduler import missing_volume_scheduler
    from blueprints.mangabaka.scheduler import refresh_scheduler
    library_import_scheduler.stop()
    missing_volume_scheduler.stop()
    if refresh_scheduler.scheduler:
        refresh_scheduler.scheduler.shutdown(wait=False)
    shutil.rmtree(DATA_DIR, ignore_errors=True)


class Client:
    """Client de test connecté, qui envoie le jeton CSRF à chaque écriture"""

    def __init__(self, flask_client):
        self.raw = flask_client

    def _headers(self):
        token = self.raw.get_cookie('csrf_token')
        return {'X-CSRFToken': token.value if token else ''}

    def get(self, url, **kwargs):
        return self.raw.get(url, **kwargs)

    def post(self, url, body=None):
        return self.raw.post(url, json=body or {}, headers=self._headers())

    def put(self, url, body=None):
        return self.raw.put(url, json=body or {}, headers=self._headers())

    def delete(self, url):
        return self.raw.delete(url, headers=self._headers())

    def wait_task(self, timeout=60):
        """Attend la fin de la tâche de fond en cours et retourne son état"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.get('/api/tasks/status').get_json()
            if not state.get('running'):
                return state
            time.sleep(0.1)
        raise TimeoutError('tâche de fond trop longue')


def login(app, username, password):
    """Retourne (Client, réponse de connexion)"""
    client = Client(app.test_client())
    client.get('/auth/login')  # dépose le cookie CSRF
    return client, client.post('/auth/login', {'username': username, 'password': password})


@pytest.fixture
def admin(app):
    client, response = login(app, *ADMIN)
    assert response.get_json()['success']
    return client


@pytest.fixture
def reader(app):
    client, response = login(app, *READER)
    assert response.get_json()['success']
    return client


@pytest.fixture
def anon(app):
    return Client(app.test_client())


@pytest.fixture
def db(app):
    import sqlite3
    conn = sqlite3.connect(app.config['DATABASE'])
    yield conn
    conn.close()


def make_cbz(path, pages, junk=0):
    """Archive CBZ de test : pages images + métadonnées macOS (non comptées)"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, 'w') as archive:
        for i in range(pages):
            archive.writestr(f'p{i:03}.jpg', b'x' * 100)
        archive.writestr('__MACOSX/._p000.jpg', b'x')
        for i in range(junk):
            archive.writestr(f'junk{i}.txt', os.urandom(2000))


def mb_series(id, title, *other_titles, type='manga', status='En cours', total_volumes=None):
    """Série MangaBaka au format normalisé (normalize_series)"""
    return {
        'id': id, 'title': title, 'all_titles': [title, *other_titles],
        'url': f'https://mangabaka.org/manga/{id}', 'type': type,
        'status_raw': None, 'status': status, 'total_volumes': total_volumes,
        'total_chapters': None, 'editor': None, 'editor_is_french': False,
        'mangaka': None, 'year_start': None, 'year_end': None, 'description': None,
        'content_rating': None, 'cover_url': None,
    }


class FakeMangaBaka:
    """Remplace les appels réseau de MangaBakaClient.

    search_results : {requête: [séries]} ; series_by_id : {id: série}
    """

    def __init__(self):
        self.search_results = {}
        self.series_by_id = {}
        self.searches = []

    def search(self, client, query, limit=10):
        self.searches.append(query)
        return list(self.search_results.get(query, []))[:limit]

    def get_series(self, client, series_id):
        return self.series_by_id.get(int(series_id))


@pytest.fixture
def fake_mangabaka(monkeypatch):
    from blueprints.mangabaka.client import MangaBakaClient
    fake = FakeMangaBaka()
    monkeypatch.setattr(MangaBakaClient, 'search', lambda self, q, limit=10: fake.search(self, q, limit))
    monkeypatch.setattr(MangaBakaClient, 'get_series', lambda self, i: fake.get_series(self, i))
    monkeypatch.setattr(MangaBakaClient, 'download_cover', lambda self, info: None)
    return fake


@pytest.fixture
def library(admin, tmp_path):
    """Bibliothèque vide dans un dossier temporaire : (id, chemin)"""
    path = tmp_path / 'library'
    path.mkdir()
    response = admin.post('/api/libraries', {'name': f'Test {tmp_path.name}', 'path': str(path)})
    assert response.status_code in (200, 201), response.get_json()
    return response.get_json()['id'], path
