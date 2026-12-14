"""
Discord notifications through a webhook: settings, choice of events, sending.

Messages are sent from a background thread: a slow or unreachable Discord
never holds up a scan, an import or the monitoring. A run that sends several
volumes produces a single summary message, not one message per volume.

The webhook URL contains its secret token: it is stored encrypted, never sent
back to the browser and never written to the logs.
"""
import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

import requests

from encryption import decrypt, encrypt
from i18n import _
from paths import atomic_write_json, data_path

logger = logging.getLogger(__name__)

CONFIG_FILE = data_path('notifications_config.json')

# Only Discord webhooks: the server never posts to any other address
WEBHOOK_RE = re.compile(
    r'^https://(?:(?:ptb|canary)\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+/?$')

# Events that can be chosen, in display order
EVENTS = (
    'download_sent',       # volumes sent automatically to qBittorrent / aMule
    'download_failed',     # automatic sending refused by the client
    'new_volume',          # new volume announced by MangaBaka
    'import_done',         # automatic import: files imported
    'import_errors',       # automatic import: files in error
    'mangabaka_changes',   # nightly update: status or volume count changed
    'task_failed',         # background task ended with an error
    'ip_blocked',          # IP blocked after failed logins
)
DEFAULT_EVENTS = {event: True for event in EVENTS}

COLORS = {'success': 0x34D399, 'info': 0x8B7CF6, 'warning': 0xFBBF24, 'error': 0xF87171}
# Lines listed in one message; the rest is summed up ("… and 12 more")
MAX_LINES = 20
TIMEOUT = 10
USERNAME = 'Manga Organizer'


# ----------------------------------------------------------------- Settings
def load_config():
    """Settings with the decrypted webhook URL in 'webhook_url' ('' if none)"""
    config = {'enabled': False, 'webhook': '', 'events': dict(DEFAULT_EVENTS)}
    try:
        with open(CONFIG_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        config['enabled'] = bool(saved.get('enabled', False))
        config['webhook'] = saved.get('webhook', '')
        config['events'].update({k: bool(v) for k, v in (saved.get('events') or {}).items()
                                 if k in EVENTS})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        logger.error(f"Configuration des notifications illisible : {e}")
    config['webhook_url'] = (decrypt(config['webhook']) or '') if config['webhook'] else ''
    return config


def public_config():
    """Settings for the browser: the URL itself is never sent back"""
    config = load_config()
    return {'enabled': config['enabled'], 'events': config['events'],
            'webhook_configured': bool(config['webhook_url']), 'event_list': list(EVENTS)}


def valid_webhook(url):
    return bool(WEBHOOK_RE.match((url or '').strip()))


def save_config(enabled, events, webhook_url=None, clear_webhook=False):
    """Saves the settings. webhook_url=None keeps the saved URL.

    Raises ValueError if the URL is not a Discord webhook, or if notifications
    are enabled without any URL.
    """
    current = load_config()
    webhook = current['webhook']
    if clear_webhook:
        webhook = ''
    elif webhook_url:
        webhook_url = webhook_url.strip()
        if not valid_webhook(webhook_url):
            raise ValueError(_('Adresse de webhook Discord invalide'))
        webhook = encrypt(webhook_url)
    if enabled and not webhook:
        raise ValueError(_("Indiquez l'adresse du webhook Discord"))
    atomic_write_json(CONFIG_FILE, {
        'enabled': bool(enabled),
        'webhook': webhook,
        'events': {event: bool((events or {}).get(event, False)) for event in EVENTS},
    }, indent=4)


# ------------------------------------------------------------------ Sending
def _escape(text):
    """Series titles may contain Discord markdown characters"""
    return re.sub(r'([\\*_~`|>])', r'\\\1', str(text))


def _embed(title, lines=(), kind='info', footer=None):
    lines = list(lines)
    shown = lines[:MAX_LINES]
    if len(lines) > MAX_LINES:
        shown.append(_('… et {count} autre(s)', count=len(lines) - MAX_LINES))
    description = '\n'.join(shown)
    if len(description) > 4000:
        description = description[:4000] + '…'
    embed = {
        'title': title[:250],
        'color': COLORS.get(kind, COLORS['info']),
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'footer': {'text': footer or USERNAME},
    }
    if description:
        embed['description'] = description
    return embed


def _post(url, payload):
    """Posts to Discord; retries once after a 429 (rate limit)"""
    for attempt in range(2):
        response = requests.post(url, json=payload, timeout=TIMEOUT)
        if response.status_code == 429 and attempt == 0:
            try:
                delay = float(response.json().get('retry_after', 1))
            except ValueError:
                delay = 1
            time.sleep(min(max(delay, 0.5), 10))
            continue
        return response
    return response


def _payload(embed):
    return {'username': USERNAME, 'embeds': [embed], 'allowed_mentions': {'parse': []}}


def _send(url, embed):
    try:
        response = _post(url, _payload(embed))
        if response.status_code >= 300:
            logger.warning(f"Notification Discord refusée (HTTP {response.status_code})")
    except requests.RequestException as e:
        # Never log the URL: it contains the webhook token
        logger.warning(f"Notification Discord non envoyée : {type(e).__name__}")


def _start(func):
    threading.Thread(target=func, name='discord-notification', daemon=True).start()


def notify(event, title, lines=(), kind='info'):
    """Sends a message if notifications are on and this event is chosen"""
    if event not in EVENTS:
        raise ValueError(f'Unknown event: {event}')
    config = load_config()
    if not (config['enabled'] and config['webhook_url'] and config['events'].get(event)):
        return False
    embed = _embed(title, lines, kind)
    url = config['webhook_url']
    _start(lambda: _send(url, embed))
    return True


def send_test(webhook_url=None):
    """Sends a test message now. Returns (success, message for the user)."""
    url = (webhook_url or '').strip() or load_config()['webhook_url']
    if not url:
        return False, _("Indiquez l'adresse du webhook Discord")
    if not valid_webhook(url):
        return False, _('Adresse de webhook Discord invalide')
    embed = _embed(_('Notification de test'),
                   [_('Les notifications de Manga Organizer arriveront dans ce salon.')], 'success')
    try:
        response = _post(url, _payload(embed))
    except requests.RequestException as e:
        return False, _('Discord injoignable : {error}', error=type(e).__name__)
    if response.status_code >= 300:
        return False, _('Discord a refusé le message (HTTP {status})', status=response.status_code)
    return True, _('Message de test envoyé')


# ------------------------------------------------- Messages for each event
def _volume(title, volume):
    return _('**{title}** — volume {volume}', title=_escape(title), volume=volume)


def downloads_sent(items):
    """items: [(series title, volume number, client), ...]"""
    if items:
        notify('download_sent',
               _('{count} volume(s) envoyé(s) au téléchargement', count=len(items)),
               [_volume(title, volume) + f' → {client}' for title, volume, client in items],
               'success')


def downloads_failed(items):
    """items: [(series title, volume number, error message), ...]"""
    if items:
        notify('download_failed',
               _("{count} envoi(s) au téléchargement en échec", count=len(items)),
               [_volume(title, volume) + f' : {_escape(error)}' for title, volume, error in items],
               'error')


def new_volumes(items):
    """items: [(series title, new volume number, MangaBaka total), ...]"""
    if items:
        notify('new_volume',
               _('{count} nouveau(x) volume(s) disponible(s)', count=len(items)),
               [_volume(title, volume) + (_(' (sur {total})', total=total) if total else '')
                for title, volume, total in items],
               'info')


def import_finished(stats):
    """Automatic import summary (result of importer.run_import)"""
    imported = stats.get('imported_count', 0) + stats.get('replaced_count', 0)
    if imported:
        lines = [f"**{_escape(f.get('series_title') or '?')}** — {_escape(f.get('filename', ''))}"
                 for f in stats.get('imported_files') or []]
        if stats.get('replaced_count'):
            lines.insert(0, _('{count} fichier(s) remplacé(s) par une version plus grande',
                              count=stats['replaced_count']))
        notify('import_done', _('Import automatique : {count} fichier(s) importé(s)', count=imported),
               lines, 'success')
    failures = stats.get('failures') or []
    if stats.get('failed_count'):
        notify('import_errors',
               _('Import automatique : {count} fichier(s) en erreur', count=stats['failed_count']),
               [_escape(f"{f.get('file', '')} : {f.get('error', '')}") for f in failures],
               'error')


def mangabaka_changes(changes):
    """changes: as returned by refresh_ongoing ({title, status, total_volumes})"""
    lines = []
    for change in changes:
        parts = []
        old_status, new_status = change.get('status', [None, None])
        if old_status != new_status:
            parts.append(f"{_(old_status) if old_status else '—'} → {_(new_status) if new_status else '—'}")
        old_total, new_total = change.get('total_volumes', [None, None])
        if old_total != new_total:
            parts.append(_('volumes : {old} → {new}', old=old_total or '—', new=new_total or '—'))
        lines.append(f"**{_escape(change.get('title', ''))}** : " + ', '.join(parts))
    if lines:
        notify('mangabaka_changes',
               _('MangaBaka : {count} série(s) mise(s) à jour', count=len(lines)), lines, 'info')


def task_failed(label, error):
    notify('task_failed', _('Tâche en échec : {label}', label=label),
           [_escape(str(error))[:1000]], 'error')


def ip_blocked(ip_address, minutes):
    notify('ip_blocked', _('Adresse IP bloquée'),
           [_("{ip} : trop d'échecs de connexion, bloquée {minutes} min",
              ip=_escape(ip_address), minutes=minutes)], 'warning')
