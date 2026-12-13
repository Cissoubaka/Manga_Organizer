/**
 * Gestion de la surveillance des volumes manquants
 */

// Variables globales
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
        // Initialiser le filtre par défaut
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
    
    // Événements de recherche avec vérifications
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
            
            // Supprimer active de tous les boutons et panes
            tabButtons.forEach(btn => btn.classList.remove('active'));
            tabPanes.forEach(pane => pane.classList.remove('active'));
            
            // Ajouter active au bouton et pane cliqué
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
            
            // Afficher les téléchargements récents
            displayRecentDownloads(data.recent_downloads);
        }
    } catch (error) {
        console.error('Erreur chargement stats:', error);
    }
}

function displayRecentDownloads(downloads) {
    const container = document.getElementById('recent-downloads');
    
    if (!downloads || downloads.length === 0) {
        container.innerHTML = '<p class="no-data">Aucun téléchargement pour le moment</p>';
        return;
    }
    
    container.innerHTML = downloads.map(dl => {
        const date = new Date(dl.created_at).toLocaleDateString('fr-FR');
        return `
            <div class="download-item ${dl.success ? 'success' : 'error'}">
                <div class="result-title">${escapeHtml(dl.title)} — vol. ${escapeHtml(dl.volume_number)}</div>
                <div class="result-meta">
                    <span class="badge ${dl.success ? 'badge-success' : 'badge-danger'}">${dl.success ? 'Envoyé' : 'Échec'}</span>
                    <span>${escapeHtml(dl.client)}</span>
                    <span>${date}</span>
                </div>
                ${dl.message ? `<div class="result-message">${escapeHtml(dl.message)}</div>` : ''}
            </div>
        `;
    }).join('');
}

function refreshStats() {
    showMessage('Rafraîchissement en cours...', 'info');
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
            
            // Récupérer les bibliothèques sélectionnées
            selectedLibraries = data.libraries
                .filter(lib => lib.monitored === 1)
                .map(lib => lib.id);
            
            displayLibrariesSelection();
            
            // Charger les séries des bibliothèques sélectionnées
            await loadSeriesForSelectedLibraries();
        }
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

function displayLibrariesSelection() {
    const container = document.getElementById('libraries-selection');
    
    if (currentLibrariesData.length === 0) {
        container.innerHTML = '<p class="no-data">Aucune bibliothèque trouvée</p>';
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
                    <span class="library-info">${lib.total_series} série(s)</span>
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
        // Appeler l'API pour mettre à jour l'état de surveillance
        const response = await fetch(`/api/missing-monitor/libraries/${libraryId}/monitor`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: newState })
        });
        
        const result = await response.json();
        if (result.success) {
            // Mettre à jour la liste locale
            if (newState) {
                if (!selectedLibraries.includes(libraryId)) {
                    selectedLibraries.push(libraryId);
                }
            } else {
                if (index !== -1) {
                    selectedLibraries.splice(index, 1);
                }
            }
            
            // Recharger les séries
            await loadSeriesForSelectedLibraries();
            
            // Rafraîchir l'affichage des bibliothèques
            displayLibrariesSelection();
            
            showMessage(`Bibliothèque ${newState ? 'sélectionnée' : 'désélectionnée'}`, 'success');
        }
    } catch (error) {
        console.error('Erreur modification bibliothèque:', error);
        showMessage('Erreur lors de la mise à jour', 'error');
    }
}

// Choix de suivi faits sur cette page ({id série: 0|1}) : réappliqués à chaque
// chargement, pour qu'une réponse lue avant l'enregistrement ne les annule pas
const monitorChoices = new Map();
let seriesLoadToken = 0;

async function loadSeriesForSelectedLibraries() {
    // Seul le dernier chargement lancé met la liste à jour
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
    // Fonction héritée - maintenant remplacée par loadLibraries() et selectiveloading
    // Garder pour la compatibilité
    await loadLibraries();
}

function filterSeries() {
    const searchTerm = document.getElementById('series-search').value.toLowerCase();
    const statusFilter = document.getElementById('series-status-filter').value;
    const monitoredFilter = sessionStorage.getItem('monitoredFilter') || 'all';
    
    let filtered = currentSeriesData;
    
    // Filtre par recherche
    if (searchTerm) {
        filtered = filtered.filter(s => 
            s.title.toLowerCase().includes(searchTerm)
        );
    }
    
    // Filtre par état : volumes manquants (trous + volumes annoncés par
    // MangaBaka après le dernier possédé), complètes, ou parution en cours
    if (statusFilter === 'missing') {
        filtered = filtered.filter(s => missingVolumesOf(s).length > 0);
    } else if (statusFilter === 'complete') {
        filtered = filtered.filter(s => missingVolumesOf(s).length === 0);
    } else if (statusFilter === 'ongoing') {
        filtered = filtered.filter(s => (s.mangabaka_status || '').toLowerCase() === 'en cours');
    }
    
    // Filtre par statut monitored
    if (monitoredFilter === 'monitored') {
        filtered = filtered.filter(s => s.enabled !== 0);
    } else if (monitoredFilter === 'not-monitored') {
        filtered = filtered.filter(s => s.enabled === 0);
    }
    
    displaySeriesGrid(filtered);
}

function filterByMonitoredStatus(status) {
    sessionStorage.setItem('monitoredFilter', status);
    
    // Mettre à jour les styles des boutons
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

// Fiche de la série dans une fenêtre, sans quitter la page (Ctrl/clic milieu :
// le lien ouvre la bibliothèque dans un nouvel onglet)
function openSeriesSheet(event, seriesId) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return true;
    event.preventDefault();
    viewSeries(seriesId);
    return false;
}

// À la fermeture de la fiche, rafraîchir la liste (volumes, scan, one-shot…)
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

function displaySeriesGrid(series) {
    const grid = document.getElementById('monitor-series-list');
    
    if (series.length === 0) {
        grid.innerHTML = '<p class="no-data">Aucune série trouvée</p>';
        return;
    }
    
    grid.innerHTML = series.map(s => {
        const missingVols = missingVolumesOf(s);
        const missingVolsStr = missingVols.join(', ');
        const missingCount = missingVols.length;
        const isMonitored = s.enabled !== 0; // 0 = non suivi, 1 = suivi
        const volumes = s.mangabaka_total_volumes
            ? `${s.total_local} / ${s.mangabaka_total_volumes} volumes`
            : `${s.total_local} volume(s)`;

        return `
            <div class="monitor-row${isMonitored ? '' : ' off'}">
                <div class="monitor-row-info">
                    <a class="series-title" href="/library/${Number(s.library_id)}?series=${Number(s.id)}"
                       title="Ouvrir la fiche" onclick="return openSeriesSheet(event, ${Number(s.id)})">${escapeHtml(s.title)}</a>
                    <div class="series-info">
                        ${volumes}
                        ${missingCount > 0 ? ` · <span class="series-missing">${missingCount} manquant(s) : ${escapeHtml(missingVolsStr)}</span>` : ''}
                    </div>
                </div>
                <button type="button" class="switch" role="switch" aria-checked="${isMonitored}"
                        title="${isMonitored ? 'Arrêter la surveillance' : 'Surveiller cette série'}"
                        onclick="configureSeriesMonitor(${s.id})">
                    <span class="switch-label">${isMonitored ? 'Suivie' : 'Non suivie'}</span>
                </button>
            </div>
        `;
    }).join('');
}

async function configureSeriesMonitor(seriesId) {
    const series = currentSeriesData.find(s => s.id === seriesId);
    if (!series) return;

    // Bascule immédiate de l'interrupteur, annulée si l'enregistrement échoue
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
        showMessage(`Surveillance ${newState ? 'activée' : 'désactivée'} pour ${series.title}`, 'success');
        loadStats();
    } catch (error) {
        console.error('Erreur:', error);
        setMonitorState(seriesId, previous);
        showMessage('Erreur de configuration : ' + error.message, 'error');
    }
}

function setMonitorState(seriesId, enabled) {
    monitorChoices.set(seriesId, enabled);
    // La liste a pu être rechargée entre-temps : chercher la série à jour
    const series = currentSeriesData.find(s => s.id === seriesId);
    if (series) series.enabled = enabled;
    filterSeries();
}

// ========== SEARCH ==========

async function searchVolume() {
    const title = document.getElementById('search-title').value.trim();
    const volume = document.getElementById('search-volume').value;
    
    if (!title || !volume) {
        showMessage('Veuillez remplir tous les champs', 'error');
        return;
    }
    
    const sources = Array.from(document.querySelectorAll('input[name="search-source"]:checked'))
        .map(el => el.value);
    
    if (sources.length === 0) {
        showMessage('Sélectionnez au moins une source', 'error');
        return;
    }
    
    showMessage('Recherche en cours...', 'info');
    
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
            showMessage(`${data.results_count} résultat(s) trouvé(s)`, 'success');
        } else {
            showMessage('Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur recherche:', error);
        showMessage('Erreur de recherche', 'error');
    }
}

function displaySearchResults(results, query) {
    const section = document.getElementById('search-results-section');
    const container = document.getElementById('search-results');
    const noResults = document.getElementById('no-search-yet');
    
    if (!results || results.length === 0) {
        section.style.display = 'none';
        if (noResults) noResults.style.display = 'block';
        showMessage('Aucun résultat trouvé', 'info');
        return;
    }
    
    if (noResults) noResults.style.display = 'none';
    section.style.display = 'block';
    
    displaySortedResults(results);
    
    // Vérifier le statut aMule pour afficher/cacher les boutons
    checkEmuleStatus();
}

function displaySortedResults(results) {
    const container = document.getElementById('search-results');
    
    // Grouper par source
    const grouped = {};
    results.forEach(result => {
        const source = result.source || 'autre';
        if (!grouped[source]) {
            grouped[source] = [];
        }
        grouped[source].push(result);
    });
    
    // Ordre de priorité standard
    const sourceOrder = ['prowlarr'];
    
    let html = '';
    
    // Afficher en ordre de priorité
    sourceOrder.forEach(source => {
        if (!grouped[source] || grouped[source].length === 0) return;
        
        const sourceResults = grouped[source];
        html += `<div class="source-group"><div class="source-title">${escapeHtml(source)} · ${sourceResults.length} résultat(s)</div>`;

        sourceResults.forEach(result => {
            const seeders = result.seeders ? `${result.seeders} seeders` : '';
            const size = result.size ? `${(result.size / 1073741824).toFixed(2)} Go` : '';
            // Lien passé par un attribut data- : jamais interprété comme du code
            const actionButtons = result.source === 'prowlarr' ? `
                <a href="${safeUrl(result.link)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm">Torrent</a>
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

    // Afficher les autres sources si elles existent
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
        showMessage('Veuillez fournir un lien', 'error');
        return;
    }
    
    showMessage('Envoi du téléchargement...', 'info');
    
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
            showMessage(data.message || 'Téléchargement envoyé', 'success');
            closeDownloadModal();
            loadStats();
        } else {
            showMessage('Erreur: ' + data.message, 'error');
        }
    } catch (error) {
        console.error('Erreur:', error);
        showMessage('Erreur envoi téléchargement', 'error');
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
        container.innerHTML = '<p class="no-data">Aucun historique disponible</p>';
        return;
    }
    
    container.innerHTML = history.map(item => {
        const date = new Date(item.created_at).toLocaleDateString('fr-FR', {
            year: 'numeric',
            month: 'long',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
        
        return `
            <div class="history-item ${item.success ? 'success' : 'error'}">
                <div class="history-info">
                    <div class="history-title">${escapeHtml(item.title)} — vol. ${escapeHtml(item.volume_number)}</div>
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
        
        // Vérifications de sécurité avant d'accéder aux éléments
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
        
        // Configuration générale
        if (configEnabled) configEnabled.checked = config.enabled || false;
        if (configAutoCheck) configAutoCheck.checked = config.auto_check_enabled || false;
        if (configInterval) configInterval.value = config.auto_check_interval || 60;
        if (configIntervalUnit) configIntervalUnit.value = config.auto_check_interval_unit || 'minutes';
        if (configClient) configClient.value = config.preferred_client || 'qbittorrent';
        
        // Cocher les sources
        (config.search_sources || ['prowlarr']).forEach(source => {
            const el = document.querySelector(`input[name="source"][value="${source}"]`);
            if (el) el.checked = true;
        });

        // Configuration des volumes manquants
        const missingVolumeConfig = config.monitor_missing_volumes || {};
        if (configMonitorMissing) configMonitorMissing.checked = missingVolumeConfig.enabled !== false;
        if (configMissingSearch) configMissingSearch.checked = missingVolumeConfig.search_enabled !== false;
        if (configMissingAutoDownload) configMissingAutoDownload.checked = missingVolumeConfig.auto_download_enabled || false;

        // Configuration des nouveaux volumes
        const newVolumeConfig = config.monitor_new_volumes || {};
        if (configMonitorNew) configMonitorNew.checked = newVolumeConfig.enabled || false;
        if (configNewSearch) configNewSearch.checked = newVolumeConfig.search_enabled !== false;
        if (configNewAutoDownload) configNewAutoDownload.checked = newVolumeConfig.auto_download_enabled || false;
        if (configMangaBakaCheck) configMangaBakaCheck.checked = newVolumeConfig.check_mangabaka_updates !== false;

        // Mettre à jour l'affichage des sections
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
            auto_check_interval_unit: configIntervalUnit?.value || 'minutes',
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
            showMessage('Configuration sauvegardée', 'success');
        } else {
            showMessage('Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur sauvegarde config:', error);
        showMessage('Erreur sauvegarde configuration', 'error');
    }
}

// ========== MANUAL CHECK ==========

async function waitForBackgroundTask() {
    // Suit la tâche de fond jusqu'à sa fin ; s'arrête si la session expire
    while (true) {
        await new Promise(resolve => setTimeout(resolve, 2000));
        let response;
        try {
            response = await fetch('/api/tasks/status');
        } catch (error) {
            continue; // coupure réseau passagère
        }
        if (response.status === 401) {
            throw new Error('Session expirée, reconnectez-vous');
        }
        if (!response.ok) continue;
        const state = await response.json();
        if (!state.running) return state;
    }
}

async function runManualCheck() {
    showMessage('Vérification en cours...', 'info');
    
    try {
        const response = await fetch('/api/missing-monitor/run-check', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            // Envoi automatique : selon la configuration enregistrée
            body: JSON.stringify({ search_enabled: true })
        });
        
        const data = await response.json();
        if (!data.success) {
            showMessage('Erreur: ' + data.error, 'error');
            return;
        }
        
        const state = await waitForBackgroundTask();
        if (state.error) {
            showMessage('Erreur: ' + state.error, 'error');
            return;
        }
        const stats = state.result || {};
        const errors = (stats.errors || []).length;
        showMessage(
            `Vérification terminée:\n` +
            `• ${stats.total_series} séries analysées\n` +
            `• ${stats.total_missing} volumes manquants trouvés\n` +
            `• ${stats.searches_performed} recherches effectuées\n` +
            `• ${stats.results_found} résultats trouvés\n` +
            `• ${stats.downloads_sent || 0} envoi(s) au client de téléchargement` +
            (stats.skipped_already_sent ? `\n• ${stats.skipped_already_sent} déjà envoyé(s) récemment` : '') +
            (errors ? `\n• ⚠️ ${errors} erreur(s) de recherche` : ''),
            errors ? 'warning' : 'success'
        );
        loadStats();
        loadDownloadHistory();
    } catch (error) {
        console.error('Erreur vérification:', error);
        showMessage('Erreur lors de la vérification: ' + error.message, 'error');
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
    button.textContent = 'Envoi…';
    button.disabled = true;

    try {
        const response = await fetch('/api/emule/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({link: link})
        });

        const data = await response.json();
        
        if (data.success) {
            flashButton(button, 'Ajouté', true, originalText);
            showMessage('Lien ajouté à aMule', 'success');
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        flashButton(button, 'Erreur', false, originalText);
        showMessage('Erreur : ' + error.message, 'error');
    }
}

async function addTorrentToQbittorrent(torrentUrl, button) {
    const originalText = button.textContent;
    button.textContent = 'Envoi…';
    button.disabled = true;

    try {
        // La catégorie par défaut est appliquée par le serveur
        const payload = { torrent_url: torrentUrl };
        
        const response = await fetch('/api/qbittorrent/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });

        const data = await response.json();
        
        if (data.success) {
            flashButton(button, 'Ajouté', true, originalText);
            showMessage('Torrent ajouté à qBittorrent', 'success');
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        flashButton(button, 'Erreur', false, originalText);
        showMessage('Erreur : ' + error.message, 'error');
    }
}

// Retour visuel temporaire sur un bouton (succès / erreur)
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

// Maj perodique des stats
setInterval(() => {
    // Refresh stats silencieusement toutes les minutes
    fetch('/api/missing-monitor/stats')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                document.getElementById('monitored-count').textContent = data.monitored_series || 0;
                document.getElementById('missing-count').textContent = data.total_missing_volumes || 0;
            }
        })
        .catch(() => {}); // Ignorer les erreurs silencieusement
}, 60000);

function safeUrl(url) {
    // N'autorise que les liens http(s)/magnet (jamais javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}
