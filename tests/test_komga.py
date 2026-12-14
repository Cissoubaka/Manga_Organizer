"""Komga integration: settings, series lookup and link (no network call)"""
import json
import os

import pytest

KEY = 'komga-api-key-0123456789'


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))


def komga_series(id, name, folder):
    return {'id': id, 'name': name, 'libraryId': 'L1', 'url': f'file://{folder}',
            'metadata': {'title': name}}


@pytest.fixture
def komga(app, monkeypatch):
    """Fake Komga server: 'series' is what the search returns; 'calls' lists the requests"""
    from blueprints.komga import client
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)
    client.clear_cache()
    state = {'series': [], 'calls': [], 'status': 200}

    def fake_get(url, params=None, timeout=None, headers=None):
        state['calls'].append((url, params, headers))
        if state['status'] != 200:
            return FakeResponse({}, state['status'])
        if url.endswith('/api/v1/libraries'):
            return FakeResponse([{'id': 'L1'}, {'id': 'L2'}])
        return FakeResponse({'content': state['series']})

    monkeypatch.setattr(client.requests, 'get', fake_get)
    yield state
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)
    client.clear_cache()


def add_series(db, title, path):
    cursor = db.execute('INSERT INTO series (library_id, title, path, total_volumes) VALUES (NULL, ?, ?, 1)',
                        (title, path))
    db.commit()
    return cursor.lastrowid


def configure(admin, **values):
    body = {'enabled': True, 'url': 'komga.local:25600/', 'api_key': KEY}
    body.update(values)
    return admin.post('/api/komga/config', body)


def test_cle_chiffree_et_jamais_renvoyee(admin, komga):
    from blueprints.komga import client
    assert configure(admin).get_json()['success']
    with open(client.CONFIG_FILE, encoding='utf-8') as f:
        saved = json.load(f)
    assert KEY not in json.dumps(saved)
    assert saved['url'] == 'http://komga.local:25600'

    config = admin.get('/api/komga/config').get_json()
    assert config['api_key'] == '****' and KEY not in json.dumps(config)

    # Saving again with the masked key keeps the saved key
    assert configure(admin, api_key='****').get_json()['success']
    assert client.load_config()['api_key_decrypted'] == KEY


def test_activation_sans_adresse_ni_cle_refusee(admin, komga):
    assert configure(admin, url='').status_code == 400
    assert configure(admin, api_key='').status_code == 400
    assert configure(admin, enabled=False, url='', api_key='').get_json()['success']


def test_reglages_reserves_aux_admins(reader, komga):
    assert reader.get('/api/komga/config').status_code == 403
    assert reader.post('/api/komga/config', {'enabled': False}).status_code == 403
    assert reader.post('/api/komga/test', {}).status_code == 403


def test_connexion(admin, komga):
    configure(admin)
    response = admin.post('/api/komga/test', {'url': '', 'api_key': '****'})
    assert response.get_json()['success']
    url, _, headers = komga['calls'][-1]
    assert url == 'http://komga.local:25600/api/v1/libraries'
    assert headers['X-API-Key'] == KEY

    komga['status'] = 401
    response = admin.post('/api/komga/test', {})
    assert response.status_code == 400 and not response.get_json()['success']


def test_lien_trouve_par_le_dossier(admin, reader, db, komga):
    configure(admin)
    series_id = add_series(db, 'One Piece', '/mangas/Shonen/One Piece')
    komga['series'] = [komga_series('A1', 'One Piece', '/books/Seinen/One Piece'),
                       komga_series('B2', 'One Piece', '/books/Shonen/One Piece/'),
                       komga_series('C3', 'One Piece Party', '/books/Shonen/One Piece Party')]
    # Any logged-in user gets the link; homonyms settled by the library folder
    data = reader.get(f'/api/komga/series/{series_id}').get_json()
    assert data == {'enabled': True, 'url': 'http://komga.local:25600/series/B2'}

    # Cached: no new request
    calls = len(komga['calls'])
    reader.get(f'/api/komga/series/{series_id}')
    assert len(komga['calls']) == calls


def test_dossier_renomme_trouve_par_le_titre(admin, db, komga):
    configure(admin)
    series_id = add_series(db, 'Black Clover', '/mangas/Black Clover (Kana)')
    komga['series'] = [komga_series('X9', 'Black Clover', '/books/BC')]
    assert admin.get(f'/api/komga/series/{series_id}').get_json()['url'].endswith('/series/X9')


def test_serie_absente_de_komga(admin, db, komga):
    configure(admin)
    series_id = add_series(db, 'Inconnue', '/mangas/Inconnue')
    komga['series'] = [komga_series('Z1', 'Autre', '/books/Autre')]
    assert admin.get(f'/api/komga/series/{series_id}').get_json() == {'enabled': True, 'url': None}


def test_komga_desactive_ou_injoignable(admin, db, komga):
    series_id = add_series(db, 'Naruto', '/mangas/Naruto')
    assert admin.get(f'/api/komga/series/{series_id}').get_json() == {'enabled': False, 'url': None}
    assert komga['calls'] == []

    configure(admin)
    komga['status'] = 500
    data = admin.get(f'/api/komga/series/{series_id}').get_json()
    assert data['url'] is None and data['error']


def test_folders_depuis_url_de_fichier():
    from blueprints.komga.client import _folders
    assert _folders('file:///books/Shonen/One%20Piece/') == ('one piece', 'shonen')
    assert _folders('C:\\Mangas\\Naruto') == ('naruto', 'mangas')
