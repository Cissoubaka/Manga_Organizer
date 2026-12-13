// Page Logs : lecture du journal technique, filtres et suivi en direct

const LOGS_LIMIT = 500;
const LOGS_MAX_DISPLAYED = 2000;
const LIVE_INTERVAL_MS = 3000;

const logsState = {
    levels: '',
    logger: '',
    query: '',
    live: true,
    entries: [],        // du plus récent au plus ancien
    lastTime: null,
    requestId: 0,
    timer: null,
};

function shortLogger(name) {
    return name.replace(/^blueprints\./, '');
}

function formatLogTime(value) {
    // « 2026-12-13 14:02:11,123 » → « 13/12 14:02:11 »
    const m = /^(\d{4})-(\d\d)-(\d\d) (\d\d:\d\d:\d\d)/.exec(value);
    return m ? `${m[3]}/${m[2]} ${m[4]}` : value;
}

function logLevelBadge(level) {
    const cls = {
        CRITICAL: 'badge-danger', ERROR: 'badge-danger', WARNING: 'badge-warning',
        INFO: 'badge-info', DEBUG: 'badge-debug'
    }[level] || 'badge-info';
    const label = { CRITICAL: 'CRITIQUE', ERROR: 'ERREUR', WARNING: 'ALERTE', INFO: 'INFO', DEBUG: 'DÉTAIL' }[level] || level;
    return `<span class="badge ${cls}">${escapeHtml(label)}</span>`;
}

function logEntryHtml(entry, isNew = false) {
    const hasDetails = Boolean(entry.details);
    const classes = ['log-entry', `level-${entry.level}`];
    if (hasDetails) classes.push('has-details');
    if (isNew) classes.push('new');
    return `<div class="${classes.join(' ')}">
        <span class="log-time" title="${escapeHtml(entry.time)}">${escapeHtml(formatLogTime(entry.time))}</span>
        <span class="log-level">${logLevelBadge(entry.level)}</span>
        <span class="log-logger" title="${escapeHtml(entry.logger)}">${escapeHtml(shortLogger(entry.logger))}</span>
        <span class="log-message">${escapeHtml(entry.message)}${hasDetails ? '<span class="log-more">▸ détails</span>' : ''}</span>
        ${hasDetails ? `<pre class="log-details" hidden>${escapeHtml(entry.details)}</pre>` : ''}
    </div>`;
}

function logsQueryString(extra = {}) {
    const params = new URLSearchParams();
    if (logsState.levels) params.set('level', logsState.levels);
    if (logsState.logger) params.set('logger', logsState.logger);
    if (logsState.query) params.set('q', logsState.query);
    params.set('limit', LOGS_LIMIT);
    Object.entries(extra).forEach(([key, value]) => params.set(key, value));
    return params.toString();
}

function updateLevelPill(level) {
    const pill = document.getElementById('level-pill');
    if (!pill || !level) return;
    const detailed = level === 'DEBUG';
    pill.textContent = 'Niveau : ' + (detailed ? 'détaillé' : 'normal');
    pill.classList.toggle('debug', detailed);
}

function formatSize(bytes) {
    if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1).replace('.', ',') + ' Mo';
    if (bytes >= 1024) return Math.round(bytes / 1024) + ' Ko';
    return bytes + ' o';
}

function updateLogsStatus(extra) {
    const status = document.getElementById('logs-status');
    const count = logsState.entries.length;
    const parts = [`${count} entrée${count > 1 ? 's' : ''} affichée${count > 1 ? 's' : ''}`];
    if (count >= LOGS_LIMIT && !logsState.live) parts.push(`les ${LOGS_LIMIT} plus récentes`);
    if (extra) parts.push(extra);
    parts.push('mis à jour à ' + new Date().toLocaleTimeString('fr-FR'));
    status.textContent = parts.join(' · ');
}

function renderAllLogs() {
    const list = document.getElementById('log-list');
    if (!logsState.entries.length) {
        const filtered = logsState.levels || logsState.logger || logsState.query;
        list.innerHTML = `<div class="no-data">${filtered ? 'Aucune entrée ne correspond aux filtres' : 'Le journal est vide'}</div>`;
        return;
    }
    list.innerHTML = logsState.entries.map(entry => logEntryHtml(entry)).join('');
}

function populateLoggerFilter(loggers) {
    const select = document.getElementById('logger-filter');
    const current = select.value;
    const options = new Set(loggers);
    // Regroupements utiles (ex. « library » pour tous les modules de la bibliothèque)
    loggers.forEach(name => {
        const m = /^blueprints\.([^.]+)\./.exec(name);
        if (m) options.add(`blueprints.${m[1]}`);
    });
    select.innerHTML = '<option value="">Tous les modules</option>' + [...options].sort().map(name =>
        `<option value="${escapeHtml(name)}">${escapeHtml(shortLogger(name))}</option>`).join('');
    select.value = options.has(current) ? current : '';
}

async function loadLogs(withMeta = false) {
    const requestId = ++logsState.requestId;
    try {
        const response = await fetch('/api/logs?' + logsQueryString(withMeta ? { meta: 1 } : {}));
        const data = await response.json();
        if (requestId !== logsState.requestId) return;   // réponse dépassée
        if (!data.success) throw new Error(data.error || 'Erreur');
        logsState.entries = data.entries.reverse();
        logsState.lastTime = logsState.entries.length ? logsState.entries[0].time : logsState.lastTime;
        updateLevelPill(data.level);
        if (data.loggers) populateLoggerFilter(data.loggers);
        renderAllLogs();
        updateLogsStatus(data.size !== undefined ? 'journal : ' + formatSize(data.size) : '');
    } catch (error) {
        document.getElementById('log-list').innerHTML =
            `<div class="no-data">Impossible de lire le journal : ${escapeHtml(error.message)}</div>`;
    }
}

async function pollLogs() {
    if (!logsState.live || document.hidden) return;
    const requestId = logsState.requestId;
    try {
        const extra = logsState.lastTime ? { since: logsState.lastTime } : {};
        const response = await fetch('/api/logs?' + logsQueryString(extra));
        const data = await response.json();
        if (requestId !== logsState.requestId || !data.success) return;
        updateLevelPill(data.level);
        if (!data.entries.length) { updateLogsStatus(); return; }

        const fresh = data.entries.reverse();
        const list = document.getElementById('log-list');
        if (!logsState.entries.length) list.innerHTML = '';

        // Garder la lecture en place si l'utilisateur a fait défiler la page
        const scrolledBefore = window.scrollY;
        const heightBefore = document.documentElement.scrollHeight;
        list.insertAdjacentHTML('afterbegin', fresh.map(entry => logEntryHtml(entry, true)).join(''));
        if (scrolledBefore > 0) {
            window.scrollTo(0, scrolledBefore + document.documentElement.scrollHeight - heightBefore);
        }

        logsState.entries = fresh.concat(logsState.entries);
        logsState.lastTime = logsState.entries[0].time;
        while (logsState.entries.length > LOGS_MAX_DISPLAYED) {
            logsState.entries.pop();
            list.lastElementChild?.remove();
        }
        updateLogsStatus();
    } catch (error) {
        // Serveur momentanément injoignable : nouvel essai au prochain tour
    }
}

function setLive(enabled) {
    logsState.live = enabled;
    const toggle = document.getElementById('live-toggle');
    toggle.classList.toggle('active', enabled);
    toggle.setAttribute('aria-pressed', String(enabled));
    clearInterval(logsState.timer);
    if (enabled) logsState.timer = setInterval(pollLogs, LIVE_INTERVAL_MS);
}

document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('level-filter').addEventListener('click', event => {
        const button = event.target.closest('button[data-levels]');
        if (!button) return;
        document.querySelectorAll('#level-filter button').forEach(b => b.classList.toggle('active', b === button));
        logsState.levels = button.dataset.levels;
        loadLogs();
    });

    document.getElementById('logger-filter').addEventListener('change', event => {
        logsState.logger = event.target.value;
        loadLogs();
    });

    let searchTimer = null;
    document.getElementById('logs-query').addEventListener('input', event => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
            logsState.query = event.target.value.trim();
            loadLogs();
        }, 300);
    });

    document.getElementById('live-toggle').addEventListener('click', () => {
        setLive(!logsState.live);
        if (logsState.live) pollLogs();
    });

    // Afficher / masquer la trace d'une entrée
    document.getElementById('log-list').addEventListener('click', event => {
        const entry = event.target.closest('.log-entry.has-details');
        if (!entry || window.getSelection().toString()) return;
        const details = entry.querySelector('.log-details');
        details.hidden = !details.hidden;
        entry.querySelector('.log-more').textContent = details.hidden ? '▸ détails' : '▾ détails';
    });

    loadLogs(true);
    setLive(true);
});
