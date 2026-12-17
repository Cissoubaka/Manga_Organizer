/**
 * Sorting of Prowlarr results and hiding of the results far from the search.
 * Used by the Search page, the Discover page and the volume search of a
 * series sheet. The server gives each result a "relevance" from 0 to 100.
 */

const CLOSE_RELEVANCE = 70;  // every word of the search is in the title
const resultViews = {};

const RESULT_SORTS = {
    relevance: (a, b) => (b.relevance ?? 0) - (a.relevance ?? 0) || (b.seeders || 0) - (a.seeders || 0),
    seeders: (a, b) => (b.seeders || 0) - (a.seeders || 0),
    size: (a, b) => (b.size || 0) - (a.size || 0),
    date: (a, b) => (Date.parse(b.publish_date) || 0) - (Date.parse(a.publish_date) || 0),
};

function isFarResult(result) {
    return result.relevance != null && result.relevance < CLOSE_RELEVANCE;
}

/**
 * Shows results through render(list, controlsHtml), with sorting controls.
 * key identifies the view; its choices are kept for the next results.
 */
function showSortedResults(key, results, render) {
    const previous = resultViews[key] || {};
    resultViews[key] = {results: results || [], render,
                        sort: previous.sort || 'relevance', showFar: Boolean(previous.showFar)};
    refreshSortedResults(key);
}

function refreshSortedResults(key) {
    const view = resultViews[key];
    if (!view) return;
    const sortSelect = document.getElementById(`${key}-sort`);
    const farToggle = document.getElementById(`${key}-far`);
    if (sortSelect) view.sort = sortSelect.value;
    if (farToggle) view.showFar = farToggle.checked;

    const farCount = view.results.filter(isFarResult).length;
    const allFar = farCount === view.results.length;
    const shown = (view.showFar || allFar ? view.results : view.results.filter(r => !isFarResult(r)))
        .slice().sort(RESULT_SORTS[view.sort] || RESULT_SORTS.relevance);
    view.render(shown, sortControlsHtml(key, view, farCount, allFar));
}

function sortControlsHtml(key, view, farCount, allFar) {
    if (!view.results.length) return '';
    const options = [['relevance', t('Pertinence')], ['seeders', t('Seeders')],
                     ['size', t('Taille')], ['date', t('Date')]]
        .map(([value, label]) => `<option value="${value}"${view.sort === value ? ' selected' : ''}>${label}</option>`)
        .join('');
    let far = '';
    if (allFar) {
        far = `<span class="text-faint">${t('Aucun résultat ne contient tous les mots de la recherche : tous sont affichés.')}</span>`;
    } else if (farCount) {
        far = `<label class="results-far-toggle"><input type="checkbox" id="${key}-far"${view.showFar ? ' checked' : ''}
                   onchange="refreshSortedResults('${key}')"> ${t('Afficher les résultats éloignés ({count})', {count: farCount})}</label>`;
    }
    return `
        <div class="results-sort">
            <label>${t('Trier par')}
                <select id="${key}-sort" onchange="refreshSortedResults('${key}')">${options}</select>
            </label>
            ${far}
        </div>`;
}

function farResultBadge(result) {
    return isFarResult(result) ? `<span class="result-far" title="${t('Ce titre ne contient pas tous les mots de la recherche')}">${t('éloigné')}</span>` : '';
}
