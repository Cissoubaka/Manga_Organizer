"""Quality of the library: volumes to improve (cutoff) and duplicates"""
import os

import pytest

from conftest import make_cbz


@pytest.fixture
def cutoff_settings(admin, tmp_path):
    """Restores the import settings touched by these tests"""
    import_dir = tmp_path / 'import'
    import_dir.mkdir()
    yield import_dir
    admin.post('/api/import/config', {'preferred_teams': [], 'upgrade_min_width': 0,
                                      'upgrade_preferred_team': False, 'import_path': ''})


def scan(admin, lib_id, deep=True):
    assert admin.post(f'/api/scan/{lib_id}').status_code == 202
    admin.wait_task()
    if deep:
        assert admin.post('/api/deep-scan/start', {'library_id': lib_id}).status_code == 202
        admin.wait_task()


def test_raisons_du_seuil():
    from blueprints.library.quality import load_cutoff, upgrade_reasons, file_quality
    assert load_cutoff({'upgrade_min_width': 0, 'upgrade_preferred_team': False}) is None
    # A preferred team is required only when the list is not empty
    assert load_cutoff({'upgrade_preferred_team': True, 'preferred_teams': []}) is None
    cutoff = load_cutoff({'upgrade_min_width': '1400', 'upgrade_preferred_team': True,
                          'preferred_teams': ['NRC ALLIANCE']})
    assert cutoff == {'min_width': 1400, 'preferred_team': True, 'teams': ['NRC ALLIANCE']}

    good = file_quality('Tough T03 [Digital-1900px] [NRC ALLIANCE].cbz', 1900)
    assert upgrade_reasons(good, cutoff) == []
    small = file_quality('Tough T03 [NRC ALLIANCE].cbz', 1200)
    assert len(upgrade_reasons(small, cutoff)) == 1
    other = file_quality('Tough T03 [Other].cbz', 1200)
    assert len(upgrade_reasons(other, cutoff)) == 2
    # Resolution unknown (PDF, not measured, no tag): not flagged for it
    assert upgrade_reasons(file_quality('Tough T03 [NRC ALLIANCE].pdf', None), cutoff) == []
    # The width of the tag is used when the file was not measured
    assert upgrade_reasons(file_quality('Tough T03 [Digital-1000px] [NRC ALLIANCE].cbz', None), cutoff)


def test_meilleure_version():
    from blueprints.library.quality import is_upgrade
    current = {'team': 'Other', 'resolution': 1200}
    assert is_upgrade({'team': 'Best', 'resolution': None}, current, ['Best'])
    assert is_upgrade({'team': None, 'resolution': 1920}, {'team': None, 'resolution': 1200}, [])
    assert not is_upgrade({'team': 'Other', 'resolution': None}, current, ['Best'])
    assert not is_upgrade({'team': 'Best', 'resolution': 900}, current, ['Best'])


def test_volumes_a_ameliorer(admin, library, db, cutoff_settings):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Upseries/Upseries T01 [Best].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Upseries/Upseries T02 [Other].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Upseries/Upseries T03 [Best].cbz', 3, width=1000)
    scan(admin, lib_id)

    series = admin.get(f'/api/library/{lib_id}/series').get_json()[0]
    assert series['upgrade_count'] == 0  # no cutoff yet

    assert admin.post('/api/import/config', {'upgrade_min_width': -5}).status_code == 400
    assert admin.post('/api/import/config', {'preferred_teams': ['Best'], 'upgrade_min_width': 1400,
                                             'upgrade_preferred_team': True}).get_json()['success']
    series = admin.get(f'/api/library/{lib_id}/series').get_json()[0]
    assert series['upgrade_count'] == 2
    details = admin.get(f"/api/series/{series['id']}").get_json()
    flagged = {v['volume_number']: bool(v['upgrade']) for v in details['volumes']}
    assert flagged == {1: False, 2: True, 3: True}


def test_recherche_de_meilleures_versions(app, admin, library, db, cutoff_settings, monkeypatch):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Monup/Monup T01 [Other].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Monup/Monup T02 [Best].cbz', 3, width=1800)
    scan(admin, lib_id)
    admin.post('/api/import/config', {'preferred_teams': ['Best'], 'upgrade_preferred_team': True})
    series_id = db.execute("SELECT id FROM series WHERE title = 'Monup'").fetchone()[0]
    db.execute('INSERT INTO missing_volume_monitor (series_id, enabled, search_sources, auto_download_enabled) '
               "VALUES (?, 1, '[\"prowlarr\"]', 1)", (series_id,))
    db.commit()

    from blueprints.missing_monitor.scheduler import MonitorManager
    from blueprints.missing_monitor.searcher import MissingVolumeSearcher
    from blueprints.missing_monitor.downloader import MissingVolumeDownloader
    searched, sent = [], []

    def fake_search(self, title, volume_num, sources=None):
        searched.append((title, volume_num))
        if title != 'Monup':
            return []
        return [{'title': f'Monup T{volume_num:02d} [Other]', 'link': 'magnet:?a', 'volume_match': True,
                 'quality': {'team': 'Other', 'resolution': None}},
                {'title': f'Monup T{volume_num:02d} [Best]', 'link': 'magnet:?b', 'volume_match': True,
                 'quality': {'team': 'Best', 'resolution': None}}]

    monkeypatch.setattr(MissingVolumeSearcher, 'search_for_volume', fake_search)
    monkeypatch.setattr(MissingVolumeDownloader, 'was_recently_sent', lambda self, title, vol: False)
    monkeypatch.setattr(MissingVolumeDownloader, 'send_torrent_download',
                        lambda self, link, title, vol: sent.append((link, title, vol)) or (True, 'ok'))
    try:
        with app.app_context():
            stats = MonitorManager().run_missing_volume_check(download_enabled=True, upgrade_enabled=True)
        # Only volume 1 is below the cutoff; the result of the preferred team is sent
        assert ('Monup', 1) in searched and ('Monup', 2) not in searched
        assert stats['upgrades_searched'] >= 1 and stats['upgrades_found'] >= 1
        assert ('magnet:?b', 'Monup', 1) in sent

        # Disabled: no search for better copies
        searched.clear()
        with app.app_context():
            MonitorManager().run_missing_volume_check(download_enabled=False, upgrade_enabled=False)
        assert ('Monup', 1) not in searched
    finally:
        db.execute('DELETE FROM missing_volume_monitor WHERE series_id = ?', (series_id,))
        db.commit()


def test_doublons(admin, reader, library, db, cutoff_settings):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Dupseries/Dupseries T01 [Other].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Dupseries/Dupseries T01 [Best].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Dupseries/Dupseries T02 [A].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Dupseries/Dupseries T02 [B].cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Dupseries/Dupseries T03.cbz', 3, width=1800)
    scan(admin, lib_id)
    admin.post('/api/import/config', {'preferred_teams': ['Best']})

    groups = reader.get(f'/api/library/{lib_id}/duplicates').get_json()['groups']
    assert [g['volume_number'] for g in groups] == [1, 2]
    first, second = groups
    assert first['decided'] and next(f for f in first['files'] if f['keep'])['filename'] == 'Dupseries T01 [Best].cbz'
    assert not second['decided']  # no copy better: undecided
    assert 'filepath' not in first['files'][0]

    keep = next(f['id'] for f in first['files'] if f['keep'])
    # Readers cannot remove; an import folder is needed
    assert reader.post(f'/api/library/{lib_id}/duplicates/resolve', {'keep': [keep]}).status_code == 403
    assert admin.post(f'/api/library/{lib_id}/duplicates/resolve', {'keep': [keep]}).status_code == 400
    admin.post('/api/import/config', {'import_path': str(cutoff_settings)})
    assert admin.post(f'/api/library/{lib_id}/duplicates/resolve', {'keep': [999999]}).status_code == 404
    assert admin.post(f'/api/library/{lib_id}/duplicates/resolve', {'keep': 'x'}).status_code == 400

    result = admin.post(f'/api/library/{lib_id}/duplicates/resolve', {'keep': [keep]}).get_json()
    assert result['success'] and result['moved'] == 1
    assert os.path.exists(cutoff_settings / '_old_files' / 'Dupseries T01 [Other].cbz')
    assert not os.path.exists(f'{lib_path}/Dupseries/Dupseries T01 [Other].cbz')
    assert os.path.exists(f'{lib_path}/Dupseries/Dupseries T01 [Best].cbz')

    groups = admin.get(f'/api/library/{lib_id}/duplicates').get_json()['groups']
    assert [g['volume_number'] for g in groups] == [2]
    series = admin.get(f'/api/library/{lib_id}/series').get_json()[0]
    assert series['total_volumes'] == 3


def test_signature_des_noms():
    from blueprints.library.quality import name_signature as sig
    assert sig('Capeta v01 (2023) (Digital) (danke-repack).cbz') == sig('Capeta - T01.cbz')
    assert sig('Hellsing INT01 (Kohta Hirano) (2025) [Digital-1607px].cbz') == sig('Hellsing - T01.cbz')
    assert sig('Le retour du Roi-Démon T01.cbz') == sig('Le retour du Roi-Démon T01.pdf')
    # Chapters, spin-offs, half volumes and variants are other contents
    assert sig('Vol.01 Ch.0003 (fr) [Team].cbz') != sig('Vol.01 Ch.0005 (fr) [Team].cbz')
    assert sig('Bakuman T01.cbz') != sig('Bakuman - Character Guide T01.cbz')
    assert sig('NeuN T06.cbz') != sig('NeuN T06.5.cbz')
    assert sig('Love & Lies T12.cbz') != sig('Love & Lies T12b.cbz')
    assert sig('Jojo - Part 01 - Phantom Blood T02.cbz') != sig('Jojo - Part 01 - Phantom Blood T03.cbz')
    assert sig('484  Le plan de Mister Long (1).cbz') != sig('006  Yakumo Fuji (1).cbz')


def test_chapitres_pas_des_doublons(admin, library, db, cutoff_settings):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Chapseries/Chapseries Vol.01 Ch.0001.cbz', 3, width=1800)
    make_cbz(f'{lib_path}/Chapseries/Chapseries Vol.01 Ch.0002.cbz', 3, width=1800)
    scan(admin, lib_id, deep=False)
    numbers = [v[0] for v in db.execute('SELECT v.volume_number FROM volumes v JOIN series s ON s.id = v.series_id '
                                         'WHERE s.library_id = ?', (lib_id,))]
    assert numbers == [1, 1]  # same volume number for both chapters
    assert admin.get(f'/api/library/{lib_id}/duplicates').get_json()['groups'] == []


def test_series_en_double(admin, reader, library, db):
    lib_id, lib_path = library
    for name, volumes in {'Trefle': (1, 2), 'Clover.Edition.X': (2, 3), 'Capetan': (1,), 'Capétan (Soda)': (1,),
                          'Homonyme': (1,), 'Homonyme (Autre)': (1,), 'Unique': (1,)}.items():
        for volume in volumes:
            make_cbz(f'{lib_path}/{name}/{name} T{volume:02}.cbz', 2)
    scan(admin, lib_id, deep=False)
    # Same MangaBaka series / one of the two matched / same title but different works
    for name, mangabaka_id in {'Trefle': 990001, 'Clover.Edition.X': 990001, 'Capetan': 990002,
                               'Homonyme': 990003, 'Homonyme (Autre)': 990004}.items():
        db.execute('UPDATE series SET mangabaka_id = ? WHERE library_id = ? AND title = ?',
                   (mangabaka_id, lib_id, name))
    # Second record of the same folder: not a duplicate
    db.execute('INSERT INTO series (library_id, title, path, mangabaka_id) '
               "SELECT library_id, title, path, 990005 FROM series WHERE library_id = ? AND title = 'Unique'", (lib_id,))
    db.commit()

    data = reader.get(f'/api/library/{lib_id}/duplicate-series').get_json()
    assert [{s['title'] for s in g['series']} for g in data['groups']] == [
        {'Capetan', 'Capétan (Soda)'}, {'Trefle', 'Clover.Edition.X'}]
    by_title, by_id = data['groups']
    assert by_id['same_mangabaka'] and not by_title['same_mangabaka']
    assert by_id['common_volumes'] == 1
    assert {s['title']: s['volumes'] for s in by_id['series']} == {'Trefle': '1-2', 'Clover.Edition.X': '2-3'}
    assert data['unmatched'] == 2  # Capétan (Soda), Unique
    assert 'path' not in by_id['series'][0]
    assert reader.get('/api/library/999999/duplicate-series').status_code == 404


def test_series_en_double_autre_bibliotheque(admin, library, db, tmp_path):
    lib_id, lib_path = library
    other_path = tmp_path / 'other'
    other_path.mkdir()
    other_id = admin.post('/api/libraries', {'name': f'Autre {tmp_path.name}', 'path': str(other_path)}).get_json()['id']
    make_cbz(f'{lib_path}/Leviatan/Leviatan T01.cbz', 2)
    make_cbz(f'{other_path}/Léviatan/Léviatan T02.cbz', 2)
    scan(admin, lib_id, deep=False)
    scan(admin, other_id, deep=False)
    for library_id in (lib_id, other_id):
        groups = admin.get(f'/api/library/{library_id}/duplicate-series').get_json()['groups']
        assert len(groups) == 1 and groups[0]['common_volumes'] == 0
        assert {s['library_id'] for s in groups[0]['series']} == {lib_id, other_id}


def test_scan_retire_les_fiches_en_double(admin, library, db):
    """Several records with one title: the scan used to remove only one"""
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Present/Present T01.cbz', 2)
    scan(admin, lib_id, deep=False)
    first = db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]
    for title in ('Present', 'Present', 'Absent', 'Absent', 'Absent'):
        db.execute('INSERT INTO series (library_id, title, path) VALUES (?, ?, ?)',
                   (lib_id, title, f'{lib_path}/{title}'))
    db.commit()
    scan(admin, lib_id, deep=False)
    assert db.execute('SELECT id, title FROM series WHERE library_id = ?', (lib_id,)).fetchall() == [(first, 'Present')]
