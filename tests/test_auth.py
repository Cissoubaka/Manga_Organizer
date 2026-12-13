"""Authentification, CSRF, droits et changement obligatoire du mot de passe"""
import json

import pytest

from conftest import login


def test_anonyme_redirige_vers_la_connexion(anon):
    assert anon.get('/').status_code in (302, 401)
    assert anon.get('/search').status_code in (302, 401)
    assert anon.get('/api/libraries').status_code == 401
    assert anon.get('/covers/x.jpg').status_code in (302, 401)


def test_page_de_connexion_sans_identifiants_de_demo(anon):
    assert 'admin123' not in anon.get('/auth/login').data.decode()


def test_connexion_sans_jeton_csrf_refusee(app):
    response = app.test_client().post('/auth/login', json={'username': 'admin', 'password': 'x'})
    assert response.status_code == 400


def test_ecriture_sans_jeton_csrf_refusee(admin, tmp_path):
    response = admin.raw.post('/api/libraries', json={'name': 'x', 'path': str(tmp_path)})
    assert response.status_code == 400


def test_droits_lecteur(reader, admin, tmp_path):
    assert reader.post('/api/import/scan', {'path': str(tmp_path)}).status_code == 403
    assert reader.get('/api/qbittorrent/config').status_code == 403
    emule = reader.get('/api/emule/config')
    assert emule.status_code == 200 and set(emule.get_json()) == {'enabled'}
    assert 'host' in admin.get('/api/emule/config').get_json()


@pytest.fixture
def user(admin):
    """Utilisateur créé pour le test : (id, nom, mot de passe)"""
    import uuid
    name = 'u' + uuid.uuid4().hex[:8]
    response = admin.post('/auth/users', {'username': name, 'password': 'Initial123'})
    assert response.status_code == 201, response.get_json()
    return response.get_json()['user']['id'], name, 'Initial123'


def test_nouvel_utilisateur_sans_changement_impose(app, user):
    _, name, password = user
    _, response = login(app, name, password)
    assert response.get_json()['user']['must_change_password'] is False


def test_reinitialisation_impose_un_changement(app, admin, user):
    user_id, name, _ = user
    assert admin.post(f'/auth/users/{user_id}/reset-password', {'password': 'Temporaire1'}).status_code == 200

    client, response = login(app, name, 'Temporaire1')
    assert response.get_json()['user']['must_change_password'] is True

    # Tout est bloqué sauf la page de changement et la déconnexion
    page = client.get('/')
    assert page.status_code == 302 and '/auth/change-password' in page.headers['Location']
    api = client.get('/api/libraries')
    assert api.status_code == 403 and api.get_json()['password_change_required']
    assert client.post('/api/libraries', {'name': 'x', 'path': '/tmp'}).status_code == 403
    assert client.get('/auth/change-password').status_code == 200
    assert client.get('/auth/current-user').status_code == 200

    # Mots de passe refusés
    def change(old, new):
        return client.post('/auth/change-password', {'old_password': old, 'new_password': new})
    assert change('Temporaire1', 'Temporaire1').status_code == 400   # identique
    assert change('mauvais', 'NouveauMdp1').status_code == 401       # ancien incorrect
    assert change('Temporaire1', 'court').status_code == 400         # trop court
    assert change('Temporaire1', 'admin123').status_code == 400      # mot de passe public

    assert change('Temporaire1', 'NouveauMdp1').get_json()['success']
    assert client.get('/').status_code == 200
    assert client.get('/api/libraries').status_code == 200


def test_compte_admin_par_defaut(monkeypatch, tmp_path):
    import auth
    users_file = tmp_path / 'users.json'
    monkeypatch.setattr(auth, 'USERS_FILE', str(users_file))

    # Premier démarrage : admin/admin123 avec changement obligatoire
    auth._create_default_user()
    users = json.loads(users_file.read_text())
    assert users['1']['username'] == 'admin' and users['1']['must_change_password'] is True

    # Installation antérieure encore sur admin123, sans drapeau : détectée
    users['1'].pop('must_change_password')
    users_file.write_text(json.dumps(users))
    auth._create_default_user()
    assert json.loads(users_file.read_text())['1']['must_change_password'] is True


def test_export_audit_inclut_toute_la_journee_de_fin():
    from blueprints.audit.analytics import ReportGenerator
    logs = [{'timestamp': '2026-12-13T17:24:19', 'username': 'admin'},
            {'timestamp': '2026-12-14T00:00:01', 'username': 'admin'}]
    filtered = ReportGenerator.apply_filters(logs, {'date_from': '2026-12-06', 'date_to': '2026-12-13'})
    assert [l['timestamp'] for l in filtered] == ['2026-12-13T17:24:19']


PAGES = ['/', '/import', '/transfer', '/mangabaka', '/search', '/discover', '/missing-monitor',
         '/settings', '/users', '/audit/dashboard', '/audit/monitor', '/audit/export', '/logs',
         '/auth/change-password']


def test_toutes_les_pages_sont_rendues(admin, anon):
    for path in PAGES:
        response = admin.get(path)
        assert response.status_code == 200, path
        html = response.data.decode()
        assert 'css/app.css' in html, path
    assert anon.get('/auth/login').status_code == 200


def test_menu_administration_reserve_aux_admins(admin, reader):
    assert 'href="/users"' in admin.get('/').data.decode()
    html = reader.get('/').data.decode()
    assert 'href="/transfer"' in html
    assert 'href="/users"' not in html and 'href="/settings"' not in html


def test_version_affichee_dans_la_configuration(admin, monkeypatch):
    import version
    monkeypatch.setenv('APP_VERSION', 'v9.8.7')
    version.get_version.cache_clear()
    try:
        assert version.get_version() == '9.8.7'
    finally:
        version.get_version.cache_clear()
    assert 'id="app-version"' in admin.get('/settings').data.decode()
