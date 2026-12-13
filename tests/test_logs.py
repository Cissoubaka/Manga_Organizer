"""
Journal technique : écriture dans data/logs, lecture filtrée, masquage des
secrets, niveau réglable et accès réservé aux administrateurs.
"""
import logging
import os

import pytest


@pytest.fixture
def journal(app):
    """Journal vide au départ du test, niveau normal à la fin"""
    import app_logging
    for path in app_logging.log_files():
        open(path, 'w').close()
    yield app_logging
    app_logging.set_level('INFO')


def test_messages_ecrits_dans_le_fichier(journal):
    logging.getLogger('blueprints.library.scanner').info('Scan du répertoire: /mangas')
    logging.getLogger('blueprints.qbittorrent.routes').warning('Envoi refusé')
    assert os.path.exists(journal.LOG_FILE)

    entries = journal.read_entries()
    messages = [(e['level'], e['logger'], e['message']) for e in entries]
    assert ('INFO', 'blueprints.library.scanner', 'Scan du répertoire: /mangas') in messages
    assert messages[-1] == ('WARNING', 'blueprints.qbittorrent.routes', 'Envoi refusé')


def test_trace_exception_rattachee_a_son_entree(journal):
    log = logging.getLogger('tasks')
    try:
        raise ValueError('archive illisible')
    except ValueError:
        log.exception('Erreur pendant la tâche « Scan »')
    log.info('après')

    entries = journal.read_entries()
    error = next(e for e in entries if e['level'] == 'ERROR')
    assert 'Traceback' in error['details'] and 'ValueError: archive illisible' in error['details']
    assert entries[-1]['message'] == 'après' and entries[-1]['details'] == ''


def test_secrets_masques(journal):
    logging.getLogger('test').warning(
        'GET http://prowlarr:9696/api/v1/download?apikey=abc123def&link=x password=hunter2')
    text = open(journal.LOG_FILE, encoding='utf-8').read()
    assert 'abc123def' not in text and 'hunter2' not in text
    assert 'apikey=***' in text and 'password=***' in text


def test_filtres_niveau_module_texte_et_suivi(journal):
    logging.getLogger('blueprints.library.scanner').info('premier')
    logging.getLogger('blueprints.library.importer').error('import raté')
    logging.getLogger('blueprints.mangabaka.client').warning('limite atteinte')

    assert [e['message'] for e in journal.read_entries(levels=['ERROR'])] == ['import raté']
    assert {e['message'] for e in journal.read_entries(logger_prefix='blueprints.library')} == \
        {'premier', 'import raté'}
    assert [e['message'] for e in journal.read_entries(query='LIMITE')] == ['limite atteinte']

    last = journal.read_entries()[-1]['time']
    logging.getLogger('blueprints.library.scanner').info('nouveau')
    new = journal.read_entries(since=last)
    assert [e['message'] for e in new] == ['nouveau'] or new == []  # même milliseconde : ignoré


def test_niveau_detaille_applique_et_enregistre(admin, journal):
    assert admin.get('/api/logs/level').get_json()['level'] == 'INFO'
    logging.getLogger('test').debug('invisible')

    response = admin.post('/api/logs/level', {'level': 'DEBUG'})
    assert response.get_json() == {'success': True, 'level': 'DEBUG'}
    assert journal.load_level() == 'DEBUG'
    logging.getLogger('test').debug('visible')
    # Mode détaillé : chaque requête reçue est journalisée
    admin.get('/api/libraries')

    messages = [e['message'] for e in journal.read_entries()]
    assert 'visible' in messages and 'invisible' not in messages
    assert any(m.startswith('GET /api/libraries → 200') for m in messages)

    assert admin.post('/api/logs/level', {'level': 'BAVARD'}).status_code == 400


def test_api_et_page_reservees_aux_admins(admin, reader, journal):
    logging.getLogger('test').info('message de test')
    data = admin.get('/api/logs?meta=1').get_json()
    assert data['success'] and data['entries'][-1]['message'] == 'message de test'
    assert 'test' in data['loggers'] and data['size'] > 0

    download = admin.get('/api/logs/download')
    assert download.status_code == 200
    assert 'attachment' in download.headers['Content-Disposition']
    assert b'message de test' in download.data

    assert 'href="/logs"' in admin.get('/').data.decode()
    assert 'href="/logs"' not in reader.get('/').data.decode()
    for url in ('/logs', '/api/logs', '/api/logs/download', '/api/logs/level'):
        assert reader.get(url).status_code == 403, url
    assert reader.post('/api/logs/level', {'level': 'DEBUG'}).status_code == 403
