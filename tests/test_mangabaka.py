"""MangaBaka: title matching, enrichment, linking by URL
and update of the ongoing series (simulated API, no network call)"""
import pytest

from conftest import mb_series


# ------------------------------------------------------------- titres
@pytest.mark.parametrize('title, expected', [
    ('Ranma - Édition originale', ['Ranma - Édition originale', 'Ranma']),
    ('Monster - Intégrale Deluxe', ['Monster - Intégrale Deluxe', 'Monster']),
    ('Shaman King - Star Edition', ['Shaman King - Star Edition', 'Shaman King']),
    ('Whistle! VO', ['Whistle! VO', 'Whistle!']),
    ('Sky-High Survival (Miura-Oba)', ['Sky-High Survival (Miura-Oba)', 'Sky-High Survival']),
    # "Final Edition" is a sequel, not an edition mention
    ('Saint Seiya Final Edition', ['Saint Seiya Final Edition', 'Saint Seiya Final']),
    # Variant too short once simplified: ignored
    ('And (&)', ['And (&)']),
])
def test_variantes_de_titre(title, expected):
    from blueprints.mangabaka.client import title_variants
    assert title_variants(title) == expected


@pytest.mark.parametrize('a, b', [
    ('Code Breaker', 'CØDE:BREAKER'),
    ('Spy X Family', 'SPY×FAMILY'),
    ('Enfants de la Mer (Les)', 'Les Enfants de la mer'),
    ('Kusakabe & moi', 'Kusakabe et moi'),
    ('Lone Wolf & Cub', 'Lone Wolf and Cub'),
    ('Prince Of Tennis', 'The Prince of Tennis'),
    ('Tokkô', 'Tokko'),
])
def test_titres_equivalents(a, b):
    from blueprints.mangabaka.client import _simplify
    assert _simplify(a) == _simplify(b)


@pytest.mark.parametrize('wanted, title, expected', [
    ('Kaguya-sama', 'Kaguya-sama: Love is War', True),
    ('Crows Zero II', 'Crows Zero II: Suzuran × Housen', True),
    ('Bokkô - Stratège', 'Stratège', True),
    ("Le Cauchemar d'Innsmouth", "Les Chefs-d'œuvre de Lovecraft - Le Cauchemar d'Innsmouth", True),
    ('Shine - Smile Down the Runway', 'Shine', False),            # trop court
    ('Secret Desire Stories', 'Secret Desire Stories 2', False),  # suite
    ('Dragon Ball', 'Dragon Ball Z', False),                      # another work
    ('Fairy Tail - La Grande Aventure de Happy', 'Fairy Tail', False),  # spin-off
    ('Naruto - Sasuke Retsuden', 'Naruto', False),
])
def test_titre_qui_en_prolonge_un_autre(wanted, title, expected):
    from blueprints.mangabaka.client import _extends, _words
    assert _extends(_words(wanted), _words(title)) is expected


# ------------------------------------------------------------- search
def best(fake, title, results, exact=True, **by_query):
    from blueprints.mangabaka.client import MangaBakaClient
    fake.search_results = {title: results, **by_query}
    match = MangaBakaClient().search_best_match(title, exact=exact)
    return match and match['title']


def test_titre_identique_au_caractere_pres_prefere(fake_mangabaka):
    results = [mb_series(1, 'Bâtard', 'Bastard', type='manhwa'), mb_series(2, 'Bastard!!')]
    assert best(fake_mangabaka, 'Bastard !!', results) == 'Bastard!!'


def test_manga_prefere_au_roman(fake_mangabaka):
    results = [mb_series(1, 'Overlord', type='novel'), mb_series(2, 'Overlord')]
    assert best(fake_mangabaka, 'Overlord', results) == 'Overlord'
    assert fake_mangabaka.searches == ['Overlord']


def test_serie_principale_preferee_a_son_prototype(fake_mangabaka):
    # Both carry the title "Black Clover"; only the main series has volumes
    results = [mb_series(1, 'Black Clover (Pre-Serialization)', 'Black Clover', status='Terminé'),
               mb_series(2, 'Noir clover', 'Black Clover', status='Terminé', total_volumes=38)]
    assert best(fake_mangabaka, 'Black Clover', results) == 'Noir clover'


@pytest.mark.parametrize('title, result', [
    ('Code Breaker', 'CØDE:BREAKER'),
    ('Kasane - La voleuse de visage', 'Kasane - La Voleuse de visages'),  # quasi identique
    ('Complement Affectif', 'Complément affectif (French)'),              # parenthesis on the MangaBaka side
    ('Crows Zero II', 'Crows Zero II: Suzuran × Housen'),                 # extended title
])
def test_correspondances_trouvees(fake_mangabaka, title, result):
    assert best(fake_mangabaka, title, [mb_series(1, result)]) == result


@pytest.mark.parametrize('title, result', [
    ('And (&)', '○ and ×'),
    ('Fairy Tail - La Grande Aventure de Happy', 'Fairy Tail'),
    ('Secret Desire Stories', 'Secret Desire Stories 2'),
    ('Ils étaient dix', 'Dix petits nègres'),
])
def test_mauvaises_correspondances_refusees(fake_mangabaka, title, result):
    assert best(fake_mangabaka, title, [mb_series(1, result)]) is None
    # Manual search (exact=False): first result, the user checks
    assert best(fake_mangabaka, title, [mb_series(1, result)], exact=False) == result


def test_variante_sans_mention_edition(fake_mangabaka):
    match = best(fake_mangabaka, 'Monster - Intégrale Deluxe', [], Monster=[mb_series(1, 'Monster')])
    assert match == 'Monster'
    assert fake_mangabaka.searches == ['Monster - Intégrale Deluxe', 'Monster']


# ------------------------------------------------------------- enrichissement
@pytest.fixture
def add_series(db, library):
    lib_id, _ = library

    def add(title, **columns):
        names = ['library_id', 'title', 'path', *columns]
        db.execute(f"INSERT INTO series ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})",
                   (lib_id, title, f'/x/{title}', *columns.values()))
        db.commit()
        return db.execute('SELECT max(id) FROM series').fetchone()[0]
    return add


def column(db, series_id, name):
    return db.execute(f'SELECT {name} FROM series WHERE id = ?', (series_id,)).fetchone()[0]


def test_series_introuvables_memorisees(admin, library, add_series, db, fake_mangabaka):
    lib_id, _ = library
    fake_mangabaka.search_results = {'Trouvee': [mb_series(10, 'Trouvee')]}
    found = add_series('Trouvee')
    missing = add_series('Introuvable')

    response = admin.post(f'/api/library/{lib_id}/enrich')
    assert response.status_code == 202
    result = admin.wait_task()['result']
    assert result['enriched_count'] == 1 and result['not_found'] == ['Introuvable']
    assert column(db, found, 'mangabaka_id') == 10
    assert column(db, missing, 'mangabaka_not_found_at')
    listed = {s['title']: s for s in admin.get(f'/api/library/{lib_id}/series').get_json()}
    assert listed['Introuvable']['mangabaka_not_found'] is True

    # Next pass: the series not found is not searched again
    data = admin.post(f'/api/library/{lib_id}/enrich').get_json()
    assert not data.get('started') and data['skipped_not_found'] == 1

    # ... unless requested
    assert admin.post(f'/api/library/{lib_id}/enrich', {'retry_not_found': True}).status_code == 202
    admin.wait_task()

    # ... or after 30 days
    db.execute("UPDATE series SET mangabaka_not_found_at = datetime('now', '-31 days') WHERE id = ?", (missing,))
    db.commit()
    assert admin.post(f'/api/library/{lib_id}/enrich').status_code == 202
    admin.wait_task()


def test_association_par_lien(admin, add_series, db, fake_mangabaka):
    fake_mangabaka.series_by_id[37791] = mb_series(37791, "Midori's Perch")
    series_id = add_series('Our Green Birdcage', mangabaka_not_found_at='2026-01-01 00:00:00')

    for value in ('https://mangabaka.org/manga/37791/Midori-s-Perch', '37791'):
        response = admin.post(f'/api/mangabaka/enrich/{series_id}', {'search_by': 'url', 'value': value})
        assert response.status_code == 200, response.get_json()
    assert column(db, series_id, 'mangabaka_id') == 37791
    assert column(db, series_id, 'mangabaka_not_found_at') is None

    invalid = admin.post(f'/api/mangabaka/enrich/{series_id}', {'search_by': 'url', 'value': "n'importe quoi"})
    assert invalid.status_code == 400 and 'Invalid' in invalid.get_json()['error']
    unknown = admin.post(f'/api/mangabaka/enrich/{series_id}', {'search_by': 'url', 'value': '999999'})
    assert unknown.status_code == 404


def test_mise_a_jour_des_series_en_cours(admin, add_series, db, fake_mangabaka):
    fake_mangabaka.series_by_id[377] = mb_series(377, 'One Piece', status='En cours', total_volumes=116)
    fake_mangabaka.series_by_id[5] = mb_series(5, 'Fini', status='Terminé', total_volumes=10)
    old = add_series('One Piece', mangabaka_id=377, mangabaka_status='streaming', mangabaka_total_volumes=1,
                     mangabaka_updated_at='2000-01-01 00:00:00')
    add_series('Terminée', mangabaka_id=5, mangabaka_status='Terminé', mangabaka_updated_at='2000-01-01 00:00:00',
               mangabaka_details_at='2000-01-01 00:00:00')
    add_series('Récente', mangabaka_id=377, mangabaka_status='En cours',
               mangabaka_updated_at=db.execute("SELECT datetime('now', '-1 days')").fetchone()[0],
               mangabaka_details_at='2000-01-01 00:00:00')

    # Only the ongoing series with old info is concerned
    assert admin.get('/api/mangabaka/refresh').get_json()['pending'] == 1
    assert admin.post('/api/mangabaka/refresh').status_code == 202
    result = admin.wait_task()['result']
    assert result['refreshed_count'] == 1
    assert result['changes'] == [{'title': 'One Piece', 'status': ['streaming', 'En cours'],
                                  'total_volumes': [1, 116]}]
    assert (column(db, old, 'mangabaka_status'), column(db, old, 'mangabaka_total_volumes')) == ('En cours', 116)
    assert admin.get('/api/mangabaka/refresh').get_json()['pending'] == 0


def test_mise_a_jour_refusee_si_une_tache_tourne(admin):
    import tasks
    with tasks.exclusive('scan', 'Scan de test'):
        assert admin.post('/api/mangabaka/refresh').status_code == 409


def test_mise_a_jour_planifiee_chaque_nuit(app):
    from blueprints.mangabaka.scheduler import refresh_scheduler
    assert refresh_scheduler.scheduler.get_job('mangabaka_refresh') is not None


# ------------------------------------------------- genres, audience, themes
def raw_tag(id, path, weight='core', is_genre=False, spoiler=False, rating='safe', parent=None, count=100):
    return {'id': id, 'name': path.split(' > ')[-1], 'name_path': path, 'weight': weight,
            'is_genre': is_genre, 'is_spoiler': spoiler, 'content_rating': rating,
            'parent_id': parent, 'series_count': count}


def test_genres_public_et_themes_extraits():
    from blueprints.mangabaka.client import normalize_series
    raw = {
        'id': 1915, 'titles': [{'title': 'Black Clover', 'language': 'en'}], 'type': 'manga',
        'status': 'completed', 'final_volume': '38', 'rating': 77.2, 'content_rating': 'suggestive',
        'anime': {'exists': True},
        'tags': [
            raw_tag(36, 'Settings > Fantasy', 'defining', is_genre=True),
            raw_tag(39, 'Themes > Action', 'defining', is_genre=True),
            raw_tag(5, 'Themes > Tragedy', 'recurrent', is_genre=True),
            raw_tag(37, 'Themes > Adventure', 'defining', is_genre=True),
            raw_tag(38, 'Audience Demographics > Male Oriented > Shounen'),
            raw_tag(100, 'World Building > Magic'),
            raw_tag(101, 'World Building > Magic > Black/Dark Magic', parent=100),
            raw_tag(102, 'Themes > Kinship > Orphans'),
            raw_tag(103, 'Narrative Tropes > Reincarnation', spoiler=True),          # spoiler
            raw_tag(104, 'Character Types > Male Protagonist'),                       # not a theme branch
            raw_tag(105, 'Themes > Violence', 'recurrent'),                           # minor
            raw_tag(106, 'Sexual Content > Nudity', rating='erotica'),                # explicit
        ],
    }
    info = normalize_series(raw)
    assert info['details_loaded']
    assert info['genres'] == ['Fantasy', 'Action', 'Aventure', 'Tragédie']   # French labels, by weight
    assert info['demographic'] == 'Shōnen'
    assert info['themes'] == ['Orphans', 'Black/Dark Magic']                  # "Magic" replaced by its child
    assert (info['rating'], info['has_anime'], info['content_rating']) == (77, True, 'suggestive')

    # Search results have no tags: nothing to save yet
    assert not normalize_series({**raw, 'tags': None})['details_loaded']


def test_libelles_de_genre_traduits():
    import json
    from blueprints.mangabaka.client import GENRE_LABELS
    en = json.load(open('translations/en.json', encoding='utf-8'))
    assert [label for label in GENRE_LABELS.values() if label not in en] == []


def test_enrichissement_charge_la_fiche_complete(admin, add_series, db, fake_mangabaka):
    full = mb_series(1915, 'Black Clover', status='Terminé', total_volumes=38)
    full.update(genres=['Fantasy', 'Action'], demographic='Shōnen', themes=['Orphans'],
                type='manga', rating=77, has_anime=True, content_rating='suggestive')
    fake_mangabaka.series_by_id[1915] = full
    found = mb_series(1915, 'Black Clover', status='Terminé', total_volumes=38)
    found['details_loaded'] = False          # like a search result
    fake_mangabaka.search_results['Black Clover'] = [found]

    series_id = add_series('Black Clover')
    response = admin.post(f'/api/mangabaka/enrich/{series_id}',
                          {'search_by': 'title', 'value': 'Black Clover'})
    assert response.get_json()['success'], response.get_json()

    mb = admin.get(f'/api/series/{series_id}').get_json()['mangabaka']
    assert mb['genres'] == ['Fantasy', 'Action'] and mb['demographic'] == 'Shōnen'
    assert (mb['themes'], mb['rating'], mb['has_anime'], mb['type']) == (['Orphans'], 77, True, 'manga')
    assert column(db, series_id, 'mangabaka_details_at') is not None

    library_id = db.execute('SELECT library_id FROM series WHERE id = ?', (series_id,)).fetchone()[0]
    listed = next(s for s in admin.get(f'/api/library/{library_id}/series').get_json() if s['id'] == series_id)
    assert (listed['mangabaka_genres'], listed['mangabaka_demographic']) == (['Fantasy', 'Action'], 'Shōnen')


def test_rattrapage_des_series_deja_enrichies(admin, add_series, db, fake_mangabaka):
    full = mb_series(8, 'Ancienne', status='Terminé', total_volumes=10)
    full.update(genres=['Drame'], demographic='Seinen')
    fake_mangabaka.series_by_id[8] = full
    old = add_series('Ancienne', mangabaka_id=8, mangabaka_status='Terminé',
                     mangabaka_updated_at=db.execute("SELECT datetime('now')").fetchone()[0])

    # Finished and recently updated, but without genres: included in the update
    assert admin.get('/api/mangabaka/refresh').get_json()['pending'] == 1
    assert admin.post('/api/mangabaka/refresh').status_code == 202
    admin.wait_task()
    assert column(db, old, 'mangabaka_demographic') == 'Seinen'
    assert admin.get('/api/mangabaka/refresh').get_json()['pending'] == 0


def test_nom_propose_pour_une_nouvelle_serie(admin, fake_mangabaka):
    """The title typed (e.g. of the French edition) names the new series when
    it is one of its titles; the titles in another script are not offered"""
    series = mb_series(534, 'The Strongest Hero Who Longs for Revenge', 'The Brave Wish Revenging',
                       '復讐を希う最強勇者', 'the brave wish revenging')
    fake_mangabaka.search_results['the brave  wish revenging'] = [series]
    fake_mangabaka.search_results['revenge hero'] = [series]

    result = admin.get('/api/mangabaka/search?q=the+brave++wish+revenging').get_json()['results'][0]
    assert result['name'] == 'The Brave Wish Revenging'
    assert result['titles'] == ['The Strongest Hero Who Longs for Revenge', 'The Brave Wish Revenging']
    assert 'all_titles' not in result

    result = admin.get('/api/mangabaka/search?q=revenge+hero').get_json()['results'][0]
    assert result['name'] == 'The Strongest Hero Who Longs for Revenge'
