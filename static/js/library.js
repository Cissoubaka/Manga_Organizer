// The libraryId is defined by the HTML template
// If it is not defined (e.g. from index.html), get it from the URL
if (typeof window.libraryId === 'undefined') {
    const params = new URLSearchParams(window.location.search);
    const urlLibraryId = params.get('libraryId');
    window.libraryId = urlLibraryId ? parseInt(urlLibraryId) : null;
}

let seriesData = [];
let showOnlyMissing = false;
let showOnlyUnenriched = false;
let showOnlyUpgrade = false;
let seriesStatusFilter = 'all'; // 'all', 'completed', 'ongoing'
let currentSeriesTitle = '';

async function loadLibraryInfo() {
    try {
        const titleEl = document.getElementById('library-title');
        const pathEl = document.getElementById('library-path');
        
        // Only load when on the library.html page
        if (!titleEl || !pathEl) {
            return;
        }
        
        const response = await fetch(`/api/libraries/${libraryId}`);
        const library = await response.json();
        
        titleEl.textContent = library.name;
        pathEl.textContent = library.path;
        document.title = t('{name} · Manga Organizer', {name: library.name});
    } catch (error) {
        console.error('Erreur chargement bibliothèque:', error);
    }
}


async function loadLibraryData(options = {}) {
    // options.quiet: refreshes without showing the loading state (keeps the scroll position)
    console.log('loadLibraryData appelée, libraryId:', libraryId);
    const grid = document.getElementById('series-grid');
    
    // Only load the data when on the library.html page
    if (!grid) {
        console.warn('series-grid non trouvé, pas sur library.html');
        return;
    }
    
    if (!options.quiet) {
        grid.innerHTML = '<div class="loading"><div class="spinner"></div><p>' + t('Chargement des données...') + '</p></div>';
    }

    try {
        console.log('Appel API pour libraryId:', libraryId);
        const [seriesResponse, statsResponse] = await Promise.all([
            fetch(`/api/library/${libraryId}/series`),
            fetch(`/api/library/${libraryId}/stats`)
        ]);

        console.log('Réponses reçues:', seriesResponse.ok, statsResponse.ok);
        
        const series = await seriesResponse.json();
        const stats = await statsResponse.json();

        console.log('Données chargées:', series.length, 'séries');
        
        seriesData = series;
        const upgradeChip = document.getElementById('filter-upgrade-btn');
        if (upgradeChip) {
            const count = series.filter(s => s.upgrade_count > 0).length;
            upgradeChip.hidden = !count && !showOnlyUpgrade;
        }
        applyReadingProgress();
        fillMetadataFilters();
        updateStats(stats);
        // Apply the active search and filters again
        filterSeries();
        loadReadingProgress();  // not awaited: Komga may be slow
    } catch (error) {
        console.error('Erreur dans loadLibraryData:', error);
        grid.innerHTML = `<div class="no-data"><h3>${t('Erreur de chargement')}</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
}

// Komga reading progress by series id (null while unknown or Komga disabled)
let readingProgress = null;

async function loadReadingProgress() {
    try {
        const response = await fetch(`/api/komga/progress?library_id=${libraryId}`);
        if (!response.ok) return;
        const data = await response.json();
        if (!data.enabled || data.error) return;
        readingProgress = data.progress || {};
        applyReadingProgress();
        const select = document.getElementById('reading-filter');
        if (select) select.hidden = false;
        filterSeries();
    } catch (error) {
        // Komga unreachable: no reading progress
    }
}

function applyReadingProgress() {
    if (!readingProgress) return;
    seriesData.forEach(s => { s.reading = readingProgress[String(s.id)] || null; });
}

const READING_LABELS = {
    read: () => t('Lue'),
    in_progress: () => t('En cours de lecture'),
    unread: () => t('Non commencée'),
};

function readingBadge(progress) {
    // Small pill: ✓ read, ▶ read/total in progress, nothing when unread
    if (!progress || !progress.total) return '';
    if (progress.status === 'read') {
        return `<span class="reading-pill reading-read" title="${t('Lue')}">✓</span>`;
    }
    if (progress.status === 'in_progress') {
        const title = t('{read} / {total} volumes lus', {read: progress.read, total: progress.total});
        return `<span class="reading-pill reading-progress" title="${escapeHtml(title)}">▶ ${progress.read}/${progress.total}</span>`;
    }
    return '';
}

function updateStats(stats) {
    // Check that the stats elements exist (they only exist on library.html)
    const seriesCountEl = document.getElementById('series-count');
    const volumesCountEl = document.getElementById('volumes-count');
    const totalSizeEl = document.getElementById('total-size');
    const avgPagesEl = document.getElementById('avg-pages');
    
    if (seriesCountEl) seriesCountEl.textContent = stats.total_series;
    if (volumesCountEl) volumesCountEl.textContent = stats.total_volumes;
    if (totalSizeEl) totalSizeEl.textContent = formatBytes(stats.total_size);
    if (avgPagesEl) avgPagesEl.textContent = stats.avg_pages;
}

function displaySeries(series) {
    const grid = document.getElementById('series-grid');
    const counter = document.getElementById('result-count');
    if (counter) {
        counter.textContent = series.length === seriesData.length
            ? (series.length > 1 ? t('{count} séries', {count: series.length}) : t('{count} série', {count: series.length}))
            : t('{shown} / {total} séries', {shown: series.length, total: seriesData.length});
    }

    if (series.length === 0) {
        grid.innerHTML = seriesData.length
            ? '<div class="no-data"><h3>' + t('Aucune série ne correspond') + '</h3><p>' + t('Modifiez la recherche ou les filtres.') + '</p></div>'
            : '<div class="no-data"><h3>' + t('Aucune série') + '</h3><p>' + t('Scannez la bibliothèque pour détecter vos séries.') + '</p></div>';
        return;
    }

    grid.innerHTML = series.map(s => {
        const missing = s.is_oneshot ? [] : (s.missing_volumes || []);
        const total = s.mangabaka_total_volumes;
        const count = s.is_oneshot ? t('One-shot')
            : total ? `${s.total_volumes} / ${total}` : t('{count} vol.', {count: s.total_volumes});
        let meta;
        if (s.is_oneshot) {
            meta = t('One-shot');
        } else if (missing.length) {
            meta = `<span class="warn">${missing.length > 1 ? t('{count} manquants', {count: missing.length}) : t('{count} manquant', {count: missing.length})}</span> · ${t('{count} vol.', {count: s.total_volumes})}`;
        } else {
            meta = s.total_volumes > 1 ? t('{count} volumes', {count: s.total_volumes}) : t('{count} volume', {count: s.total_volumes});
        }
        if (s.upgrade_count) {
            meta += ` · <span class="upgrade-note">${t('{count} à améliorer', {count: s.upgrade_count})}</span>`;
        }
        return `
        <button type="button" class="series-card" onclick="viewSeries(${s.id})">
            <div class="series-cover">
                ${seriesCoverHtml(s)}
                <div class="cover-badges">${calculateSeriesBadge(s)}${s.mangabaka_demographic
                    ? `<span class="cover-demographic">${escapeHtml(s.mangabaka_demographic)}</span>` : ''}</div>
                <span class="cover-count${missing.length ? ' has-missing' : ''}">${count}</span>
                ${readingBadge(s.reading)}
            </div>
            <div class="series-card-title" title="${escapeHtml(s.title)}">${escapeHtml(s.title)}</div>
            ${s.authors ? `<div class="series-card-author" title="${escapeHtml(s.authors)}">${escapeHtml(s.authors)}</div>` : ''}
            <div class="series-card-meta">${meta}</div>
            ${releaseCardLine(s.release)}
        </button>`;
    }).join('');
}

function seriesInitials(title) {
    return String(title || '?').replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/)
        .slice(0, 2).map(w => w[0]).join('').toUpperCase() || '?';
}

// Cover: MangaBaka image, or an empty placeholder if the series is not enriched
function seriesCoverHtml(s) {
    const path = s.mangabaka_cover_path || '';
    const label = s.mangabaka_url ? t('Pas d\'image')
        : s.mangabaka_not_found ? t('Introuvable sur MangaBaka') : t('Non enrichie');
    const empty = `<div class="series-cover-empty"><span class="initials">${escapeHtml(seriesInitials(s.title))}</span>${label}</div>`;
    if (/^covers\/[^/]+$/.test(path)) {
        return `<img src="/${escapeHtml(path)}" alt="" loading="lazy"
                     onerror="this.insertAdjacentHTML('afterend', this.dataset.empty); this.remove();"
                     data-empty="${escapeHtml(empty)}">`;
    }
    return empty;
}

// Helper deciding the status of a series (for the filter)
function getSeriesStatus(series) {
    const hasMangaBakaInfo = series.mangabaka_total_volumes;
    const hasMissingVolumes = series.missing_volumes && series.missing_volumes.length > 0;
    const isMangaBakaComplete = series.mangabaka_status && (
        series.mangabaka_status.toLowerCase().includes('terminé') || 
        series.mangabaka_status.toLowerCase().includes('termin')
    );
    const isMangaBakaOngoing = series.mangabaka_status && 
        series.mangabaka_status.toLowerCase().includes('en cours');
    const volumesMatch = hasMangaBakaInfo && series.total_volumes === series.mangabaka_total_volumes;
    const volumesDontMatch = hasMangaBakaInfo && series.total_volumes !== series.mangabaka_total_volumes;
    
    // For the FILTER, only "Finished" (really finished, nothing missing) is "completed"
    // All the others (Missing, Incomplete, Ongoing) are "ongoing"
    
    // "Finished": local volumes = MangaBaka volumes AND series finished on MangaBaka AND nothing missing
    if (volumesMatch && isMangaBakaComplete && !hasMissingVolumes) {
        return 'completed';
    }
    
    // Everything else is "ongoing"
    if (hasMissingVolumes || volumesDontMatch || isMangaBakaOngoing) {
        return 'ongoing';
    }
    
    // Without MangaBaka info, treat as "unknown"
    return 'unknown';
}

// MangaBaka type and content rating (content suitable for everyone is not shown)
const MANGABAKA_TYPE_LABELS = {
    manga: t('Manga'), manhwa: t('Manhwa'), manhua: t('Manhua'),
    novel: t('Roman'), oel: t('OEL (manga non asiatique)'), other: t('Autre'),
};
const MANGABAKA_CONTENT_LABELS = {
    suggestive: t('Contenu suggestif'), erotica: t('Contenu érotique'), pornographic: t('Contenu pornographique'),
};

function mangaBakaTypeLabel(type) {
    return MANGABAKA_TYPE_LABELS[type] || type;
}

// Status pill of a series (colours customisable in the settings)
const BADGE_DEFAULT_COLORS = {
    complete: '#10b981',    // green
    ongoing: '#ef4444',     // red
    incomplete: '#f59e0b',  // orange
    missing: '#3b82f6'      // blue
};

function calculateSeriesBadge(series) {
    let colors = BADGE_DEFAULT_COLORS;
    try {
        colors = { ...BADGE_DEFAULT_COLORS, ...(JSON.parse(localStorage.getItem('badgeColors')) || {}) };
    } catch (e) { /* unreadable value: default colours */ }
    const badge = (color, label) =>
        `<span class="status-badge" style="--badge: ${escapeHtml(color)}">${label}</span>`;

    const hasMangaBakaInfo = series.mangabaka_total_volumes;
    const hasMissingVolumes = series.missing_volumes && series.missing_volumes.length > 0;
    const isMangaBakaComplete = series.mangabaka_status && (
        series.mangabaka_status.toLowerCase().includes('terminé') ||
        series.mangabaka_status.toLowerCase().includes('termin')
    );
    const isMangaBakaOngoing = series.mangabaka_status &&
        series.mangabaka_status.toLowerCase().includes('en cours');
    const volumesMatch = hasMangaBakaInfo && series.total_volumes === series.mangabaka_total_volumes;
    const volumesDontMatch = hasMangaBakaInfo && series.total_volumes !== series.mangabaka_total_volumes;

    // "Missing" is tested before "Finished": missing volumes take priority
    if (isMangaBakaComplete && hasMissingVolumes) return badge(colors.missing, t('Manquant'));
    if (volumesMatch && isMangaBakaComplete) return badge(colors.complete, t('Finie'));
    if (hasMissingVolumes && !isMangaBakaComplete) return badge(colors.incomplete, t('Incomplet'));
    if (volumesDontMatch || isMangaBakaOngoing) return badge(colors.ongoing, t('En cours'));
    return '';
}

// ----- Teams, types and resolution of the files of a series -----
const RELEASE_TYPE_LABELS = {
    'digital': () => t('Digital'),
    'scan': () => t('Scan'),
    'scan-sp': () => t('Scan SP'),
    'scan-dp': () => t('Scan DP'),
};
const RESOLUTION_CLASSES = {
    'low': { label: () => t('< 1000 px'), test: w => w < 1000 },
    'mid': { label: () => t('1000 à 1499 px'), test: w => w >= 1000 && w < 1500 },
    'high': { label: () => t('≥ 1500 px'), test: w => w >= 1500 },
};

function releaseWidthText(release) {
    if (!release || !release.width_min) return '';
    const { width_min: min, width_max: max } = release;
    return max > min * 1.05 ? t('{min} à {max} px', {min, max}) : t('{width} px', {width: max});
}

function releaseCardLine(release) {
    if (!release) return '';
    const parts = [...(release.types || []).map(k => RELEASE_TYPE_LABELS[k]()), releaseWidthText(release)]
        .filter(Boolean);
    return parts.length ? `<div class="series-card-release">${escapeHtml(parts.join(' · '))}</div>` : '';
}

function releaseTagsHtml(release) {
    if (!release) return '';
    const types = (release.types || []).map(k =>
        seriesFieldLink('release', k, 'badge badge-release-type'));
    const width = releaseWidthText(release);
    const teams = (release.teams || []).map(team =>
        seriesFieldLink('team', team, 'badge badge-team', `👥 ${escapeHtml(team)}`));
    const widthClass = Object.keys(RESOLUTION_CLASSES).find(k => release.width_max && RESOLUTION_CLASSES[k].test(release.width_max));
    return [...types,
        width ? seriesFieldLink('width', widthClass, 'badge badge-resolution', `🖼 ${escapeHtml(width)}`) : '',
        ...teams].join('');
}

// Text without case or accents ("Hôzuki" = "hozuki")
function foldText(text) {
    return String(text || '').normalize('NFKD').replace(/\p{M}/gu, '').replace(/[’`]/g, "'").toLowerCase();
}

// Words of an author name; the long vowels are written in several ways
// ("Junji Itou", "Itō", "Ito")
function authorWords(text) {
    return foldText(text).split(/[^\p{L}\p{N}]+/u).filter(Boolean)
        .map(word => word.replace(/o[ou]+/g, 'o').replace(/uu+/g, 'u'));
}

// How a series answers a search: 'title', 'author' (every word typed starts a
// word of the authors, in any order) or null
function seriesSearchMatch(series, query) {
    const term = foldText(query).trim();
    if (!term || foldText(series.title).includes(term)) return 'title';
    const words = authorWords(query);
    const known = authorWords([series.authors, ...(series.author_aliases || [])].join(' '));
    return words.length && words.every(word => known.some(name => name.startsWith(word))) ? 'author' : null;
}

// Fields of the series sheet that lead to the series with the same value
// (home page, every library): label, text of a value, and its test on a series
const SERIES_FIELDS = {
    author: { label: () => t('Auteur'), test: (s, value) => {
        const known = authorWords([s.authors, ...(s.author_aliases || [])].join(' '));
        const words = authorWords(value);
        return words.length > 0 && words.every(word => known.includes(word));
    } },
    editor: { label: () => t('Éditeur'), test: (s, value) => s.mangabaka_editor === value },
    demographic: { label: () => t('Démographie'), test: (s, value) => s.mangabaka_demographic === value },
    genre: { label: () => t('Genre'), text: value => t(value), test: (s, value) => (s.mangabaka_genres || []).includes(value) },
    theme: { label: () => t('Thème'), test: (s, value) => (s.mangabaka_themes || []).includes(value) },
    type: { label: () => t('Type'), text: value => mangaBakaTypeLabel(value), test: (s, value) => s.mangabaka_type === value },
    status: { label: () => t('Statut'), text: value => t(value), test: (s, value) => s.mangabaka_status === value },
    year: { label: () => t('Année de début'), test: (s, value) => String(s.mangabaka_year_start) === value },
    anime: { label: () => t('Anime'), text: () => t('Adapté en anime'), test: s => s.mangabaka_has_anime },
    content: { label: () => t('Contenu'), text: value => MANGABAKA_CONTENT_LABELS[value] || value,
               test: (s, value) => s.mangabaka_content_rating === value },
    release: { label: () => t('Type des fichiers'), text: value => RELEASE_TYPE_LABELS[value] ? RELEASE_TYPE_LABELS[value]() : value,
               test: (s, value) => ((s.release || {}).types || []).includes(value) },
    width: { label: () => t('Largeur des pages'), text: value => RESOLUTION_CLASSES[value] ? RESOLUTION_CLASSES[value].label() : value,
             test: (s, value) => Boolean(RESOLUTION_CLASSES[value] && (s.release || {}).width_max
                 && RESOLUTION_CLASSES[value].test(s.release.width_max)) },
    team: { label: () => t('Team'), test: (s, value) => ((s.release || {}).teams || [])
        .some(team => foldText(team) === foldText(value)) },
    tag: { label: () => t('Tag'), test: (s, value) => (s.tags || []).includes(value) },
};

function seriesFieldText(field, value) {
    const definition = SERIES_FIELDS[field];
    return definition.text ? definition.text(value) : value;
}

function seriesFieldUrl(field, value) {
    return `/?${new URLSearchParams({ field, value })}`;
}

// Value of a sheet as a link; className: look of a badge, content: HTML shown
// in place of the value
function seriesFieldLink(field, value, className = 'field-link', content = null) {
    const text = seriesFieldText(field, String(value));
    return `<a href="${escapeHtml(seriesFieldUrl(field, value))}" class="${className}"
        title="${escapeHtml(t('Voir les séries avec la même valeur : {value}', {value: text}))}">${content ?? escapeHtml(text)}</a>`;
}

function filterSeries() {
    const searchTerm = document.getElementById('search').value;
    let filtered = seriesData.filter(s => seriesSearchMatch(s, searchTerm));
    
    if (showOnlyMissing) {
        filtered = filtered.filter(s => s.missing_volumes.length > 0);
    }
    
    if (showOnlyUpgrade) {
        filtered = filtered.filter(s => s.upgrade_count > 0);
    }

    if (showOnlyUnenriched) {
        filtered = filtered.filter(s => !s.mangabaka_url);
    }

    const genre = document.getElementById('genre-filter')?.value;
    if (genre) {
        filtered = filtered.filter(s => (s.mangabaka_genres || []).includes(genre));
    }
    const demographic = document.getElementById('demographic-filter')?.value;
    if (demographic) {
        filtered = filtered.filter(s => s.mangabaka_demographic === demographic);
    }
    const team = document.getElementById('team-filter')?.value;
    if (team) {
        filtered = filtered.filter(s => ((s.release || {}).teams || []).includes(team));
    }
    const releaseType = document.getElementById('type-filter')?.value;
    if (releaseType) {
        filtered = filtered.filter(s => ((s.release || {}).types || []).includes(releaseType));
    }
    const resolution = document.getElementById('resolution-filter')?.value;
    if (resolution) {
        filtered = filtered.filter(s => (s.release || {}).width_max
            && RESOLUTION_CLASSES[resolution].test(s.release.width_max));
    }
    
    const reading = document.getElementById('reading-filter')?.value;
    if (reading && readingProgress) {
        filtered = filtered.filter(s => (s.reading ? s.reading.status : 'unread') === reading);
    }

    // Use getSeriesStatus for consistency with the badges
    if (seriesStatusFilter === 'completed') {
        filtered = filtered.filter(s => getSeriesStatus(s) === 'completed');
    } else if (seriesStatusFilter === 'ongoing') {
        filtered = filtered.filter(s => getSeriesStatus(s) === 'ongoing');
    }
    
    displaySeries(filtered);
}

// Genre and audience lists built from the series of the library (with counts);
// a list stays hidden while no series has this information
function fillMetadataFilters() {
    const fill = (id, valuesOf, label, order = null) => {
        const select = document.getElementById(id);
        if (!select) return;
        const counts = new Map();
        seriesData.forEach(s => valuesOf(s).forEach(v => counts.set(v, (counts.get(v) || 0) + 1)));
        const current = select.value;
        const options = [...counts.entries()]
            .map(([value, count]) => ({ value, count, text: label(value) }))
            .sort(order ? (a, b) => order.indexOf(a.value) - order.indexOf(b.value)
                        : (a, b) => a.text.localeCompare(b.text, uiLocale()));
        select.length = 1;  // keep "All"
        options.forEach(o => select.add(new Option(`${o.text} (${o.count})`, o.value)));
        select.value = counts.has(current) ? current : '';
        select.hidden = options.length === 0;
    };
    fill('genre-filter', s => s.mangabaka_genres || [], g => t(g));
    fill('demographic-filter', s => s.mangabaka_demographic ? [s.mangabaka_demographic] : [], d => d);
    fill('team-filter', s => (s.release || {}).teams || [], team => team);
    fill('type-filter', s => (s.release || {}).types || [], k => RELEASE_TYPE_LABELS[k](), Object.keys(RELEASE_TYPE_LABELS));
    // Resolution: class of the best file of the series
    fill('resolution-filter', s => {
        const width = (s.release || {}).width_max;
        return width ? Object.keys(RESOLUTION_CLASSES).filter(k => RESOLUTION_CLASSES[k].test(width)) : [];
    }, k => RESOLUTION_CLASSES[k].label(), Object.keys(RESOLUTION_CLASSES));
}

function setStatusFilter(status) {
    seriesStatusFilter = status;
    document.querySelectorAll('#status-filter button').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.status === status);
    });
    filterSeries();
}

// Kept for compatibility: cycles All → Finished → Ongoing
function toggleStatusFilter() {
    const next = { all: 'completed', completed: 'ongoing', ongoing: 'all' };
    setStatusFilter(next[seriesStatusFilter] || 'all');
}

function toggleMissingFilter() {
    showOnlyMissing = !showOnlyMissing;
    document.getElementById('filter-btn').classList.toggle('active', showOnlyMissing);
    filterSeries();
}

function toggleUpgradeFilter() {
    showOnlyUpgrade = !showOnlyUpgrade;
    document.getElementById('filter-upgrade-btn').classList.toggle('active', showOnlyUpgrade);
    filterSeries();
}

function openDuplicates() {
    showDuplicates({
        libraryId: Number(libraryId),
        title: document.getElementById('library-title').textContent,
        canEdit: window.IS_ADMIN,
        onSeries: viewSeries,
        onDone: () => loadLibraryData({ quiet: true }),
    });
}

function toggleUnenrichedFilter() {
    showOnlyUnenriched = !showOnlyUnenriched;
    document.getElementById('filter-unenriched-btn').classList.toggle('active', showOnlyUnenriched);
    filterSeries();
}

function openDeepScanReport(result = null) {
    showDeepScanReport({
        libraryId: Number(libraryId),
        title: document.getElementById('library-title').textContent,
        result,
        onSeries: viewSeries,
        onReplace: file => searchMissingVolume(file.series_title, file.volume_number),
    });
}

// ComicInfo.xml written in the CBZ of a series (background task)
async function writeSeriesComicInfo(seriesId) {
    if (!await showConfirm(t('Écrire un ComicInfo.xml dans chaque CBZ de « {title} » ? Les fichiers sont réécrits (les pages ne changent pas) ; un ComicInfo.xml déjà présent est mis à jour, ses autres champs sont gardés. Les CBR et CB7 sont ignorés.', {title: currentSeriesTitle}),
                           {okLabel: t('Écrire les métadonnées')})) {
        return;
    }
    const button = document.getElementById(`comicinfo-btn-${seriesId}`);
    try {
        const response = await fetch('/api/comicinfo/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ series_id: seriesId })
        });
        const start = await response.json();
        if (!start.success) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (start.error || t('Erreur inconnue')));
            return;
        }
        if (button) button.disabled = true;
        const state = await MangaBakaAPI.waitForTask(st => {
            if (button && st.total) button.textContent = t('Écriture {done}/{total}…', {done: st.done, total: st.total});
        });
        await showAlert(comicInfoSummary(state));
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = t('Écrire les métadonnées');
        }
    }
}

function comicInfoSummary(state) {
    if (state.error) return '❌ ' + t('Erreur:') + ' ' + state.error;
    const r = state.result || {};
    let message = (r.failed ? '⚠️ ' : '✅ ') + t('{written} fichier(s) mis à jour, {unchanged} déjà à jour, {skipped} ignoré(s) (CBR, CB7, PDF, EPUB ou absents), {failed} en erreur', r);
    (r.errors || []).slice(0, 5).forEach(e => { message += `\n- ${e.file} : ${e.error}`; });
    return message;
}

// Deep scan of one series: every file is measured again
async function deepScanSeries(seriesId) {
    const button = document.getElementById(`deep-scan-series-btn-${seriesId}`);
    try {
        const response = await fetch('/api/deep-scan/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ series_id: seriesId })
        });
        const start = await response.json();
        if (!start.success) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (start.error || t('Erreur inconnue')));
            return;
        }
        if (button) button.disabled = true;
        const state = await MangaBakaAPI.waitForTask(st => {
            if (button && st.total) button.textContent = t('Analyse {done}/{total}…', {done: st.done, total: st.total});
        });
        markTaskSeen(state);
        if (state.error) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + state.error);
            return;
        }
        const r = state.result || {};
        const parts = [
            t('{count} analysé(s)', {count: r.measured || 0}),
            r.unreadable ? t('{count} illisible(s)', {count: r.unreadable}) : '',
            r.damaged ? t('{count} avec des pages abîmées', {count: r.damaged}) : '',
            r.skipped ? t('{count} non analysable(s) (PDF, EPUB…)', {count: r.skipped}) : '',
            r.missing ? t('{count} absent(s) du disque', {count: r.missing}) : '',
        ].filter(Boolean);
        await showAlert(((r.unreadable || r.damaged) ? '⚠️ ' : '✅ ') + t('Scan approfondi terminé : {details}', {details: parts.join(', ')}));
        // The sheet shows the new widths and damaged pages
        if (document.getElementById(`series-actions-${seriesId}`)) viewSeries(seriesId);
        if (typeof loadLibraryData === 'function' && document.getElementById('series-grid')) {
            loadLibraryData({ quiet: true });
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    } finally {
        if (button) {
            button.disabled = false;
            button.textContent = t('Scan approfondi');
        }
    }
}

// Deep scan of this library; a second click while it runs offers to stop it
async function deepScanLibrary() {
    const state = await fetch('/api/tasks/status').then(r => r.json()).catch(() => ({}));
    if (state.running && state.name === 'deep_scan') {
        if (await showConfirm(t('Arrêter le scan approfondi en cours ?'), {okLabel: t('Arrêter'), danger: true})) {
            await fetch('/api/deep-scan/cancel', { method: 'POST' });
        }
        return;
    }
    if (!await showConfirm(t('Mesurer la largeur des pages de chaque fichier de cette bibliothèque ? Seuls les fichiers nouveaux ou modifiés sont ouverts ; cela peut prendre du temps.'),
                           {okLabel: t('Scan approfondi')})) {
        return;
    }
    try {
        const response = await fetch('/api/deep-scan/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ library_id: Number(libraryId) })
        });
        const start = await response.json();
        if (!start.success) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (start.error || t('Erreur inconnue')));
            return;
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
        return;
    }
    await followLibraryTask('deep_scan');
}

async function scanLibrary(passedLibraryId) {
    // Two ways of calling it:
    // 1. From library.html: without a parameter, uses the global libraryId and event.target for the button
    // 2. From index.html: with libraryId as a parameter
    
    let libId = passedLibraryId || libraryId;
    
    if (!libId) {
        await showAlert('❌ ' + t('Erreur: Aucune bibliothèque sélectionnée'));
        return;
    }
    
    // Check whether we are on library.html by looking for the series-grid element
    const isLibraryPage = document.getElementById('series-grid') !== null;
    
    if (isLibraryPage) {
        // library.html mode: the "Scan" button on the detail page
        try {
            const response = await fetch(`/api/scan/${libId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });
            const start = await response.json();
            if (!start.success) {
                await showAlert('❌ ' + t('Erreur:') + ' ' + (start.error || t('Erreur inconnue')));
                return;
            }
        } catch (error) {
            await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
            return;
        }
        await followLibraryTask('scan');
    } else {
        // index.html mode: the "Scan" button on the library list
        if (!await showConfirm(t('Voulez-vous scanner cette bibliothèque ? Cela peut prendre du temps.'), {okLabel: t('Scanner')})) {
            return;
        }

        try {
            const data = await MangaBakaAPI.startScanAndWait(libId);

            if (data.success) {
                await showAlert('✅ ' + t('Scan terminé ! {series_count} séries trouvées.', {series_count: data.series_count}));
                location.reload();
            } else {
                await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
            }
        } catch (error) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + error.message);
        }
    }
}

async function scanSeries(seriesId) {
    try {
        const response = await fetch(`/api/scan/series/${seriesId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        
        const data = await response.json();
        
        if (data.success) {
            await showAlert('✅ ' + t('Scan de la série terminé !\n{volumes_count} volume(s) détecté(s).', {volumes_count: data.volumes_count}));
            // Reload the series details
            const seriesData = await fetch(`/api/series/${seriesId}`);
            if (seriesData.ok) {
                closeModal();
                // Reload the page to see the changes (if on library.html)
                if (typeof loadLibraryData === 'function') {
                    await loadLibraryData();
                }
            }
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    }
}

async function toggleOneshot(seriesId) {
    try {
        const response = await fetch(`/api/series/${seriesId}/toggle-oneshot`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        
        const data = await response.json();
        
        if (data.success) {
            // Reload the modal to show the new state
            viewSeries(seriesId);
            
            // Also reload the list to update the badges (if on library.html)
            setTimeout(() => {
                if (typeof loadLibraryData === 'function') {
                    loadLibraryData();
                }
            }, 500);
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    }
}

async function enrichAllSeries() {
    if (!await showConfirm(t('Enrichir toutes les séries sans infos MangaBaka?\n\nCette opération peut prendre du temps...'), {okLabel: t('Enrichir')})) {
        return;
    }

    const startEnrich = async (retryNotFound) => {
        const response = await fetch(`/api/library/${libraryId}/enrich`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ retry_not_found: retryNotFound })
        });
        return response.json();
    };

    try {
        let data = await startEnrich(false);

        if (!data.success) {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
            return;
        }
        // Series not found during a recent pass are skipped:
        // only retry them on request
        if (!data.started && data.skipped_not_found) {
            if (!await showConfirm(t('Toutes les séries restantes ({count}) ont déjà été cherchées sans succès ces 30 derniers jours.', {count: data.skipped_not_found})
                + '\n\n' + t('Les rechercher à nouveau quand même ?') + '\n\n💡 '
                + t('Pour une série précise, collez son lien MangaBaka dans sa fiche.'))) {
                return;
            }
            data = await startEnrich(true);
            if (!data.success) {
                await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
                return;
            }
        }
        if (!data.started) {
            await showAlert('ℹ️ ' + (data.message || t('Aucune série à enrichir')));
            return;
        }
        if (data.skipped_not_found) {
            showMessage(t('{count} série(s) introuvable(s) récemment ignorée(s) (nouvel essai automatique après 30 jours)', {count: data.skipped_not_found}), 'info', 6000);
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
        return;
    }

    // Background task: follow the progress (about 2 s per series)
    await followLibraryTask('enrich');
}

// ===== Following background tasks (scan / enrichment) =====
// The task runs on the server: leaving the page does not stop it.
// Back on the page, resumeLibraryTask() resumes showing the progress.

const LIBRARY_TASKS = {
    scan: {
        buttonId: 'scan-btn',
        idleText: t('Scanner'),
        progressText: () => t('Scan en cours…'),
        resultMessage: r => '✅ ' + t('Scan terminé !\n{series_count} séries trouvées.\n\n💡 Utilisez le bouton "Enrichir" pour récupérer les infos MangaBaka', {series_count: r.series_count}),
    },
    deep_scan: {
        buttonId: 'deep-scan-btn',
        idleText: t('Scan approfondi'),
        progressText: st => st.cancel_requested ? t('Arrêt en cours…')
            : st.total ? t('Analyse {done}/{total}…', {done: st.done, total: st.total}) : t('Analyse en cours…'),
        // The result is shown in the results window (deep-scan-report.js)
        resultMessage: () => '',
    },
    enrich: {
        buttonId: 'enrich-btn',
        idleText: t('Enrichir'),
        progressText: st => st.total ? t('Enrichissement {done}/{total}…', {done: st.done, total: st.total}) : t('Enrichissement en cours…'),
        resultMessage: r => {
            let msg = '✅ ' + t('Enrichissement terminé!\n{enriched_count} séries enrichies\n{failed_count} non trouvées', {enriched_count: r.enriched_count, failed_count: r.failed_count});
            const notFound = r.not_found || [];
            if (notFound.length) {
                msg += '\n\n' + t('Non trouvées (collez leur lien MangaBaka dans leur fiche) :\n- {notFound}', {notFound: notFound.slice(0, 20).join('\n- ')});
                if (notFound.length > 20) msg += '\n… ' + t('et {p} autres (filtre « Séries non enrichies »)', {p: notFound.length - 20});
            }
            const errors = r.errors || [];
            if (errors.length) {
                msg += '\n\n⚠️ ' + t('{count} erreur(s), ex. : {title} — {error}', {count: errors.length, title: errors[0].title, error: errors[0].error});
            }
            return msg;
        },
    },
};

function isTaskForThisLibrary(state) {
    return state && LIBRARY_TASKS[state.name] && state.context
        && Number(state.context.library_id) === Number(libraryId);
}

function markTaskSeen(state) {
    // Avoid showing again the result of a task already seen
    if (state && state.finished_at) localStorage.setItem('lastSeenTaskFinishedAt', String(state.finished_at));
}

async function showTaskResult(name, state) {
    markTaskSeen(state);
    if (name === 'deep_scan' && !state.error) {
        openDeepScanReport(state.result);
        return;
    }
    if (state.error) {
        await showAlert('❌ ' + t('Erreur:') + ' ' + state.error);
    } else {
        await showAlert(LIBRARY_TASKS[name].resultMessage(state.result || {}));
    }
}

async function followLibraryTask(name, initialState = null) {
    const task = LIBRARY_TASKS[name];
    const button = document.getElementById(task.buttonId);
    // The label is in a <span> next to the icon
    const label = button && (button.querySelector('span') || button);
    if (button) {
        // The deep scan button stays active: a click while it runs offers to stop it
        button.disabled = name !== 'deep_scan';
        label.textContent = task.progressText(initialState || {});
    }
    try {
        const state = await MangaBakaAPI.waitForTask(st => {
            if (button) label.textContent = task.progressText(st);
        });
        showTaskResult(name, state);
        await loadLibraryData();
    } finally {
        if (button) {
            button.disabled = false;
            label.textContent = task.idleText;
        }
    }
}

async function resumeLibraryTask() {
    let state;
    try {
        const response = await fetch('/api/tasks/status');
        if (!response.ok) return;
        state = await response.json();
    } catch (error) {
        return;
    }
    if (!isTaskForThisLibrary(state)) return;

    if (state.running) {
        await followLibraryTask(state.name, state);
        return;
    }
    // Task finished while away (within the last hour): show its result once
    const seen = Number(localStorage.getItem('lastSeenTaskFinishedAt') || 0);
    const recent = state.finished_at && (Date.now() / 1000 - state.finished_at) < 3600;
    if (recent && state.finished_at > seen) {
        showTaskResult(state.name, state);
    }
}

function volumeRowHtml(v, isOneshot) {
    // Width measured in the file (deep scan, import), otherwise the tag of the name
    const resolution = v.page_width ? t('{width} px', {width: v.page_width}) : v.resolution;
    const details = [v.author, v.year, resolution].filter(Boolean).map(escapeHtml).join(' · ');
    const damaged = v.damaged_pages || [];
    const upgrade = v.upgrade || [];
    let problem = '';
    const badges = [];
    const notes = [];
    if (v.unreadable || damaged.length) {
        const label = v.unreadable ? t('Illisible') : t('{count} page(s) abîmée(s)', {count: damaged.length});
        const detail = [v.read_error, damaged.length ? t('Pages : {pages}', {pages: damaged.join(', ')}) : '']
            .filter(Boolean).join(' — ');
        badges.push(`<span class="badge badge-danger" title="${escapeHtml(detail)}">⚠ ${escapeHtml(label)}</span>`);
        notes.push(detail);
    }
    if (upgrade.length) {
        const detail = upgrade.join(' · ');
        badges.push(`<span class="badge badge-warning" title="${escapeHtml(detail)}">${t('À améliorer')}</span>`);
        notes.push(detail);
    }
    if (v.duplicate) {
        badges.push(`<span class="badge" title="${t('Ce volume est présent en plusieurs fichiers (bouton Doublons de la bibliothèque)')}">${t('Doublon')}</span>`);
    }
    if (badges.length) {
        const search = (v.unreadable || damaged.length || upgrade.length) && v.volume_number != null;
        problem = `<div class="volume-problem">
            ${badges.join('')}
            <span class="text-faint">${escapeHtml(notes.filter(Boolean).join(' — '))}</span>
            ${search ? `<button type="button" class="btn btn-secondary btn-sm"
                onclick="searchMissingVolume(currentSeriesTitle, ${Number(v.volume_number)})">${
                v.unreadable || damaged.length ? t('Chercher un remplaçant') : t('Chercher mieux')}</button>` : ''}
        </div>`;
    }
    return `
        <div class="volume-item${v.unreadable || damaged.length ? ' volume-damaged' : ''}${upgrade.length ? ' volume-upgrade' : ''}" data-filename="${escapeHtml(String(v.filename || '').toLowerCase())}">
            <div class="volume-number">${isOneshot ? 'OS' : (v.volume_number ?? '?')}</div>
            <div style="min-width: 0">
                <div class="volume-filename" title="${escapeHtml(v.filename)}">${escapeHtml(v.filename)}</div>
                ${details ? `<div class="volume-sub">${details}</div>` : ''}
                ${problem}
            </div>
            <div class="volume-meta">
                <span>${v.page_count} p.</span>
                <span>${formatBytes(v.file_size)}</span>
                <span class="fmt">${escapeHtml((v.format || '').toUpperCase())}</span>
                <span class="volume-reading"></span>
            </div>
        </div>`;
}

async function viewSeries(seriesId) {
    const modal = document.getElementById('series-modal');
    const modalBody = document.getElementById('modal-body');

    modal.classList.add('active');
    modalBody.innerHTML = '<div class="loading"><div class="spinner"></div><p>' + t('Chargement des détails…') + '</p></div>';

    try {
        const response = await fetch(`/api/series/${seriesId}`);
        if (!response.ok) {
            const text = await response.text();
            throw new Error(t('Erreur serveur {status}: {text}', {status: response.status, text: text.substring(0, 200)}));
        }
        const data = await response.json();
        currentSeriesTitle = data.title;
        // Same volume in several files: marked on each copy
        const copies = {};
        (data.volumes || []).forEach(v => {
            if (v.volume_number == null || data.is_oneshot) return;
            const key = `${v.part_number ?? ''}/${v.volume_number}`;
            copies[key] = (copies[key] || 0) + 1;
        });
        (data.volumes || []).forEach(v => {
            v.duplicate = v.volume_number != null && copies[`${v.part_number ?? ''}/${v.volume_number}`] > 1;
        });

        const mb = data.mangabaka || {};
        const enriched = Boolean(mb.url);
        const cover = /^covers\/[^/]+$/.test(mb.cover_path || '') ? `/${escapeHtml(mb.cover_path)}` : '';
        const missing = data.is_oneshot ? [] : (data.missing_volumes || []);

        // ----- Header: cover and info -----
        const authors = String(data.authors || '').split(',').map(a => a.trim()).filter(Boolean);
        const metaItems = [  // label, HTML, wide
            [t('Volumes'), data.is_oneshot ? t('One-shot')
                : (mb.total_volumes ? t('{count} dans la collection sur {total}', {count: data.total_volumes, total: mb.total_volumes})
                    : t('{count} dans la collection', {count: data.total_volumes}))],
            [t('Statut'), mb.status ? seriesFieldLink('status', mb.status) : ''],
            [t('Années'), mb.year_start ? `${seriesFieldLink('year', mb.year_start)}${mb.year_end ? ` – ${escapeHtml(mb.year_end)}` : ''}` : ''],
            [t('Type'), mb.type ? seriesFieldLink('type', mb.type) : ''],
            [t('Note MangaBaka'), mb.rating ? t('{rating} / 100', {rating: mb.rating}) : ''],
            [t('Mangaka'), authors.map(a => seriesFieldLink('author', a)).join(', '), true],
            [t('Éditeur'), mb.editor ? seriesFieldLink('editor', mb.editor) : '', true],
            [t('Thèmes'), (mb.themes || []).map(theme => seriesFieldLink('theme', theme)).join(' · '), true],
        ].filter(([, value]) => value);

        const contentLabel = MANGABAKA_CONTENT_LABELS[mb.content_rating];
        const genreTags = [
            mb.demographic ? seriesFieldLink('demographic', mb.demographic, 'badge badge-accent') : '',
            ...(mb.genres || []).map(g => seriesFieldLink('genre', g, 'badge badge-genre')),
            mb.has_anime ? seriesFieldLink('anime', '1', 'badge badge-info') : '',
            contentLabel ? seriesFieldLink('content', mb.content_rating, 'badge badge-warning') : '',
        ].join('');

        const tags = [
            calculateSeriesBadge({ ...data, mangabaka_total_volumes: mb.total_volumes, mangabaka_status: mb.status }),
            data.is_oneshot ? '<span class="badge badge-accent">' + t('One-shot') + '</span>' : '',
            data.has_parts ? '<span class="badge">' + t('Arcs / parties') + '</span>' : '',
            enriched ? '' : '<span class="badge badge-warning">' + t('Non enrichie') + '</span>',
        ].join('');

        const ebdz = data.ebdz;
        const actions = `
            ${ebdz ? (ebdz.topic_url
                ? `<a href="${safeUrl(ebdz.topic_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm">${t('Voir sur ebdz ↗')}</a>`
                : `<a href="${safeUrl(ebdz.search_url)}" target="_blank" rel="noopener noreferrer" class="btn btn-secondary btn-sm"
                     onclick="localStorage.setItem('ebdzLastSeries', '${seriesId}')">${t('Chercher sur ebdz ↗')}</a>`) : ''}
            ${enriched
                ? `<a href="${safeUrl(mb.url)}" target="_blank" rel="noopener" class="btn btn-sm">${t('Voir sur MangaBaka ↗')}</a>`
                : `<button class="btn btn-sm" onclick="enrichSeriesFromModal(${seriesId}, currentSeriesTitle, event)">${t('Enrichir')}</button>`}
            <button class="btn btn-secondary btn-sm" onclick="searchMangaBakaManually(${seriesId}, ${data.library.id})">
                ${enriched ? t('Chercher un autre titre') : t('Chercher manuellement')}
            </button>
            <button class="btn btn-secondary btn-sm" onclick="scanSeries(${seriesId})">${t('Scanner la série')}</button>
            <button class="btn btn-secondary btn-sm" onclick="openRenameModal(${seriesId}, currentSeriesTitle)">${t('Renommer les fichiers')}</button>
            <button class="btn btn-secondary btn-sm" id="oneshot-btn-${seriesId}" onclick="toggleOneshot(${seriesId})">
                ${data.is_oneshot ? t('Ce n\'est pas un one-shot') : t('Marquer comme one-shot')}
            </button>
            ${window.IS_ADMIN ? `<button class="btn btn-secondary btn-sm" id="deep-scan-series-btn-${seriesId}" onclick="deepScanSeries(${seriesId})"
                title="${t('Mesure de nouveau la largeur des pages de chaque fichier de la série et liste les pages abîmées')}">${t('Scan approfondi')}</button>` : ''}
            ${window.IS_ADMIN ? `<button class="btn btn-secondary btn-sm" id="comicinfo-btn-${seriesId}" onclick="writeSeriesComicInfo(${seriesId})"
                title="${t('Écrit un ComicInfo.xml (titre, numéro, auteurs, genres…) dans chaque CBZ, lu par Komga et Kavita')}">${t('Écrire les métadonnées')}</button>` : ''}
            <button class="btn btn-danger-ghost btn-sm" onclick="toggleSeriesDelete(${seriesId})">${t('Supprimer la série')}</button>`;

        const hero = `
            <div class="series-detail-hero">
                ${cover ? `<div class="series-detail-backdrop" style="background-image: url('${cover}')"></div>` : ''}
                <div class="series-detail-cover">
                    ${cover ? `<img src="${cover}" alt="">`
                        : `<div class="series-cover-empty"><span class="initials">${escapeHtml(seriesInitials(data.title))}</span></div>`}
                </div>
                <div class="series-detail-info">
                    <div class="text-faint" style="font-size: 0.8rem">${escapeHtml(data.library.name || '')}</div>
                    <h2 class="series-detail-title">${escapeHtml(data.title)}<button type="button" class="series-title-edit"
                        title="${t('Renommer la série')}" onclick="startSeriesRename(${seriesId}, ${Number(mb.id) || 'null'})">✎</button></h2>
                    <div class="series-rename" id="series-rename-${seriesId}" hidden></div>
                    ${data.path ? `<div class="series-detail-path" title="${t('Chemin du dossier de la série')}">${escapeHtml(data.path)}</div>` : ''}
                    ${tags.trim() ? `<div class="series-detail-tags">${tags}</div>` : ''}
                    ${genreTags ? `<div class="series-detail-tags">${genreTags}</div>` : ''}
                    ${releaseTagsHtml(data.release) ? `<div class="series-detail-tags">${releaseTagsHtml(data.release)}</div>` : ''}
                    <dl class="meta-grid">
                        ${metaItems.map(([label, value, wide]) => `
                            <div class="meta-item${wide ? ' wide' : ''}"><dt>${label}</dt><dd>${value}</dd></div>
                        `).join('')}
                    </dl>
                    <div class="series-detail-actions" id="series-actions-${seriesId}">${actions}</div>
                    <div class="series-delete" id="series-delete-${seriesId}" hidden>
                        <p>⚠️ ${t('Supprimer « {title} » ?', {title: escapeHtml(data.title)})}</p>
                        <div class="series-delete-option">
                            <button type="button" class="btn btn-danger-ghost btn-sm" onclick="deleteSeries(${seriesId}, false)">${t('Supprimer la fiche seulement')}</button>
                            <span class="text-faint">${t('Les fichiers restent sur le disque : la série réapparaîtra au prochain scan de la bibliothèque, sans ses tags ni ses réglages.')}</span>
                        </div>
                        <div class="series-delete-option">
                            <button type="button" class="btn btn-danger btn-sm" onclick="deleteSeries(${seriesId}, true)">${t('Supprimer la fiche et les fichiers')}</button>
                            <span class="text-faint">${t('Le dossier de la série et tous ses fichiers sont effacés du disque, sans corbeille.')}</span>
                        </div>
                        <div><button type="button" class="btn btn-ghost btn-sm" onclick="toggleSeriesDelete(${seriesId})">${t('Annuler')}</button></div>
                    </div>
                    ${mangabakaLinkFormHtml(seriesId, enriched
                        ? t('Mauvaise série ? Collez le bon lien MangaBaka')
                        : t('Ou collez le lien de la série sur MangaBaka'))}
                    ${ebdz ? ebdzLinkFormHtml(seriesId, ebdz.topic_url) : ''}
                </div>
            </div>`;

        // ----- Volumes -----
        let volumesHtml = '';
        if (data.has_parts && data.parts) {
            const partNumbers = Object.keys(data.parts).sort((a, b) => parseInt(a) - parseInt(b));
            volumesHtml = partNumbers.map(partNum => {
                const part = data.parts[partNum];
                return `
                    <div class="part-section">
                        <div class="part-header">
                            <h4>${escapeHtml(part.name)}</h4>
                            <span class="part-count">${t('{count} volume', {count: part.volumes.length})}${part.volumes.length > 1 ? 's' : ''}</span>
                        </div>
                        <div class="volume-list">${part.volumes.map(v => volumeRowHtml(v, data.is_oneshot)).join('')}</div>
                    </div>`;
            }).join('');
        }
        if (!volumesHtml) {
            const volumes = data.volumes || [];
            volumesHtml = volumes.length
                ? `<div class="volume-list">${volumes.map(v => volumeRowHtml(v, data.is_oneshot)).join('')}</div>`
                : '<p class="text-faint">' + t('Aucun fichier détecté.') + '</p>';
        }

        const missingHtml = missing.length
            ? `<div class="missing-volumes-grid">
                   ${missing.map(volNum => `
                       <button type="button" class="missing-volume-card" data-volume-number="${volNum}"
                               title="Rechercher le volume ${volNum}">${volNum}</button>`).join('')}
               </div>
               <p class="missing-hint">${t('Cliquez sur un numéro pour le rechercher sur Prowlarr.')}</p>`
            : `<span class="collection-state">${data.is_oneshot ? t('One-shot') : t('Collection complète')}</span>`;

        modalBody.innerHTML = `
            ${hero}
            <div class="series-detail-body">
                <section class="detail-section">
                    <h3>${t('Volumes manquants')}${missing.length ? ` <span class="count">${missing.length}</span>` : ''}</h3>
                    ${missingHtml}
                </section>
                <section class="detail-section">
                    <h3>${t('Tags')}</h3>
                    <div class="tags-editor" id="tags-list-${seriesId}"></div>
                    <form class="tag-add" onsubmit="event.preventDefault(); addTagToSeries(${seriesId})">
                        <input type="text" id="new-tag-input-${seriesId}" placeholder="${t('Ajouter un tag…')}">
                        <button type="submit" class="btn btn-secondary btn-sm">${t('Ajouter')}</button>
                    </form>
                </section>
                <section class="detail-section">
                    <h3>${t('Fichiers')} <span class="count">${data.total_volumes}</span></h3>
                    ${volumesHtml}
                </section>
            </div>
        `;

        addKomgaLink(seriesId);  // not awaited: Komga may be slow
        addKavitaLink(seriesId);  // same for Kavita
        await loadAndDisplayTags(seriesId);

        modalBody.querySelectorAll('.missing-volume-card').forEach(card => {
            card.addEventListener('click', (e) => {
                e.stopPropagation();
                searchMissingVolume(data.title, parseInt(card.dataset.volumeNumber));
            });
        });
    } catch (error) {
        modalBody.innerHTML = `<div class="no-data"><h3>${t('Erreur')}</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
}

// Enriches a series from the modal
async function enrichSeriesFromModal(seriesId, seriesTitle, evt) {
    const btn = evt.target;
    btn.disabled = true;
    btn.textContent = t('Enrichissement…');

    try {
        // Imports the MangaBaka API if available
        if (typeof MangaBakaAPI !== 'undefined') {
            const result = await MangaBakaAPI.enrichSeries(seriesId, seriesTitle, 'title');
            
            if (result.success) {
                btn.textContent = t('Enrichie');
                // Update the list: the series may no longer match the active filter
                loadLibraryData({ quiet: true });
                // Reload the modal
                setTimeout(() => {
                    viewSeries(seriesId);
                    btn.disabled = false;
                }, 1000);
            } else {
                btn.textContent = '❌ ' + t('Erreur');
                btn.disabled = false;
            }
        } else {
            btn.textContent = '❌ ' + t('API non disponible');
            btn.disabled = false;
            console.error('MangaBakaAPI n\'est pas défini');
        }
    } catch (error) {
        btn.textContent = '❌ ' + t('Erreur');
        btn.disabled = false;
        console.error('Erreur enrichissement:', error);
    }
}

// "MangaBaka link" field of the sheet: links the series to a precise entry,
// for titles the search does not find or to fix a mistake
function mangabakaLinkFormHtml(seriesId, label) {
    return `
        <form class="mb-link-form" onsubmit="linkSeriesToMangaBaka(event, ${seriesId})">
            <label for="mb-link-${seriesId}">${escapeHtml(label)}</label>
            <input type="text" id="mb-link-${seriesId}" required
                   placeholder="${t('https://mangabaka.org/manga/12345 ou 12345')}">
            <button type="submit" class="btn btn-secondary btn-sm">${t('Associer')}</button>
        </form>
    `;
}

async function linkSeriesToMangaBaka(evt, seriesId) {
    evt.preventDefault();
    const input = document.getElementById(`mb-link-${seriesId}`);
    const btn = evt.target.querySelector('button[type="submit"]');
    const value = input.value.trim();
    if (!value) return;

    btn.disabled = true;
    btn.textContent = t('Association…');
    try {
        const response = await fetch(`/api/mangabaka/enrich/${seriesId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ search_by: 'url', value })
        });
        const result = await response.json();
        if (!result.success) {
            throw new Error(result.error || t('Erreur {status}', {status: response.status}));
        }
        showMessage(`✅ ${result.message}`, 'success');
        loadLibraryData({ quiet: true });
        viewSeries(seriesId);
    } catch (error) {
        showMessage(`❌ ${error.message}`, 'error', 6000);
        btn.disabled = false;
        btn.textContent = t('Associer');
    }
}

// ----- Deleting a series -----
function toggleSeriesDelete(seriesId) {
    const panel = document.getElementById(`series-delete-${seriesId}`);
    if (panel) panel.hidden = !panel.hidden;
}

async function deleteSeries(seriesId, withFiles) {
    if (withFiles) {
        const ok = await showConfirm(
            '⚠️ ' + t('Effacer définitivement le dossier de « {title} » et tous ses fichiers ? Cette action est irréversible.',
                      {title: currentSeriesTitle}),
            {danger: true, okLabel: t('Effacer les fichiers')});
        if (!ok) return;
    }
    try {
        const response = await fetch(`/api/series/${seriesId}${withFiles ? '?files=1' : ''}`, {method: 'DELETE'});
        const result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || t('Erreur {status}', {status: response.status}));
        }
        closeModal();
        showMessage(withFiles
            ? `✅ ${t('Série supprimée avec {count} fichier(s)', {count: result.deleted_files})}`
            : `✅ ${t('Fiche supprimée, fichiers conservés')}`, 'success');
        loadLibraryData({ quiet: true });
    } catch (error) {
        await showAlert(`❌ ${error.message}`);
    }
}

// ----- Renaming a series (its folder and its title) -----
async function startSeriesRename(seriesId, mangabakaId) {
    const box = document.getElementById(`series-rename-${seriesId}`);
    if (!box) return;
    if (!box.hidden) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = `
        <form class="series-rename-row" onsubmit="event.preventDefault(); saveSeriesRename(${seriesId})">
            <input type="text" id="series-rename-input-${seriesId}" value="${escapeHtml(currentSeriesTitle)}"
                   oninput="highlightSeriesName(${seriesId})" aria-label="${t('Nouveau nom de la série')}">
            <button type="submit" class="btn btn-primary btn-sm">${t('Renommer')}</button>
            <button type="button" class="btn btn-ghost btn-sm" onclick="document.getElementById('series-rename-${seriesId}').hidden = true">${t('Annuler')}</button>
        </form>
        <p class="text-faint" style="font-size: 0.8rem">${t('Le dossier de la série est renommé sur le disque ; les recherches Prowlarr utilisent ce nom.')}</p>
        <div class="series-name-choices" id="series-rename-choices-${seriesId}"></div>`;
    const input = document.getElementById(`series-rename-input-${seriesId}`);
    input.focus();
    input.select();

    if (!mangabakaId) return;
    try {
        const response = await fetch(`/api/mangabaka/info?id=${mangabakaId}`);
        const data = await response.json();
        const titles = (data.success && data.info && data.info.titles) || [];
        const choices = document.getElementById(`series-rename-choices-${seriesId}`);
        if (!choices || !titles.length) return;
        choices.innerHTML = `<span class="text-faint" style="font-size: 0.8rem; width: 100%">${t('Titres connus de MangaBaka : cliquez pour choisir')}</span>`
            + titles.map(title => `
                <button type="button" class="series-name-choice" data-name="${escapeHtml(title.replace(/[\\/:*?"<>|]/g, ' ').replace(/\s+/g, ' ').trim())}"
                        onclick="chooseSeriesRename(${seriesId}, this.dataset.name)">${escapeHtml(title)}</button>`).join('');
        highlightSeriesName(seriesId);
    } catch (error) {
        // MangaBaka unreachable: the name can still be typed
    }
}

function highlightSeriesName(seriesId) {
    const input = document.getElementById(`series-rename-input-${seriesId}`);
    document.querySelectorAll(`#series-rename-choices-${seriesId} .series-name-choice`).forEach(btn =>
        btn.classList.toggle('active', Boolean(input) && btn.dataset.name === input.value.trim()));
}

function chooseSeriesRename(seriesId, name) {
    const input = document.getElementById(`series-rename-input-${seriesId}`);
    if (!input) return;
    input.value = name;
    highlightSeriesName(seriesId);
    input.focus();
}

async function saveSeriesRename(seriesId) {
    const input = document.getElementById(`series-rename-input-${seriesId}`);
    const title = input ? input.value.trim() : '';
    if (!title || title === currentSeriesTitle) {
        document.getElementById(`series-rename-${seriesId}`).hidden = true;
        return;
    }
    try {
        const response = await fetch(`/api/series/${seriesId}/title`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title })
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || t('Erreur {status}', {status: response.status}));
        }
        showMessage(`✅ ${t('Série renommée en « {title} »', {title: result.title})}`, 'success');
        loadLibraryData({ quiet: true });
        viewSeries(seriesId);
    } catch (error) {
        await showAlert(`❌ ${error.message}`);
    }
}

function ebdzLinkFormHtml(seriesId, topicUrl) {
    return `
        <form class="mb-link-form" onsubmit="linkSeriesToEbdz(event, ${seriesId})">
            <label for="ebdz-link-${seriesId}">${topicUrl
                ? t('Sujet ebdz enregistré : collez un autre lien pour le remplacer')
                : t('Collez le lien du sujet de la série sur ebdz')}</label>
            <input type="text" id="ebdz-link-${seriesId}" placeholder="https://ebdz.net/forum/showthread.php?tid=…"
                   value="${topicUrl ? escapeHtml(topicUrl) : ''}">
            <button type="submit" class="btn btn-secondary btn-sm">${t('Associer')}</button>
            ${topicUrl ? `<button type="button" class="btn btn-ghost btn-sm" onclick="unlinkSeriesFromEbdz(${seriesId})">${t('Retirer')}</button>` : ''}
        </form>
    `;
}

async function saveEbdzLink(seriesId, url) {
    try {
        const response = await fetch(`/api/ebdz/series/${seriesId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url })
        });
        const result = await response.json();
        if (!result.success) {
            throw new Error(result.error || t('Erreur {status}', {status: response.status}));
        }
        showMessage(url ? `✅ ${t('Sujet ebdz associé')}` : `✅ ${t('Sujet ebdz retiré')}`, 'success');
        viewSeries(seriesId);
    } catch (error) {
        showMessage(`❌ ${error.message}`, 'error', 6000);
    }
}

function linkSeriesToEbdz(evt, seriesId) {
    evt.preventDefault();
    const value = document.getElementById(`ebdz-link-${seriesId}`).value.trim();
    if (value) saveEbdzLink(seriesId, value);
}

function unlinkSeriesFromEbdz(seriesId) {
    saveEbdzLink(seriesId, '');
}

// Searches a series manually on MangaBaka
async function searchMangaBakaManually(seriesId, libraryId) {
    // Go to the MangaBaka page with the library and the series preselected
    window.location.href = `/mangabaka?libraryId=${libraryId}&seriesId=${seriesId}`;
}

async function searchMissingVolume(seriesTitle, volumeNumber) {
    const searchModal = document.getElementById('search-ed2k-modal');
    const searchModalBody = document.getElementById('search-modal-body');
    
    searchModal.classList.add('active');
    searchModalBody.innerHTML = '<div class="loading"><div class="spinner"></div><p>' + t('Recherche en cours...') + '</p></div>';

    try {
        const params = new URLSearchParams();
        params.append('query', seriesTitle);
        params.append('volume', volumeNumber);

        const response = await fetch(`/api/search?${params}`);
        const data = await response.json();

        if (data.results && data.results.length > 0) {
            displayVolumeSearchResults(seriesTitle, volumeNumber, data.results);
        } else {
            searchModalBody.innerHTML = `
                <div class="search-header">
                    <h2>${t('{seriesTitle} — volume {volumeNumber}', {seriesTitle: escapeHtml(seriesTitle), volumeNumber})}</h2>
                </div>
                <div class="no-data">
                    <h3>${t('Aucun résultat')}</h3>
                    <p>${t('Prowlarr n\'a rien trouvé pour ce volume.')}</p>
                </div>
            `;
        }
    } catch (error) {
        searchModalBody.innerHTML = `
            <div class="no-data">
                <h3>${t('Erreur')}</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

function displayVolumeSearchResults(seriesTitle, volumeNumber, results) {
    showSortedResults('volume-results', results, (list, controls) =>
        renderVolumeSearchResults(seriesTitle, volumeNumber, results.length, list, controls));
}

function renderVolumeSearchResults(seriesTitle, volumeNumber, total, results, controls) {
    const searchModalBody = document.getElementById('search-modal-body');

    const cards = results.map(result => {
        const publishDate = result.publish_date ? new Date(result.publish_date).toLocaleDateString(uiLocale()) : null;
        const meta = [
            formatBytes(result.size),
            publishDate,
            result.seeders != null ? `${result.seeders} seeders` : null,
            result.peers != null ? `${result.peers} peers` : null,
        ].filter(Boolean).map(m => `<span>${escapeHtml(m)}</span>`).join('');
        return `
            <div class="result-card">
                <div class="result-content">
                    <div class="result-title">${escapeHtml(result.title)}</div>
                    <div class="result-meta"><span class="result-category">${escapeHtml(result.indexer || 'Prowlarr')}</span>${farResultBadge(result)}${qualityBadges(result)}${meta}</div>
                    ${result.description ? `<div class="description">${escapeHtml(result.description)}</div>` : ''}
                </div>
                <div class="result-actions">
                    <button class="copy-button" data-link="${escapeHtml(result.link || result.download_url || '')}"
                            onclick="copyLink(this.dataset.link, this)">${t('Copier le lien')}</button>
                    ${result.download_url ? `
                        <button class="add-button" data-link="${escapeHtml(result.download_url)}"
                                onclick="addTorrentToQbittorrent(this.dataset.link, this)">qBittorrent</button>
                    ` : ''}
                </div>
            </div>`;
    }).join('');

    searchModalBody.innerHTML = `
        <div class="search-header">
            <h2>${t('{seriesTitle} — volume {volumeNumber}', {seriesTitle: escapeHtml(seriesTitle), volumeNumber})}</h2>
            <p>${total > 1 ? t('{count} résultats sur Prowlarr', {count: total}) : t('{count} résultat sur Prowlarr', {count: total})}</p>
        </div>
        ${controls}
        ${results.length ? `<div class="result-list">${cards}</div>`
            : '<div class="no-data"><h3>' + t('Aucun résultat') + '</h3><p>' + t('Aucun lien trouvé pour ce volume.') + '</p></div>'}
    `;

    // Check whether aMule is enabled to show/hide the buttons
    checkEmuleStatus();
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

function decodeFilename(filename) {
    try {
        return decodeURIComponent(filename);
    } catch (e) {
        return filename;
    }
}

async function copyLink(link, button) {
    try {
        await navigator.clipboard.writeText(link);
        const original = button.textContent;
        button.textContent = t('Copié');
        button.classList.add('copied');
        setTimeout(() => {
            button.textContent = original;
            button.classList.remove('copied');
        }, 2000);
    } catch (error) {
        await showAlert(t('Erreur lors de la copie:') + ' ' + error);
    }
}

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
        if (!data.success) throw new Error(data.error || t('Erreur inconnue'));
        flashButton(button, t('Ajouté'), true, originalText);
    } catch (error) {
        flashButton(button, t('Erreur'), false, originalText);
        showMessage(t('Erreur :') + ' ' + error.message, 'error', 6000);
    }
}

async function checkEmuleStatus() {
    try {
        const response = await fetch('/api/emule/config');
        const config = await response.json();
        
        const addButtons = document.querySelectorAll('.add-button');
        addButtons.forEach(button => {
            button.style.display = config.enabled ? 'inline-block' : 'none';
        });
    } catch (error) {
        console.error('Erreur lors de la vérification du statut aMule:', error);
    }
}

function closeModal() {
    document.getElementById('series-modal').classList.remove('active');
}

function closeSearchModal() {
    document.getElementById('search-ed2k-modal').classList.remove('active');
}

function formatBytes(bytes) {
    if (!bytes) return 'N/A';
    const b = parseInt(bytes);
    if (b === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(b) / Math.log(k));
    return Math.round(b / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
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

/**
 * Loads and shows the tags of a series
 */
async function loadAndDisplayTags(seriesId) {
    try {
        const response = await fetch(`/api/series/${seriesId}/tags`);
        
        if (!response.ok) {
            console.warn(`Erreur chargement tags: ${response.status}`);
            return;
        }
        
        const data = await response.json();
        
        const tagsList = document.getElementById(`tags-list-${seriesId}`);
        if (!tagsList) return;
        
        tagsList.innerHTML = '';
        
        if (data.tags && data.tags.length > 0) {
            data.tags.forEach(tag => {
                const tagElement = document.createElement('span');
                tagElement.className = 'tag-badge';
                // DOM building: the tag is never interpreted as HTML/JS
                const link = document.createElement('a');
                link.href = seriesFieldUrl('tag', tag);
                link.title = t('Voir les séries avec la même valeur : {value}', {value: tag});
                link.textContent = tag;
                tagElement.appendChild(link);
                const removeBtn = document.createElement('button');
                removeBtn.type = 'button';
                removeBtn.textContent = '×';
                removeBtn.title = t('Retirer ce tag');
                removeBtn.addEventListener('click', (e) => removeTagFromSeries(seriesId, tag, e));
                tagElement.appendChild(removeBtn);
                tagsList.appendChild(tagElement);
            });
        } else {
            tagsList.innerHTML = '<span class="tags-empty">' + t('Aucun tag') + '</span>';
        }
    } catch (error) {
        console.error('Erreur lors du chargement des tags:', error);
    }
}

/**
 * Adds a tag to a series
 */
async function addTagToSeries(seriesId) {
    const input = document.getElementById(`new-tag-input-${seriesId}`);
    const tagText = input.value.trim();
    
    if (!tagText) {
        await showAlert(t('Veuillez entrer un tag'));
        return;
    }
    
    try {
        // Load the current tags
        const response = await fetch(`/api/series/${seriesId}/tags`);
        const data = await response.json();
        
        let tags = data.tags || [];
        
        // Check that the tag does not exist yet
        if (tags.includes(tagText)) {
            await showAlert(t('Ce tag existe déjà'));
            input.value = '';
            return;
        }
        
        // Add the new tag
        tags.push(tagText);
        
        // Save
        const updateResponse = await fetch(`/api/series/${seriesId}/tags`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ tags: tags })
        });
        
        if (updateResponse.ok) {
            input.value = '';
            await loadAndDisplayTags(seriesId);
            // Reload the library data to update the filters
            loadLibraryData();
        } else {
            await showAlert(t('Erreur lors de l\'ajout du tag'));
        }
    } catch (error) {
        console.error('Erreur:', error);
        await showAlert(t('Erreur lors de l\'ajout du tag'));
    }
}

/**
 * Removes a tag from a series
 */
async function removeTagFromSeries(seriesId, tag, event) {
    event.preventDefault();
    event.stopPropagation();
    
    try {
        // Load the current tags
        const response = await fetch(`/api/series/${seriesId}/tags`);
        const data = await response.json();
        
        let tags = data.tags || [];
        
        // Remove the tag
        tags = tags.filter(t => t !== tag);
        
        // Save
        const updateResponse = await fetch(`/api/series/${seriesId}/tags`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ tags: tags })
        });
        
        if (updateResponse.ok) {
            await loadAndDisplayTags(seriesId);
            // Reload the library data to update the filters
            loadLibraryData();
        } else {
            await showAlert(t('Erreur lors de la suppression du tag'));
        }
    } catch (error) {
        console.error('Erreur:', error);
        await showAlert(t('Erreur lors de la suppression du tag'));
    }
}

// ===== qBITTORRENT =====
// Add a torrent to qBittorrent with the default category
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
        if (!data.success) throw new Error(data.error || t('Erreur inconnue'));
        flashButton(button, t('Ajouté'), true, originalText);
    } catch (error) {
        flashButton(button, t('Erreur'), false, originalText);
        showMessage(t('Erreur :') + ' ' + error.message, 'error', 6000);
    }
}

window.onclick = function(event) {
    const modal = document.getElementById('series-modal');
    const searchModal = document.getElementById('search-ed2k-modal');
    if (event.target == modal) {
        closeModal();
    }
    if (event.target == searchModal) {
        closeSearchModal();
    }
}

// ========== FILE RENAMING ==========

let currentRenameSeriesId = null;
let currentRenameSeries = null;

async function openRenameModal(seriesId, seriesTitle) {
    currentRenameSeriesId = seriesId;
    currentRenameSeries = {
        id: seriesId,
        title: seriesTitle
    };
    
    // Create the rename modal if it does not exist
    let renameModal = document.getElementById('rename-modal');
    if (!renameModal) {
        renameModal = document.createElement('div');
        renameModal.id = 'rename-modal';
        renameModal.className = 'modal rename-modal';
        document.body.appendChild(renameModal);
    }
    
    renameModal.innerHTML = `
        <div class="modal-content rename-modal-content">
            <button type="button" class="close-modal" onclick="closeRenameModal()" aria-label="${t('Fermer')}">×</button>
            <div class="rename-modal-header">
                <h2>${t('Renommer les fichiers')}</h2>
                <p class="rename-modal-subtitle">${t('Série:')} <strong>${escapeHtml(seriesTitle)}</strong></p>
            </div>
            
            <div class="rename-modal-body">
                <div class="rename-section">
                    <h3>${t('Pattern de renommage')}</h3>
                    <p class="rename-help-text">${t('Utilisez des tags pour personnaliser les noms de fichiers:')}</p>
                    
                    <div class="tags-reference">
                        <div class="tag-info">
                            <code>[T]</code> - ${t('Titre de la série')}
                        </div>
                        <div class="tag-info">
                            <code>[V]</code> - ${t('Numéro de volume')}
                        </div>
                        <div class="tag-info">
                            <code>[${t('C:départ:longueur')}]</code> - ${t('Compteur (Ex: [C:01:3] = 001, 002, ...)')}
                        </div>
                        <div class="tag-info">
                            <code>[E]</code> - ${t('Extension du fichier (Ex: pdf, cbz)')}
                        </div>
                        <div class="tag-info">
                            <code>[N]</code> - ${t('Nom du fichier original')}
                        </div>
                        <div class="tag-info">
                            <code>[P]</code> - ${t('Numéro de partie (si applicable)')}
                        </div>
                    </div>
                    
                    <label>${t('Exemple de patterns:')}</label>
                    <ul class="rename-examples">
                        <li><code>[T] - Vol [V].[E]</code> → "${t('Mon Manga')} - Vol 1.pdf"</li>
                        <li><code>[T] [C:01:3].[E]</code> → "${t('Mon Manga')} 001.pdf"</li>
                        <li><code>[C:01:2] - [N].[E]</code> → "01 - ${t('Nom original')}.pdf"</li>
                    </ul>
                    
                    <div class="form-group" style="margin: 0">
                        <label for="rename-pattern-input">${t('Votre pattern')}</label>
                        <input 
                            type="text" 
                            id="rename-pattern-input" 
                            class="rename-pattern-input"
                            placeholder="${t('Ex: [T] - Vol [V].[E]')}"
                            onkeyup="updateRenamePreview()">
                    </div>
                </div>
                
                <div class="rename-section">
                    <h3>${t('Aperçu du renommage')}</h3>
                    <div id="rename-preview-container" class="rename-preview-container">
                        <p class="rename-preview-empty">${t('Entrez un pattern pour voir l\'aperçu du renommage')}</p>
                    </div>
                </div>
                
                <div class="modal-actions">
                    <button onclick="closeRenameModal()" class="btn btn-secondary">${t('Annuler')}</button>
                    <button onclick="executeRename(event)" class="btn">${t('Appliquer le renommage')}</button>
                </div>
            </div>
        </div>
    `;
    
    renameModal.classList.add('active');
}

function closeRenameModal() {
    const modal = document.getElementById('rename-modal');
    if (modal) {
        modal.classList.remove('active');
    }
    currentRenameSeriesId = null;
    currentRenameSeries = null;
}

async function updateRenamePreview() {
    const pattern = document.getElementById('rename-pattern-input').value;
    const previewContainer = document.getElementById('rename-preview-container');
    
    if (!pattern.trim()) {
        previewContainer.innerHTML = `
            <p class="rename-preview-empty">${t('Entrez un pattern pour voir l\'aperçu du renommage')}</p>
        `;
        return;
    }
    
    previewContainer.innerHTML = `
        <div class="loading" style="padding: 24px">
            <div class="spinner"></div>
            <p>${t('Calcul de l\'aperçu...')}</p>
        </div>
    `;
    
    try {
        const response = await fetch(`/api/series/${currentRenameSeriesId}/rename/preview`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                pattern: pattern
            })
        });
        
        if (!response.ok) {
            const text = await response.text();
            throw new Error(t('Erreur serveur {status}: {text}', {status: response.status, text: text.substring(0, 100)}));
        }
        
        const data = await response.json();
        
        if (data.error) {
            previewContainer.innerHTML = `
                <div class="error-message">
                    ${escapeHtml(data.error)}
                </div>
            `;
            return;
        }
        
        if (data.preview && data.preview.length > 0) {
            previewContainer.innerHTML = `
                <div class="rename-preview-list">
                    ${data.preview.map((item, idx) => `
                        <div class="rename-preview-item">
                            <div class="rename-preview-old">
                                <span class="rename-preview-label">${t('Avant:')}</span>
                                <code>${escapeHtml(item.old_name)}</code>
                            </div>
                            <div class="rename-preview-arrow">→</div>
                            <div class="rename-preview-new">
                                <span class="rename-preview-label">${t('Après:')}</span>
                                <code>${escapeHtml(item.new_name)}</code>
                                ${item.error ? `<div class="rename-preview-error">${t('{error} — non renommé', {error: escapeHtml(item.error)})}</div>` : ''}
                            </div>
                        </div>
                    `).join('')}
                </div>
            `;
        } else {
            previewContainer.innerHTML = `
                <p class="rename-preview-empty">${t('Aucun fichier à renommer')}</p>
            `;
        }
    } catch (error) {
        previewContainer.innerHTML = `
            <div class="error-message">
                ${t('Erreur : {message}', {message: escapeHtml(error.message)})}
            </div>
        `;
    }
}

async function executeRename(event) {
    const pattern = document.getElementById('rename-pattern-input').value;
    
    if (!pattern.trim()) {
        await showAlert(t('Veuillez entrer un pattern de renommage'));
        return;
    }
    
    if (!await showConfirm(t('Êtes-vous sûr de vouloir renommer tous les fichiers de cette série?\n\nCette action ne peut pas être annulée.'), {danger: true, okLabel: t('Renommer')})) {
        return;
    }
    
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = t('Renommage en cours…');
    
    try {
        // First get the files through the preview
        const previewResponse = await fetch(`/api/series/${currentRenameSeriesId}/rename/preview`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                pattern: pattern
            })
        });
        
        if (!previewResponse.ok) {
            const text = await previewResponse.text();
            throw new Error(t('Erreur serveur {status}: {text}', {status: previewResponse.status, text: text.substring(0, 200)}));
        }
        
        const previewData = await previewResponse.json();
        
        if (previewData.error) {
            await showAlert(t('Erreur: {error}', {error: previewData.error}));
            btn.disabled = false;
            btn.textContent = t('Appliquer le renommage');
            return;
        }
        
        // Extract the file names
        const filesToRename = previewData.preview.map(item => item.old_name);
        
        // Run the renaming
        const executeResponse = await fetch(`/api/series/${currentRenameSeriesId}/rename/execute`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                pattern: pattern,
                files: filesToRename
            })
        });
        
        if (!executeResponse.ok) {
            const text = await executeResponse.text();
            throw new Error(t('Erreur serveur {status}: {text}', {status: executeResponse.status, text: text.substring(0, 200)}));
        }
        
        const executeData = await executeResponse.json();
        
        if (executeData.error) {
            await showAlert(t('Erreur: {error}', {error: executeData.error}));
            btn.disabled = false;
            btn.textContent = t('Appliquer le renommage');
            return;
        }
        
        // Show the result
        const successful = executeData.results.filter(r => r.success).length;
        const failed = executeData.results.filter(r => !r.success).length;
        
        let resultMessage = '✅ ' + t('Renommage terminé!\n\n{successful} fichier(s) renommé(s)', {successful});
        if (failed > 0) {
            resultMessage += '\n⚠️ ' + t('{failed} erreur(s)', {failed});
        }
        
        await showAlert(resultMessage);
        
        // Close the modals and reload the series list
        closeRenameModal();
        closeModal();
        loadLibraryData();
        
    } catch (error) {
        await showAlert('❌ ' + t('Erreur: {message}', {message: error.message}));
        btn.disabled = false;
        btn.textContent = t('Appliquer le renommage');
    }
}

// Close the rename modal when clicking outside
document.addEventListener('click', function(event) {
    const renameModal = document.getElementById('rename-modal');
    if (renameModal && event.target == renameModal) {
        closeRenameModal();
    }
});

// Only load the data when on a library's detail page
console.log('Library ID:', libraryId);
if (libraryId) {
    window.addEventListener('load', function() {
        console.log('Chargement des données de la bibliothèque:', libraryId);
        loadLibraryInfo();
        loadLibraryData();
        resumeLibraryTask();
        // Direct link to a series (?series=ID), e.g. from Monitoring
        const seriesParam = parseInt(new URLSearchParams(window.location.search).get('series'));
        if (seriesParam) viewSeries(seriesParam);
    });
}
async function addKomgaLink(seriesId) {
    // Button to read the series in Komga, added once Komga has answered
    try {
        const response = await fetch(`/api/komga/series/${seriesId}`);
        if (!response.ok) return;
        const data = await response.json();
        const actions = document.getElementById(`series-actions-${seriesId}`);
        if (!data.url || !actions || actions.querySelector('.komga-link')) return;
        const progress = data.progress;
        const label = progress && progress.total
            ? `<span class="reading-summary reading-${progress.status}">${escapeHtml(READING_LABELS[progress.status]())} · ${escapeHtml(t('{read} / {total} volumes lus', {read: progress.read, total: progress.total}))}</span>`
            : '';
        actions.insertAdjacentHTML('afterbegin',
            `<a class="btn btn-primary btn-sm komga-link" href="${safeUrl(data.url)}" target="_blank" rel="noopener noreferrer">${t('Lire sur Komga')} ↗</a>${label}`);
        showVolumeReading(document.getElementById('modal-body') || document, data.books || {});
    } catch (error) {
        // Komga unreachable: the sheet simply has no link
    }
}

function showVolumeReading(root, books) {
    // Read / in progress mark on each volume, matched by file name
    const byName = {};
    Object.entries(books).forEach(([name, book]) => { byName[name.toLowerCase()] = book; });
    root.querySelectorAll('.volume-item[data-filename]').forEach(row => {
        const book = byName[row.dataset.filename];
        const cell = row.querySelector('.volume-reading');
        if (!book || !cell) return;
        if (book.completed) {
            cell.className = 'volume-reading reading-read';
            cell.textContent = t('Lu');
        } else if (book.page > 0) {
            cell.className = 'volume-reading reading-progress';
            cell.textContent = book.pages ? t('p. {page}/{pages}', {page: book.page, pages: book.pages})
                                          : t('p. {page}', {page: book.page});
        }
    });
}

async function addKavitaLink(seriesId) {
    // Button to read the series in Kavita, added once Kavita has answered
    try {
        const response = await fetch(`/api/kavita/series/${seriesId}`);
        if (!response.ok) return;
        const data = await response.json();
        const actions = document.getElementById(`series-actions-${seriesId}`);
        if (!data.url || !actions || actions.querySelector('.kavita-link')) return;
        actions.insertAdjacentHTML('afterbegin',
            `<a class="btn btn-primary btn-sm kavita-link" href="${safeUrl(data.url)}" target="_blank" rel="noopener noreferrer">${t('Lire sur Kavita')} ↗</a>`);
    } catch (error) {
        // Kavita unreachable: the sheet simply has no link
    }
}

function safeUrl(url) {
    // Only allows http(s)/magnet links (never javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}
