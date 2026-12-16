"""
Links to the ebdz forum: a topic link pasted for each series, or else a
search of the forum on the series title.

The forum has no API and does not accept scraping: this application never
sends any request to it. It only builds links, which the user's browser
opens when they click on them.
"""
import json
import logging
import re
from urllib.parse import quote_plus, urlparse

from blueprints.mangabaka.client import _words
from i18n import _
from paths import atomic_write_json, data_path

logger = logging.getLogger(__name__)

CONFIG_FILE = data_path('ebdz_config.json')
# MyBB search (postthread=2: thread titles only), newest activity first
DEFAULT_SEARCH_URL = ('https://ebdz.net/forum/search.php?action=do_search&keywords={title}'
                      '&postthread=2&showresults=threads&sortby=lastpost&sortordr=desc')
MAX_URL_LENGTH = 500


def load_config():
    config = {'enabled': False, 'search_url': DEFAULT_SEARCH_URL}
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        config.update({k: saved[k] for k in config if k in saved})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        logger.error(f"Configuration ebdz illisible : {e}")
    return config


def _is_web_url(url):
    parsed = urlparse(url)
    return parsed.scheme in ('http', 'https') and bool(parsed.hostname)


def save_config(enabled, search_url):
    search_url = str(search_url or '').strip() or DEFAULT_SEARCH_URL
    if len(search_url) > MAX_URL_LENGTH or not _is_web_url(search_url) or '{title}' not in search_url:
        raise ValueError(_("L'adresse de recherche doit commencer par http(s):// et contenir {title}"))
    atomic_write_json(CONFIG_FILE, {'enabled': bool(enabled), 'search_url': search_url}, indent=4)


def forum_host(config=None):
    """Host name of the forum, without www."""
    host = urlparse((config or load_config())['search_url']).hostname or ''
    return host[4:] if host.startswith('www.') else host


def clean_topic_url(url, config=None):
    """The pasted topic link, checked: '' to remove it. ValueError if it is not a forum link."""
    url = str(url or '').strip()
    if not url:
        return ''
    if '://' not in url:
        url = 'https://' + url
    host = (urlparse(url).hostname or '').lower()
    forum = forum_host(config)
    if (len(url) > MAX_URL_LENGTH or not _is_web_url(url)
            or not forum or not (host == forum or host.endswith('.' + forum))):
        raise ValueError(_('Ce lien ne mène pas au forum {forum}', forum=forum or 'ebdz'))
    return url


def links(title, topic_url):
    """What the series sheet shows: None if the links are off"""
    config = load_config()
    if not config['enabled']:
        return None
    return {'topic_url': topic_url or None,
            'search_url': config['search_url'].replace('{title}', quote_plus(title or ''))}


# ------------------------------------------------- Topic -> series of the library
_NOISE = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")           # [Tome 37], (Kana), {VF}
_VOLUME = re.compile(r"\b(?:tomes?|vol(?:ume)?s?|t)\s*\.?\s*\d+\b|\b\d+\b", re.IGNORECASE)


def topic_words(title):
    """Comparable words of a topic title, without its details and numbers"""
    text = _VOLUME.sub(' ', _NOISE.sub(' ', title or ''))
    return _words(text) or _words(title)


def candidates(conn, topic_title, last_id=None, limit=8):
    """Series of the library closest to the topic title, best first; the
    series whose ebdz search was opened last comes first when it matches at all"""
    wanted = set(topic_words(topic_title))
    rows = conn.execute('SELECT s.id, s.title, s.ebdz_url, l.id, l.name FROM series s '
                        'JOIN libraries l ON s.library_id = l.id').fetchall()
    scored = []
    for series_id, title, ebdz_url, library_id, library_name in rows:
        words = set(_words(title))
        common = len(words & wanted)
        if not words or not common:
            if series_id != last_id:
                continue
        # Share of the series title found in the topic, then of the topic in the series title
        score = (common / len(words) if words else 0) + (common / len(wanted) if wanted else 0)
        if series_id == last_id:
            score += 10
        scored.append((score, title.casefold(), {
            'id': series_id, 'title': title, 'library_id': library_id, 'library': library_name,
            'ebdz_url': ebdz_url, 'last': series_id == last_id}))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored[:limit]]


# --------------------------------------------------------------- User script
def userscript(app_url, config=None):
    """Tampermonkey / Violentmonkey script adding a button to the forum topics.
    It runs in the user's browser on the page they are reading: it only reads
    the address and the title of that page, then opens this application."""
    config = config or load_config()
    parsed = urlparse(config['search_url'])
    folder = parsed.path.rsplit('/', 1)[0] + '/'
    host = forum_host(config)
    app_url = app_url.rstrip('/')
    return USERSCRIPT.replace('__HOST__', host).replace('__FOLDER__', folder) \
        .replace('__APP__', json.dumps(app_url)).replace('__APP_HOST__', urlparse(app_url).netloc)


USERSCRIPT = r"""// ==UserScript==
// @name         Manga Organizer: link ebdz topics
// @namespace    manga-organizer
// @version      1.0
// @description  Adds a button to the ebdz topics to link them to a series of Manga Organizer (__APP_HOST__)
// @match        *://__HOST____FOLDER__*
// @match        *://*.__HOST____FOLDER__*
// @grant        none
// @noframes
// ==/UserScript==

(function () {
    'use strict';
    const APP = __APP__;

    // Address of the topic, without page or post number
    const params = new URLSearchParams(location.search);
    let topic = null;
    if (/showthread\.php$/i.test(location.pathname) && params.get('tid')) {
        topic = location.origin + location.pathname + '?tid=' + encodeURIComponent(params.get('tid'));
    } else if (/\/Thread-[^/]+$/i.test(location.pathname)) {
        topic = location.origin + location.pathname;
    }
    if (!topic) return;

    const crumb = document.querySelector('.navigation .active');
    const title = ((crumb && crumb.textContent) || document.title || '').trim();

    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = '📚 Manga Organizer';
    button.title = 'Link this topic to a series of Manga Organizer';
    Object.assign(button.style, {
        position: 'fixed', right: '18px', bottom: '18px', zIndex: 99999,
        padding: '10px 16px', border: 'none', borderRadius: '8px', cursor: 'pointer',
        background: '#8b7cf6', color: '#fff', font: '600 14px sans-serif',
        boxShadow: '0 4px 14px rgba(0, 0, 0, 0.3)'
    });
    button.addEventListener('click', () => {
        const url = APP + '/ebdz/link?url=' + encodeURIComponent(topic) + '&title=' + encodeURIComponent(title);
        window.open(url, '_blank', 'noopener');
    });
    document.body.appendChild(button);
})();
"""
