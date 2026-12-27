"""Merge of duplicate series, and groups marked as not duplicates"""
import os

import pytest

from conftest import make_cbz


@pytest.fixture
def import_dir(admin, tmp_path):
    path = tmp_path / 'import'
    path.mkdir()
    admin.post('/api/import/config', {'import_path': str(path), 'preferred_teams': ['Best']})
    yield path
    admin.post('/api/import/config', {'import_path': '', 'preferred_teams': []})


@pytest.fixture
def series(admin, library, db):
    """series({folder: {file: pages}}): creates, scans and matches them all with
    one MangaBaka series; returns {title: id}"""
    lib_id, lib_path = library

    def create(folders):
        for folder, files in folders.items():
            os.makedirs(f'{lib_path}/{folder}', exist_ok=True)
            for filename, pages in files.items():
                make_cbz(f'{lib_path}/{folder}/{filename}', pages)
        assert admin.post(f'/api/scan/{lib_id}').status_code == 202
        admin.wait_task()
        db.execute('UPDATE series SET mangabaka_id = ? WHERE library_id = ?', (880000 + lib_id, lib_id))
        db.commit()
        return dict(db.execute('SELECT title, id FROM series WHERE library_id = ?', (lib_id,)).fetchall())
    return create


def url(library, action):
    return f'/api/library/{library[0]}/duplicate-series/{action}'


def merge(admin, library, keep, ids):
    response = admin.post(url(library, 'merge'), {'keep': keep, 'series': ids})
    assert response.status_code == 202, response.get_json()
    state = admin.wait_task()
    assert not state['error']
    return state['result']


def test_fusion(admin, reader, library, db, series, import_dir):
    lib_id, lib_path = library
    ids = series({
        'Trefle': {'Trefle T01 [Other].cbz': 20, 'Trefle T02 [Best].cbz': 20, 'Trefle T03.cbz': 20},
        'Clover': {'Clover T01 [Best].cbz': 21, 'Clover T02 [Other].cbz': 20, 'Clover T03.cbz': 60,
                   'Clover T04.cbz': 20, 'Clover 5 - Volume 5.cbz': 20},
    })
    (lib_path / 'Clover' / 'cover.jpg').write_bytes(b'x')
    trefle, clover = ids['Trefle'], ids['Clover']
    db.execute("UPDATE series SET tags = '[\"clamp\"]' WHERE id = ?", (clover,))
    db.execute('INSERT INTO missing_volume_monitor (series_id, enabled) VALUES (?, 1)', (clover,))
    db.execute("INSERT INTO missing_volume_downloads (title, volume_number, success) VALUES ('Clover', 6, 1)")
    db.commit()

    body = {'keep': trefle, 'series': [trefle, clover]}
    assert reader.post(url(library, 'merge'), body).status_code == 403
    assert admin.post(url(library, 'merge'), {**body, 'keep': 999999}).status_code == 400
    assert admin.post(url(library, 'merge'), {**body, 'series': [trefle]}).status_code == 400
    assert admin.post(url(library, 'merge'), {**body, 'series': [trefle, 999999]}).status_code == 400

    # The preview touches nothing and gives no server path
    response = admin.post(url(library, 'merge'), {**body, 'preview': True})
    actions = {a['file']['filename']: a['action'] for a in response.get_json()['actions']}
    assert actions == {'Clover T01 [Best].cbz': 'replace', 'Clover T02 [Other].cbz': 'set_aside',
                       'Clover T03.cbz': 'keep_both', 'Clover T04.cbz': 'move', 'Clover 5 - Volume 5.cbz': 'move'}
    assert str(lib_path) not in response.get_data(as_text=True)
    assert len(os.listdir(lib_path / 'Clover')) == 6

    result = merge(admin, library, trefle, [trefle, clover])
    assert result == {'moved': 4, 'set_aside': 2, 'merged': ['Clover'], 'errors': []}
    expected = ['Clover 5 - Volume 5.cbz', 'Clover T01 [Best].cbz', 'Clover T03.cbz', 'Clover T04.cbz',
                'Trefle T02 [Best].cbz', 'Trefle T03.cbz']
    assert sorted(os.listdir(lib_path / 'Trefle')) == expected
    assert not (lib_path / 'Clover').exists()
    old = import_dir / '_old_files'
    assert sorted(os.listdir(old)) == ['Clover', 'Clover T02 [Other].cbz', 'Trefle T01 [Other].cbz']
    assert os.listdir(old / 'Clover') == ['cover.jpg']

    assert db.execute('SELECT id, total_volumes, tags FROM series WHERE library_id = ?', (lib_id,)).fetchall() \
        == [(trefle, 5, '["clamp"]')]
    rows = db.execute('SELECT filename, filepath FROM volumes WHERE series_id = ?', (trefle,)).fetchall()
    assert sorted(r[0] for r in rows) == expected and all(os.path.isfile(r[1]) for r in rows)
    assert db.execute('SELECT 1 FROM missing_volume_monitor WHERE series_id = ?', (trefle,)).fetchone()
    assert db.execute("SELECT title FROM missing_volume_downloads WHERE volume_number = 6 "
                      "AND title IN ('Clover', 'Trefle')").fetchall() == [('Trefle',)]
    # A scan finds the same thing
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    assert db.execute('SELECT id, total_volumes FROM series WHERE library_id = ?', (lib_id,)).fetchall() == [(trefle, 5)]


def test_fusion_contenus_differents(admin, library, series, import_dir):
    """Other editions, chapters, unnumbered files: nothing is set aside"""
    ids = series({
        'Tough': {'Tough T01.cbz': 20, 'Tough T02.cbz': 20},
        'New Tough': {'New Tough T01.cbz': 20},
        'Dur': {'Dur Vol.02 Ch.0007.cbz': 20, 'Dur - Guide.cbz': 20, 'Dur - Artbook.cbz': 20},
    })
    plan = admin.post(url(library, 'merge'), {'keep': ids['Tough'], 'series': list(ids.values()),
                                              'preview': True}).get_json()
    actions = {a['file']['filename']: a['action'] for a in plan['actions']}
    assert actions == {'New Tough T01.cbz': 'keep_both', 'Dur Vol.02 Ch.0007.cbz': 'keep_both',
                       'Dur - Guide.cbz': 'move', 'Dur - Artbook.cbz': 'move'}


def test_fusion_fichier_abime(admin, library, db, series, import_dir):
    """The file in good condition wins, even against the preferred team"""
    lib_path = library[1]
    ids = series({'Alpha': {'Alpha T01 [Best].cbz': 20}, 'Beta': {'Beta T01 [Other].cbz': 20}})
    db.execute("INSERT INTO file_measurements (filepath, damaged_pages) VALUES (?, '[\"p003.jpg\"]')",
               (f'{lib_path}/Alpha/Alpha T01 [Best].cbz',))
    db.commit()
    merge(admin, library, ids['Alpha'], [ids['Alpha'], ids['Beta']])
    assert os.listdir(lib_path / 'Alpha') == ['Beta T01 [Other].cbz']
    assert os.listdir(import_dir / '_old_files') == ['Alpha T01 [Best].cbz']


def test_fusion_volumes_inconnus_et_dossier_absent(admin, library, db, series, import_dir):
    lib_path = library[1]
    ids = series({'Alpha': {'Alpha T01.cbz': 20}, 'Beta': {'Beta T02.cbz': 20}})
    # A volume added since the scan: the folder and the record stay
    make_cbz(f'{lib_path}/Beta/Bonus/Beta T09.cbz', 5)
    result = merge(admin, library, ids['Alpha'], list(ids.values()))
    assert result['moved'] == 1 and result['merged'] == [] and len(result['errors']) == 1
    assert os.path.isfile(lib_path / 'Beta' / 'Bonus' / 'Beta T09.cbz')
    assert db.execute('SELECT COUNT(*) FROM series WHERE id = ?', (ids['Beta'],)).fetchone()[0] == 1

    # Folder missing (disk not mounted): refused
    os.rename(lib_path / 'Beta', lib_path / 'Away')
    response = admin.post(url(library, 'merge'), {'keep': ids['Alpha'], 'series': list(ids.values())})
    assert response.status_code == 400


def test_fusion_echec_annule(admin, library, db, series, import_dir, monkeypatch):
    """A failed move leaves both files where they were"""
    import shutil
    lib_path = library[1]
    ids = series({'Alpha': {'Alpha T01.cbz': 20}, 'Beta': {'Beta T01 [Best].cbz': 20}})
    real = shutil.move

    def move(source, destination, *args):
        if destination.endswith('Alpha/Beta T01 [Best].cbz'):
            raise OSError('disk full')
        return real(source, destination, *args)
    monkeypatch.setattr(shutil, 'move', move)
    result = merge(admin, library, ids['Alpha'], list(ids.values()))
    assert result['moved'] == 0 and len(result['errors']) == 1
    assert os.listdir(lib_path / 'Alpha') == ['Alpha T01.cbz']
    assert os.listdir(lib_path / 'Beta') == ['Beta T01 [Best].cbz']
    marks = ','.join('?' * len(ids))
    assert db.execute(f'SELECT COUNT(*) FROM volumes WHERE series_id IN ({marks})',
                      tuple(ids.values())).fetchone()[0] == 2


def test_pas_des_doublons(admin, reader, library, db, series):
    ids = list(series({'Tough': {'Tough T01.cbz': 3}, 'New Tough': {'New Tough T01.cbz': 3}}).values())
    list_url = f'/api/library/{library[0]}/duplicate-series'
    assert reader.post(url(library, 'ignore'), {'series': ids}).status_code == 403
    assert admin.post(url(library, 'ignore'), {'series': [ids[0], 999999]}).status_code == 400
    assert not admin.get(list_url).get_json()['groups'][0]['ignored']
    assert admin.post(url(library, 'ignore'), {'series': ids}).get_json()['success']
    assert admin.get(list_url).get_json()['groups'][0]['ignored']

    # A series added to the group brings it back
    series({'Tough 3': {'Tough 3 T01.cbz': 3}})
    assert not admin.get(list_url).get_json()['groups'][0]['ignored']
    admin.delete(f"/api/series/{db.execute('SELECT MAX(id) FROM series').fetchone()[0]}?files=1")
    assert admin.get(list_url).get_json()['groups'][0]['ignored']
    admin.post(url(library, 'ignore'), {'series': ids, 'ignored': False})
    assert not admin.get(list_url).get_json()['groups'][0]['ignored']
