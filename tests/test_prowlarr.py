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
