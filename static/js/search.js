/**
 * Recherche de volumes sur Prowlarr.
 * Les fonctions d'affichage des résultats sont aussi utilisées par la page Découvrir.
 */

let currentResults = [];
let allResults = [];

function formatBytes(bytes) {
    if (!bytes) return '';
    const b = parseInt(bytes);
    if (b < 1024) return b + ' o';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' Ko';
    if (b < 1073741824) return (b / 1048576).toFixed(1) + ' Mo';
    return (b / 1073741824).toFixed(2) + ' Go';
}

function safeUrl(url) {
    // N'autorise que les liens http(s)/magnet (jamais javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}

/**
 * Carte d'un résultat Prowlarr. Le lien passe par data-link, jamais dans le code du onclick.
 */
function prowlarrResultHtml(result) {
    const meta = [];
    meta.push(`<span class="result-category">${escapeHtml(result.indexer || 'Prowlarr')}</span>`);
    if (result.tracker) {
        meta.push(result.info_url
            ? `<a href="${safeUrl(result.info_url)}" target="_blank" rel="noopener">${escapeHtml(result.tracker)}</a>`
            : `<span>${escapeHtml(result.tracker)}</span>`);
    }
    if (result.size) meta.push(`<span>${formatBytes(result.size)}</span>`);
    if (result.seeders > 0) meta.push(`<span class="text-success">${result.seeders} seeders</span>`);
    const peers = result.peers ?? result.leechers;
    if (peers > 0) meta.push(`<span>${peers} pairs</span>`);
    if (result.publish_date) {
        const date = new Date(result.publish_date);
        if (!isNaN(date)) meta.push(`<span>${date.toLocaleDateString('fr-FR')}</span>`);
    }

    const downloadUrl = result.download_url || result.link || '';
    const actions = [];
    if (downloadUrl) {
        actions.push(`<button class="add-button" data-link="${escapeHtml(downloadUrl)}"
            onclick="addTorrentToQbittorrent(this.dataset.link, this)">Envoyer à qBittorrent</button>`);
        actions.push(`<a class="copy-button" href="${safeUrl(downloadUrl)}" target="_blank" rel="noopener">Fichier .torrent</a>`);
    }
    if (result.info_url && result.info_url !== downloadUrl) {
        actions.push(`<a class="copy-button" href="${safeUrl(result.info_url)}" target="_blank" rel="noopener">Page source</a>`);
    }

    return `
        <div class="result-card">
            <div class="result-content">
                <div class="result-title">${escapeHtml(result.title)}</div>
                <div class="result-meta">${meta.join('')}</div>
                ${result.description ? `<div class="description">${escapeHtml(result.description)}</div>` : ''}
            </div>
            ${actions.length ? `<div class="result-actions">${actions.join('')}</div>` : ''}
        </div>`;
}

async function searchProwlarr() {
    const query = document.getElementById('searchInput').value.trim();
    const volume = document.getElementById('volumeInput').value;

    if (!query) {
        showMessage('Entrez au moins un titre', 'warning');
        document.getElementById('searchInput').focus();
        return;
    }

    const resultsDiv = document.getElementById('results');
    resultsDiv.innerHTML = '<div class="loading"><div class="spinner"></div>Recherche sur Prowlarr…</div>';
    document.getElementById('filterBox').hidden = true;

    try {
        const params = new URLSearchParams({ query });
        if (volume) params.append('volume', volume);

        const response = await fetch(`/api/prowlarr/search?${params}`);
        const data = await response.json();

        if (data.error) {
            resultsDiv.innerHTML = `
                <div class="alert alert-error">
                    ${escapeHtml(data.error)}
                    · <a href="/settings">Configurer Prowlarr</a>
                </div>`;
            return;
        }

        allResults = data.results || [];
        document.getElementById('filterInput').value = '';
        currentResults = allResults;
        displayProwlarrResults(currentResults);

        if (allResults.length > 0) {
            document.getElementById('filterBox').hidden = false;
            updateFilterStats();
        }
    } catch (error) {
        resultsDiv.innerHTML = `<div class="alert alert-error">Erreur : ${escapeHtml(error.message)}</div>`;
    }
}

function filterResults() {
    const filterText = document.getElementById('filterInput').value.toLowerCase();

    currentResults = !filterText ? allResults : allResults.filter(result =>
        (result.title || '').toLowerCase().includes(filterText) ||
        (result.indexer || '').toLowerCase().includes(filterText));

    displayProwlarrResults(currentResults);
    updateFilterStats();
}

function clearFilter() {
    document.getElementById('filterInput').value = '';
    filterResults();
}

function updateFilterStats() {
    document.getElementById('filteredCount').textContent = currentResults.length;
    document.getElementById('totalCount').textContent = allResults.length;
}

function displayProwlarrResults(results) {
    const resultsDiv = document.getElementById('results');

    if (results.length === 0) {
        resultsDiv.innerHTML = `
            <div class="no-data">
                <h3>Aucun résultat</h3>
                <p>Essayez d'autres mots-clés ou modifiez le filtre.</p>
            </div>`;
        return;
    }

    resultsDiv.innerHTML = `<div class="result-list">${results.map(prowlarrResultHtml).join('')}</div>`;
}

async function copyAllLinks(button) {
    const links = currentResults.map(r => r.download_url || r.link || r.guid).filter(Boolean);
    try {
        await navigator.clipboard.writeText(links.join('\n'));
        showMessage(`${links.length} lien(s) copié(s)`, 'success');
    } catch (error) {
        showMessage('Copie impossible : ' + error.message, 'error');
    }
}

function flashButton(button, text, ok, originalText) {
    button.textContent = text;
    button.classList.add(ok ? 'btn-feedback-ok' : 'btn-feedback-error');
    setTimeout(() => {
        button.textContent = originalText;
        button.disabled = false;
        button.classList.remove('btn-feedback-ok', 'btn-feedback-error');
    }, 3000);
}

// Ajouter un torrent à qBittorrent avec la catégorie par défaut
async function addTorrentToQbittorrent(torrentUrl, button) {
    const originalText = button.textContent;
    button.textContent = 'Envoi…';
    button.disabled = true;

    try {
        const configResponse = await fetch('/api/qbittorrent/config');
        const config = await configResponse.json();

        const payload = { torrent_url: torrentUrl };
        if (config.default_category) payload.category = config.default_category;

        const response = await fetch('/api/qbittorrent/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        const data = await response.json();

        if (!data.success) throw new Error(data.error || 'Erreur inconnue');
        flashButton(button, 'Ajouté', true, originalText);
    } catch (error) {
        flashButton(button, 'Erreur', false, originalText);
        showMessage('Erreur : ' + error.message, 'error', 6000);
    }
}
