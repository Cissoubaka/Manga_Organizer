"""Import, annulation, renommage, scan, transfert et formats de fichiers"""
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
    """Série « Testseries » importée avec 2 volumes : dict de contexte"""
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
        f['parsed'] = {'volume': 999, 'title': 'hack'}  # doit être ignoré par le serveur
    data = admin.post('/api/import/execute', {'files': files, 'import_path': str(imp)}).get_json()
    assert data['imported_count'] == 2, data

    rows = db.execute('SELECT id, path FROM series WHERE library_id = ?', (lib_id,)).fetchall()
    assert len(rows) == 1
    return {'lib_id': lib_id, 'lib_path': lib_path, 'imp': imp, 'series_id': rows[0][0],
            'series_path': rows[0][1], 'destination': destination}


def test_import(imported, db):
    # Chemin de la bibliothèque côté serveur (library_path envoyé par le client ignoré)
    assert imported['series_path'] == f"{imported['lib_path']}/Testseries"
    # Numéros recalculés côté serveur, pages comptées sans les fichiers __MACOSX
    assert series_volumes(db, imported['series_id']) == [(1, 3), (2, 4)]
    stats = db.execute('SELECT total_volumes, missing_volumes FROM series WHERE id = ?',
                       (imported['series_id'],)).fetchone()
    assert stats == (2, '[]')
    assert not os.path.exists(f"{imported['imp']}/sub")  # dossier vide nettoyé


def test_remplacement_doublon_et_annulation(admin, imported, db):
    imp, series_id = imported['imp'], imported['series_id']
    existing = {'library_id': imported['lib_id'], 'series_id': series_id,
                'series_title': 'ignored', 'is_new_series': False}

    def import_file(name):
        return admin.post('/api/import/execute', {
            'files': [{'filepath': f'{imp}/{name}', 'destination': existing}],
            'import_path': str(imp)}).get_json()

    # Fichier plus gros : remplace l'ancien, archivé dans _old_files
    make_cbz(f'{imp}/Testseries T01 HQ.cbz', 5, junk=5)
    data = import_file('Testseries T01 HQ.cbz')
    assert data['replaced_count'] == 1
    assert os.path.exists(f'{imp}/_old_files/Testseries T01.cbz')

    # Doublon plus petit : mis de côté
    make_cbz(f'{imp}/Testseries T02 small.cbz', 1)
    assert import_file('Testseries T02 small.cbz')['skipped_count'] == 1

    # Annulation du remplacement
    response = admin.post(f"/api/import/history/{data['operation_id']}/undo")
    assert response.status_code == 200 and response.get_json()['success']
    assert os.path.exists(f"{imported['series_path']}/Testseries T01.cbz")
    assert os.path.exists(f'{imp}/Testseries T01 HQ.cbz')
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

    for bad_pattern in ('../[T]', 'same.[E]'):  # chemin, collision de noms
        preview = admin.post(f'/api/series/{series_id}/rename/preview', {'pattern': bad_pattern}).get_json()
        assert all(p.get('error') for p in preview['preview'])
    assert reader.post(f'/api/series/{series_id}/rename/execute', {'pattern': 'x [V].[E]'}).status_code == 403


def test_scan(admin, imported, db):
    response = admin.post(f"/api/scan/{imported['lib_id']}")
    assert response.status_code == 202
    assert not admin.wait_task().get('error')
    assert len(series_volumes(db, imported['series_id'])) == 2


def test_scan_bibliotheque_vide_ne_supprime_rien(admin, imported, db, tmp_path):
    # Disque non monté : le dossier de la bibliothèque apparaît vide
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
    assert count == 0  # séries supprimées en cascade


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

    # Scan : .cb7 détecté avec 4 pages (sans __MACOSX ni texte)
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
    assert scanner.get_page_count(str(tmp_path / 'absent.cb7'), 'cb7') == 0  # illisible : 0, pas d'erreur


def test_divers(admin, anon):
    assert admin.post('/api/import/cleanup', {'path': '/etc'}).status_code == 403
    assert admin.post('/api/import/config', {'auto_import_interval': 0}).status_code == 400
    pdf = admin.post('/audit/export/pdf', {'filters': {}})
    assert pdf.status_code == 200 and pdf.data[:4] == b'%PDF'
    assert admin.post('/audit/export/json', {'filters': {}}).get_json()['success']
    assert admin.get('/covers/doesnotexist.jpg').status_code == 404
    assert admin.get('/api/missing-monitor/config').status_code == 200
    html = admin.get('/').data.decode()
    # Menu latéral commun (base.html) ; le groupe Administration est réservé aux admins
    assert 'href="/transfer"' in html and '<span>Transfert</span>' in html
    assert 'href="/audit/dashboard"' in html


@pytest.mark.parametrize('status, body, ok', [
    (200, 'Ok.', True),                                                    # ancienne API
    (200, 'Fails.', False),
    (200, '{"success_count":1,"pending_count":0,"failure_count":0}', True),  # WebAPI 2.14+
    (202, '{"success_count":0,"pending_count":1,"failure_count":0}', True),  # magnet en attente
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
