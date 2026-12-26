"""Deep scan: page width of every file of the libraries"""
import os

from conftest import make_cbz


def series_id_of(db, lib_id):
    return db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]


def test_deep_scan(admin, reader, library, db):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Deepseries/Deepseries T01.cbz', 6, width=1500)
    make_cbz(f'{lib_path}/Deepseries/Deepseries T02.cbz', 6, width=900)
    make_cbz(f'{lib_path}/Deepseries/Deepseries T03.cbz', 2)  # unreadable pages
    assert admin.post(f'/api/scan/{lib_id}').status_code == 202
    admin.wait_task()

    # Settings: between 1 and 100 images, admin only
    assert reader.get('/api/deep-scan/config').status_code == 403
    assert admin.post('/api/deep-scan/config', {'measure_pages': 0}).status_code == 400
    assert admin.post('/api/deep-scan/config', {'measure_pages': 'x'}).status_code == 400
    assert admin.post('/api/deep-scan/config', {'measure_pages': 3}).get_json()['measure_pages'] == 3

    try:
        assert admin.post('/api/deep-scan/start', {'library_id': lib_id}).status_code == 202
        state = admin.wait_task()
        assert state['name'] == 'deep_scan' and not state['error'], state
        assert state['result'] == {'total': 3, 'measured': 2, 'already': 0, 'unreadable': 1,
                                   'damaged': 0, 'skipped': 0, 'missing': 0, 'cancelled': False}

        # Results window: counts by format and the unreadable file with its reason
        report = admin.get(f'/api/deep-scan/report?library_id={lib_id}').get_json()
        assert report['formats'] == [{'format': 'cbz', 'files': 3, 'measured': 2, 'unreadable': 1,
                                      'damaged': 0, 'not_measurable': 0, 'pending': 0}]
        assert report['totals'] == {'unreadable': 1, 'damaged': 0, 'not_measurable': 0, 'pending': 0}
        assert report['unreadable'][0]['filename'] == 'Deepseries T03.cbz'
        assert report['unreadable'][0]['error']
        assert reader.get('/api/deep-scan/report').status_code == 403

        stats = next(lib for lib in admin.get('/api/deep-scan/stats').get_json()['libraries']
                     if lib['id'] == lib_id)
        assert (stats['files'], stats['measured'], stats['under_1000'], stats['from_1500']) == (3, 2, 1, 1)

        # The series sheet shows the width; it survives a new scan of the library
        assert admin.post(f'/api/scan/{lib_id}').status_code == 202
        admin.wait_task()
        details = admin.get(f'/api/series/{series_id_of(db, lib_id)}').get_json()
        widths = {v['volume_number']: v['page_width'] for v in details['volumes']}
        assert widths == {1: 1500, 2: 900, 3: None}
        assert details['release'] == {'teams': [], 'types': [], 'width_min': 900, 'width_max': 1500}
        listed = admin.get(f'/api/library/{lib_id}/series').get_json()
        assert listed[0]['release']['width_max'] == 1500

        # Second run: unchanged files are not opened again
        admin.post('/api/deep-scan/start', {})
        assert admin.wait_task()['result']['already'] >= 3

        # A modified file is measured again
        make_cbz(f'{lib_path}/Deepseries/Deepseries T02.cbz', 6, width=1200)
        os.utime(f'{lib_path}/Deepseries/Deepseries T02.cbz', (1, 1))
        admin.post('/api/deep-scan/start', {'library_id': lib_id})
        result = admin.wait_task()['result']
        assert (result['measured'], result['already']) == (1, 2)

        # force: everything again
        admin.post('/api/deep-scan/start', {'library_id': lib_id, 'force': True})
        assert admin.wait_task()['result']['measured'] == 2
    finally:
        admin.post('/api/deep-scan/config', {'measure_pages': 5})

    assert admin.post('/api/deep-scan/start', {'library_id': 999999}).status_code == 404
    assert admin.post('/api/deep-scan/cancel').status_code == 409


def test_deep_scan_cancel(app, tmp_path):
    """The task stops at the next file once a stop is asked"""
    import tasks
    from blueprints.library import deep_scan

    calls = []

    def fake_measure(filepath, file_format=None, pages=5):
        calls.append(filepath)
        tasks.request_cancel('deep_scan')
        return 1000, None, []

    original = deep_scan.measure_resolution_detailed
    deep_scan.measure_resolution_detailed = fake_measure
    try:
        for i in range(3):
            make_cbz(f'{tmp_path}/c{i}.cbz', 1)
        db_path = app.config['DATABASE']
        import database
        conn = database.connect(db_path)
        conn.execute("INSERT INTO libraries (name, path) VALUES ('Cancel lib', ?)", (str(tmp_path),))
        lib_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        conn.execute("INSERT INTO series (library_id, title, path) VALUES (?, 'C', ?)", (lib_id, str(tmp_path)))
        series_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]
        for i in range(3):
            conn.execute("INSERT INTO volumes (series_id, volume_number, filepath, format) VALUES (?, ?, ?, 'cbz')",
                         (series_id, i, f'{tmp_path}/c{i}.cbz'))
        conn.commit()
        conn.close()
        with tasks.exclusive('deep_scan', 'test'):
            result = deep_scan.run_deep_scan(db_path, lib_id, 5)
        assert result['cancelled'] and len(calls) == 1
    finally:
        deep_scan.measure_resolution_detailed = original
        conn = database.connect(app.config['DATABASE'])
        conn.execute('DELETE FROM libraries WHERE id = ?', (lib_id,))
        conn.commit()
        conn.close()


def test_report_pending_and_not_measurable(admin, library):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Pdfseries/Pdfseries T01.cbz', 3, width=1200)
    os.makedirs(f'{lib_path}/Pdfseries', exist_ok=True)
    with open(f'{lib_path}/Pdfseries/Pdfseries T02.pdf', 'wb') as f:
        f.write(b'%PDF-1.4\n%%EOF\n')
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    report = admin.get(f'/api/deep-scan/report?library_id={lib_id}').get_json()
    assert report['totals'] == {'unreadable': 0, 'damaged': 0, 'not_measurable': 1, 'pending': 1}
    assert report['not_measurable'][0]['format'] == 'pdf'
    assert report['pending'][0]['filename'] == 'Pdfseries T01.cbz'


def make_damaged_cbz(path, width=1200):
    """CBZ whose 2nd page is an HTML error page saved as .jpg"""
    import io, zipfile
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('L', (width, width * 3 // 2)).save(buffer, 'PNG')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('01.png', buffer.getvalue())
        archive.writestr('02.jpg', b'<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML 2.0//EN">')
        for i in range(3, 8):
            archive.writestr(f'{i:02}.png', buffer.getvalue())


def test_pages_abimees(admin, library, db):
    """Measured on the readable pages; the damaged ones are listed"""
    from blueprints.library.release_tags import measure_resolution_detailed
    lib_id, lib_path = library
    make_damaged_cbz(f'{lib_path}/Damaged/Damaged T01.cbz')
    width, error, damaged = measure_resolution_detailed(f'{lib_path}/Damaged/Damaged T01.cbz', pages=5)
    assert (width, error, damaged) == (1200, None, ['02.jpg'])

    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    admin.post('/api/deep-scan/start', {'library_id': lib_id})
    assert admin.wait_task()['result']['damaged'] == 1

    report = admin.get(f'/api/deep-scan/report?library_id={lib_id}').get_json()
    assert report['totals']['damaged'] == 1
    entry = report['damaged'][0]
    assert (entry['damaged_pages'], entry['volume_number'], entry['library_id']) == (['02.jpg'], 1, lib_id)

    series_id = db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]
    volume = admin.get(f'/api/series/{series_id}').get_json()['volumes'][0]
    assert (volume['page_width'], volume['damaged_pages'], volume['unreadable']) == (1200, ['02.jpg'], False)


def test_illisible_avant_040_remesure(admin, library, db):
    """A file marked unreadable by an older version (no list of damaged
    pages) is measured again on its readable pages"""
    lib_id, lib_path = library
    path = f'{lib_path}/Oldbad/Oldbad T01.cbz'
    make_damaged_cbz(path)
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    admin.post('/api/deep-scan/start', {'library_id': lib_id})
    admin.wait_task()
    # As written before 0.4.0: an error, no width, no list
    db.execute("UPDATE file_measurements SET page_width = NULL, error = 'cannot identify image file', "
               "damaged_pages = NULL WHERE filepath = ?", (path,))
    db.commit()

    admin.post('/api/deep-scan/start', {'library_id': lib_id})
    result = admin.wait_task()['result']
    assert (result['measured'], result['damaged'], result['unreadable']) == (1, 1, 0)
    row = db.execute('SELECT page_width, error, damaged_pages FROM file_measurements WHERE filepath = ?',
                     (path,)).fetchone()
    assert row == (1200, None, '["02.jpg"]')

    # Measured again only once
    admin.post('/api/deep-scan/start', {'library_id': lib_id})
    assert admin.wait_task()['result']['already'] == 1


def test_scan_approfondi_d_une_serie(admin, reader, library, db):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Onlyme/Onlyme T01.cbz', 6, width=1500)
    make_cbz(f'{lib_path}/Onlyme/Onlyme T02.cbz', 6, width=1500)
    make_cbz(f'{lib_path}/Notme/Notme T01.cbz', 6, width=1500)
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    series_id = db.execute("SELECT id FROM series WHERE title = 'Onlyme'").fetchone()[0]

    assert reader.post('/api/deep-scan/start', {'series_id': series_id}).status_code == 403
    assert admin.post('/api/deep-scan/start', {'series_id': 999999}).status_code == 404

    assert admin.post('/api/deep-scan/start', {'series_id': series_id}).status_code == 202
    state = admin.wait_task()
    assert state['context']['series_id'] == series_id and state['context']['library_id'] is None
    assert (state['result']['total'], state['result']['measured']) == (2, 2)
    measured = {row[0] for row in db.execute('SELECT filepath FROM file_measurements')}
    assert f'{lib_path}/Notme/Notme T01.cbz' not in measured

    # The files of the series are measured again, even unchanged
    admin.post('/api/deep-scan/start', {'series_id': series_id})
    assert admin.wait_task()['result']['measured'] == 2
