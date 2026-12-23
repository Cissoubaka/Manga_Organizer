"""Relevance and order of the Prowlarr results (no network call)"""
from blueprints.prowlarr.client import CLOSE_RELEVANCE, format_results, relevance_score


def test_pertinence_d_un_titre():
    query = 'The Brave Wish Revenging'
    assert relevance_score(query, 'The.Brave.Wish.Revenging.T01.FRENCH.CBZ') == 100
    assert relevance_score(query, '[Manga] The Brave Wish Revenging - Tome 3') == 90
    assert relevance_score(query, 'Revenging Brave Wish The') == CLOSE_RELEVANCE
    # Sharing a word or two is not enough to be close
    assert 0 < relevance_score(query, 'The Brave Hero Returns T05') < CLOSE_RELEVANCE
    assert relevance_score(query, 'Naruto T01') == 0
    # Accents, glued words and release-name separators
    assert relevance_score('Élan', 'Elan.Vital.T02') == 100
    assert relevance_score('Black Clover', 'BlackClover T37') >= CLOSE_RELEVANCE


def test_resultats_tries_par_pertinence_puis_seeders():
    items = [{'title': 'The Brave Hero T01', 'seeders': 500},
             {'title': 'Naruto T01', 'seeders': 900},
             {'title': 'The Brave Wish Revenging T02', 'seeders': 1},
             {'title': 'The Brave Wish Revenging T01', 'seeders': 10}]
    results = format_results('The Brave Wish Revenging', items)
    assert [r['title'] for r in results] == ['The Brave Wish Revenging T01', 'The Brave Wish Revenging T02',
                                             'The Brave Hero T01']
    assert results[0]['relevance'] == 100 and results[2]['relevance'] < CLOSE_RELEVANCE


def test_qualite_lue_dans_le_titre(admin, app):
    """Team, type and resolution of each result; rank of the preferred team"""
    admin.post('/api/import/config', {'preferred_teams': ['NRC ALLIANCE', 'PapriKa+']})
    try:
        with app.test_request_context():
            results = format_results('Tough', [
                {'title': 'Tough INT03 (Saruwatari) [Manga FR] [Digital-1900px] [NRC ALLIANCE]', 'seeders': 1},
                {'title': 'Tough.T03.FRENCH.CBZ.eBook-PapriKa+', 'seeders': 9},
                {'title': 'Tough T03 [Scan DP-1600]', 'seeders': 3},
            ])
        quality = {r['title'][:12]: r['quality'] for r in results}
        assert quality['Tough INT03 '] == {'team': 'NRC ALLIANCE', 'type': 'digital',
                                           'resolution': 1900, 'team_rank': 0}
        assert quality['Tough.T03.FR'] == {'team': 'PapriKa+', 'type': 'digital',
                                           'resolution': None, 'team_rank': 1}
        assert quality['Tough T03 [S'] == {'team': None, 'type': 'scan-dp',
                                           'resolution': 1600, 'team_rank': None}
    finally:
        admin.post('/api/import/config', {'preferred_teams': []})


def test_surveillance_prefere_les_teams():
    from blueprints.missing_monitor.searcher import MissingVolumeSearcher
    ranked = MissingVolumeSearcher()._deduplicate_and_rank([
        {'link': 'a', 'volume_match': True, 'seeders': 9, 'quality': {'team_rank': None}},
        {'link': 'b', 'volume_match': True, 'seeders': 2, 'quality': {'team_rank': 1}},
        {'link': 'c', 'volume_match': True, 'seeders': 0, 'quality': {'team_rank': 0}},  # nobody shares it
        {'link': 'd', 'volume_match': False, 'seeders': 5, 'quality': {'team_rank': 0}},
    ])
    assert [r['link'] for r in ranked] == ['b', 'a', 'c', 'd']
