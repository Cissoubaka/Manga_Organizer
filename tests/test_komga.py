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
    state = {'series': [], 'calls': [], 'status': 200, 'books': {}}

    def fake_get(url, params=None, timeout=None, headers=None):
        state['calls'].append((url, params, headers))
        if state['status'] != 200:
            return FakeResponse({}, state['status'])
        if url.endswith('/api/v1/libraries'):
            return FakeResponse([{'id': 'L1'}, {'id': 'L2'}])
        path = url.split('/api/v1/series', 1)[1]
        if path.endswith('/books'):
            return FakeResponse({'content': state['books'].get(path.split('/')[1], [])})
        if path:
            found = [s for s in state['series'] if s['id'] == path.strip('/')]
            return FakeResponse(found[0] if found else {}, 200 if found else 404)
        if state.get('search_misses') and params and 'search' in params:
            return FakeResponse({'content': [], 'last': True})
        return FakeResponse({'content': state['series'], 'last': True})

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
    assert data['enabled'] and data['url'] == 'http://komga.local:25600/series/B2'

    # Link cached: no new search
    searches = lambda: sum(1 for url, params, _ in komga['calls'] if params and 'search' in params)
    calls = searches()
    reader.get(f'/api/komga/series/{series_id}')
    assert searches() == calls


def test_dossier_renomme_trouve_par_le_titre(admin, db, komga):
    configure(admin)
    series_id = add_series(db, 'Black Clover', '/mangas/Black Clover (Kana)')
    komga['series'] = [komga_series('X9', 'Black Clover', '/books/BC')]
    assert admin.get(f'/api/komga/series/{series_id}').get_json()['url'].endswith('/series/X9')


def test_serie_absente_de_komga(admin, db, komga):
    configure(admin)
    series_id = add_series(db, 'Inconnue', '/mangas/Inconnue')
    komga['series'] = [komga_series('Z1', 'Autre', '/books/Autre')]
    data = admin.get(f'/api/komga/series/{series_id}').get_json()
    assert data['enabled'] and data['url'] is None and data['books'] == {}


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


def test_progression_de_lecture():
    from blueprints.komga.client import reading_progress
    assert reading_progress({'booksCount': 3, 'booksReadCount': 3})['status'] == 'read'
    assert reading_progress({'booksCount': 3, 'booksReadCount': 1})['status'] == 'in_progress'
    assert reading_progress({'booksCount': 3, 'booksInProgressCount': 1})['status'] == 'in_progress'
    progress = reading_progress({'booksCount': 3})
    assert progress['status'] == 'unread' and progress['unread'] == 3
    assert reading_progress({})['status'] == 'unread'


def test_progression_par_serie_de_la_bibliotheque(admin, reader, db, komga):
    library_id = db.execute("INSERT INTO libraries (name, path) VALUES ('Test', '/mangas')").lastrowid
    db.commit()
    add = lambda title, path: db.execute(
        'INSERT INTO series (library_id, title, path, total_volumes) VALUES (?, ?, ?, 1)',
        (library_id, title, path)).lastrowid
    naruto, bleach, absent = add('Naruto', '/mangas/Naruto'), add('Bleach', '/mangas/Bleach'), add('Absente', '/mangas/Absente')
    db.commit()

    # Komga disabled: nothing is asked
    assert reader.get(f'/api/komga/progress?library_id={library_id}').get_json() == {'enabled': False, 'progress': {}}
    assert komga['calls'] == []

    configure(admin)
    komga['series'] = [{**komga_series('N1', 'Naruto', '/books/Naruto'), 'booksCount': 72, 'booksReadCount': 72},
                       {**komga_series('B1', 'Bleach', '/books/Bleach'), 'booksCount': 74, 'booksReadCount': 10,
                        'booksInProgressCount': 1}]
    data = reader.get(f'/api/komga/progress?library_id={library_id}').get_json()
    assert data['enabled']
    assert data['progress'][str(naruto)]['status'] == 'read'
    assert data['progress'][str(bleach)]['status'] == 'in_progress'
    assert data['progress'][str(bleach)]['url'].endswith('/series/B1')
    assert str(absent) not in data['progress']


def test_progression_par_volume(admin, db, komga):
    configure(admin)
    series_id = add_series(db, 'Bleach', '/mangas/Bleach')
    komga['series'] = [{**komga_series('B1', 'Bleach', '/books/Bleach'), 'booksCount': 2, 'booksReadCount': 1}]
    komga['books'] = {'B1': [
        {'url': 'file:///books/Bleach/Bleach%20T01.cbz', 'readProgress': {'page': 180, 'completed': True},
         'media': {'pagesCount': 180}},
        {'url': 'file:///books/Bleach/Bleach T02.CBZ', 'readProgress': {'page': 12, 'completed': False},
         'media': {'pagesCount': 190}},
    ]}
    data = admin.get(f'/api/komga/series/{series_id}').get_json()
    assert data['progress']['status'] == 'in_progress'
    assert data['books']['bleach t01.cbz'] == {'completed': True, 'page': 180, 'pages': 180}
    assert data['books']['bleach t02.cbz'] == {'completed': False, 'page': 12, 'pages': 190}


def test_progression_komga_injoignable(admin, db, komga):
    configure(admin)
    komga['status'] = 500
    data = admin.get('/api/komga/progress?library_id=1').get_json()
    assert data['progress'] == {} and data['error']


def test_recherche_komga_sans_resultat(admin, db, komga):
    # The Komga search finds nothing for "Gantz E" (titled "Gantz:E" there):
    # the series is found in the full list by its folder
    configure(admin)
    series_id = add_series(db, 'Gantz E', '/mangas/En cours/Gantz E')
    komga['series'] = [komga_series('G1', 'Gantz', '/books/Finis/Gantz'),
                       komga_series('G2', 'Gantz:E', '/books/En cours/Gantz E')]
    komga['search_misses'] = True
    assert admin.get(f'/api/komga/series/{series_id}').get_json()['url'].endswith('/series/G2')
