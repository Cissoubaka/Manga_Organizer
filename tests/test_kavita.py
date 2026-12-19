"""Kavita integration: settings, series lookup and link (no network call)"""
import json
import os

import pytest

KEY = 'kavita-auth-key-0123456789'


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


@pytest.fixture
def kavita(app, monkeypatch):
    """Fake Kavita server. 'series': {id: SeriesDto}; 'legacy': True for a Kavita
    before 0.9 (no x-api-key, token through /api/Plugin/authenticate)"""
    from blueprints.kavita import client
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)
    client.clear_cache()
    state = {'series': {}, 'calls': [], 'status': 200, 'legacy': False}

    def authorized(headers):
        if state['legacy']:
            return headers.get('Authorization') == 'Bearer jwt-token'
        return headers.get('x-api-key') == KEY

    def fake_get(url, params=None, timeout=None, headers=None):
        state['calls'].append(('GET', url, params))
        if state['status'] != 200:
            return FakeResponse({}, state['status'])
        if not authorized(headers or {}):
            return FakeResponse({}, 401)
        path = url.split('25600', 1)[-1] if '25600' in url else url
        if path.endswith('/api/Library/libraries'):
            return FakeResponse([{'id': 1}, {'id': 2}])
        if path.endswith('/api/Search/search'):
            term = params['queryString'].casefold()
            hits = [{'seriesId': s['id'], 'name': s['name'], 'libraryId': s['libraryId']}
                    for s in state['series'].values() if term in s['name'].casefold()
                    or term in s['folderPath'].casefold()]
            return FakeResponse({'series': hits})
        series_id = int(path.rsplit('/', 1)[-1])
        return FakeResponse(state['series'][series_id])

    def fake_post(url, params=None, timeout=None, headers=None):
        state['calls'].append(('POST', url, params))
        if state['legacy'] and params.get('apiKey') == KEY:
            return FakeResponse({'token': 'jwt-token'})
        return FakeResponse({}, 401)

    monkeypatch.setattr(client.requests, 'get', fake_get)
    monkeypatch.setattr(client.requests, 'post', fake_post)
    yield state
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)
    client.clear_cache()


def kavita_series(id, name, folder, library_id=1, mangabaka_id=None):
    return {'id': id, 'name': name, 'localizedName': '', 'originalName': '', 'libraryId': library_id,
            'folderPath': folder, 'mangaBakaId': mangabaka_id}


def add_series(db, title, path, mangabaka_id=None):
    cursor = db.execute('INSERT INTO series (library_id, title, path, total_volumes, mangabaka_id) '
                        'VALUES (NULL, ?, ?, 1, ?)', (title, path, mangabaka_id))
    db.commit()
    return cursor.lastrowid


def configure(admin, **values):
    body = {'enabled': True, 'url': 'kavita.local:25600/', 'api_key': KEY}
    body.update(values)
    return admin.post('/api/kavita/config', body)


def test_cle_chiffree_et_jamais_renvoyee(admin, kavita):
    from blueprints.kavita import client
    assert configure(admin).get_json()['success']
    with open(client.CONFIG_FILE, encoding='utf-8') as f:
        assert KEY not in f.read()
    config = admin.get('/api/kavita/config').get_json()
    assert config['api_key'] == '****' and config['url'] == 'http://kavita.local:25600'
    assert configure(admin, api_key='****').get_json()['success']
    assert client.load_config()['api_key_decrypted'] == KEY


def test_reglages_reserves_aux_admins(reader, kavita):
    assert reader.get('/api/kavita/config').status_code == 403
    assert reader.post('/api/kavita/test', {}).status_code == 403


def test_connexion_recente_et_ancienne(admin, kavita):
    configure(admin)
    response = admin.post('/api/kavita/test', {})
    assert response.get_json()['success'], response.get_json()
    assert not any(method == 'POST' for method, _, _ in kavita['calls'])

    # Kavita before 0.9: the key is exchanged for a token
    kavita['legacy'] = True
    assert admin.post('/api/kavita/test', {}).get_json()['success']
    assert any(method == 'POST' and url.endswith('/api/Plugin/authenticate') for method, url, _ in kavita['calls'])


def test_mauvaise_cle(admin, kavita):
    configure(admin, api_key='wrong')
    response = admin.post('/api/kavita/test', {})
    assert response.status_code == 400 and not response.get_json()['success']


def test_lien_trouve_par_le_dossier(admin, reader, db, kavita):
    configure(admin)
    series_id = add_series(db, 'One Piece', '/mangas/Shonen/One Piece')
    kavita['series'] = {
        7: kavita_series(7, 'One Piece', '/books/Seinen/One Piece', library_id=2),
        8: kavita_series(8, 'One Piece', '/books/Shonen/One Piece', library_id=3),
    }
    data = reader.get(f'/api/kavita/series/{series_id}').get_json()
    assert data == {'enabled': True, 'url': 'http://kavita.local:25600/library/3/series/8'}

    calls = len(kavita['calls'])
    reader.get(f'/api/kavita/series/{series_id}')
    assert len(kavita['calls']) == calls  # cached


def test_lien_trouve_par_l_identifiant_mangabaka(admin, db, kavita):
    configure(admin)
    series_id = add_series(db, 'Black Clover', '/mangas/Black Clover (Kana)', mangabaka_id=1915)
    kavita['series'] = {
        4: kavita_series(4, 'Black Clover', '/books/BC Quartet', mangabaka_id=99),
        5: kavita_series(5, 'Black Clover', '/books/BC', mangabaka_id=1915),
    }
    try:
        assert admin.get(f'/api/kavita/series/{series_id}').get_json()['url'].endswith('/library/1/series/5')
    finally:
        # A series linked to MangaBaka would join the MangaBaka refresh of other tests
        db.execute('DELETE FROM series WHERE id = ?', (series_id,))
        db.commit()


def test_serie_absente_ou_kavita_desactive(admin, db, kavita):
    series_id = add_series(db, 'Inconnue Kavita', '/mangas/Inconnue Kavita')
    assert admin.get(f'/api/kavita/series/{series_id}').get_json() == {'enabled': False, 'url': None}
    configure(admin)
    assert admin.get(f'/api/kavita/series/{series_id}').get_json() == {'enabled': True, 'url': None}
    kavita['status'] = 500
    from blueprints.kavita import client
    client.clear_cache()
    data = admin.get(f'/api/kavita/series/{series_id}').get_json()
    assert data['url'] is None and data['error']
