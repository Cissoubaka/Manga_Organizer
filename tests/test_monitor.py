"""Surveillance des volumes manquants : quels volumes sont recherchés"""
import json

from blueprints.missing_monitor.detector import volumes_to_search


def test_volumes_to_search():
    # Trous seulement : total MangaBaka inconnu
    assert volumes_to_search('[2, 4]', 5, None) == [2, 4]
    # Série vide : tous les volumes annoncés par MangaBaka
    assert volumes_to_search('[]', 0, 6) == [1, 2, 3, 4, 5, 6]
    # Trous + volumes après le dernier possédé
    assert volumes_to_search([3], 5, 8) == [3, 6, 7, 8]
    # Série complète
    assert volumes_to_search([], 6, 6) == []
    # One-shot possédé : rien à chercher
    assert volumes_to_search([], 1, 3, is_oneshot=True) == []


def test_detecteur_serie_vide_et_incomplete(app, admin, library, db):
    lib_id, lib_path = library

    def add_series(title, owned, mb_total):
        cur = db.execute(
            'INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, '
            'mangabaka_total_volumes) VALUES (?, ?, ?, ?, ?, ?)',
            (lib_id, title, f'{lib_path}/{title}', len(owned), '[]', mb_total))
        series_id = cur.lastrowid
        for n in owned:
            db.execute('INSERT INTO volumes (series_id, volume_number, filename, filepath) '
                       'VALUES (?, ?, ?, ?)', (series_id, n, f'{title} T{n}.cbz',
                                               f'{lib_path}/{title}/{title} T{n}.cbz'))
        db.execute('INSERT INTO missing_volume_monitor (series_id, enabled, search_sources, '
                   'auto_download_enabled) VALUES (?, 1, ?, 0)',
                   (series_id, json.dumps(['prowlarr'])))
        db.commit()
        return series_id

    empty_id = add_series('Monitor Vide', [], 3)
    partial_id = add_series('Monitor Partielle', [1, 2], 4)
    complete_id = add_series('Monitor Complete', [1, 2], 2)

    from blueprints.missing_monitor.detector import MissingVolumeDetector
    with app.app_context():
        monitored = {s['series_id']: s['missing_volumes']
                     for s in MissingVolumeDetector().get_monitored_series()}
    assert monitored[empty_id] == [1, 2, 3]
    assert monitored[partial_id] == [3, 4]
    assert complete_id not in monitored

    # La page Surveillance affiche la même liste
    rows = admin.get(f'/api/missing-monitor/libraries/{lib_id}/series').get_json()['series']
    shown = {s['id']: s['missing_volumes'] for s in rows}
    assert shown[empty_id] == [1, 2, 3]
    assert shown[partial_id] == [3, 4]


def test_correspondance_volume_et_serie():
    from blueprints.missing_monitor.searcher import matches_volume
    assert matches_volume('Raw.Hero.T01.Akira.HIRAMOTO.FR.[CBZ]-PapriKa', 1, 'RaW Hero')
    assert matches_volume('[Team] Goblin Slayer - Tome 10 (2023) [FR]', 10, 'Goblin Slayer')
    assert not matches_volume('Goblin Slayer Year One T10 FR CBZ', 10, 'Goblin Slayer')
    assert not matches_volume('Raw.Hero.T02.FR.CBZ', 1, 'RaW Hero')
    assert not matches_volume('Raw.Hero.T01-T06.FR.CBZ', 1, 'RaW Hero')
    assert matches_volume('Pokémon.Noir.et.Blanc.T03.FR', 3, 'Pokemon - Noir et Blanc')


def test_recherche_prowlarr_titre_seul_puis_variantes(app, monkeypatch):
    """Le titre seul est cherché une fois par série ; « T03 » puis « 3 » si besoin"""
    import blueprints.prowlarr.client as prowlarr
    from blueprints.missing_monitor.searcher import MissingVolumeSearcher

    index = {
        'raw hero': [f'Raw.Hero.T0{n}.FR.[CBZ]-PapriKa' for n in (1, 2)],
        'raw hero T03': ['Raw.Hero.T03.FR.[CBZ]-PapriKa'],
    }
    queries = []

    def fake_search(query, timeout=30, config=None):
        queries.append(query)
        return [{'title': t, 'link': f'magnet:{t}'} for t in index.get(query, [])]

    monkeypatch.setattr(prowlarr, 'raw_search', fake_search)
    monkeypatch.setattr(prowlarr, 'get_connection', lambda config=None: ('http://prowlarr', 'key'))
    monkeypatch.setattr(prowlarr, 'load_prowlarr_config', lambda: {})
    MissingVolumeSearcher._cache.cache.clear()
    monkeypatch.setattr(MissingVolumeSearcher._throttler, 'wait_if_needed', lambda source: None)

    searcher = MissingVolumeSearcher()
    with app.app_context():
        found = {n: [r['title'] for r in searcher.search_for_volume('RaW Hero', n, ['prowlarr'])
                     if r['volume_match']] for n in (1, 2, 3, 4)}
    assert found[1] == ['Raw.Hero.T01.FR.[CBZ]-PapriKa']
    assert found[2] == ['Raw.Hero.T02.FR.[CBZ]-PapriKa']
    assert found[3] == ['Raw.Hero.T03.FR.[CBZ]-PapriKa']
    assert found[4] == []
    # Titre seul une seule fois pour toute la série
    assert queries == ['raw hero', 'raw hero T03', 'raw hero T04', 'raw hero 4']


def test_verification_manuelle_suit_la_configuration(admin, monkeypatch):
    """Le bouton « Vérifier » applique l'envoi automatique configuré"""
    import blueprints.missing_monitor.routes as routes
    calls = []

    def fake_check(**kwargs):
        calls.append(kwargs)
        return {'check_type': 'missing_volumes', 'errors': []}

    monkeypatch.setattr(routes.monitor_manager, 'run_missing_volume_check', fake_check)
    for enabled in (True, False):
        monkeypatch.setattr(routes, 'load_monitor_config', lambda enabled=enabled: {
            'monitor_missing_volumes': {'auto_download_enabled': enabled, 'search_enabled': True}})
        assert admin.post('/api/missing-monitor/run-check', {'search_enabled': True}).status_code == 202
        admin.wait_task()
    assert [c['download_enabled'] for c in calls] == [True, False]


def test_fiche_serie_meme_liste_que_la_surveillance(admin, library, db):
    """La fiche compte aussi les volumes annoncés après le dernier possédé"""
    lib_id, lib_path = library
    cur = db.execute(
        'INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, '
        'mangabaka_total_volumes) VALUES (?, ?, ?, 2, ?, 5)',
        (lib_id, 'Fiche Partielle', f'{lib_path}/Fiche Partielle', '[2]'))
    series_id = cur.lastrowid
    for n in (1, 3):
        db.execute('INSERT INTO volumes (series_id, volume_number, filename, filepath) '
                   'VALUES (?, ?, ?, ?)', (series_id, n, f'T{n}.cbz', f'{lib_path}/T{n}.cbz'))
    db.commit()
    data = admin.get(f'/api/series/{series_id}').get_json()
    assert data['missing_volumes'] == [2, 4, 5]
