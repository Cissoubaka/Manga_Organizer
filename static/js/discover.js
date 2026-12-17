/**
 * Discover page: search a series on MangaBaka, add it to a library,
 * then search its volumes on Prowlarr (display shared with search.js).
 */

const currentState = {
    searchResults: [],
    selectedSeries: null,
    selectedLibrary: null,
    libraries: []
};

const STEP_IDS = {
    1: { loading: 'mangabaka-loading', error: 'mangabaka-error' },
    2: { loading: 'library-loading', error: 'library-error' },
    3: { loading: 'sources-loading', error: 'sources-error' }
};

function stepNumber(step) {
    return typeof step === 'number' ? step : parseInt(String(step).replace('step-', ''), 10);
}

function goToStep(n) {
    [1, 2, 3].forEach(i => { document.getElementById(`step-${i}`).hidden = i !== n; });
    document.querySelectorAll('#stepper li').forEach(li => {
        const i = parseInt(li.dataset.step, 10);
        li.classList.toggle('active', i === n);
        li.classList.toggle('done', i < n);
    });
}

// ============================================
// Step 1: search on MangaBaka
// ============================================

async function searchMangaBaka() {
    const seriesName = document.getElementById('seriesNameInput').value.trim();
    if (!seriesName) {
        showError(1, t('Entrez un nom de série'));
        return;
    }

    showLoading(1, true);
    hideError(1);
    hideElement('mangabaka-results');

    try {
        const response = await fetch(`/api/mangabaka/search?q=${encodeURIComponent(seriesName)}`);
        const data = await response.json();

        if (!data.success) {
            showError(1, data.error || t('Erreur lors de la recherche'));
            return;
        }

        const results = data.results || [];
        if (results.length === 0) {
            showError(1, t('Aucune série trouvée. Essayez d\'autres mots-clés.'));
            return;
        }

        currentState.searchResults = results;
        displayMangaBakaResults(results);
        showElement('mangabaka-results');
    } catch (error) {
        showError(1, t('Erreur lors de la recherche :') + ' ' + error.message);
    } finally {
        showLoading(1, false);
    }
}

function coverHtml(url, cls) {
    return url
        ? `<img class="${cls}" src="${escapeHtml(url)}" alt="" loading="lazy">`
        : `<div class="${cls} cover-empty"></div>`;
}

function displayMangaBakaResults(results) {
    document.getElementById('results-count').textContent = results.length;

    document.getElementById('results-list').innerHTML = results.map((result, index) => {
        const meta = [];
        if (result.total_volumes) meta.push(`${result.total_volumes} vol.`);
        if (result.year_start) meta.push(`${result.year_start}${result.year_end ? '–' + result.year_end : ''}`);
        if (result.status) meta.push(escapeHtml(t(result.status)));
        if (result.type && result.type !== 'manga') meta.push(escapeHtml(result.type));

        return `
            <button type="button" class="discover-result" onclick="selectSeries(${index})">
                ${coverHtml(result.cover_url, 'discover-cover')}
                <span class="discover-info">
                    <span class="discover-title">${escapeHtml(result.name || result.title)}</span>
                    ${result.name && result.name !== result.title ? `<span class="discover-sub">${escapeHtml(result.title)}</span>` : ''}
                    ${result.mangaka ? `<span class="discover-sub">${escapeHtml(result.mangaka)}</span>` : ''}
                    ${result.editor ? `<span class="discover-sub">${escapeHtml(result.editor)}</span>` : ''}
                    <span class="discover-meta">${meta.join(' · ')}</span>
                </span>
            </button>`;
    }).join('');
}

// A title becomes a folder name: remove the forbidden characters
function toFolderName(title) {
    return (title || '').replace(/[\\/:*?"<>|]/g, ' ').replace(/\s+/g, ' ').trim();
}

function selectSeries(index) {
    const result = currentState.searchResults[index];
    if (!result) return;

    currentState.selectedSeries = {
        title: toFolderName(result.name || result.title),
        titles: result.titles || [],
        url: result.url,
        mangabakaId: result.id,
        cover: result.cover_url,
        mangaka: result.mangaka,
        volumes: result.total_volumes
    };

    goToStep(2);
    loadLibraries();
    displaySelectedSeries();
}

function displaySelectedSeries() {
    const series = currentState.selectedSeries;
    if (!series) return;

    document.getElementById('selected-series-display').innerHTML = `
        <div class="selected-series-body">
            ${coverHtml(series.cover, 'selected-cover')}
            <div>
                <label class="discover-sub" for="series-name-input">${t('Nom de la série (dossier et recherches Prowlarr)')}</label>
                <input type="text" id="series-name-input" class="series-name-input"
                       value="${escapeHtml(series.title)}" oninput="renameSelectedSeries(this.value)">
                ${(series.titles || []).length > 1 ? `
                    <p class="discover-sub">${t('Titres connus de MangaBaka : cliquez pour choisir')}</p>
                    <div class="series-name-choices">
                        ${series.titles.map(title => `
                            <button type="button" class="series-name-choice" data-name="${escapeHtml(toFolderName(title))}"
                                    onclick="chooseSeriesName(this.dataset.name)">${escapeHtml(title)}</button>`).join('')}
                    </div>` : ''}
                ${series.mangaka ? `<p class="discover-sub">${escapeHtml(series.mangaka)}</p>` : ''}
                ${series.volumes ? `<p class="discover-sub">${t('{volumes} volumes', {volumes: series.volumes})}</p>` : ''}
                ${series.url ? `<a href="${safeUrl(series.url)}" target="_blank" rel="noopener">${t('Voir sur MangaBaka')}</a>` : ''}
            </div>
        </div>`;
    renameSelectedSeries(series.title);  // highlights the current name
}

function renameSelectedSeries(value) {
    if (currentState.selectedSeries) currentState.selectedSeries.title = toFolderName(value);
    document.querySelectorAll('.series-name-choice').forEach(btn =>
        btn.classList.toggle('active', btn.dataset.name === toFolderName(value)));
}

function chooseSeriesName(name) {
    const input = document.getElementById('series-name-input');
    if (input) input.value = name;
    renameSelectedSeries(name);
}

function resetToStep1() {
    currentState.selectedSeries = null;
    currentState.selectedLibrary = null;
    [1, 2, 3].forEach(hideError);
    hideElement('series-verification-loading');
    goToStep(1);
    document.getElementById('seriesNameInput').focus();
}

// ============================================
// Step 2: choice of the library
// ============================================

async function loadLibraries() {
    showLoading(2, true);
    hideError(2);
    document.getElementById('libraries-list').innerHTML = '';

    try {
        const response = await fetch('/api/libraries');
        currentState.libraries = await response.json();
        displayLibraries(currentState.libraries);
    } catch (error) {
        showError(2, t('Erreur lors du chargement des bibliothèques'));
    } finally {
        showLoading(2, false);
    }
}

function displayLibraries(libraries) {
    const list = document.getElementById('libraries-list');

    if (libraries.length === 0) {
        list.innerHTML = '<p class="hint">' + t('Aucune bibliothèque.') + ' <a href="/">' + t('En créer une') + '</a>.</p>';
        return;
    }

    list.innerHTML = libraries.map(lib => `
        <button type="button" class="library-item" data-id="${lib.id}" onclick="selectLibrary(${lib.id}, this)">
            <span class="library-item-icon">${uiIcon('library')}</span>
            <span class="library-item-info">
                <span class="library-name">${escapeHtml(lib.name)}</span>
                <span class="library-path mono">${escapeHtml(lib.path)}</span>
            </span>
            <span class="library-stats">${t('{series_count} séries · {volumes_count} vol.', {series_count: lib.series_count, volumes_count: lib.volumes_count})}</span>
        </button>`).join('');
}

function selectLibrary(libraryId, element) {
    const lib = currentState.libraries.find(l => l.id === libraryId);
    if (!lib) return;
    currentState.selectedLibrary = { ...lib, id: libraryId };

    document.querySelectorAll('.library-item').forEach(el => el.classList.remove('selected'));
    if (element) element.classList.add('selected');

    createSeriesDirectory();
}

async function createSeriesDirectory() {
    const libraryId = currentState.selectedLibrary.id;
    const seriesName = currentState.selectedSeries.title;
    if (!seriesName) {
        showError(2, t('Indiquez le nom de la série'));
        return;
    }

    hideError(2);
    showElement('series-verification-loading');

    try {
        const response = await fetch(`/api/libraries/${libraryId}/create-series`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ series_name: seriesName })
        });
        const data = await response.json();
        hideElement('series-verification-loading');

        if (!data.success) {
            showError(2, t('Impossible de créer la série :') + ' ' + (data.error || t('erreur inconnue')));
            return;
        }

        // Save the MangaBaka metadata of the series (in the background)
        enrichCreatedSeries(data.series_id);

        if (data.exists) {
            let warning = t('Cette série existe déjà :') + '\n';
            if (data.series_exists_in_db) warning += '• ' + t('elle est déjà dans la base de données') + '\n';
            if (data.directory_exists) warning += '• ' + t('son dossier existe déjà sur le disque') + '\n';
            warning += '\n' + t('Continuer quand même ?');
            if (!await showConfirm(warning, {kind: 'warning', okLabel: t('Continuer')})) return;
        } else {
            showMessage(t('Dossier « {seriesName} » créé', {seriesName}), 'success');
        }

        goToStep(3);
        displaySourceSelection();
    } catch (error) {
        hideElement('series-verification-loading');
        showError(2, t('Impossible de créer la série :') + ' ' + error.message);
    }
}

function enrichCreatedSeries(seriesId) {
    const mangabakaId = currentState.selectedSeries && currentState.selectedSeries.mangabakaId;
    if (!seriesId || !mangabakaId) return;

    fetch(`/api/mangabaka/enrich/${seriesId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ search_by: 'id', value: String(mangabakaId) })
    }).catch(error => console.warn('Enrichissement MangaBaka impossible:', error));
}

function displaySourceSelection() {
    const series = currentState.selectedSeries;
    const library = currentState.selectedLibrary;
    if (!series || !library) return;

    document.getElementById('selection-summary').innerHTML = `
        ${coverHtml(series.cover, 'summary-cover')}
        <div>
            <p class="selected-title">${escapeHtml(series.title)}</p>
            <p class="discover-sub">${t('Ajoutée à')} <strong>${escapeHtml(library.name)}</strong></p>
        </div>`;
}

function resetToStep2() {
    currentState.selectedLibrary = null;
    hideElement('series-verification-loading');
    hideElement('sources-results');
    hideError(2);
    hideError(3);
    goToStep(2);
    displaySelectedSeries();
    document.querySelectorAll('.library-item').forEach(el => el.classList.remove('selected'));
}

// ============================================
// Step 3: search the volumes on Prowlarr
// ============================================

async function searchSources() {
    if (!currentState.selectedSeries) {
        showError(3, t('Aucune série choisie'));
        return;
    }

    const volume = document.getElementById('volume-override').value;

    showLoading(3, true);
    hideError(3);
    hideElement('sources-results');

    try {
        let url = `/api/search/prowlarr?q=${encodeURIComponent(currentState.selectedSeries.title)}`;
        if (volume) url += '&volume=' + encodeURIComponent(volume);

        const response = await fetch(url);
        const data = await response.json();
        if (!data.success) throw new Error(data.error || t('Prowlarr indisponible'));

        const results = data.results || [];
        if (results.length === 0) {
            showError(3, t('Aucun résultat sur Prowlarr'));
            return;
        }

        document.getElementById('sources-count').textContent = results.length;
        showSortedResults('discover-results', results, (list, controls) => {
            document.getElementById('prowlarr-list').innerHTML = controls + list.map(prowlarrResultHtml).join('');
        });
        showElement('sources-results');
    } catch (error) {
        showError(3, t('Erreur lors de la recherche :') + ' ' + error.message);
    } finally {
        showLoading(3, false);
    }
}

// ============================================
// Interface helpers
// ============================================

function showLoading(step, show) {
    const ids = STEP_IDS[stepNumber(step)];
    if (ids) document.getElementById(ids.loading).hidden = !show;
}

function showError(step, message) {
    const ids = STEP_IDS[stepNumber(step)];
    if (!ids) return;
    const el = document.getElementById(ids.error);
    el.textContent = message;
    el.hidden = false;
}

function hideError(step) {
    const ids = STEP_IDS[stepNumber(step)];
    if (ids) document.getElementById(ids.error).hidden = true;
}

function showElement(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = false;
}

function hideElement(id) {
    const el = document.getElementById(id);
    if (el) el.hidden = true;
}
