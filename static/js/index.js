let libraries = [];

async function loadLibraries() {
    const container = document.getElementById('libraries-container');
    
    try {
        const response = await fetch('/api/libraries');
        libraries = await response.json();

        if (libraries.length === 0) {
            container.innerHTML = `
                <div class="no-data">
                    <h3>Aucune bibliothèque</h3>
                    <p>Créez votre première bibliothèque pour commencer.</p>
                    <button class="btn" style="margin-top: 16px" onclick="openCreateModal()">Nouvelle bibliothèque</button>
                </div>
            `;
            return;
        }

        displayLibraries(libraries);
    } catch (error) {
        container.innerHTML = `
            <div class="no-data">
                <h3>Erreur de chargement</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

function displayLibraries(libs) {
    const container = document.getElementById('libraries-container');

    const cardsHtml = libs.map(lib => {
        const scanned = lib.last_scanned
            ? `<span class="dot"></span>Analysée le ${new Date(lib.last_scanned).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })}`
            : '<span class="dot never"></span>Jamais analysée';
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
                        <div class="stat-value">${lib.series_count.toLocaleString('fr-FR')}</div>
                        <div class="stat-label">séries</div>
                    </div>
                    <div class="stat-item">
                        <div class="stat-value">${lib.volumes_count.toLocaleString('fr-FR')}</div>
                        <div class="stat-label">volumes</div>
                    </div>
                </div>

                <div class="library-footer">${scanned}</div>

                <div class="library-actions">
                    <a class="btn" href="/library/${lib.id}">Ouvrir</a>
                    <button class="btn btn-secondary" onclick="scanLibrary(${lib.id})">${uiIcon('refresh')}Scanner</button>
                    <span class="spacer"></span>
                    <button class="btn btn-danger-ghost btn-sm" onclick="deleteLibraryConfirm(${lib.id})">Supprimer</button>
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
            alert('✅ Bibliothèque créée avec succès !');
            closeCreateModal();
            loadLibraries();
        } else {
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
        }
    } catch (error) {
        alert('❌ Erreur de connexion: ' + error.message);
    }
}

async function scanLibrary(libraryId) {
    if (!confirm('Voulez-vous scanner cette bibliothèque ? Cela peut prendre du temps.')) {
        return;
    }

    try {
        const data = await MangaBakaAPI.startScanAndWait(libraryId);

        if (data.success) {
            alert(`✅ Scan terminé ! ${data.series_count} séries trouvées.`);
            loadLibraries();
        } else {
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
        }
    } catch (error) {
        alert('❌ Erreur: ' + error.message);
    }
}

async function deleteLibraryConfirm(libraryId) {
    const library = libraries.find(lib => lib.id === libraryId);
    if (!library) return;
    
    const libraryName = library.name;
    
    if (!confirm(`Voulez-vous vraiment supprimer la bibliothèque "${libraryName}" ?\n\nCela supprimera toutes les données associées (séries et volumes scannés).\nLes fichiers sur votre disque ne seront PAS supprimés.`)) {
        return;
    }

    try {
        const response = await fetch(`/api/libraries/${libraryId}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            alert('✅ Bibliothèque supprimée avec succès !');
            loadLibraries();
        } else {
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
        }
    } catch (error) {
        alert('❌ Erreur: ' + error.message);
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

// Recherche dans toutes les bibliothèques (séries chargées une fois, puis filtrées localement)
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

async function runGlobalSearch() {
    const query = document.getElementById('global-search').value.trim().toLowerCase();
    const resultsContainer = document.getElementById('search-results-container');
    const seq = ++globalSearchSeq;

    if (!query) {
        resultsContainer.innerHTML = '';
        return;
    }

    try {
        const results = (await loadAllSeries()).filter(s => s.title.toLowerCase().includes(query));
        if (seq !== globalSearchSeq) return;  // une frappe plus récente a pris le relais

        if (results.length === 0) {
            resultsContainer.innerHTML = '<div class="text-muted">Aucune série trouvée</div>';
            return;
        }

        const grouped = {};
        results.forEach(series => {
            (grouped[series.library_name] = grouped[series.library_name] || []).push(series);
        });

        let html = `<h3>${results.length} série${results.length > 1 ? 's' : ''} trouvée${results.length > 1 ? 's' : ''}</h3>`;
        for (const [libraryName, seriesList] of Object.entries(grouped)) {
            html += `<h4>${escapeHtml(libraryName)}</h4><div class="search-hit-list">`;
            seriesList.slice(0, 60).forEach(series => {
                const cover = /^covers\/[^/]+$/.test(series.mangabaka_cover_path || '')
                    ? `<img src="/${escapeHtml(series.mangabaka_cover_path)}" alt="" loading="lazy">`
                    : '<span class="thumb-empty"></span>';
                html += `
                    <button type="button" class="search-hit" onclick="viewSeries(${series.id})">
                        ${cover}
                        <span>
                            <div class="search-hit-title">${escapeHtml(series.title)}</div>
                            <div class="search-hit-meta">${series.total_volumes} volume${series.total_volumes > 1 ? 's' : ''}</div>
                        </span>
                    </button>`;
            });
            html += '</div>';
        }
        resultsContainer.innerHTML = html;
    } catch (error) {
        console.error('Erreur recherche:', error);
        resultsContainer.innerHTML = '<div class="error-message">Erreur lors de la recherche</div>';
    }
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

window.addEventListener('load', loadLibraries);