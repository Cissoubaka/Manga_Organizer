"""Interface translation: complete catalog, English by default, French on request."""
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRING = r"""(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")"""
CALL = re.compile(r"(?<![\w.$])(?:_|t)\(\s*" + STRING)
PLACEHOLDER = re.compile(r'\{(\w+)\}')
# The translation module itself only contains examples
SKIPPED = {'i18n.py', 'i18n.js'}


def _unescape(text):
    return re.sub(r'\\(.)', lambda m: {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)), text)


def _sources():
    for folder, extensions in (('templates', ('.html',)), ('static/js', ('.js',)),
                               ('.', ('.py',)), ('blueprints', ('.py',))):
        base = os.path.join(ROOT, folder)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in ('__pycache__', 'venv', 'tests', 'data', '.git')]
            if folder == '.' and dirpath != base:
                continue
            for name in filenames:
                if name.endswith(extensions) and name not in SKIPPED:
                    yield os.path.join(dirpath, name)


def _msgids():
    found = {}
    for path in _sources():
        with open(path, encoding='utf-8') as f:
            for match in CALL.finditer(f.read()):
                text = _unescape(next(g for g in match.groups() if g is not None))
                found.setdefault(text, os.path.relpath(path, ROOT))
    return found


@pytest.fixture(scope='module')
def english():
    with open(os.path.join(ROOT, 'translations', 'en.json'), encoding='utf-8') as f:
        return json.load(f)


def test_every_text_has_an_english_translation(english):
    missing = {text: where for text, where in _msgids().items() if text not in english}
    assert not missing, f'Textes sans traduction anglaise : {missing}'


def test_translations_keep_the_same_placeholders(english):
    wrong = {fr: en for fr, en in english.items()
             if set(PLACEHOLDER.findall(fr)) != set(PLACEHOLDER.findall(en))}
    assert not wrong, f'Paramètres différents entre le français et l\'anglais : {wrong}'


def test_gettext_formats_parameters(app):
    import i18n
    with app.test_request_context(headers={'Cookie': 'lang=en'}):
        assert i18n.gettext('Utilisateur {username} créé', username='bob') == 'User bob created'
    with app.test_request_context(headers={'Cookie': 'lang=fr'}):
        assert i18n.gettext('Utilisateur {username} créé', username='bob') == 'Utilisateur bob créé'
    # Unknown language: default language (English)
    with app.test_request_context(headers={'Cookie': 'lang=xx'}):
        assert i18n.gettext('Annuler') == 'Cancel'


def test_pages_are_english_by_default(anon):
    html = anon.get('/auth/login').get_data(as_text=True)
    assert '<html lang="en">' in html
    assert 'Sign in to continue' in html and 'Connectez-vous' not in html


def test_french_is_available(anon):
    anon.raw.set_cookie('lang', 'fr')
    html = anon.get('/auth/login').get_data(as_text=True)
    assert '<html lang="fr">' in html and 'Connectez-vous pour continuer' in html


def test_api_messages_follow_the_language(app):
    from conftest import Client
    client = Client(app.test_client())
    client.get('/auth/login')
    response = client.post('/auth/login', {'username': 'admin', 'password': 'wrong-password'})
    assert response.get_json()['error'] == 'Incorrect username or password'

    client.raw.set_cookie('lang', 'fr')
    response = client.post('/auth/login', {'username': 'admin', 'password': 'wrong-password'})
    assert response.get_json()['error'] == 'Identifiant ou mot de passe incorrect'


def test_catalog_script(anon):
    response = anon.get('/i18n/en.js')
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert body.startswith('window.I18N_LANG="en";') and '"Annuler":"Cancel"' in body
    assert anon.get('/i18n/xx.js').status_code == 404


def test_menu_offers_both_languages(admin):
    html = admin.get('/').get_data(as_text=True)
    assert 'id="lang-select"' in html
    assert '<option value="en" selected>English</option>' in html
    assert '<option value="fr">Français</option>' in html
