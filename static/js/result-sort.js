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
    // Preferred team first (import settings), then the resolution of the title
    quality: (a, b) => qualityRank(a) - qualityRank(b)
        || ((b.quality || {}).resolution || 0) - ((a.quality || {}).resolution || 0)
        || (b.relevance ?? 0) - (a.relevance ?? 0) || (b.seeders || 0) - (a.seeders || 0),
};

function qualityRank(result) {
    const rank = (result.quality || {}).team_rank;
    return rank == null ? Number.MAX_SAFE_INTEGER : rank;
}

const QUALITY_TYPE_LABELS = {
    'digital': () => t('Digital'),
    'scan': () => t('Scan'),
    'scan-sp': () => t('Scan SP'),
    'scan-dp': () => t('Scan DP'),
};

/** Type, resolution and team read in the title of a result */
function qualityBadges(result) {
    const quality = result.quality || {};
    const esc = text => String(text ?? '').replace(/[&<>"']/g, c => (
        {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const badges = [];
    if (quality.type) badges.push(`<span class="badge badge-release-type">${esc(QUALITY_TYPE_LABELS[quality.type]())}</span>`);
    if (quality.resolution) badges.push(`<span class="badge badge-resolution">${esc(t('{width} px', {width: quality.resolution}))}</span>`);
    if (quality.team) {
        const preferred = quality.team_rank != null;
        badges.push(`<span class="badge ${preferred ? 'badge-team-preferred' : 'badge-team'}"
            title="${preferred ? esc(t('Team préférée n° {rank}', {rank: quality.team_rank + 1})) : esc(t('Team'))}">${preferred ? '★ ' : ''}${esc(quality.team)}</span>`);
    }
    return badges.join('');
}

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
    const options = [['relevance', t('Pertinence')], ['quality', t('Qualité')], ['seeders', t('Seeders')],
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
