/* MangaBaka page: enrichment of one series, a batch or a library.
   Relies on MangaBakaAPI (mangabaka.js). */

let allSeries = [];
let selectedSeriesIds = new Set();

// Get the URL parameters to preselect the library and the series
const urlParams = new URLSearchParams(window.location.search);
const initialLibraryId = urlParams.get('libraryId');
const initialSeriesId = urlParams.get('seriesId');

function switchTab(tabName) {
    document.querySelectorAll('.tab-content').forEach(el => {
        el.classList.toggle('active', el.id === tabName);
    });
    document.querySelectorAll('.tabs .tab').forEach(el => {
        el.classList.toggle('active', el.dataset.tab === tabName);
    });

    // Loads the data when needed
    if (tabName === 'batch') {
        loadLibrariesForBatch();
    } else if (tabName === 'library') {
        loadLibrariesForLibrary();
        loadRefreshPending();
    } else if (tabName === 'single') {
        loadLibrariesForSingle();
    }
}

async function loadLibrariesForSingle() {
    try {
        console.log('Loading libraries for single...');
        const response = await fetch('/api/libraries');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const libraries = await response.json();
        console.log('Libraries loaded:', libraries);
        const select = document.getElementById('library-select-single');
        if (!select) {
            console.error('Select element library-select-single not found');
            return;
        }
        select.innerHTML = libraries.map(l => `<option value="${l.id}">${escapeText(l.name)}</option>`).join('');

        // When coming from a modal (libraryId in the parameters), preselect
        if (initialLibraryId) {
            select.value = initialLibraryId;
            // Load the series of this library
            await loadSeriesSelect();

            // Preselect the series if given
            if (initialSeriesId) {
                setTimeout(() => {
                    const serieSelect = document.getElementById('series-select');
                    serieSelect.value = initialSeriesId;
                    // Prefill the custom title
                    onSeriesSelectChange();
                }, 100);
            }
        } else if (libraries.length > 0) {
            // Otherwise, load the series of the first library
            loadSeriesSelect();
        }
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

async function loadLibrariesForBatch() {
    try {
        console.log('Loading libraries for batch...');
        const response = await fetch('/api/libraries');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const libraries = await response.json();
        console.log('Libraries loaded:', libraries);
        const select = document.getElementById('library-select-batch');
        if (!select) {
            console.error('Select element library-select-batch not found');
            return;
        }
        select.innerHTML = libraries.map(l => `<option value="${l.id}">${escapeText(l.name)}</option>`).join('');
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

async function loadLibrariesForLibrary() {
    try {
        console.log('Loading libraries for library...');
        const response = await fetch('/api/libraries');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const libraries = await response.json();
        console.log('Libraries loaded:', libraries);
        const select = document.getElementById('library-select');
        if (!select) {
            console.error('Select element library-select not found');
            return;
        }
        select.innerHTML = libraries.map(l => `<option value="${l.id}">${escapeText(l.name)}</option>`).join('');
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

// Mode manual search toggle
let manualSearchVisible = false;

// MangaBaka results shown (selection by index, without injecting a title into onclick)
let currentMangaBakaResults = [];

function escapeText(text) {
    // Safe in text AND in attributes (quotes escaped)
    return (text == null ? '' : String(text))
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function renderMangaBakaResults(seriesId, heading, results) {
    currentMangaBakaResults = results;
    let html = `<div class="results-heading">${heading} <span class="text-faint">· ${results.length > 1 ? t('{count} résultats', {count: results.length}) : t('{count} résultat', {count: results.length})}</span></div>
        <p class="form-help" style="margin: 0 0 10px">${t('Cliquez sur la bonne fiche pour l\'associer à la série.')}</p>`;
    results.forEach((result, index) => {
        const meta = [];
        if (result.type) meta.push(result.type);
        if (result.total_volumes) meta.push(t('{total_volumes} tomes', {total_volumes: result.total_volumes}));
        if (result.status) meta.push(result.status);
        if (result.year_start) meta.push(`${result.year_start}${result.year_end ? ' – ' + result.year_end : ''}`);
        if (result.editor) meta.push(result.editor);
        html += `
            <button type="button" class="result-item" onclick="selectSearchResultForEnrichment(${Number(seriesId)}, ${index})">
                ${result.cover_url ? `<img src="${escapeText(result.cover_url)}" alt="" loading="lazy">` : '<span class="thumb-empty"></span>'}
                <span class="result-body">
                    <span class="result-title">${escapeText(result.title)}</span>
                    ${result.mangaka ? `<span class="result-url">${escapeText(result.mangaka)}</span>` : ''}
                    <span class="result-meta">${escapeText(meta.join(' · '))}</span>
                </span>
            </button>
        `;
    });
    return html;
}

async function searchWithCustomTitle() {
    const title = document.getElementById('custom-search-title').value.trim();
    const seriesId = document.getElementById('series-select').value;

    if (!title) {
        await showAlert(t('Veuillez entrer un titre'));
        return;
    }

    if (!seriesId) {
        await showAlert(t('Veuillez sélectionner une série'));
        return;
    }

    const resultsDiv = document.getElementById('search-results');
    resultsDiv.innerHTML = '<div class="loading" style="padding: 24px"><div class="spinner"></div><p>' + t('Recherche…') + '</p></div>';
    resultsDiv.style.display = 'block';
    document.getElementById('enrich-result').innerHTML = '';

    try {
        const results = await MangaBakaAPI.searchManga(title);

        if (!results.length) {
            resultsDiv.innerHTML = '<p class="text-muted">' + t('Aucun résultat pour « {title} »', {title: '<strong>' + escapeText(title) + '</strong>'}) + '</p>';
            return;
        }

        const html = renderMangaBakaResults(seriesId, `« ${escapeText(title)} »`, results);
        resultsDiv.innerHTML = html;
    } catch (error) {
        resultsDiv.innerHTML = `<div class="error-message">${t('Erreur : {message}', {message: escapeText(error.message)})}</div>`;
    }
}

// Direct link by URL or ID: for series that the
// title search does not find
async function linkSeriesByUrl() {
    const value = document.getElementById('mangabaka-link').value.trim();
    const seriesId = document.getElementById('series-select').value;
    if (!seriesId) {
        await showAlert(t('Veuillez sélectionner une série'));
        return;
    }
    if (!value) {
        await showAlert(t('Veuillez coller un lien ou un ID MangaBaka'));
        return;
    }

    const resultDiv = document.getElementById('enrich-result');
    document.getElementById('search-results').style.display = 'none';
    resultDiv.innerHTML = '<div class="loading" style="padding: 24px"><div class="spinner"></div><p>' + t('Récupération de la fiche MangaBaka…') + '</p></div>';
    try {
        const response = await fetch(`/api/mangabaka/info?url=${encodeURIComponent(value)}`);
        const data = await response.json();
        if (!data.success) {
            throw new Error(data.error || t('Erreur {status}', {status: response.status}));
        }
        currentMangaBakaResults = [data.info];
        await selectSearchResultForEnrichment(seriesId, 0);
    } catch (error) {
        resultDiv.innerHTML = `<div class="error-message">${t('Erreur : {message}', {message: escapeText(error.message)})}</div>`;
    }
}

async function searchSeriesOnMangaBaka() {
    const seriesId = document.getElementById('series-select').value;
    if (!seriesId) {
        await showAlert(t('Veuillez sélectionner une série'));
        return;
    }

    const resultsDiv = document.getElementById('search-results');
    resultsDiv.innerHTML = '<div class="loading" style="padding: 24px"><div class="spinner"></div><p>' + t('Recherche sur MangaBaka…') + '</p></div>';
    resultsDiv.style.display = 'block';
    document.getElementById('enrich-result').innerHTML = '';

    try {
        const data = await MangaBakaAPI.getSearchResultsForSeries(seriesId);

        if (!data.success || !data.results || data.results.length === 0) {
            resultsDiv.innerHTML = '<p class="text-muted">' + t('Aucun résultat. Essayez un autre titre ou collez le lien de la fiche.') + '</p>';
            return;
        }

        const html = renderMangaBakaResults(data.series_id, `« ${escapeText(data.series_title)} »`, data.results);
        resultsDiv.innerHTML = html;
    } catch (error) {
        resultsDiv.innerHTML = `<div class="error-message">${t('Erreur : {message}', {message: escapeText(error.message)})}</div>`;
    }
}

async function selectSearchResultForEnrichment(seriesId, index) {
    const selected = currentMangaBakaResults[index];
    if (!selected) return;
    const title = selected.title || '';
    const resultDiv = document.getElementById('enrich-result');
    resultDiv.innerHTML = '<div class="loading" style="padding: 24px"><div class="spinner"></div><p>' + t('Récupération et enregistrement des informations…') + '</p></div>';
    document.getElementById('search-results').style.display = 'none';

    try {
        const result = await MangaBakaAPI.enrichSeries(seriesId, String(selected.id), 'id');

        if (result.success) {
            // Reload the series data to check the save
            const seriesCheckResponse = await fetch(`/api/series/${seriesId}`);
            const seriesCheck = await seriesCheckResponse.json();

            const linkSaved = seriesCheck.mangabaka && seriesCheck.mangabaka.id === result.info.id;
            const savedCover = (result.mangabaka_data || {}).cover_path;
            const coverSrc = savedCover ? `/${savedCover}` : result.info.cover_url;

            const info = result.info;
            const meta = [
                [t('Volumes'), info.total_volumes], [t('Statut'), info.status ? t(info.status) : ''],
                [t('Mangaka'), info.mangaka, true], [t('Éditeur'), info.editor, true],
            ].filter(([, v]) => v);
            resultDiv.innerHTML = `
                <div class="enriched-card">
                    ${coverSrc ? `<img src="${escapeText(coverSrc)}" alt="">` : ''}
                    <div class="enriched-body">
                        <span class="badge badge-success">${t('Série associée')}</span>
                        <h3>${escapeText(info.title)}</h3>
                        <dl class="meta-grid">
                            ${meta.map(([label, value, wide]) => `<div class="meta-item${wide ? ' wide' : ''}"><dt>${label}</dt><dd>${escapeText(value)}</dd></div>`).join('')}
                        </dl>
                        <p class="form-help">${linkSaved
                            ? t('Les informations ont été enregistrées.')
                            : t('Enregistrement effectué, mais la vérification a échoué : rechargez la page pour confirmer.')}</p>
                    </div>
                </div>
            `;
        } else {
            resultDiv.innerHTML = `<div class="error-message">${t('Erreur : {error}', {error: escapeText(result.error)})}</div>`;
        }
    } catch (error) {
        resultDiv.innerHTML = `<div class="error-message">${t('Erreur : {message}', {message: escapeText(error.message)})}</div>`;
    }
}

async function loadSeriesSelect() {
    const libraryId = document.getElementById('library-select-single').value;
    const select = document.getElementById('series-select');

    if (!libraryId) {
        select.innerHTML = '<option value="">' + t('Sélectionnez une bibliothèque') + '</option>';
        return;
    }

    select.innerHTML = '<option value="">' + t('Chargement...') + '</option>';

    try {
        const response = await fetch(`/api/library/${libraryId}/series`);
        if (!response.ok) throw new Error(t('Erreur API'));

        const series = await response.json();
        if (series.length === 0) {
            select.innerHTML = '<option value="">' + t('Aucune série trouvée dans cette bibliothèque') + '</option>';
        } else {
            select.innerHTML = series.map(s => `<option value="${s.id}">${escapeText(s.title)}</option>`).join('');
        }
    } catch (error) {
        console.error('Erreur chargement séries:', error);
        select.innerHTML = '<option value="">' + t('Erreur lors du chargement') + '</option>';
    }
}

function onLibrarySelectChange() {
    loadSeriesSelect();
    // Reset the custom title
    document.getElementById('custom-search-title').value = '';
}

function onSeriesSelectChange() {
    // Prefill the custom title with the title of the selected series
    const seriesSelect = document.getElementById('series-select');
    const customTitleInput = document.getElementById('custom-search-title');
    const selectedOption = seriesSelect.options[seriesSelect.selectedIndex];

    if (selectedOption.value) {
        customTitleInput.value = selectedOption.text;
    } else {
        customTitleInput.value = '';
    }

    // Reset the previous results
    document.getElementById('search-results').style.display = 'none';
    document.getElementById('enrich-result').innerHTML = '';
}

function onBatchLibrarySelectChange() {
    selectedSeriesIds.clear();
    loadAllSeries();
}

async function loadAllSeries() {
    const libraryId = document.getElementById('library-select-batch').value;

    if (!libraryId) {
        await showAlert(t('Veuillez sélectionner une bibliothèque'));
        return;
    }

    try {
        const response = await fetch(`/api/library/${libraryId}/series`);
        if (!response.ok) return;

        allSeries = await response.json();
        displaySeriesList();
    } catch (error) {
        console.error('Erreur chargement séries:', error);
    }
}

function displaySeriesList() {
    const listDiv = document.getElementById('series-list');
    listDiv.innerHTML = allSeries.map(s => `
        <label class="series-select-item" id="series-${s.id}">
            <input type="checkbox" value="${s.id}" onchange="toggleSeries(${s.id})">
            <span>${escapeText(s.title)}</span>
            ${s.mangabaka_url ? '<span class="badge badge-success">' + t('Enrichie') + '</span>' : ''}
        </label>
    `).join('');
}

function toggleSeries(seriesId) {
    const item = document.getElementById(`series-${seriesId}`);
    if (item.querySelector('input').checked) {
        selectedSeriesIds.add(seriesId);
        item.classList.add('selected');
    } else {
        selectedSeriesIds.delete(seriesId);
        item.classList.remove('selected');
    }
    updateSelectedCount();
}

function selectAllSeries() {
    allSeries.forEach(s => {
        selectedSeriesIds.add(s.id);
        const item = document.getElementById(`series-${s.id}`);
        item.querySelector('input').checked = true;
        item.classList.add('selected');
    });
    updateSelectedCount();
}

function deselectAllSeries() {
    selectedSeriesIds.clear();
    document.querySelectorAll('#series-list input').forEach(input => {
        input.checked = false;
    });
    document.querySelectorAll('#series-list .series-select-item').forEach(item => {
        item.classList.remove('selected');
    });
    updateSelectedCount();
}

function updateSelectedCount() {
    const count = selectedSeriesIds.size;
    document.getElementById('selected-count').textContent = t('{count} série(s) sélectionnée(s)', {count});
}

async function startBatchEnrichment() {
    if (selectedSeriesIds.size === 0) {
        await showAlert(t('Veuillez sélectionner au moins une série'));
        return;
    }

    const ids = Array.from(selectedSeriesIds);
    const resultDiv = document.getElementById('batch-result');

    const results = await MangaBakaAPI.showEnrichmentProgress(ids);
    if (results.success === false) return;  // error already shown (e.g. task running)

    resultDiv.innerHTML = `
        <div class="alert alert-success" style="margin-top: 16px">
            ${t('{count} série(s) enrichie(s)', {count: `<strong>${results.enriched_count}/${results.total}</strong>`})}
            ${results.failed_count > 0 ? ` · <span class="text-warning">${t('{failed_count} non trouvée(s)', {failed_count: results.failed_count})}</span>` : ''}
        </div>
    `;
}

async function loadLibraries() {
    try {
        const response = await fetch('/api/libraries');
        const libraries = await response.json();

        const select = document.getElementById('library-select');
        select.innerHTML = libraries.map(l => `<option value="${l.id}">${escapeText(l.name)}</option>`).join('');
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}

async function loadRefreshPending() {
    try {
        const data = await (await fetch('/api/mangabaka/refresh')).json();
        document.getElementById('refresh-pending').textContent = data.pending
            ? t('{pending} série(s) en cours à mettre à jour.', {pending: data.pending})
            : t('Toutes les séries en cours sont à jour.');
    } catch (error) {
        // information facultative
    }
}

async function refreshOngoing() {
    const resultDiv = document.getElementById('refresh-result');
    resultDiv.innerHTML = '<p class="text-muted">' + t('Démarrage…') + '</p>';
    try {
        const response = await fetch('/api/mangabaka/refresh', { method: 'POST' });
        const start = await response.json();
        if (!start.success) {
            resultDiv.innerHTML = `<div class="error-message">${escapeText(start.error)}</div>`;
            return;
        }
        const state = await MangaBakaAPI.waitForTask(st => {
            if (st.total) {
                resultDiv.innerHTML = `<div class="progress"><div class="progress-fill" style="width: ${Math.round(st.done / st.total * 100)}%"></div></div>
                    <p class="text-muted" style="margin-top: 8px">${st.done}/${st.total}${st.message ? ` — ${escapeText(st.message)}` : ''}</p>`;
            }
        });
        if (state.error) {
            resultDiv.innerHTML = `<div class="error-message">${escapeText(state.error)}</div>`;
            return;
        }
        const r = state.result || {};
        const fmt = (pair) => pair[0] === pair[1] ? escapeText(pair[1] ?? '—')
            : `${escapeText(pair[0] ?? '—')} → <strong>${escapeText(pair[1] ?? '—')}</strong>`;
        const rows = (r.changes || []).map(c => `<tr><td>${escapeText(c.title)}</td>`
            + `<td>${fmt((c.status || []).map(v => v ? t(v) : v))}</td><td>${fmt(c.total_volumes)}</td></tr>`).join('');
        resultDiv.innerHTML = `
            <div class="alert alert-success">
                ${r.refreshed_count || 0}/${r.total || 0} série(s) mise(s) à jour,
                ${(r.changes || []).length} changement(s)${(r.errors || []).length ? ', ' + t('{count} erreur(s)', {count: r.errors.length}) : ''}
            </div>
            ${rows ? `<table class="table" style="margin-top: 12px">
                <thead><tr><th>${t('Série')}</th><th>${t('Statut')}</th><th>${t('Volumes')}</th></tr></thead>
                <tbody>${rows}</tbody></table>` : ''}`;
        loadRefreshPending();
    } catch (error) {
        resultDiv.innerHTML = `<div class="error-message">${escapeText(error.message)}</div>`;
    }
}

async function enrichLibrary() {
    const libraryId = document.getElementById('library-select').value;
    const autoScan = document.getElementById('auto-scan').checked;

    if (!libraryId) {
        await showAlert(t('Veuillez sélectionner une bibliothèque'));
        return;
    }

    const resultDiv = document.getElementById('library-result');
    resultDiv.innerHTML = '<p class="text-muted">' + t('Traitement en cours…') + '</p>';

    const okBox = (html) => `<div class="alert alert-success">${html}</div>`;
    const errBox = (msg) => `<div class="error-message">${t('Erreur : {msg}', {msg: escapeText(msg)})}</div>`;

    try {
        let scanned = null;
        if (autoScan) {
            resultDiv.innerHTML = '<p class="text-muted">' + t('Scan de la bibliothèque…') + '</p>';
            const scanResult = await MangaBakaAPI.startScanAndWait(libraryId);
            if (!scanResult.success) {
                resultDiv.innerHTML = errBox(scanResult.error || t('Scan impossible'));
                return;
            }
            scanned = scanResult.series_count;
        }

        // Enrich the series not yet linked to MangaBaka
        const seriesResponse = await fetch(`/api/library/${libraryId}/series`);
        if (!seriesResponse.ok) throw new Error(`HTTP ${seriesResponse.status}`);
        const series = await seriesResponse.json();
        // Series recently not found are not searched
        // again (automatic retry after 30 days)
        const notEnriched = series.filter(s => !s.mangabaka_url);
        const ids = notEnriched.filter(s => !s.mangabaka_not_found).map(s => s.id);
        const skipped = notEnriched.length - ids.length;
        const skippedHtml = skipped
            ? `<p>${t('{skipped} série(s) introuvable(s) lors d\'un passage récent, ignorée(s) : associez-les avec leur lien MangaBaka (onglet « Une série » ou fiche de la série).', {skipped})}</p>`
            : '';

        if (ids.length === 0) {
            resultDiv.innerHTML = okBox(`<strong>${t('Terminé.')}</strong>
                ${scanned !== null ? `<p>${t('{scanned} séries détectées', {scanned})}</p>` : ''}
                <p>${t('Aucune série à rechercher.')}</p>${skippedHtml}`);
            return;
        }

        const results = await MangaBakaAPI.showEnrichmentProgress(ids);
        if (results.success === false || results.error) {
            resultDiv.innerHTML = errBox(results.error || t('Enrichissement impossible'));
            return;
        }
        resultDiv.innerHTML = okBox(`<strong>${t('Enrichissement terminé.')}</strong>
            ${scanned !== null ? `<p>${t('{scanned} séries détectées', {scanned})}</p>` : ''}
            <p>${results.enriched_count || 0}/${results.total || ids.length} séries enrichies</p>
            ${results.failed_count ? `<p>${t('{failed_count} non trouvée(s)', {failed_count: results.failed_count})}</p>` : ''}${skippedHtml}`);
    } catch (error) {
        resultDiv.innerHTML = errBox(error.message);
    }
}

// Init
window.addEventListener('load', () => {
    // When coming from a modal with parameters, activate the 'single' tab
    if (initialLibraryId || initialSeriesId) {
        // Activate the 'Enrich a series' tab
        document.querySelectorAll('.tab-content').forEach(el => {
            el.classList.remove('active');
        });
        document.querySelectorAll('.tab').forEach(el => {
            el.classList.remove('active');
        });
        document.getElementById('single').classList.add('active');
        document.querySelector('[onclick="switchTab(\'single\')"]').classList.add('active');
    }

    loadLibrariesForSingle();
});
