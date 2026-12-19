"""Release tags of file names and the choice between two copies of a volume"""
import pytest

from conftest import make_cbz
from blueprints.library.release_tags import (
    parse_release, resolution_from_tag, measure_resolution, compare_releases, clean_team_list,
    release_info)
from blueprints.library.scanner import LibraryScanner


@pytest.mark.parametrize('filename, resolution, team', [
    ('Tough INT03 (Tetsuya Saruwatari) (2026) [Manga FR] [Digital-1900px] [NRC ALLIANCE].cbz',
     1900, 'NRC ALLIANCE'),
    ('One Piece T105 [Digital-1920] [Team X].cbz', 1920, 'Team X'),
    ('Berserk Tome 01 (Miura) [1600].cbr', 1600, None),
    ('[Team Z] Gantz - 02 [FR].cbz', None, 'Team Z'),
    ('Naruto Vol.12 FR.cbz', None, None),
    ('Akira T01 [1440x2048] [Scan-FR].cbz', 1440, None),
])
def test_parse_release(filename, resolution, team):
    info = parse_release(filename)
    assert (info['resolution'], info['team']) == (resolution, team)


def test_resolution_from_tag():
    assert resolution_from_tag('HD-1600') == 1600
    assert resolution_from_tag('1200') == 1200
    assert resolution_from_tag('2020') is None  # a year
    assert resolution_from_tag('320p') is None  # a page count
    assert resolution_from_tag('WebRip - 2921p') == 2921
    assert resolution_from_tag('NRC ALLIANCE') is None
    assert resolution_from_tag('12') is None


def test_parse_filename_ignores_tags():
    info = LibraryScanner.parse_filename(
        'Tough INT03 (Tetsuya Saruwatari) (2026) [Manga FR] [Digital-1900px] [NRC ALLIANCE].cbz')
    assert (info['title'], info['volume'], info['year'], info['resolution']) == \
        ('Tough', 3, 2026, 'Digital-1900px')
    info = LibraryScanner.parse_filename('One Piece T105 [Digital-1920] [Team X].cbz')
    assert (info['title'], info['volume'], info['year']) == ('One Piece', 105, None)


def test_measure_resolution(tmp_path):
    make_cbz(f'{tmp_path}/a.cbz', 8, width=1400)
    assert measure_resolution(f'{tmp_path}/a.cbz') == 1400
    make_cbz(f'{tmp_path}/b.cbz', 2)  # fake pages
    assert measure_resolution(f'{tmp_path}/b.cbz') is None
    assert measure_resolution(f'{tmp_path}/missing.cbz') is None


def test_measure_first_five_images(tmp_path):
    """Page width, median of the first 5 images (natural order): a cover of another
    size does not count, a double page counts for half its width"""
    import io, zipfile
    from PIL import Image

    def png(width, height=None):
        buffer = io.BytesIO()
        Image.new('L', (width, height or width * 3 // 2)).save(buffer, 'PNG')
        return buffer.getvalue()

    with zipfile.ZipFile(f'{tmp_path}/c.cbz', 'w') as archive:
        archive.writestr('p1.png', png(3000))  # cover
        archive.writestr('p2.png', png(3200, 2400))  # double page: 1600 px pages
        for i in range(3, 6):
            archive.writestr(f'p{i}.png', png(1600))
        for i in range(6, 12):  # after the 5th image (p10, p11 sort after p9)
            archive.writestr(f'p{i}.png', png(800))
    assert measure_resolution(f'{tmp_path}/c.cbz') == 1600


def test_release_info_prefers_measure(tmp_path):
    make_cbz(f'{tmp_path}/X T01 [Digital-2400px] [Team].cbz', 3, width=1200)
    info = release_info(f'{tmp_path}/X T01 [Digital-2400px] [Team].cbz')
    assert (info['resolution'], info['measured'], info['tag_resolution']) == (1200, True, 2400)
    make_cbz(f'{tmp_path}/X T02 [Digital-2400px].cbz', 3)  # unreadable pages: the tag
    assert release_info(f'{tmp_path}/X T02 [Digital-2400px].cbz')['resolution'] == 2400


def test_compare_releases(app):
    teams = ['NRC ALLIANCE', 'Team X']
    with app.test_request_context():
        # Better on one criterion, equal on the other: replaces
        assert compare_releases({'resolution': 1900, 'team': 'Team X'},
                                {'resolution': 1400, 'team': 'team x'}, teams)[0]
        assert compare_releases({'resolution': 1900, 'team': 'nrc  alliance'},
                                {'resolution': 1920, 'team': 'Team X'}, teams)[0]
        assert compare_releases({'team': 'Team X'}, {'team': 'Someone'}, teams)[0]
        assert compare_releases({'resolution': 1900}, {'resolution': 1400}, teams)[0]
        # Better on both
        assert compare_releases({'resolution': 1900, 'team': 'NRC ALLIANCE'},
                                {'resolution': 1400, 'team': 'Team X'}, teams)[0]
        # Better on one, worse on the other: kept
        replace, reason = compare_releases({'resolution': 2400, 'team': 'Team X'},
                                           {'resolution': 1400, 'team': 'NRC ALLIANCE'}, teams)
        assert not replace and '2400' in reason
        assert not compare_releases({'resolution': 1200, 'team': 'NRC ALLIANCE'},
                                    {'resolution': 1900, 'team': 'Team X'}, teams)[0]
        # Worse or equal: kept
        assert not compare_releases({'resolution': 1400}, {'resolution': 1900}, teams)[0]
        assert not compare_releases({'team': 'Someone'}, {'team': 'Team X'}, teams)[0]
        assert not compare_releases({'team': 'A'}, {'team': 'B'}, teams)[0]
        assert not compare_releases({}, {}, teams)[0]


def test_clean_team_list():
    assert clean_team_list('A\n  b  \n\na\nB') == ['A', 'b']


@pytest.mark.parametrize('filename, resolution, team', [
    ('Tokyo Ghoul - Zakki (Ishida) (2016) [Digital-1920] [Manga FR] (PRiNTER-PapriKa+).cbz',
     1920, 'PRiNTER-PapriKa+'),
    ("L'attaque des Titans T21 (Hajime ISAYAMA) [eBook officiel 1920].cbz", 1920, None),
    ('XXX Holic T02 [Digital 1920+].cbz', 1920, None),
    ('Rash (Hojo) (2024) [Digital-1920u] [Manga FR] (PapriKa+).cbz', 1920, 'PapriKa+'),
    ('Artbook (ARAKAWA) [Scan SP-1152] [Manga FR].cbz', 1152, None),
    ('Akira T03 [PapriKa-Digital-1920].cbz', 1920, 'PapriKa'),
    ('Akira T04 [096p] [2019].cbz', None, None),
    ('Golden kamui 01 (Noda).cbz', None, None),
])
def test_parse_release_real_names(filename, resolution, team):
    info = parse_release(filename)
    assert (info['resolution'], info['team']) == (resolution, team)


@pytest.mark.parametrize('tag, kind', [
    ('Digital-1920u', 'digital'), ('eBook officiel 1920', 'digital'), ('eBooks Officiels', 'digital'),
    ('PapriKa-Digital-1920', 'digital'), ('Scan SP-1152', 'scan-sp'), ('Scans papier DP', 'scan-dp'),
    ('Scan DP-870 N&B', 'scan-dp'), ('Scantrad', 'scan'), ('Sushi scans', 'scan'), ('Scan papier', 'scan'),
    ('Manga FR', None), ('NRC ALLIANCE', None), ('Spice', None),
])
def test_release_type(tag, kind):
    from blueprints.library.release_tags import release_type
    assert release_type(tag) == kind


def test_summarize_series():
    from blueprints.library.release_tags import summarize_series
    summary = summarize_series([
        ('A T01 [Digital-1920] (PapriKa+).cbz', None),
        ('A T02 [Digital-1920] (paprika+).cbz', 1880),
        ('A T03 [Scan DP-780] [Team B].cbz', 780),
        ('A T04.cbz', None),
    ])
    assert summary == {'teams': ['PapriKa+', 'Team B'], 'types': ['digital', 'scan-dp'],
                       'width_min': 780, 'width_max': 1920}
    assert summarize_series([]) == {'teams': [], 'types': [], 'width_min': None, 'width_max': None}
