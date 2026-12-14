"""Discord notifications: settings, choice of events, messages and API (no network call)"""
import os

import pytest

WEBHOOK = 'https://discord.com/api/webhooks/123456789/secret-token_ABC'


class FakeResponse:
    def __init__(self, status_code=204, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


@pytest.fixture
def sent(app, monkeypatch):
    """Messages "posted" to Discord, sent at once (no thread); settings reset"""
    import notifications
    if os.path.exists(notifications.CONFIG_FILE):
        os.remove(notifications.CONFIG_FILE)
    posts = []

    def fake_post(url, json=None, timeout=None):
        posts.append((url, json))
        return FakeResponse()

    monkeypatch.setattr(notifications.requests, 'post', fake_post)
    monkeypatch.setattr(notifications, '_start', lambda func: func())
    yield posts
    if os.path.exists(notifications.CONFIG_FILE):
        os.remove(notifications.CONFIG_FILE)


def enable(**events):
    import notifications
    chosen = {event: True for event in notifications.EVENTS}
    chosen.update(events)
    notifications.save_config(True, chosen, webhook_url=WEBHOOK)


def test_adresse_chiffree_et_jamais_renvoyee(sent, admin):
    import notifications
    response = admin.post('/api/notifications', {'enabled': True, 'webhook_url': WEBHOOK,
                                                 'events': {'download_sent': True}})
    data = response.get_json()
    assert data['success'] and data['webhook_configured']
    assert WEBHOOK not in response.get_data(as_text=True)
    assert 'secret-token' not in open(notifications.CONFIG_FILE).read()
    assert notifications.load_config()['webhook_url'] == WEBHOOK

    # Saving again without an address keeps the saved one
    admin.post('/api/notifications', {'enabled': True, 'events': {'new_volume': True}})
    config = notifications.load_config()
    assert config['webhook_url'] == WEBHOOK
    assert config['events']['new_volume'] and not config['events']['download_sent']
    assert WEBHOOK not in admin.get('/api/notifications').get_data(as_text=True)


@pytest.mark.parametrize('url', [
    'http://discord.com/api/webhooks/1/abc',          # not https
    'https://example.com/api/webhooks/1/abc',         # not Discord
    'https://discord.com.evil.net/api/webhooks/1/x',  # look-alike host
    'https://discord.com/api/users/1',
])
def test_seules_les_adresses_discord_sont_acceptees(sent, admin, url):
    response = admin.post('/api/notifications', {'enabled': True, 'webhook_url': url, 'events': {}})
    assert response.status_code == 400
    assert not sent


def test_activation_sans_adresse_refusee(sent, admin):
    assert admin.post('/api/notifications', {'enabled': True, 'events': {}}).status_code == 400


def test_reserve_aux_administrateurs(sent, reader):
    assert reader.get('/api/notifications').status_code == 403
    assert reader.post('/api/notifications', {'enabled': False}).status_code == 403
    assert reader.post('/api/notifications/test', {'webhook_url': WEBHOOK}).status_code == 403


def test_message_de_test(sent, admin):
    data = admin.post('/api/notifications/test', {'webhook_url': WEBHOOK}).get_json()
    assert data['success']
    url, payload = sent[0]
    assert url == WEBHOOK
    assert payload['embeds'][0]['title']
    assert payload['allowed_mentions'] == {'parse': []}


def test_seuls_les_evenements_choisis_sont_envoyes(sent):
    import notifications
    enable(new_volume=False)
    notifications.new_volumes([('One Piece', 110, 110)])
    assert not sent
    notifications.downloads_sent([('One Piece', 110, 'qBittorrent')])
    assert len(sent) == 1

    notifications.save_config(False, {'download_sent': True})
    notifications.downloads_sent([('One Piece', 111, 'qBittorrent')])
    assert len(sent) == 1


def test_un_seul_message_par_passage_avec_liste_limitee(sent):
    import notifications
    enable()
    items = [(f'Série {i}', i, 'qBittorrent') for i in range(1, 31)]
    notifications.downloads_sent(items)
    assert len(sent) == 1
    embed = sent[0][1]['embeds'][0]
    lines = embed['description'].split('\n')
    assert len(lines) == notifications.MAX_LINES + 1
    assert '10' in lines[-1]          # "… and 10 more"
    assert '30' in embed['title']


def test_titres_echappes(sent):
    import notifications
    enable()
    notifications.new_volumes([('Kaguya_sama *Love* is War', 3, None)])
    description = sent[0][1]['embeds'][0]['description']
    assert r'Kaguya\_sama \*Love\*' in description


def test_resume_d_import(sent):
    import notifications
    enable()
    notifications.import_finished({
        'imported_count': 2, 'replaced_count': 0, 'failed_count': 1,
        'imported_files': [{'filename': 'Gantz T01.cbz', 'series_title': 'Gantz', 'action': 'imported'},
                           {'filename': 'Gantz T02.cbz', 'series_title': 'Gantz', 'action': 'imported'}],
        'failures': [{'file': 'abimé.cbz', 'error': 'archive illisible'}],
    })
    assert len(sent) == 2
    done, errors = (p['embeds'][0] for _, p in sent)
    assert 'Gantz T02.cbz' in done['description']
    assert 'archive illisible' in errors['description']


def test_changements_mangabaka(sent):
    import notifications
    enable()
    notifications.mangabaka_changes([{'title': 'Black Clover', 'status': ['En cours', 'Terminé'],
                                      'total_volumes': [37, 38]}])
    description = sent[0][1]['embeds'][0]['description']
    assert 'Black Clover' in description and '37' in description and '38' in description


def test_tache_en_echec_notifiee(sent):
    import notifications
    import tasks
    enable()
    with pytest.raises(RuntimeError):
        with tasks.exclusive('scan', 'Scan de test'):
            raise RuntimeError('disque absent')
    assert len(sent) == 1
    embed = sent[0][1]['embeds'][0]
    assert 'Scan de test' in embed['title'] and 'disque absent' in embed['description']
    assert embed['color'] == notifications.COLORS['error']


def test_discord_injoignable_sans_consequence(sent, monkeypatch):
    import notifications
    enable()

    def unreachable(*args, **kwargs):
        raise notifications.requests.ConnectionError('down')

    monkeypatch.setattr(notifications.requests, 'post', unreachable)
    notifications.downloads_sent([('One Piece', 110, 'qBittorrent')])  # no exception


def test_jeton_du_webhook_masque_dans_le_journal():
    import app_logging
    assert 'secret-token' not in app_logging.redact(f'POST {WEBHOOK} échoué')
