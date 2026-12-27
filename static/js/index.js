let libraries = [];

async function loadLibraries() {
    const container = document.getElementById('libraries-container');
    
    try {
        const response = await fetch('/api/libraries');
        libraries = await response.json();

        if (libraries.length === 0) {
            container.innerHTML = `
                <div class="no-data">
                    <h3>${t('Aucune bibliothèque')}</h3>
                    <p>${t('Créez votre première bibliothèque pour commencer.')}</p>
                    <button class="btn" style="margin-top: 16px" onclick="openCreateModal()">${t('Nouvelle bibliothèque')}</button>
                </div>
            `;
            return;
        }

        displayLibraries(libraries);
    } catch (error) {
        container.innerHTML = `
            <div class="no-data">
                <h3>${t('Erreur de chargement')}</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

function displayLibraries(libs) {
    const container = document.getElementById('libraries-container');

    const cardsHtml = libs.map(lib => {
        const scanned = lib.last_scanned
            ? `<span class="dot"></span>${t('Analysée le {last_scanned}', {last_scanned: new Date(lib.last_scanned).toLocaleString(uiLocale(), { dateStyle: 'short', timeStyle: 'short' })})}`
            : '<span class="dot never"></span>' + t('Jamais analysée') + '';
        return `
            <div class="library-card">
                <div class="library-card-head">
                    <div class="library-card-icon">${uiIcon('library')}</div>
                    <div style="min-width: 0">
                        <div class="library-name"><a href="/library/${lib.id}">${escapeHtml(lib.name)}</a></div>
                        ${lib.description ? `<div class="library-description">${escapeHtml(lib.description)}</div>` : ''}
                        <div class="library-path">${escapeHtml(lib.path)}</div>
                    </div>
                </div>

                <div class="library-stats">
                    <div class="stat-item">
                        <div class="stat-value">${lib.series_count.toLocaleString(uiLocale())}</div>
                        <div class="stat-label">${t('séries')}</div>
                    </div>
                    <div class="stat-item">
                        <div class="stat-value">${lib.volumes_count.toLocaleString(uiLocale())}</div>
                        <div class="stat-label">${t('volumes')}</div>
                    </div>
                </div>

                <div class="library-footer">${scanned}</div>

                <div class="library-actions">
                    <a class="btn" href="/library/${lib.id}">${t('Ouvrir')}</a>
                    <button class="btn btn-secondary" onclick="scanLibrary(${lib.id})">${uiIcon('refresh')}${t('Scanner')}</button>
                    <span class="spacer"></span>
                    <button class="btn btn-danger-ghost btn-sm" onclick="deleteLibraryConfirm(${lib.id})">${t('Supprimer')}</button>
                </div>
            </div>
        `;
    }).join('');

    container.innerHTML = `<div class="libraries-grid">${cardsHtml}</div>`;
}

function openCreateModal() {
    document.getElementById('create-modal').classList.add('active');
}

function closeCreateModal() {
    document.getElementById('create-modal').classList.remove('active');
    document.getElementById('create-form').reset();
}

async function createLibrary(event) {
    event.preventDefault();

    const name = document.getElementById('library-name').value;
    const path = document.getElementById('library-path').value;
    const description = document.getElementById('library-description').value;

    try {
        const response = await fetch('/api/libraries', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ name, path, description })
        });

        const data = await response.json();

        if (data.success) {
            await showAlert('✅ ' + t('Bibliothèque créée avec succès !'));
            closeCreateModal();
            loadLibraries();
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    }
}

async function scanLibrary(libraryId) {
    if (!await showConfirm(t('Voulez-vous scanner cette bibliothèque ? Cela peut prendre du temps.'), {okLabel: t('Scanner')})) {
        return;
    }

    try {
        const data = await MangaBakaAPI.startScanAndWait(libraryId);

        if (data.success) {
            await showAlert('✅ ' + t('Scan terminé ! {series_count} séries trouvées.', {series_count: data.series_count}));
            loadLibraries();
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur:') + ' ' + error.message);
    }
}

async function deleteLibraryConfirm(libraryId) {
    const library = libraries.find(lib => lib.id === libraryId);
    if (!library) return;
    
    const libraryName = library.name;
    
    if (!await showConfirm(t('Voulez-vous vraiment supprimer la bibliothèque "{libraryName}" ?\n\nCela supprimera toutes les données associées (séries et volumes scannés).\nLes fichiers sur votre disque ne seront PAS supprimés.', {libraryName}), {danger: true, okLabel: t('Supprimer')})) {
        return;
    }

    try {
        const response = await fetch(`/api/libraries/${libraryId}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            await showAlert('✅ ' + t('Bibliothèque supprimée avec succès !'));
            loadLibraries();
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur:') + ' ' + error.message);
    }
}


function handleFolderSelect(event) {
    const files = event.target.files;
    if (files.length > 0) {
        const firstFile = files[0];
        let folderPath = firstFile.webkitRelativePath || firstFile.name;
        
        const pathParts = folderPath.split('/');
        if (pathParts.length > 1) {
            pathParts.pop();
            folderPath = pathParts.join('/');
        }
        
        if (firstFile.path) {
            const fullPath = firstFile.path;
            const fileName = firstFile.name;
            folderPath = fullPath.substring(0, fullPath.lastIndexOf(fileName.split('/').pop()));
            folderPath = folderPath.replace(/\\/g, '/').replace(/\/$/, '');
        }
        
        document.getElementById('library-path').value = folderPath;
    }
}

let globalSearchTimer = null;
let globalSearchSeq = 0;
let allSeriesCache = null;

// Search in every library (series loaded once, then filtered locally)
function searchSeriesGlobal() {
    clearTimeout(globalSearchTimer);
    globalSearchTimer = setTimeout(runGlobalSearch, 250);
}

async function loadAllSeries() {
    if (allSeriesCache) return allSeriesCache;
    const perLibrary = await Promise.all(libraries.map(async library => {
        try {
            const response = await fetch(`/api/library/${library.id}/series`);
            if (!response.ok) return [];
            const series = await response.json();
            return series.map(s => ({ ...s, library_id: library.id, library_name: library.name }));
        } catch (error) {
            console.error(`Erreur recherche bibliothèque ${library.id}:`, error);
            return [];
        }
    }));
    allSeriesCache = perLibrary.flat();
    return allSeriesCache;
}

// Series with the same author, genre, tag... as a sheet (/?field=...&value=...)
async function showSeriesOfField() {
    const params = new URLSearchParams(window.location.search);
    const field = params.get('field'), value = params.get('value');
    if (!value || !Object.hasOwn(SERIES_FIELDS, field)) return;
    const container = document.getElementById('search-results-container');
    const seq = ++globalSearchSeq;
    container.innerHTML = '<div class="loading"><div class="spinner"></div></div>';
    const results = (await loadAllSeries()).filter(s => SERIES_FIELDS[field].test(s, value));
    if (seq !== globalSearchSeq) return;  // a search was typed meanwhile
    container.innerHTML = `<div class="field-filter"><span class="badge badge-accent">${escapeHtml(SERIES_FIELDS[field].label())} :
            ${escapeHtml(seriesFieldText(field, value))}</span>
            <button type="button" class="btn btn-secondary btn-sm" onclick="clearSeriesField()">${t('Effacer')}</button></div>`
        + (results.length ? searchResultsHtml(results, Infinity) : '<div class="text-muted">' + t('Aucune série trouvée') + '</div>');
}

function clearSeriesField() {
    globalSearchSeq++;
    history.replaceState(null, '', '/');
    document.getElementById('search-results-container').innerHTML = '';
}

async function runGlobalSearch() {
    if (window.location.search) history.replaceState(null, '', '/');  // the search replaces the field
    const query = document.getElementById('global-search').value.trim();
    const resultsContainer = document.getElementById('search-results-container');
    const seq = ++globalSearchSeq;

    if (!query) {
        resultsContainer.innerHTML = '';
        return;
    }

    try {
        const results = (await loadAllSeries()).filter(s => seriesSearchMatch(s, query));
        if (seq !== globalSearchSeq) return;  // a more recent keystroke took over

        if (results.length === 0) {
            resultsContainer.innerHTML = '<div class="text-muted">' + t('Aucune série trouvée') + '</div>';
            return;
        }

        resultsContainer.innerHTML = searchResultsHtml(results, 60);
    } catch (error) {
        console.error('Erreur recherche:', error);
        resultsContainer.innerHTML = '<div class="error-message">' + t('Erreur lors de la recherche') + '</div>';
    }
}

// Series grouped by library, at most limit per library
function searchResultsHtml(results, limit) {
    const grouped = {};
    results.forEach(series => {
        (grouped[series.library_name] = grouped[series.library_name] || []).push(series);
    });

    let html = `<h3>${results.length > 1 ? t('{count} séries trouvées', {count: results.length}) : t('{count} série trouvée', {count: results.length})}</h3>`;
    for (const [libraryName, seriesList] of Object.entries(grouped)) {
        html += `<h4>${escapeHtml(libraryName)}</h4><div class="search-hit-list">`;
        seriesList.slice(0, limit).forEach(series => {
            const cover = /^covers\/[^/]+$/.test(series.mangabaka_cover_path || '')
                ? `<img src="/${escapeHtml(series.mangabaka_cover_path)}" alt="" loading="lazy">`
                : '<span class="thumb-empty"></span>';
            html += `
                <button type="button" class="search-hit" onclick="viewSeries(${series.id})">
                    ${cover}
                    <span>
                        <div class="search-hit-title">${escapeHtml(series.title)}</div>
                        ${series.authors ? `<div class="search-hit-meta">${escapeHtml(series.authors)}</div>` : ''}
                        <div class="search-hit-meta">${series.total_volumes > 1 ? t('{count} volumes', {count: series.total_volumes}) : t('{count} volume', {count: series.total_volumes})}</div>
                    </span>
                </button>`;
        });
        html += '</div>';
    }
    return html;
}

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



window.onclick = function(event) {
    const createModal = document.getElementById('create-modal');
    const seriesModal = document.getElementById('series-modal');
    
    if (event.target == createModal) {
        closeCreateModal();
    }
    if (event.target == seriesModal) {
        closeModal();
    }
}

window.addEventListener('load', () => loadLibraries().then(showSeriesOfField));