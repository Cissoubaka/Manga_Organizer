"""Import, undo, renaming, scan, transfer and file formats"""
import os
import shutil
import subprocess

import pytest

from conftest import make_cbz


def series_volumes(db, series_id, columns='volume_number, page_count'):
    return db.execute(f'SELECT {columns} FROM volumes WHERE series_id = ? ORDER BY volume_number, filename',
                      (series_id,)).fetchall()


@pytest.fixture
def imported(admin, library, tmp_path, db):
    """Series "Testseries" imported with 2 volumes: context dict"""
    lib_id, lib_path = library
    imp = tmp_path / 'import'
    make_cbz(f'{imp}/Testseries T01.cbz', 3)
    make_cbz(f'{imp}/sub/Testseries T02.cbz', 4)

    files = admin.post('/api/import/scan', {'path': str(imp)}).get_json()['files']
    assert len(files) == 2
    destination = {'library_id': lib_id, 'library_name': 'x', 'library_path': '/etc',
                   'series_title': 'Testseries', 'series_id': None, 'is_new_series': True}
    for f in files:
        f['destination'] = destination
        f['parsed'] = {'volume': 999, 'title': 'hack'}  # must be ignored by the server
    data = admin.post('/api/import/execute', {'files': files, 'import_path': str(imp)}).get_json()
    assert data['imported_count'] == 2, data

    rows = db.execute('SELECT id, path FROM series WHERE library_id = ?', (lib_id,)).fetchall()
    assert len(rows) == 1
    return {'lib_id': lib_id, 'lib_path': lib_path, 'imp': imp, 'series_id': rows[0][0],
            'series_path': rows[0][1], 'destination': destination}


def test_import(imported, db):
    # Library path on the server side (library_path sent by the client is ignored)
    assert imported['series_path'] == f"{imported['lib_path']}/Testseries"
    # Numbers recomputed on the server side, pages counted without the __MACOSX files
    assert series_volumes(db, imported['series_id']) == [(1, 3), (2, 4)]
    stats = db.execute('SELECT total_volumes, missing_volumes FROM series WHERE id = ?',
                       (imported['series_id'],)).fetchone()
    assert stats == (2, '[]')
    assert not os.path.exists(f"{imported['imp']}/sub")  # empty folder cleaned up


def test_remplacement_doublon_et_annulation(admin, imported, db):
    imp, series_id = imported['imp'], imported['series_id']
    existing = {'library_id': imported['lib_id'], 'series_id': series_id,
                'series_title': 'ignored', 'is_new_series': False}

    def import_file(name):
        return admin.post('/api/import/execute', {
            'files': [{'filepath': f'{imp}/{name}', 'destination': existing}],
            'import_path': str(imp)}).get_json()

    # Preferred team: replaces the old one (no tag), archived in _old_files
    assert admin.post('/api/import/config', {'preferred_teams': ['Good Team', ' good team ', '']}) \
        .get_json()['config']['preferred_teams'] == ['Good Team']
    make_cbz(f'{imp}/Testseries T01 [Good Team].cbz', 2)
    data = import_file('Testseries T01 [Good Team].cbz')
    assert data['replaced_count'] == 1
    assert os.path.exists(f'{imp}/_old_files/Testseries T01.cbz')

    # Bigger file from an unlisted team: set aside, the size does not count
    make_cbz(f'{imp}/Testseries T02 [Other].cbz', 9, junk=20)
    assert import_file('Testseries T02 [Other].cbz')['skipped_count'] == 1
    assert os.path.exists(f'{imp}/_doublons/Testseries T02 [Other].cbz')

    # Undo of the replacement
    response = admin.post(f"/api/import/history/{data['operation_id']}/undo")
    assert response.status_code == 200 and response.get_json()['success']
    assert os.path.exists(f"{imported['series_path']}/Testseries T01.cbz")
    assert os.path.exists(f'{imp}/Testseries T01 [Good Team].cbz')
    admin.post('/api/import/config', {'preferred_teams': []})
    assert [v[0] for v in series_volumes(db, series_id, 'filename')] == \
        ['Testseries T01.cbz', 'Testseries T02.cbz']


def test_import_refuse_les_chemins_dangereux(admin, imported):
    imp = imported['imp']
    evil = dict(imported['destination'], series_title='../evil')
    make_cbz(f'{imp}/Evil 01.cbz', 1)
    data = admin.post('/api/import/execute', {
        'files': [{'filepath': f'{imp}/Evil 01.cbz', 'destination': evil}],
        'import_path': str(imp)}).get_json()
    assert data['failed_count'] == 1 and os.path.exists(f'{imp}/Evil 01.cbz')

    data = admin.post('/api/import/execute', {
        'files': [{'filepath': '/etc/hostname', 'destination': imported['destination']}],
        'import_path': str(imp)}).get_json()
    assert data['failed_count'] == 1 and os.path.exists('/etc/hostname')


def test_renommage(admin, reader, imported):
    series_id = imported['series_id']
    pattern = '[T] - Tome [V].[E]'
    preview = admin.post(f'/api/series/{series_id}/rename/preview', {'pattern': pattern}).get_json()['preview']
    assert [p['new_name'] for p in preview] == ['Testseries - Tome 1.cbz', 'Testseries - Tome 2.cbz']

    results = admin.post(f'/api/series/{series_id}/rename/execute', {
        'pattern': pattern, 'files': [p['old_name'] for p in preview]}).get_json()['results']
    assert all(r['success'] for r in results)
    assert sorted(os.listdir(imported['series_path'])) == ['Testseries - Tome 1.cbz', 'Testseries - Tome 2.cbz']

    for bad_pattern in ('../[T]', 'same.[E]'):  # path, name collision
        preview = admin.post(f'/api/series/{series_id}/rename/preview', {'pattern': bad_pattern}).get_json()
        assert all(p.get('error') for p in preview['preview'])
    assert reader.post(f'/api/series/{series_id}/rename/execute', {'pattern': 'x [V].[E]'}).status_code == 403


def test_scan(admin, imported, db):
    response = admin.post(f"/api/scan/{imported['lib_id']}")
    assert response.status_code == 202
    assert not admin.wait_task().get('error')
    assert len(series_volumes(db, imported['series_id'])) == 2


def test_scan_bibliotheque_vide_ne_supprime_rien(admin, imported, db, tmp_path):
    # Disk not mounted: the library folder looks empty
    shutil.move(imported['series_path'], tmp_path / 'ailleurs')
    admin.post(f"/api/scan/{imported['lib_id']}")
    assert admin.wait_task().get('error')
    assert db.execute('SELECT COUNT(*) FROM series WHERE id = ?', (imported['series_id'],)).fetchone()[0] == 1


def test_transfert_et_suppression(admin, imported, db, tmp_path):
    target = tmp_path / 'libB'
    target.mkdir()
    lib_b = admin.post('/api/libraries', {'name': 'B', 'path': str(target)}).get_json()['id']
    series_id = imported['series_id']
    response = admin.post('/api/transfer/move', {'series_id': str(series_id),
                                                 'from_library_id': str(imported['lib_id']),
                                                 'to_library_id': lib_b})
    assert response.status_code == 200 and (target / 'Testseries').is_dir()
    paths = [p[0] for p in series_volumes(db, series_id, 'filepath')]
    assert all(p.startswith(f'{target}/Testseries/') for p in paths)

    for lib_id in (imported['lib_id'], lib_b):
        admin.delete(f'/api/libraries/{lib_id}')
    count = db.execute('SELECT COUNT(*) FROM series WHERE library_id IN (?, ?)',
                       (imported['lib_id'], lib_b)).fetchone()[0]
    assert count == 0  # series deleted in cascade


@pytest.mark.skipif(not shutil.which('7z'), reason='outil 7z absent')
def test_formats_7z(admin, library, tmp_path, db):
    lib_id, lib_path = library
    src = tmp_path / 'src'
    (src / 'chap1').mkdir(parents=True)
    (src / '__MACOSX').mkdir()
    for i in range(3):
        (src / 'chap1' / f'p{i}.jpg').write_bytes(b'x')
    (src / 'p4.png').write_bytes(b'x')
    (src / '__MACOSX' / '._p4.png').write_bytes(b'x')
    (src / 'info.txt').write_bytes(b'x')
    archive = tmp_path / 'archive.cb7'
    subprocess.run(['7z', 'a', '-bd', '-bso0', str(archive), '.'], cwd=src, check=True)

    # Scan: .cb7 detected with 4 pages (without __MACOSX or text)
    (lib_path / 'Ma Serie').mkdir()
    shutil.copy(archive, lib_path / 'Ma Serie' / 'Ma Serie - T01.cb7')
    admin.post(f'/api/scan/{lib_id}')
    assert not admin.wait_task().get('error')
    series_id = db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]
    assert series_volumes(db, series_id, 'volume_number, page_count, format') == [(1, 4, 'cb7')]

    # Import : .7z
    imp = tmp_path / 'imp'
    imp.mkdir()
    shutil.copy(archive, imp / 'Ma Serie - T02.7z')
    files = admin.post('/api/import/scan', {'path': str(imp)}).get_json()['files']
    for f in files:
        f['destination'] = {'library_id': lib_id, 'series_id': series_id,
                            'series_title': 'Ma Serie', 'is_new_series': False}
    data = admin.post('/api/import/execute', {'files': files, 'import_path': str(imp)}).get_json()
    assert data['imported_count'] == 1
    assert (2, 4, '7z') in series_volumes(db, series_id, 'volume_number, page_count, format')


def test_comptage_pages_pdf(tmp_path):
    from reportlab.pdfgen import canvas
    from blueprints.library.scanner import LibraryScanner
    pdf = tmp_path / 'test.pdf'
    page = canvas.Canvas(str(pdf))
    for _ in range(3):
        page.showPage()
    page.save()
    scanner = LibraryScanner.__new__(LibraryScanner)
    assert scanner.get_page_count(str(pdf), 'pdf') == 3
    assert scanner.get_page_count(str(tmp_path / 'absent.cb7'), 'cb7') == 0  # unreadable: 0, no error


def test_divers(admin, anon):
    assert admin.post('/api/import/cleanup', {'path': '/etc'}).status_code == 403
    assert admin.post('/api/import/config', {'auto_import_interval': 0}).status_code == 400
    pdf = admin.post('/audit/export/pdf', {'filters': {}})
    assert pdf.status_code == 200 and pdf.data[:4] == b'%PDF'
    assert admin.post('/audit/export/json', {'filters': {}}).get_json()['success']
    assert admin.get('/covers/doesnotexist.jpg').status_code == 404
    assert admin.get('/api/missing-monitor/config').status_code == 200
    html = admin.get('/').data.decode()
    # Shared sidebar menu (base.html); the Administration group is for admins only
    assert 'href="/transfer"' in html and '<span>Transfer</span>' in html
    assert 'href="/audit/dashboard"' in html


@pytest.mark.parametrize('status, body, ok', [
    (200, 'Ok.', True),                                                    # ancienne API
    (200, 'Fails.', False),
    (200, '{"success_count":1,"pending_count":0,"failure_count":0}', True),  # WebAPI 2.14+
    (202, '{"success_count":0,"pending_count":1,"failure_count":0}', True),  # pending magnet
    (200, '{"success_count":0,"pending_count":0,"failure_count":1}', False),
    (409, '', False),
    (403, 'Forbidden', False),
    (500, 'boom', False),
])
def test_reponse_ajout_qbittorrent(status, body, ok):
    import requests
    from blueprints.qbittorrent.routes import _interpret_add_response
    response = requests.Response()
    response.status_code = status
    response._content = body.encode()
    assert _interpret_add_response(response)[0] is ok


def test_renommer_une_serie(admin, reader, library, db):
    lib_id, lib_path = library
    (lib_path / 'Long Titre').mkdir()
    make_cbz(lib_path / 'Long Titre' / 'Long Titre - T01.cbz', 2)
    (lib_path / 'Autre').mkdir()
    make_cbz(lib_path / 'Autre' / 'Autre - T01.cbz', 2)
    make_cbz(lib_path / 'Racine - T01.cbz', 2)
    admin.post(f'/api/scan/{lib_id}')
    assert not admin.wait_task().get('error')
    ids = dict(db.execute('SELECT title, id FROM series WHERE library_id = ?', (lib_id,)).fetchall())
    series_id = ids['Long Titre']
    db.execute("INSERT INTO missing_volume_downloads (title, volume_number, success) VALUES ('Long Titre', 2, 1)")
    db.commit()

    assert reader.post(f'/api/series/{series_id}/title', {'title': 'Court'}).status_code == 403
    assert admin.post(f'/api/series/{series_id}/title', {'title': 'A/B'}).status_code == 400
    assert admin.post(f'/api/series/{series_id}/title', {'title': 'Autre'}).status_code == 409
    # A series made of files at the root of the library has no folder of its own
    assert admin.post(f"/api/series/{ids['Racine']}/title", {'title': 'Nouveau'}).status_code == 400

    response = admin.post(f'/api/series/{series_id}/title', {'title': '  The Brave   Wish Revenging '})
    assert response.get_json()['title'] == 'The Brave Wish Revenging'
    new_folder = lib_path / 'The Brave Wish Revenging'
    assert new_folder.is_dir() and not (lib_path / 'Long Titre').exists()
    assert db.execute('SELECT title, path FROM series WHERE id = ?', (series_id,)).fetchone() == \
        ('The Brave Wish Revenging', str(new_folder))
    assert db.execute('SELECT filepath FROM volumes WHERE series_id = ?', (series_id,)).fetchone()[0] == \
        str(new_folder / 'Long Titre - T01.cbz')
    assert db.execute("SELECT title FROM missing_volume_downloads WHERE volume_number = 2").fetchone()[0] == \
        'The Brave Wish Revenging'

    # A new scan keeps the same series, with its volume
    admin.post(f'/api/scan/{lib_id}')
    assert not admin.wait_task().get('error')
    rows = db.execute('SELECT id FROM series WHERE library_id = ? AND title = ?',
                      (lib_id, 'The Brave Wish Revenging')).fetchall()
    assert rows == [(series_id,)]
    assert db.execute('SELECT COUNT(*) FROM volumes WHERE series_id = ?', (series_id,)).fetchone()[0] == 1


def test_supprimer_une_serie(admin, reader, library, db):
    lib_id, lib_path = library
    for name in ('Garder', 'Effacer'):
        (lib_path / name).mkdir()
        make_cbz(lib_path / name / f'{name} - T01.cbz', 2)
    make_cbz(lib_path / 'Racine - T01.cbz', 2)
    make_cbz(lib_path / 'Voisine - T01.cbz', 2)
    admin.post(f'/api/scan/{lib_id}')
    assert not admin.wait_task().get('error')
    ids = dict(db.execute('SELECT title, id FROM series WHERE library_id = ?', (lib_id,)).fetchall())

    assert reader.delete(f"/api/series/{ids['Garder']}").status_code == 403
    assert admin.delete('/api/series/999999').status_code == 404

    # Sheet only: the files stay, and the series comes back at the next scan
    assert admin.delete(f"/api/series/{ids['Garder']}").get_json() == {'success': True, 'deleted_files': 0}
    assert (lib_path / 'Garder' / 'Garder - T01.cbz').is_file()
    assert not db.execute('SELECT 1 FROM series WHERE id = ?', (ids['Garder'],)).fetchone()
    assert not db.execute('SELECT 1 FROM volumes WHERE series_id = ?', (ids['Garder'],)).fetchone()

    # With the files: the folder goes
    assert admin.delete(f"/api/series/{ids['Effacer']}?files=1").get_json()['deleted_files'] == 1
    assert not (lib_path / 'Effacer').exists()

    # Series at the root of the library: only its own files, never the library
    assert admin.delete(f"/api/series/{ids['Racine']}?files=1").get_json()['deleted_files'] == 1
    assert not (lib_path / 'Racine - T01.cbz').exists() and (lib_path / 'Voisine - T01.cbz').is_file()

    admin.post(f'/api/scan/{lib_id}')
    assert not admin.wait_task().get('error')
    titles = {r[0] for r in db.execute('SELECT title FROM series WHERE library_id = ?', (lib_id,))}
    assert titles == {'Garder', 'Voisine'}


def test_remplacement_team_et_resolution(admin, imported, db):
    """Team and resolution looked at together, the resolution measured on the pages"""
    imp, series_id = imported['imp'], imported['series_id']
    existing = {'library_id': imported['lib_id'], 'series_id': series_id,
                'series_title': 'ignored', 'is_new_series': False}

    def import_file(name):
        return admin.post('/api/import/execute', {
            'files': [{'filepath': f'{imp}/{name}', 'destination': existing}],
            'import_path': str(imp)}).get_json()

    admin.post('/api/import/config', {'preferred_teams': ['Best']})
    try:
        # Nothing better: unlisted team, resolution unknown on the volume in place
        make_cbz(f'{imp}/Testseries T01 [Digital-1900px] [Other].cbz', 2)
        assert import_file('Testseries T01 [Digital-1900px] [Other].cbz')['skipped_count'] == 1

        # Preferred team, resolution not comparable: replaces
        make_cbz(f'{imp}/Testseries T02 [Best].cbz', 3, width=1200)
        assert import_file('Testseries T02 [Best].cbz')['replaced_count'] == 1

        # Higher resolution but a worse team: kept
        make_cbz(f'{imp}/Testseries T02 [Other].cbz', 3, width=1900)
        data = import_file('Testseries T02 [Other].cbz')
        assert data['skipped_count'] == 1, data

        # Same team, higher resolution: replaces
        make_cbz(f'{imp}/Testseries T02 HD [Best].cbz', 3, width=1900)
        assert import_file('Testseries T02 HD [Best].cbz')['replaced_count'] == 1

        # The tag of the name does not count, the pages do (1900 px measured)
        make_cbz(f'{imp}/Testseries T02 [Digital-2400px] [Best].cbz', 3, width=1900)
        assert import_file('Testseries T02 [Digital-2400px] [Best].cbz')['skipped_count'] == 1

        # The scan shows the measured resolution
        make_cbz(f'{imp}/Testseries T03 [Digital-2400px] [Best].cbz', 6, width=1500)
        files = admin.post('/api/import/scan', {'path': str(imp)}).get_json()['files']
        release = next(f['release'] for f in files if 'T03' in f['filename'])
        assert (release['resolution'], release['measured'], release['team']) == (1500, True, 'Best')
    finally:
        admin.post('/api/import/config', {'preferred_teams': []})


def test_auteurs_des_series(admin, library, db):
    """Authors for the search: MangaBaka first, else the file names"""
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Tomie/Tomie T01 (Ito).cbz', 2)
    make_cbz(f'{lib_path}/Capeta/Capeta T01 (Soda).cbz', 2)
    make_cbz(f'{lib_path}/Rien/Rien T01.cbz', 2)
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    db.execute("UPDATE series SET mangabaka_mangaka = 'Junji Itou' WHERE library_id = ? AND title = 'Tomie'", (lib_id,))
    db.commit()
    series = {s['title']: (s['authors'], s['author_aliases'])
              for s in admin.get(f'/api/library/{lib_id}/series').get_json()}
    assert series == {'Tomie': ('Junji Itou', ['Ito']), 'Capeta': ('Soda', []), 'Rien': ('', [])}


def test_noms_de_fichiers_sans_auteur():
    from blueprints.library.routes import _series_authors
    assert _series_authors(None, ['Les', 'Perfect Edition', 'Toriyama'])['authors'] == 'Toriyama'
    assert _series_authors('Akira Toriyama', ['Les'])['author_aliases'] == []


def test_champs_pour_retrouver_les_series(admin, library, db):
    """The list has every field a sheet links to"""
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Tomie/Tomie T01 (Ito).cbz', 2)
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    series_id = db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]
    assert admin.get(f'/api/series/{series_id}').get_json()['authors'] == 'Ito'  # no MangaBaka match yet
    db.execute('''UPDATE series SET mangabaka_mangaka = 'Junji Itou', mangabaka_themes = '["Demons"]',
                  mangabaka_editor = 'Asahi', mangabaka_year_start = 1987, mangabaka_has_anime = 1,
                  mangabaka_content_rating = 'suggestive', tags = '["lu"]' WHERE id = ?''', (series_id,))
    db.commit()
    assert admin.get(f'/api/series/{series_id}').get_json()['authors'] == 'Junji Itou'
    series = admin.get(f'/api/library/{lib_id}/series').get_json()[0]
    assert (series['mangabaka_themes'], series['mangabaka_editor'], series['mangabaka_year_start'],
            series['mangabaka_has_anime'], series['mangabaka_content_rating'], series['tags']) \
        == (['Demons'], 'Asahi', 1987, True, 'suggestive', ['lu'])
