"""Links to the ebdz forum: settings, topic per series, search link (never any request to the forum)"""
import os

import pytest


@pytest.fixture
def ebdz(app, monkeypatch):
    """Settings reset; any HTTP request from the ebdz code fails the test"""
    from blueprints.ebdz import client
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)

    def no_request(*args, **kwargs):
        raise AssertionError('no request may be sent to the forum')

    import requests
    for name in ('get', 'post', 'head', 'request'):
        monkeypatch.setattr(requests, name, no_request)
    yield client
    if os.path.exists(client.CONFIG_FILE):
        os.remove(client.CONFIG_FILE)


@pytest.fixture
def series_id(library, db):
    library_id, path = library
    cursor = db.execute('INSERT INTO series (library_id, title, path, total_volumes) VALUES (?, ?, ?, 1)',
                        (library_id, 'Black Clover', str(path / 'Black Clover')))
    db.commit()
    return cursor.lastrowid


def enable(admin, **values):
    body = {'enabled': True, 'search_url': ''}
    body.update(values)
    return admin.post('/api/ebdz/config', body)


def test_desactive_par_defaut(admin, ebdz, series_id):
    assert admin.get(f'/api/series/{series_id}').get_json()['ebdz'] is None
    response = admin.post(f'/api/ebdz/series/{series_id}', {'url': 'https://ebdz.net/forum/showthread.php?tid=1'})
    assert response.status_code == 400


def test_lien_de_recherche_sur_le_titre(admin, ebdz, series_id):
    assert enable(admin).get_json()['success']
    links = admin.get(f'/api/series/{series_id}').get_json()['ebdz']
    assert links['topic_url'] is None
    assert links['search_url'].startswith('https://ebdz.net/forum/search.php?action=do_search&keywords=Black+Clover&')


def test_adresse_de_recherche_personnalisee(admin, ebdz, series_id):
    assert enable(admin, search_url='http://forum.example/find?q=').status_code == 400
    assert enable(admin, search_url='javascript:alert(1)//{title}').status_code == 400
    assert enable(admin, search_url='https://www.ebdz.net/s?k={title}').get_json()['success']
    links = admin.get(f'/api/series/{series_id}').get_json()['ebdz']
    assert links['search_url'] == 'https://www.ebdz.net/s?k=Black+Clover'


def test_sujet_associe_puis_retire(admin, reader, ebdz, series_id):
    enable(admin)
    topic = 'https://ebdz.net/forum/showthread.php?tid=12345'
    # Any logged-in user can link a topic, as for MangaBaka
    assert reader.post(f'/api/ebdz/series/{series_id}', {'url': topic}).get_json()['success']
    assert admin.get(f'/api/series/{series_id}').get_json()['ebdz']['topic_url'] == topic

    assert admin.post(f'/api/ebdz/series/{series_id}', {'url': ''}).get_json()['success']
    assert admin.get(f'/api/series/{series_id}').get_json()['ebdz']['topic_url'] is None


def test_seuls_les_liens_du_forum_sont_acceptes(admin, ebdz, series_id):
    enable(admin)
    for url in ('https://evil.example/ebdz.net', 'javascript:alert(1)', 'https://ebdz.net.evil.example/t',
                'ftp://ebdz.net/forum'):
        response = admin.post(f'/api/ebdz/series/{series_id}', {'url': url})
        assert response.status_code == 400, url
    # Without https:// it is added
    response = admin.post(f'/api/ebdz/series/{series_id}', {'url': 'www.ebdz.net/forum/showthread.php?tid=9'})
    assert response.get_json()['url'] == 'https://www.ebdz.net/forum/showthread.php?tid=9'


def test_reglages_reserves_aux_admins(reader, ebdz):
    assert reader.get('/api/ebdz/config').status_code == 403
    assert reader.post('/api/ebdz/config', {'enabled': True}).status_code == 403


def test_serie_inconnue(admin, ebdz):
    enable(admin)
    assert admin.post('/api/ebdz/series/999999', {'url': 'https://ebdz.net/forum/showthread.php?tid=1'}).status_code == 404


def test_titre_du_sujet_nettoye():
    from blueprints.ebdz.client import topic_words
    assert topic_words('Black Clover [Tome 37] (Kana) T38') == ['black', 'clover']
    assert topic_words('20th Century Boys') == ['20th', 'century', 'boys']
    assert topic_words('[VF]') == ['vf']


def test_series_proposees_pour_un_sujet(admin, ebdz, library, db):
    library_id, path = library

    def add(title):
        cursor = db.execute('INSERT INTO series (library_id, title, path, total_volumes) VALUES (?, ?, ?, 1)',
                            (library_id, title, str(path / title)))
        db.commit()
        return cursor.lastrowid

    exact, partial, unrelated = add('Qwyxor Bakuren'), add('Qwyxor'), add('Zzyzx Unrelated')
    found = admin.get('/api/ebdz/candidates?title=Qwyxor+Bakuren+%5BTome+37%5D').get_json()['series']
    ids = [s['id'] for s in found]
    assert ids[:2] == [exact, partial] and unrelated not in ids

    # The series of the last ebdz search comes first, even without a common word
    found = admin.get(f'/api/ebdz/candidates?title=Qwyxor&last={unrelated}').get_json()['series']
    assert found[0]['id'] == unrelated and found[0]['last']


def test_page_d_association(admin, ebdz):
    enable(admin)
    html = admin.get('/ebdz/link?url=https%3A%2F%2Febdz.net%2Fforum%2Fshowthread.php%3Ftid%3D5'
                     '&title=%3Cb%3EBlack+Clover%3C%2Fb%3E').get_data(as_text=True)
    assert 'data-topic-url="https://ebdz.net/forum/showthread.php?tid=5"' in html
    assert '<b>Black' not in html  # the title of the topic is escaped
    html = admin.get('/ebdz/link?url=https%3A%2F%2Fevil.example%2Fx').get_data(as_text=True)
    assert 'data-topic-url' not in html and 'href="https://evil.example' not in html


def test_script_tampermonkey(anon, admin, ebdz):
    enable(admin)
    response = anon.get('/ebdz/manga-organizer.user.js')
    assert response.status_code == 200
    script = response.get_data(as_text=True)
    assert '// @match        *://ebdz.net/forum/*' in script
    assert '// @match        *://*.ebdz.net/forum/*' in script
    assert 'const APP = "http://localhost";' in script
    assert 'fetch(' not in script and 'XMLHttpRequest' not in script  # reads the page, never requests the forum
