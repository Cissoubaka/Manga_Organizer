"""ComicInfo.xml written into the CBZ files"""
import os
import zipfile

from conftest import make_cbz
from blueprints.library import comicinfo


def test_merge_garde_les_autres_champs():
    existing = b'''<?xml version="1.0"?>
<ComicInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Series>Old</Series><Translator>Someone</Translator><Number>9</Number>
</ComicInfo>'''
    xml = comicinfo.merge_xml(existing, {'Series': 'Tough', 'Number': '3', 'Writer': 'Saruwatari'})
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml)
    fields = {child.tag: child.text for child in root}
    assert fields == {'Series': 'Tough', 'Number': '3', 'Writer': 'Saruwatari', 'Translator': 'Someone'}
    # Schema order
    assert [child.tag for child in root] == ['Series', 'Number', 'Writer', 'Translator']
    # Unreadable XML: replaced
    assert b'<Series>Tough</Series>' in comicinfo.merge_xml(b'<not xml', {'Series': 'Tough'})


def test_ecriture_dans_un_cbz(tmp_path):
    path = f'{tmp_path}/Tough T03 [NRC ALLIANCE].cbz'
    make_cbz(path, 4, width=800)
    with zipfile.ZipFile(path) as archive:
        pages_before = {name: archive.read(name) for name in archive.namelist()}

    base = comicinfo.series_fields(('Tough', 'Tetsuya Saruwatari', 'Akita Shoten',
                                    '["Action", "Arts martiaux"]', '["Fighting"]', 'manga',
                                    'suggestive', 39, 'https://mangabaka.org/manga/12', 12), 'fr')
    fields = comicinfo.volume_fields(base, (os.path.basename(path), 3, 2026, 4, None))
    assert comicinfo.write_comicinfo(path, fields) == 'written'
    assert comicinfo.write_comicinfo(path, fields) == 'unchanged'

    info = comicinfo.read_comicinfo(path)
    assert info['Series'] == 'Tough' and info['Number'] == '3' and info['Count'] == '39'
    assert info['Genre'] == 'Action, Arts martiaux' and info['Tags'] == 'Fighting'
    assert info['Manga'] == 'YesAndRightToLeft' and info['LanguageISO'] == 'fr'
    assert info['ScanInformation'] == 'NRC ALLIANCE' and info['PageCount'] == '4'
    assert 'AgeRating' not in info
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        for name, data in pages_before.items():
            assert archive.read(name) == data
        assert archive.namelist().count('ComicInfo.xml') == 1
    assert not [f for f in os.listdir(tmp_path) if f.startswith('.comicinfo-')]


def test_tache_comicinfo(admin, reader, library, db):
    lib_id, lib_path = library
    make_cbz(f'{lib_path}/Infoseries/Infoseries T01.cbz', 3, width=900)
    make_cbz(f'{lib_path}/Infoseries/Infoseries T02.cbz', 3, width=900)
    with open(f'{lib_path}/Infoseries/Infoseries T03.cbr', 'wb') as f:
        f.write(b'Rar!')
    admin.post(f'/api/scan/{lib_id}')
    admin.wait_task()
    series_id = db.execute('SELECT id FROM series WHERE library_id = ?', (lib_id,)).fetchone()[0]

    assert reader.post('/api/comicinfo/start', {'series_id': series_id}).status_code == 403
    assert admin.post('/api/comicinfo/config', {'language': 'pas une langue'}).status_code == 400
    assert admin.post('/api/comicinfo/config', {'language': 'FR'}).get_json()['language'] == 'fr'
    try:
        assert admin.post('/api/comicinfo/start', {'series_id': series_id}).status_code == 202
        result = admin.wait_task()['result']
        assert (result['written'], result['skipped'], result['failed']) == (2, 1, 0)
        info = comicinfo.read_comicinfo(f'{lib_path}/Infoseries/Infoseries T02.cbz')
        assert (info['Series'], info['Number'], info['LanguageISO']) == ('Infoseries', '2', 'fr')
        # File size kept up to date in the database
        size = db.execute('SELECT file_size FROM volumes WHERE filename = ?', ('Infoseries T02.cbz',)).fetchone()[0]
        assert size == os.path.getsize(f'{lib_path}/Infoseries/Infoseries T02.cbz')

        admin.post('/api/comicinfo/start', {'library_id': lib_id})
        assert admin.wait_task()['result']['unchanged'] == 2
    finally:
        admin.post('/api/comicinfo/config', {'language': ''})
    assert admin.post('/api/comicinfo/start', {'series_id': 999999}).status_code == 404
    assert admin.post('/api/comicinfo/cancel').status_code == 409
