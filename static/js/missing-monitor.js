/**
 * Missing volume monitoring
 */

// Global variables
let currentLibrariesData = [];
let currentSeriesData = [];
let currentSearchResults = [];
let currentHistoryData = [];
let selectedLibraries = [];

// Initialisation
document.addEventListener('DOMContentLoaded', function() {
    console.log('🚀 DOMContentLoaded triggered - Initializing missing-monitor page');
    
    try {
        initializeTabs();
        console.log('✅ Tabs initialized');
    } catch (e) {
        console.error('❌ Erreur initializeTabs:', e);
    }
    
    try {
        loadStats();
        console.log('✅ Stats loaded');
    } catch (e) {
        console.error('❌ Erreur loadStats:', e);
    }
    
    try {
        loadLibraries();
        // Initialise the default filter
        document.getElementById('filter-all-series')?.classList.add('active');
        console.log('✅ Libraries loaded');
    } catch (e) {
        console.error('❌ Erreur loadLibraries:', e);
    }
    
    try {
        loadDownloadHistory();
        console.log('✅ Download history loaded');
    } catch (e) {
        console.error('❌ Erreur loadDownloadHistory:', e);
    }
    
    // Configuration moved to /settings - no longer loading here
    console.log('✅ Configuration is now managed in /settings');
    
    // Search events with checks
    const seriesSearch = document.getElementById('series-search');
    if (seriesSearch) {
        seriesSearch.addEventListener('input', filterSeries);
        console.log('✅ Series search listener added');
    } else {
        console.warn('⚠️ series-search element not found');
    }
    
    const seriesStatusFilter = document.getElementById('series-status-filter');
    if (seriesStatusFilter) {
        seriesStatusFilter.addEventListener('change', filterSeries);
        console.log('✅ Series status filter listener added');
    } else {
        console.warn('⚠️ series-status-filter element not found');
    }
    
    const seriesBadgesFilter = document.getElementById('series-badges-filter');
    if (seriesBadgesFilter) {
        seriesBadgesFilter.addEventListener('change', filterSeries);
        console.log('✅ Series badges filter listener added');
    } else {
        console.warn('⚠️ series-badges-filter element not found');
    }
    
    const historyFilter = document.getElementById('history-filter');
    if (historyFilter) {
        historyFilter.addEventListener('change', filterHistory);
        console.log('✅ History filter listener added');
    } else {
        console.warn('⚠️ history-filter element not found');
    }
    
    console.log('🎉 Page initialization complete');
});

// ========== TAB MANAGEMENT ==========

function initializeTabs() {
    const tabButtons = document.querySelectorAll('.tab-button');
    const tabPanes = document.querySelectorAll('.tab-pane');
    
    console.log('initializeTabs called - found', tabButtons.length, 'buttons and', tabPanes.length, 'panes');
    
    tabButtons.forEach(button => {
        button.addEventListener('click', function(e) {
            // Skip if not a real tab button (e.g., configuration link)
            if (!this.hasAttribute('data-tab')) {
                console.log('Skipping non-tab button');
                return;
            }
            
            e.preventDefault();
            const tabName = this.getAttribute('data-tab');
            console.log('Tab clicked:', tabName);
            
            // Remove active from every button and pane
            tabButtons.forEach(btn => btn.classList.remove('active'));
            tabPanes.forEach(pane => pane.classList.remove('active'));
            
            // Add active to the clicked button and pane
            this.classList.add('active');
            const targetPane = document.getElementById(tabName);
            console.log('Target pane:', targetPane ? 'Found' : 'Not found');
            if (targetPane) {
                targetPane.classList.add('active');
            }
        });
    });
}

// ========== STATS ==========

async function loadStats() {
    try {
        const response = await fetch('/api/missing-monitor/stats');
        const data = await response.json();
        
        if (data.success) {
            document.getElementById('monitored-count').textContent = data.monitored_series || 0;
            document.getElementById('missing-count').textContent = data.total_missing_volumes || 0;
            document.getElementById('download-count').textContent = data.recent_downloads.length || 0;
            
            // Show the recent downloads
            displayRecentDownloads(data.recent_downloads);
        }
    } catch (error) {
        console.error('Erreur chargement stats:', error);
    }
}

function displayRecentDownloads(downloads) {
    const container = document.getElementById('recent-downloads');
    
    if (!downloads || downloads.length === 0) {
        container.innerHTML = '<p class="no-data">' + t('Aucun téléchargement pour le moment') + '</p>';
        return;
    }
    
    container.innerHTML = downloads.map(dl => {
        const date = new Date(dl.created_at).toLocaleDateString(uiLocale());
        return `
            <div class="download-item ${dl.success ? 'success' : 'error'}">
                <div class="result-title">${t('{title} — vol. {volume_number}', {title: escapeHtml(dl.title), volume_number: escapeHtml(dl.volume_number)})}</div>
                <div class="result-meta">
                    <span class="badge ${dl.success ? 'badge-success' : 'badge-danger'}">${dl.success ? t('Envoyé') : t('Échec')}</span>
                    <span>${escapeHtml(dl.client)}</span>
                    <span>${date}</span>
                </div>
                ${dl.message ? `<div class="result-message">${escapeHtml(dl.message)}</div>` : ''}
            </div>
        `;
    }).join('');
}

function refreshStats() {
    showMessage(t('Rafraîchissement en cours...'), 'info');
    loadStats();
    loadLibraries();
    loadDownloadHistory();
}

// ========== LIBRARIES ==========

async function loadLibraries() {
    try {
        const response = await fetch('/api/missing-monitor/libraries');
        const data = await response.json();
        
        if (data.success) {
            currentLibrariesData = data.libraries;
            
            // Get the selected libraries
            selectedLibraries = data.libraries
                .filter(lib => lib.monitored === 1)
                .map(lib => lib.id);
            
            displayLibrariesSelection();
            
            // Load the series of the selected libraries
            await loadSeriesForSelectedLibraries();
        }
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

function displayLibrariesSelection() {
    const container = document.getElementById('libraries-selection');
    
    if (currentLibrariesData.length === 0) {
        container.innerHTML = '<p class="no-data">' + t('Aucune bibliothèque trouvée') + '</p>';
        return;
    }
    
    container.innerHTML = currentLibrariesData.map(lib => {
        const isSelected = selectedLibraries.includes(lib.id);
        const selectedClass = isSelected ? 'selected' : '';
        
        return `
            <label class="library-card ${selectedClass}">
                <input type="checkbox" class="library-checkbox" ${isSelected ? 'checked' : ''} 
                       onchange="toggleLibrarySelection(${lib.id})">
                <span>
                    <span class="library-name">${escapeHtml(lib.name)}</span>
                    <span class="library-info">${t('{count} série(s)', {count: lib.total_series})}</span>
                </span>
            </label>
        `;
    }).join('');
}

async function toggleLibrarySelection(libraryId) {
    const index = selectedLibraries.indexOf(libraryId);
    const isCurrentlySelected = index !== -1;
    const newState = !isCurrentlySelected;
    
    try {
        // Call the API to update the monitoring state
        const response = await fetch(`/api/missing-monitor/libraries/${libraryId}/monitor`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: newState })
        });
        
        const result = await response.json();
        if (result.success) {
            // Update the local list
            if (newState) {
                if (!selectedLibraries.includes(libraryId)) {
                    selectedLibraries.push(libraryId);
                }
            } else {
                if (index !== -1) {
                    selectedLibraries.splice(index, 1);
                }
            }
            
            // Reload the series
            await loadSeriesForSelectedLibraries();
            
            // Refresh the library display
            displayLibrariesSelection();
            
            showMessage(newState ? t('Bibliothèque sélectionnée') : t('Bibliothèque désélectionnée'), 'success');
        }
    } catch (error) {
        console.error('Erreur modification bibliothèque:', error);
        showMessage(t('Erreur lors de la mise à jour'), 'error');
    }
}

// Monitoring choices made on this page ({series id: 0|1}): applied again on each
// load, so that a response read before the save does not undo them
const monitorChoices = new Map();
let seriesLoadToken = 0;

async function loadSeriesForSelectedLibraries() {
    // Only the latest load started updates the list
    const token = ++seriesLoadToken;
    if (selectedLibraries.length === 0) {
        currentSeriesData = [];
        filterSeries();
        return;
    }

    try {
        const responses = await Promise.all(selectedLibraries.map(libraryId =>
            fetch(`/api/missing-monitor/libraries/${libraryId}/series`).then(r => r.json())));
        if (token !== seriesLoadToken) return;

        const allSeries = [];
        responses.forEach(data => {
            if (data.success) allSeries.push(...data.series);
        });
        allSeries.forEach(s => {
            if (monitorChoices.has(s.id)) s.enabled = monitorChoices.get(s.id);
        });
        currentSeriesData = allSeries;
        filterSeries();
    } catch (error) {
        console.error('Erreur chargement séries:', error);
    }
}

// ========== MONITORED SERIES ==========

async function loadMonitoredSeries() {
    // Legacy function - now replaced by loadLibraries() and selective loading
    // Kept for compatibility
    await loadLibraries();
}

function filterSeries() {
    const searchTerm = document.getElementById('series-search').value.toLowerCase();
    const statusFilter = document.getElementById('series-status-filter').value;
    const monitoredFilter = sessionStorage.getItem('monitoredFilter') || 'all';
    
    let filtered = currentSeriesData;
    
    // Search filter
    if (searchTerm) {
        filtered = filtered.filter(s => 
            s.title.toLowerCase().includes(searchTerm)
        );
    }
    
    // State filter: missing volumes (gaps + volumes announced by
    // MangaBaka after the last owned one), complete, or still publishing
    if (statusFilter === 'missing') {
        filtered = filtered.filter(s => missingVolumesOf(s).length > 0);
    } else if (statusFilter === 'complete') {
        filtered = filtered.filter(s => missingVolumesOf(s).length === 0);
    } else if (statusFilter === 'ongoing') {
        filtered = filtered.filter(s => (s.mangabaka_status || '').toLowerCase() === 'en cours');
    }
    
    // Monitored status filter
    if (monitoredFilter === 'monitored') {
        filtered = filtered.filter(s => s.enabled !== 0);
    } else if (monitoredFilter === 'not-monitored') {
        filtered = filtered.filter(s => s.enabled === 0);
    }
    
    displaySeriesGrid(filtered);
}

function filterByMonitoredStatus(status) {
    sessionStorage.setItem('monitoredFilter', status);
    
    // Update the button styles
    document.getElementById('filter-all-series')?.classList.remove('active');
    document.getElementById('filter-monitored')?.classList.remove('active');
    document.getElementById('filter-not-monitored')?.classList.remove('active');
    
    if (status === 'monitored') {
        document.getElementById('filter-monitored')?.classList.add('active');
    } else if (status === 'not-monitored') {
        document.getElementById('filter-not-monitored')?.classList.add('active');
    } else {
        document.getElementById('filter-all-series')?.classList.add('active');
    }
    
    filterSeries();
}

// Series sheet in a window, without leaving the page (Ctrl/middle click:
// the link opens the library in a new tab)
function openSeriesSheet(event, seriesId) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return true;
    event.preventDefault();
    viewSeries(seriesId);
    return false;
}

// When the sheet closes, refresh the list (volumes, scan, one-shot…)
const closeSeriesSheet = closeModal;
closeModal = function () {
    closeSeriesSheet();
    loadSeriesForSelectedLibraries();
};

function missingVolumesOf(series) {
    let missing = series.missing_volumes;
    if (typeof missing === 'string') {
        try {
            missing = JSON.parse(missing);
        } catch (e) {
            missing = [];
        }
    }
    return Array.isArray(missing) ? missing : [];
}

// Series shown in the list (selected libraries, filters applied)
let shownSeries = [];

function displaySeriesGrid(series) {
    shownSeries = series;
    const grid = document.getElementById('monitor-series-list');
    
    if (series.length === 0) {
        grid.innerHTML = '<p class="no-data">' + t('Aucune série trouvée') + '</p>';
        return;
    }
    
    grid.innerHTML = series.map(s => {
        const missingVols = missingVolumesOf(s);
        const missingVolsStr = missingVols.join(', ');
        const missingCount = missingVols.length;
        const isMonitored = s.enabled !== 0; // 0 = not monitored, 1 = monitored
        const volumes = s.mangabaka_total_volumes
            ? t('{count} / {total} volumes', {count: s.total_local, total: s.mangabaka_total_volumes})
            : t('{count} volume(s)', {count: s.total_local});

        return `
            <div class="monitor-row${isMonitored ? '' : ' off'}">
                <div class="monitor-row-info">
                    <a class="series-title" href="/library/${Number(s.library_id)}?series=${Number(s.id)}"
                       title="${t('Ouvrir la fiche')}" onclick="return openSeriesSheet(event, ${Number(s.id)})">${escapeHtml(s.title)}</a>
                    <div class="series-info">
                        ${volumes}
                        ${missingCount > 0 ? ` · <span class="series-missing">${t('{missingCount} manquant(s) : {missingVolsStr}', {missingCount, missingVolsStr: escapeHtml(missingVolsStr)})}</span>` : ''}
                    </div>
                </div>
                <button type="button" class="switch" role="switch" aria-checked="${isMonitored}"
                        title="${isMonitored ? t('Arrêter la surveillance') : t('Surveiller cette série')}"
                        onclick="configureSeriesMonitor(${s.id})">
                    <span class="switch-label">${isMonitored ? t('Suivie') : t('Non suivie')}</span>
                </button>
            </div>
        `;
    }).join('');
}

async function configureSeriesMonitor(seriesId) {
    const series = currentSeriesData.find(s => s.id === seriesId);
    if (!series) return;

    // Toggle the switch at once, undone if the save fails
    const previous = series.enabled;
    const newState = series.enabled === 0;
    setMonitorState(seriesId, newState ? 1 : 0);

    try {
        const response = await fetch(`/api/missing-monitor/series/${seriesId}/monitor`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                enabled: newState,
                search_sources: ['prowlarr'],
                auto_download_enabled: true
            })
        });
        const data = await response.json();
        if (!data.success) throw new Error(data.error || `HTTP ${response.status}`);
        showMessage(newState ? t('Surveillance activée pour {title}', {title: series.title}) : t('Surveillance désactivée pour {title}', {title: series.title}), 'success');
        loadStats();
    } catch (error) {
        console.error('Erreur:', error);
        setMonitorState(seriesId, previous);
        showMessage(t('Erreur de configuration :') + ' ' + error.message, 'error');
    }
}

// Monitors (or stops monitoring) every series shown, in one request
async function monitorShownSeries(enabled) {
    const targets = shownSeries.filter(s => (s.enabled !== 0) !== enabled);
    if (!shownSeries.length) {
        showMessage(t('Aucune série affichée : sélectionnez une bibliothèque'), 'warning');
        return;
    }
    if (!targets.length) {
        showMessage(enabled ? t('Toutes les séries affichées sont déjà suivies')
                            : t('Aucune des séries affichées n\'est suivie'), 'info');
        return;
    }
    const question = enabled
        ? t('Suivre les {count} série(s) affichée(s) qui ne le sont pas encore ?', {count: targets.length})
          + '\n\n' + t('Si le téléchargement automatique est activé, la prochaine vérification pourra envoyer leurs volumes manquants.')
        : t('Arrêter la surveillance des {count} série(s) affichée(s) ?', {count: targets.length});
    if (!await showConfirm(question, {kind: 'warning', okLabel: enabled ? t('Tout suivre') : t('Ne plus rien suivre')})) return;

    try {
        const response = await fetch('/api/missing-monitor/series/monitor', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ series_ids: targets.map(s => s.id), enabled })
        });
        const data = await response.json();
        if (!data.success) throw new Error(data.error || `HTTP ${response.status}`);
        targets.forEach(s => {
            monitorChoices.set(s.id, enabled ? 1 : 0);
            s.enabled = enabled ? 1 : 0;
        });
        filterSeries();
        loadStats();
        showMessage(enabled ? t('{count} série(s) suivie(s)', {count: data.count})
                            : t('Surveillance arrêtée pour {count} série(s)', {count: data.count}), 'success');
    } catch (error) {
        showMessage(t('Erreur de configuration :') + ' ' + error.message, 'error');
    }
}

function setMonitorState(seriesId, enabled) {
    monitorChoices.set(seriesId, enabled);
    // The list may have been reloaded meanwhile: look for the up-to-date series
    const series = currentSeriesData.find(s => s.id === seriesId);
    if (series) series.enabled = enabled;
    filterSeries();
}

// ========== SEARCH ==========

async function searchVolume() {
    const title = document.getElementById('search-title').value.trim();
    const volume = document.getElementById('search-volume').value;
    
    if (!title || !volume) {
        showMessage(t('Veuillez remplir tous les champs'), 'error');
        return;
    }
    
    const sources = Array.from(document.querySelectorAll('input[name="search-source"]:checked'))
        .map(el => el.value);
    
    if (sources.length === 0) {
        showMessage(t('Sélectionnez au moins une source'), 'error');
        return;
    }
    
    showMessage(t('Recherche en cours...'), 'info');
    
    try {
        const response = await fetch('/api/missing-monitor/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                title: title,
                volume_num: parseInt(volume),
                sources: sources
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            currentSearchResults = data.results;
            displaySearchResults(data.results, data.query);
            showMessage(t('{results_count} résultat(s) trouvé(s)', {results_count: data.results_count}), 'success');
        } else {
            showMessage(t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur recherche:', error);
        showMessage(t('Erreur de recherche'), 'error');
    }
}

function displaySearchResults(results, query) {
    const section = document.getElementById('search-results-section');
    const container = document.getElementById('search-results');
    const noResults = document.getElementById('no-search-yet');
    
    if (!results || results.length === 0) {
        section.style.display = 'none';
        if (noResults) noResults.style.display = 'block';
        showMessage(t('Aucun résultat trouvé'), 'info');
        return;
    }
    
    if (noResults) noResults.style.display = 'none';
    section.style.display = 'block';
    
    displaySortedResults(results);
    
    // Check the aMule status to show/hide the buttons
    checkEmuleStatus();
}

function displaySortedResults(results) {
    const container = document.getElementById('search-results');
    
    // Group by source
    const grouped = {};
    results.forEach(result => {
        const source = result.source || 'autre';
        if (!grouped[source]) {
            grouped[source] = [];
        }
        grouped[source].push(result);
    });
    
    // Standard priority order
    const sourceOrder = ['prowlarr'];
    
    let html = '';
    
    // Show in priority order
    sourceOrder.forEach(source => {
        if (!grouped[source] || grouped[source].length === 0) return;
        
        const sourceResults = grouped[source];
        html += `<div class="source-group"><div class="source-title">${t('{source} · {count} résultat(s)', {source: escapeHtml(source), count: sourceResults.length})}</div>`;

        sourceResults.forEach(result => {
            const seeders = result.seeders ? `${result.seeders} seeders` : '';
            const size = result.size ? `${(result.size / 1073741824).toFixed(2)} Go` : '';
            // Link passed through a data- attribute: never interpreted as code
            const actionButtons = result.source === 'prowlarr' ? `
                <a href="${safeUrl(result.link)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm">${t('Torrent')}</a>
                <button class="btn btn-sm" data-link="${escapeHtml(result.link)}"
                        onclick="addTorrentToQbittorrent(this.dataset.link, this)">qBittorrent</button>
            ` : '';

            html += `
                <div class="result-item">
                    <div class="result-title">${escapeHtml(result.title)}</div>
                    <div class="result-meta">
                        ${result.indexer ? `<span>${escapeHtml(result.indexer)}</span>` : ''}
                        ${seeders ? `<span>${seeders}</span>` : ''}
                        ${size ? `<span>${size}</span>` : ''}
                    </div>
                    <div class="result-actions">${actionButtons}</div>
                </div>
            `;
        });

        html += '</div>';
    });

    // Show the other sources if there are any
    Object.keys(grouped).forEach(source => {
        if (!sourceOrder.includes(source)) {
            html += `<div class="source-title">${escapeHtml(source)}</div>`;
            grouped[source].forEach(result => {
                html += `<div class="result-item">${escapeHtml(result.title)}</div>`;
            });
        }
    });
    
    const container_el = document.getElementById('search-results');
    if (container_el) {
        container_el.innerHTML = html;
    }
}

// ========== DOWNLOAD MODAL ==========

function openDownloadModal(link, title, volume) {
    document.getElementById('modal-link').value = link;
    document.getElementById('modal-title').value = title || '';
    document.getElementById('modal-volume').value = volume || '';
    document.getElementById('download-modal').classList.add('show');
}

function closeDownloadModal() {
    document.getElementById('download-modal').classList.remove('show');
}

async function confirmDownload() {
    const link = document.getElementById('modal-link').value.trim();
    const title = document.getElementById('modal-title').value.trim();
    const volume = document.getElementById('modal-volume').value;
    
    if (!link) {
        showMessage(t('Veuillez fournir un lien'), 'error');
        return;
    }
    
    showMessage(t('Envoi du téléchargement...'), 'info');
    
    try {
        const response = await fetch('/api/missing-monitor/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                link: link,
                title: title,
                volume_num: parseInt(volume) || 0
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            showMessage(data.message || t('Téléchargement envoyé'), 'success');
            closeDownloadModal();
            loadStats();
        } else {
            showMessage(t('Erreur:') + ' ' + data.message, 'error');
        }
    } catch (error) {
        console.error('Erreur:', error);
        showMessage(t('Erreur envoi téléchargement'), 'error');
    }
}

// ========== HISTORY ==========

async function loadDownloadHistory() {
    try {
        const response = await fetch('/api/missing-monitor/history?limit=50');
        const data = await response.json();
        
        if (data.success) {
            currentHistoryData = data.history;
            filterHistory();
        }
    } catch (error) {
        console.error('Erreur chargement historique:', error);
    }
}

function filterHistory() {
    const filter = document.getElementById('history-filter').value;
    
    let filtered = currentHistoryData;
    
    if (filter === 'success') {
        filtered = filtered.filter(h => h.success);
    } else if (filter === 'error') {
        filtered = filtered.filter(h => !h.success);
    }
    
    displayHistory(filtered);
}

function displayHistory(history) {
    const container = document.getElementById('history-list');
    
    if (!history || history.length === 0) {
        container.innerHTML = '<p class="no-data">' + t('Aucun historique disponible') + '</p>';
        return;
    }
    
    container.innerHTML = history.map(item => {
        const date = new Date(item.created_at).toLocaleDateString(uiLocale(), {
            year: 'numeric',
            month: 'long',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
        
        return `
            <div class="history-item ${item.success ? 'success' : 'error'}">
                <div class="history-info">
                    <div class="history-title">${t('{title} — vol. {volume_number}', {title: escapeHtml(item.title), volume_number: escapeHtml(item.volume_number)})}</div>
                    <div class="history-meta">
                        ${escapeHtml(item.client)} • ${escapeHtml(item.message)}
                    </div>
                </div>
                <div class="history-date">${date}</div>
            </div>
        `;
    }).join('');
}

// ========== CONFIGURATION ==========

async function loadConfig() {
    try {
        const response = await fetch('/api/missing-monitor/config');
        const config = await response.json();
        
        // Safety checks before accessing the elements
        const configEnabled = document.getElementById('config-enabled');
        const configAutoCheck = document.getElementById('config-auto-check');
        const configInterval = document.getElementById('config-interval');
        const configIntervalUnit = document.getElementById('config-interval-unit');
        const configClient = document.getElementById('config-client');
        const configMonitorMissing = document.getElementById('config-monitor-missing');
        const configMissingSearch = document.getElementById('config-missing-search');
        const configMissingAutoDownload = document.getElementById('config-missing-auto-download');
        const configMonitorNew = document.getElementById('config-monitor-new');
        const configNewSearch = document.getElementById('config-new-search');
        const configNewAutoDownload = document.getElementById('config-new-auto-download');
        const configMangaBakaCheck = document.getElementById('config-mangabaka-check');
        
        // General settings
        if (configEnabled) configEnabled.checked = config.enabled || false;
        if (configAutoCheck) configAutoCheck.checked = config.auto_check_enabled || false;
        if (configInterval) configInterval.value = config.auto_check_interval || 60;
        if (configIntervalUnit) configIntervalUnit.value = config.auto_check_interval_unit || t('minutes');
        if (configClient) configClient.value = config.preferred_client || 'qbittorrent';
        
        // Check the sources
        (config.search_sources || ['prowlarr']).forEach(source => {
            const el = document.querySelector(`input[name="source"][value="${source}"]`);
            if (el) el.checked = true;
        });

        // Missing volume settings
        const missingVolumeConfig = config.monitor_missing_volumes || {};
        if (configMonitorMissing) configMonitorMissing.checked = missingVolumeConfig.enabled !== false;
        if (configMissingSearch) configMissingSearch.checked = missingVolumeConfig.search_enabled !== false;
        if (configMissingAutoDownload) configMissingAutoDownload.checked = missingVolumeConfig.auto_download_enabled || false;

        // New volume settings
        const newVolumeConfig = config.monitor_new_volumes || {};
        if (configMonitorNew) configMonitorNew.checked = newVolumeConfig.enabled || false;
        if (configNewSearch) configNewSearch.checked = newVolumeConfig.search_enabled !== false;
        if (configNewAutoDownload) configNewAutoDownload.checked = newVolumeConfig.auto_download_enabled || false;
        if (configMangaBakaCheck) configMangaBakaCheck.checked = newVolumeConfig.check_mangabaka_updates !== false;

        // Update the display of the sections
        updateAutoCheckUI();
        updateNewVolumesUI();
    } catch (error) {
        console.error('Erreur chargement config:', error);
    }
}

function updateAutoCheckUI() {
    const enabled = document.getElementById('config-auto-check');
    const settings = document.getElementById('auto-check-settings');
    if (enabled && settings) {
        settings.style.display = enabled.checked ? 'block' : 'none';
    }
}

function updateNewVolumesUI() {
    const enabled = document.getElementById('config-monitor-new');
    const settings = document.getElementById('new-volumes-settings');
    if (enabled && settings) {
        settings.style.display = enabled.checked ? 'block' : 'none';
    }
}

async function saveConfig() {
    try {
        const sources = Array.from(document.querySelectorAll('input[name="source"]:checked'))
            .map(el => el.value);
        
        const configEnabled = document.getElementById('config-enabled');
        const configAutoCheck = document.getElementById('config-auto-check');
        const configInterval = document.getElementById('config-interval');
        const configIntervalUnit = document.getElementById('config-interval-unit');
        const configClient = document.getElementById('config-client');
        const configMonitorMissing = document.getElementById('config-monitor-missing');
        const configMissingSearch = document.getElementById('config-missing-search');
        const configMissingAutoDownload = document.getElementById('config-missing-auto-download');
        const configMonitorNew = document.getElementById('config-monitor-new');
        const configNewSearch = document.getElementById('config-new-search');
        const configNewAutoDownload = document.getElementById('config-new-auto-download');
        const configMangaBakaCheck = document.getElementById('config-mangabaka-check');

        const config = {
            enabled: configEnabled?.checked || false,
            auto_check_enabled: configAutoCheck?.checked || false,
            auto_check_interval: parseInt(configInterval?.value) || 60,
            auto_check_interval_unit: configIntervalUnit?.value || t('minutes'),
            search_sources: sources,
            preferred_client: configClient?.value || 'qbittorrent',
            monitor_missing_volumes: {
                enabled: configMonitorMissing?.checked !== false,
                search_enabled: configMissingSearch?.checked !== false,
                auto_download_enabled: configMissingAutoDownload?.checked || false
            },
            monitor_new_volumes: {
                enabled: configMonitorNew?.checked || false,
                search_enabled: configNewSearch?.checked !== false,
                auto_download_enabled: configNewAutoDownload?.checked || false,
                check_mangabaka_updates: configMangaBakaCheck?.checked !== false
            }
        };
        
        const response = await fetch('/api/missing-monitor/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });
        
        const data = await response.json();
        
        if (data.success) {
            showMessage(t('Configuration sauvegardée'), 'success');
        } else {
            showMessage(t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur sauvegarde config:', error);
        showMessage(t('Erreur sauvegarde configuration'), 'error');
    }
}

// ========== MANUAL CHECK ==========

async function waitForBackgroundTask() {
    // Follows the background task until it ends; stops if the session expires
    while (true) {
        await new Promise(resolve => setTimeout(resolve, 2000));
        let response;
        try {
            response = await fetch('/api/tasks/status');
        } catch (error) {
            continue; // temporary network failure
        }
        if (response.status === 401) {
            throw new Error(t('Session expirée, reconnectez-vous'));
        }
        if (!response.ok) continue;
        const state = await response.json();
        if (!state.running) return state;
    }
}

async function runManualCheck() {
    showMessage(t('Vérification en cours...'), 'info');
    
    try {
        const response = await fetch('/api/missing-monitor/run-check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            // Automatic sending: according to the saved settings
            body: JSON.stringify({ search_enabled: true })
        });
        
        const data = await response.json();
        if (!data.success) {
            showMessage(t('Erreur:') + ' ' + data.error, 'error');
            return;
        }
        
        const state = await waitForBackgroundTask();
        if (state.error) {
            showMessage(t('Erreur:') + ' ' + state.error, 'error');
            return;
        }
        const stats = state.result || {};
        const errors = (stats.errors || []).length;
        showMessage(
            t('Vérification terminée:') + '\n' +
            '• ' + t('{total_series} séries analysées', {total_series: stats.total_series}) + '\n' +
            '• ' + t('{total_missing} volumes manquants trouvés', {total_missing: stats.total_missing}) + '\n' +
            '• ' + t('{searches_performed} recherches effectuées', {searches_performed: stats.searches_performed}) + '\n' +
            '• ' + t('{results_found} résultats trouvés', {results_found: stats.results_found}) + '\n' +
            '• ' + t('{downloads_sent} envoi(s) au client de téléchargement', {downloads_sent: stats.downloads_sent || 0}) +
            (stats.skipped_already_sent ? '\n• ' + t('{skipped_already_sent} déjà envoyé(s) récemment', {skipped_already_sent: stats.skipped_already_sent}) : '') +
            (stats.upgrades_searched ? '\n• ' + t('{found} meilleure(s) version(s) trouvée(s) pour {searched} volume(s) à améliorer', {found: stats.upgrades_found || 0, searched: stats.upgrades_searched}) : '') +
            (errors ? '\n• ⚠️ ' + t('{errors} erreur(s) de recherche', {errors}) : ''),
            errors ? 'warning' : 'success'
        );
        loadStats();
        loadDownloadHistory();
    } catch (error) {
        console.error('Erreur vérification:', error);
        showMessage(t('Erreur lors de la vérification:') + ' ' + error.message, 'error');
    }
}

// ========== UTILITIES ==========

function escapeHtml(text) {
    const map = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;'
    };
    return String(text ?? '').replace(/[&<>"']/g, m => map[m]);
}

// ========== DOWNLOAD FUNCTIONS ==========

async function addToEmule(link, button) {
    const originalText = button.textContent;
    button.textContent = t('Envoi…');
    button.disabled = true;

    try {
        const response = await fetch('/api/emule/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({link: link})
        });

        const data = await response.json();
        
        if (data.success) {
            flashButton(button, t('Ajouté'), true, originalText);
            showMessage(t('Lien ajouté à aMule'), 'success');
        } else {
            throw new Error(data.error || t('Erreur inconnue'));
        }
    } catch (error) {
        flashButton(button, t('Erreur'), false, originalText);
        showMessage(t('Erreur :') + ' ' + error.message, 'error');
    }
}

async function addTorrentToQbittorrent(torrentUrl, button) {
    const originalText = button.textContent;
    button.textContent = t('Envoi…');
    button.disabled = true;

    try {
        // The default category is applied by the server
        const payload = { torrent_url: torrentUrl };
        
        const response = await fetch('/api/qbittorrent/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });

        const data = await response.json();
        
        if (data.success) {
            flashButton(button, t('Ajouté'), true, originalText);
            showMessage(t('Torrent ajouté à qBittorrent'), 'success');
        } else {
            throw new Error(data.error || t('Erreur inconnue'));
        }
    } catch (error) {
        flashButton(button, t('Erreur'), false, originalText);
        showMessage(t('Erreur :') + ' ' + error.message, 'error');
    }
}

// Temporary visual feedback on a button (success / error)
function flashButton(button, text, ok, originalText) {
    button.textContent = text;
    button.classList.add(ok ? 'btn-feedback-ok' : 'btn-feedback-error');
    setTimeout(() => {
        button.textContent = originalText;
        button.disabled = false;
        button.classList.remove('btn-feedback-ok', 'btn-feedback-error');
    }, 3000);
}

async function checkEmuleStatus() {
    try {
        const response = await fetch('/api/emule/config');
        const config = await response.json();
        
        const addButtons = document.querySelectorAll('button[onclick*="addToEmule"]');
        addButtons.forEach(button => {
            button.style.display = config.enabled ? 'inline-block' : 'none';
        });
    } catch (error) {
        console.error('Erreur lors de la vérification du statut aMule:', error);
    }
}

// ========== UTILITIES ==========

// Periodic stats update
setInterval(() => {
    // Refresh the stats silently every minute
    fetch('/api/missing-monitor/stats')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                document.getElementById('monitored-count').textContent = data.monitored_series || 0;
                document.getElementById('missing-count').textContent = data.total_missing_volumes || 0;
            }
        })
        .catch(() => {}); // Ignore errors silently
}, 60000);

function safeUrl(url) {
    // Only allows http(s)/magnet links (never javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}
