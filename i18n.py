"""Interface translation.

The source text (French) is the key: translations/<lang>.json maps
each French text to its translation. A text missing from the catalog stays in
French, so the interface is never empty.

The language comes from the "lang" cookie (chosen in the menu or on the login
page), otherwise from the default language of the application (English).

Python side: _('Texte {nom}', nom=value). Jinja side: {{ _('Texte') }}.
JavaScript side: t('Texte {nom}', {nom: value}) (static/js/i18n.js), with the
catalog served by /i18n/<lang>.js.
"""
import json
import os
import threading

LANGUAGES = {'en': 'English', 'fr': 'Français'}
SOURCE_LANGUAGE = 'fr'
DEFAULT_LANGUAGE = os.environ.get('DEFAULT_LANGUAGE', 'en').strip().lower()
if DEFAULT_LANGUAGE not in LANGUAGES:
    DEFAULT_LANGUAGE = 'en'

# Format of the dates and numbers shown by the browser
LOCALES = {'en': 'en-GB', 'fr': 'fr-FR'}

COOKIE_NAME = 'lang'
TRANSLATIONS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'translations')

_catalogs = {}
_catalogs_lock = threading.Lock()
# Language of the background tasks (threads without an HTTP request): the one of the user
# who started them
_thread_language = threading.local()


def catalog(lang):
    """Catalog French text → translation in the requested language"""
    if lang == SOURCE_LANGUAGE or lang not in LANGUAGES:
        return {}
    with _catalogs_lock:
        if lang not in _catalogs:
            path = os.path.join(TRANSLATIONS_DIR, f'{lang}.json')
            try:
                with open(path, encoding='utf-8') as f:
                    _catalogs[lang] = json.load(f)
            except (OSError, ValueError):
                _catalogs[lang] = {}
        return _catalogs[lang]


def get_language():
    """Langue de l'utilisateur courant"""
    lang = getattr(_thread_language, 'lang', None)
    if lang:
        return lang
    try:
        from flask import has_request_context, request
        if has_request_context():
            lang = request.cookies.get(COOKIE_NAME, '')
            if lang in LANGUAGES:
                return lang
    except ImportError:
        pass
    return DEFAULT_LANGUAGE


def set_thread_language(lang):
    """Sets the message language for the current thread (background tasks)"""
    _thread_language.lang = lang if lang in LANGUAGES else None


def gettext(text, **params):
    """Translates text into the current language then replaces the {parameters}"""
    translated = catalog(get_language()).get(text) or text
    if params:
        try:
            return translated.format(**params)
        except (KeyError, IndexError, ValueError):
            return text.format(**params)
    return translated


_ = gettext


def init_app(app):
    """Makes _() and the language available in the templates"""
    from flask import Response, abort

    app.jinja_env.globals['_'] = gettext

    @app.context_processor
    def inject_language():
        lang = get_language()
        return {'lang': lang, 'languages': LANGUAGES, 'ui_locale': LOCALES[lang]}

    @app.route('/i18n/<lang>.js')
    def i18n_catalog(lang):
        if lang not in LANGUAGES:
            abort(404)
        payload = json.dumps(catalog(lang), ensure_ascii=False, separators=(',', ':'))
        body = (f'window.I18N_LANG={json.dumps(lang)};'
                f'window.I18N_LOCALE={json.dumps(LOCALES[lang])};'
                f'window.I18N_MESSAGES={payload};')
        response = Response(body, mimetype='application/javascript')
        response.headers['Cache-Control'] = 'public, max-age=3600'
        return response
