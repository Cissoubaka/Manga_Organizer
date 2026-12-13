// Le libraryId est défini par le template HTML
// Si ce n'est pas défini (par exemple depuis index.html), on le récupère depuis l'URL
if (typeof window.libraryId === 'undefined') {
    const params = new URLSearchParams(window.location.search);
    const urlLibraryId = params.get('libraryId');
    window.libraryId = urlLibraryId ? parseInt(urlLibraryId) : null;
}

let seriesData = [];
let showOnlyMissing = false;
let showOnlyUnenriched = false;
let seriesStatusFilter = 'all'; // 'all', 'completed', 'ongoing'
let currentSeriesTitle = '';

async function loadLibraryInfo() {
    try {
        const titleEl = document.getElementById('library-title');
        const pathEl = document.getElementById('library-path');
        
        // Ne charger que si on est sur la page library.html
        if (!titleEl || !pathEl) {
            return;
        }
        
        const response = await fetch(`/api/libraries/${libraryId}`);
        const library = await response.json();
        
        titleEl.textContent = library.name;
        pathEl.textContent = library.path;
        document.title = `${library.name} · Manga Organizer`;
    } catch (error) {
        console.error('Erreur chargement bibliothèque:', error);
    }
}


async function loadLibraryData(options = {}) {
    // options.quiet : rafraîchit sans afficher le chargement (garde la position de défilement)
    console.log('loadLibraryData appelée, libraryId:', libraryId);
    const grid = document.getElementById('series-grid');
    
    // Ne charger les données que si on est sur la page library.html
    if (!grid) {
        console.warn('series-grid non trouvé, pas sur library.html');
        return;
    }
    
    if (!options.quiet) {
        grid.innerHTML = '<div class="loading"><div class="spinner"></div><p>Chargement des données...</p></div>';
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
        updateStats(stats);
        // Réappliquer la recherche et les filtres actifs
        filterSeries();
    } catch (error) {
        console.error('Erreur dans loadLibraryData:', error);
        grid.innerHTML = `<div class="no-data"><h3>Erreur de chargement</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
}

function updateStats(stats) {
    // Vérifier que les éléments de stats existent (ils n'existent que sur library.html)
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
            ? `${series.length} série${series.length > 1 ? 's' : ''}`
            : `${series.length} / ${seriesData.length} séries`;
    }

    if (series.length === 0) {
        grid.innerHTML = seriesData.length
            ? '<div class="no-data"><h3>Aucune série ne correspond</h3><p>Modifiez la recherche ou les filtres.</p></div>'
            : '<div class="no-data"><h3>Aucune série</h3><p>Scannez la bibliothèque pour détecter vos séries.</p></div>';
        return;
    }

    grid.innerHTML = series.map(s => {
        const missing = s.is_oneshot ? [] : (s.missing_volumes || []);
        const total = s.mangabaka_total_volumes;
        const count = s.is_oneshot ? 'One-shot'
            : total ? `${s.total_volumes} / ${total}` : `${s.total_volumes} vol.`;
        let meta;
        if (s.is_oneshot) {
            meta = 'One-shot';
        } else if (missing.length) {
            meta = `<span class="warn">${missing.length} manquant${missing.length > 1 ? 's' : ''}</span> · ${s.total_volumes} vol.`;
        } else {
            meta = `${s.total_volumes} volume${s.total_volumes > 1 ? 's' : ''}`;
        }
        return `
        <button type="button" class="series-card" onclick="viewSeries(${s.id})">
            <div class="series-cover">
                ${seriesCoverHtml(s)}
                <div class="cover-badges">${calculateSeriesBadge(s)}</div>
                <span class="cover-count${missing.length ? ' has-missing' : ''}">${count}</span>
            </div>
            <div class="series-card-title" title="${escapeHtml(s.title)}">${escapeHtml(s.title)}</div>
            <div class="series-card-meta">${meta}</div>
        </button>`;
    }).join('');
}

function seriesInitials(title) {
    return String(title || '?').replace(/[^\p{L}\p{N} ]/gu, ' ').trim().split(/\s+/)
        .slice(0, 2).map(w => w[0]).join('').toUpperCase() || '?';
}

// Couverture : image MangaBaka, ou emplacement vide si la série n'est pas enrichie
function seriesCoverHtml(s) {
    const path = s.mangabaka_cover_path || '';
    const label = s.mangabaka_url ? 'Pas d\'image'
        : s.mangabaka_not_found ? 'Introuvable sur MangaBaka' : 'Non enrichie';
    const empty = `<div class="series-cover-empty"><span class="initials">${escapeHtml(seriesInitials(s.title))}</span>${label}</div>`;
    if (/^covers\/[^/]+$/.test(path)) {
        return `<img src="/${escapeHtml(path)}" alt="" loading="lazy"
                     onerror="this.insertAdjacentHTML('afterend', this.dataset.empty); this.remove();"
                     data-empty="${escapeHtml(empty)}">`;
    }
    return empty;
}

// Fonction utilitaire pour déterminer le statut d'une série (pour le filtre)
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
    
    // Pour le FILTRE, seule "Finie" (vraiment finie, sans manquants) est "completed"
    // Toutes les autres (Manquant, Incomplet, En cours) sont "ongoing"
    
    // "Finie" : volumes locaux = volumes MangaBaka ET série terminée sur MangaBaka ET pas de manquants
    if (volumesMatch && isMangaBakaComplete && !hasMissingVolumes) {
        return 'completed';
    }
    
    // Tout le reste est "ongoing"
    if (hasMissingVolumes || volumesDontMatch || isMangaBakaOngoing) {
        return 'ongoing';
    }
    
    // Si pas d'info MangaBaka, considérer comme "unknown"
    return 'unknown';
}

// Pastille de statut d'une série (couleurs personnalisables dans la configuration)
const BADGE_DEFAULT_COLORS = {
    complete: '#10b981',    // vert
    ongoing: '#ef4444',     // rouge
    incomplete: '#f59e0b',  // orange
    missing: '#3b82f6'      // bleu
};

function calculateSeriesBadge(series) {
    let colors = BADGE_DEFAULT_COLORS;
    try {
        colors = { ...BADGE_DEFAULT_COLORS, ...(JSON.parse(localStorage.getItem('badgeColors')) || {}) };
    } catch (e) { /* valeur illisible : couleurs par défaut */ }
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

    // « Manquant » est testé avant « Finie » : les volumes manquants sont prioritaires
    if (isMangaBakaComplete && hasMissingVolumes) return badge(colors.missing, 'Manquant');
    if (volumesMatch && isMangaBakaComplete) return badge(colors.complete, 'Finie');
    if (hasMissingVolumes && !isMangaBakaComplete) return badge(colors.incomplete, 'Incomplet');
    if (volumesDontMatch || isMangaBakaOngoing) return badge(colors.ongoing, 'En cours');
    return '';
}

function filterSeries() {
    const searchTerm = document.getElementById('search').value.toLowerCase();
    let filtered = seriesData.filter(s => 
        s.title.toLowerCase().includes(searchTerm)
    );
    
    if (showOnlyMissing) {
        filtered = filtered.filter(s => s.missing_volumes.length > 0);
    }
    
    if (showOnlyUnenriched) {
        filtered = filtered.filter(s => !s.mangabaka_url);
    }
    
    // Utiliser la fonction getSeriesStatus pour cohérence avec les badges
    if (seriesStatusFilter === 'completed') {
        filtered = filtered.filter(s => getSeriesStatus(s) === 'completed');
    } else if (seriesStatusFilter === 'ongoing') {
        filtered = filtered.filter(s => getSeriesStatus(s) === 'ongoing');
    }
    
    displaySeries(filtered);
}

function setStatusFilter(status) {
    seriesStatusFilter = status;
    document.querySelectorAll('#status-filter button').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.status === status);
    });
    filterSeries();
}

// Conservé pour compatibilité : fait défiler Toutes → Terminées → En cours
function toggleStatusFilter() {
    const next = { all: 'completed', completed: 'ongoing', ongoing: 'all' };
    setStatusFilter(next[seriesStatusFilter] || 'all');
}

function toggleMissingFilter() {
    showOnlyMissing = !showOnlyMissing;
    document.getElementById('filter-btn').classList.toggle('active', showOnlyMissing);
    filterSeries();
}

function toggleUnenrichedFilter() {
    showOnlyUnenriched = !showOnlyUnenriched;
    document.getElementById('filter-unenriched-btn').classList.toggle('active', showOnlyUnenriched);
    filterSeries();
}

async function scanLibrary(passedLibraryId) {
    // Support deux modes d'appel:
    // 1. Depuis library.html: sans paramètre, utilise libraryId global et event.target pour le bouton
    // 2. Depuis index.html: avec libraryId en paramètre
    
    let libId = passedLibraryId || libraryId;
    
    if (!libId) {
        alert('❌ Erreur: Aucune bibliothèque sélectionnée');
        return;
    }
    
    // Vérifier si on est sur library.html en regardant si l'élément series-grid existe
    const isLibraryPage = document.getElementById('series-grid') !== null;
    
    if (isLibraryPage) {
        // Mode library.html: le bouton "Scanner" sur la page de détail
        try {
            const response = await fetch(`/api/scan/${libId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });
            const start = await response.json();
            if (!start.success) {
                alert('❌ Erreur: ' + (start.error || 'Erreur inconnue'));
                return;
            }
        } catch (error) {
            alert('❌ Erreur de connexion: ' + error.message);
            return;
        }
        await followLibraryTask('scan');
    } else {
        // Mode index.html: le bouton "Scanner" sur la liste des bibliothèques
        if (!confirm('Voulez-vous scanner cette bibliothèque ? Cela peut prendre du temps.')) {
            return;
        }

        try {
            const data = await MangaBakaAPI.startScanAndWait(libId);

            if (data.success) {
                alert(`✅ Scan terminé ! ${data.series_count} séries trouvées.`);
                location.reload();
            } else {
                alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
            }
        } catch (error) {
            alert('❌ Erreur: ' + error.message);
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
            alert(`✅ Scan de la série terminé !\n${data.volumes_count} volume(s) détecté(s).`);
            // Recharger les détails de la série
            const seriesData = await fetch(`/api/series/${seriesId}`);
            if (seriesData.ok) {
                closeModal();
                // Recharger la page pour voir les changements (si on est dans library.html)
                if (typeof loadLibraryData === 'function') {
                    await loadLibraryData();
                }
            }
        } else {
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
        }
    } catch (error) {
        alert('❌ Erreur de connexion: ' + error.message);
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
            // Recharger le modal pour afficher le nouvel état
            viewSeries(seriesId);
            
            // Recharger aussi la liste pour mettre à jour les badges (si on est dans library.html)
            setTimeout(() => {
                if (typeof loadLibraryData === 'function') {
                    loadLibraryData();
                }
            }, 500);
        } else {
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
        }
    } catch (error) {
        alert('❌ Erreur de connexion: ' + error.message);
    }
}

async function enrichAllSeries() {
    if (!confirm('Enrichir toutes les séries sans infos MangaBaka?\n\nCette opération peut prendre du temps...')) {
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
            alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
            return;
        }
        // Les séries introuvables lors d'un passage récent sont ignorées :
        // ne les retenter que sur demande
        if (!data.started && data.skipped_not_found) {
            if (!confirm(`Toutes les séries restantes (${data.skipped_not_found}) ont déjà été cherchées sans succès `
                + `ces 30 derniers jours.\n\nLes rechercher à nouveau quand même ?\n\n`
                + `💡 Pour une série précise, collez son lien MangaBaka dans sa fiche.`)) {
                return;
            }
            data = await startEnrich(true);
            if (!data.success) {
                alert('❌ Erreur: ' + (data.error || 'Erreur inconnue'));
                return;
            }
        }
        if (!data.started) {
            alert('ℹ️ ' + (data.message || 'Aucune série à enrichir'));
            return;
        }
        if (data.skipped_not_found) {
            showMessage(`${data.skipped_not_found} série(s) introuvable(s) récemment ignorée(s) `
                + `(nouvel essai automatique après 30 jours)`, 'info', 6000);
        }
    } catch (error) {
        alert('❌ Erreur de connexion: ' + error.message);
        return;
    }

    // Tâche de fond : suivre la progression (environ 2 s par série)
    await followLibraryTask('enrich');
}

// ===== Suivi des tâches de fond (scan / enrichissement) =====
// La tâche tourne sur le serveur : quitter la page ne l'interrompt pas.
// Au retour sur la page, resumeLibraryTask() reprend l'affichage de la progression.

const LIBRARY_TASKS = {
    scan: {
        buttonId: 'scan-btn',
        idleText: 'Scanner',
        progressText: () => 'Scan en cours…',
        resultMessage: r => `✅ Scan terminé !\n${r.series_count} séries trouvées.\n\n💡 Utilisez le bouton "Enrichir" pour récupérer les infos MangaBaka`,
    },
    enrich: {
        buttonId: 'enrich-btn',
        idleText: 'Enrichir',
        progressText: st => st.total ? `Enrichissement ${st.done}/${st.total}…` : 'Enrichissement en cours…',
        resultMessage: r => {
            let msg = `✅ Enrichissement terminé!\n${r.enriched_count} séries enrichies\n${r.failed_count} non trouvées`;
            const notFound = r.not_found || [];
            if (notFound.length) {
                msg += `\n\nNon trouvées (collez leur lien MangaBaka dans leur fiche) :\n- ${notFound.slice(0, 20).join('\n- ')}`;
                if (notFound.length > 20) msg += `\n… et ${notFound.length - 20} autres (filtre « Séries non enrichies »)`;
            }
            const errors = r.errors || [];
            if (errors.length) {
                msg += `\n\n⚠️ ${errors.length} erreur(s), ex. : ${errors[0].title} — ${errors[0].error}`;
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
    // Évite de réafficher le résultat d'une tâche déjà vue
    if (state && state.finished_at) localStorage.setItem('lastSeenTaskFinishedAt', String(state.finished_at));
}

function showTaskResult(name, state) {
    markTaskSeen(state);
    if (state.error) {
        alert('❌ Erreur: ' + state.error);
    } else {
        alert(LIBRARY_TASKS[name].resultMessage(state.result || {}));
    }
}

async function followLibraryTask(name, initialState = null) {
    const task = LIBRARY_TASKS[name];
    const button = document.getElementById(task.buttonId);
    // Le libellé est dans un <span> à côté de l'icône
    const label = button && (button.querySelector('span') || button);
    if (button) {
        button.disabled = true;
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
    // Tâche terminée pendant l'absence (dans la dernière heure) : montrer son résultat une fois
    const seen = Number(localStorage.getItem('lastSeenTaskFinishedAt') || 0);
    const recent = state.finished_at && (Date.now() / 1000 - state.finished_at) < 3600;
    if (recent && state.finished_at > seen) {
        showTaskResult(state.name, state);
    }
}

function volumeRowHtml(v, isOneshot) {
    const details = [v.author, v.year, v.resolution].filter(Boolean).map(escapeHtml).join(' · ');
    return `
        <div class="volume-item">
            <div class="volume-number">${isOneshot ? 'OS' : (v.volume_number ?? '?')}</div>
            <div style="min-width: 0">
                <div class="volume-filename" title="${escapeHtml(v.filename)}">${escapeHtml(v.filename)}</div>
                ${details ? `<div class="volume-sub">${details}</div>` : ''}
            </div>
            <div class="volume-meta">
                <span>${v.page_count} p.</span>
                <span>${formatBytes(v.file_size)}</span>
                <span class="fmt">${escapeHtml((v.format || '').toUpperCase())}</span>
            </div>
        </div>`;
}

async function viewSeries(seriesId) {
    const modal = document.getElementById('series-modal');
    const modalBody = document.getElementById('modal-body');

    modal.classList.add('active');
    modalBody.innerHTML = '<div class="loading"><div class="spinner"></div><p>Chargement des détails…</p></div>';

    try {
        const response = await fetch(`/api/series/${seriesId}`);
        if (!response.ok) {
            const text = await response.text();
            throw new Error(`Erreur serveur ${response.status}: ${text.substring(0, 200)}`);
        }
        const data = await response.json();
        currentSeriesTitle = data.title;

        const mb = data.mangabaka || {};
        const enriched = Boolean(mb.url);
        const cover = /^covers\/[^/]+$/.test(mb.cover_path || '') ? `/${escapeHtml(mb.cover_path)}` : '';
        const missing = data.is_oneshot ? [] : (data.missing_volumes || []);

        // ----- En-tête : couverture et informations -----
        const metaItems = [
            ['Volumes', data.is_oneshot ? 'One-shot'
                : `${data.total_volumes} dans la collection${mb.total_volumes ? ` sur ${mb.total_volumes}` : ''}`],
            ['Statut', mb.status],
            ['Années', mb.year_start ? `${mb.year_start}${mb.year_end ? ` – ${mb.year_end}` : ''}` : ''],
            ['Mangaka', mb.mangaka, true],
            ['Éditeur', mb.editor, true],
        ].filter(([, value]) => value);

        const tags = [
            calculateSeriesBadge({ ...data, mangabaka_total_volumes: mb.total_volumes, mangabaka_status: mb.status }),
            data.is_oneshot ? '<span class="badge badge-accent">One-shot</span>' : '',
            data.has_parts ? '<span class="badge">Arcs / parties</span>' : '',
            enriched ? '' : '<span class="badge badge-warning">Non enrichie</span>',
        ].join('');

        const actions = `
            ${enriched
                ? `<a href="${safeUrl(mb.url)}" target="_blank" rel="noopener" class="btn btn-sm">Voir sur MangaBaka ↗</a>`
                : `<button class="btn btn-sm" onclick="enrichSeriesFromModal(${seriesId}, currentSeriesTitle, event)">Enrichir</button>`}
            <button class="btn btn-secondary btn-sm" onclick="searchMangaBakaManually(${seriesId}, ${data.library.id})">
                ${enriched ? 'Chercher un autre titre' : 'Chercher manuellement'}
            </button>
            <button class="btn btn-secondary btn-sm" onclick="scanSeries(${seriesId})">Scanner la série</button>
            <button class="btn btn-secondary btn-sm" onclick="openRenameModal(${seriesId}, currentSeriesTitle)">Renommer les fichiers</button>
            <button class="btn btn-secondary btn-sm" id="oneshot-btn-${seriesId}" onclick="toggleOneshot(${seriesId})">
                ${data.is_oneshot ? 'Ce n\'est pas un one-shot' : 'Marquer comme one-shot'}
            </button>`;

        const hero = `
            <div class="series-detail-hero">
                ${cover ? `<div class="series-detail-backdrop" style="background-image: url('${cover}')"></div>` : ''}
                <div class="series-detail-cover">
                    ${cover ? `<img src="${cover}" alt="">`
                        : `<div class="series-cover-empty"><span class="initials">${escapeHtml(seriesInitials(data.title))}</span></div>`}
                </div>
                <div class="series-detail-info">
                    <div class="text-faint" style="font-size: 0.8rem">${escapeHtml(data.library.name || '')}</div>
                    <h2 class="series-detail-title">${escapeHtml(data.title)}</h2>
                    ${data.path ? `<div class="series-detail-path" title="Chemin du dossier de la série">${escapeHtml(data.path)}</div>` : ''}
                    ${tags.trim() ? `<div class="series-detail-tags">${tags}</div>` : ''}
                    <dl class="meta-grid">
                        ${metaItems.map(([label, value, wide]) => `
                            <div class="meta-item${wide ? ' wide' : ''}"><dt>${label}</dt><dd>${escapeHtml(value)}</dd></div>
                        `).join('')}
                    </dl>
                    <div class="series-detail-actions">${actions}</div>
                    ${mangabakaLinkFormHtml(seriesId, enriched
                        ? 'Mauvaise série ? Collez le bon lien MangaBaka'
                        : 'Ou collez le lien de la série sur MangaBaka')}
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
                            <span class="part-count">${part.volumes.length} volume${part.volumes.length > 1 ? 's' : ''}</span>
                        </div>
                        <div class="volume-list">${part.volumes.map(v => volumeRowHtml(v, data.is_oneshot)).join('')}</div>
                    </div>`;
            }).join('');
        }
        if (!volumesHtml) {
            const volumes = data.volumes || [];
            volumesHtml = volumes.length
                ? `<div class="volume-list">${volumes.map(v => volumeRowHtml(v, data.is_oneshot)).join('')}</div>`
                : '<p class="text-faint">Aucun fichier détecté.</p>';
        }

        const missingHtml = missing.length
            ? `<div class="missing-volumes-grid">
                   ${missing.map(volNum => `
                       <button type="button" class="missing-volume-card" data-volume-number="${volNum}"
                               title="Rechercher le volume ${volNum}">${volNum}</button>`).join('')}
               </div>
               <p class="missing-hint">Cliquez sur un numéro pour le rechercher sur Prowlarr.</p>`
            : `<span class="collection-state">${data.is_oneshot ? 'One-shot' : 'Collection complète'}</span>`;

        modalBody.innerHTML = `
            ${hero}
            <div class="series-detail-body">
                <section class="detail-section">
                    <h3>Volumes manquants${missing.length ? ` <span class="count">${missing.length}</span>` : ''}</h3>
                    ${missingHtml}
                </section>
                <section class="detail-section">
                    <h3>Tags</h3>
                    <div class="tags-editor" id="tags-list-${seriesId}"></div>
                    <form class="tag-add" onsubmit="event.preventDefault(); addTagToSeries(${seriesId})">
                        <input type="text" id="new-tag-input-${seriesId}" placeholder="Ajouter un tag…">
                        <button type="submit" class="btn btn-secondary btn-sm">Ajouter</button>
                    </form>
                </section>
                <section class="detail-section">
                    <h3>Fichiers <span class="count">${data.total_volumes}</span></h3>
                    ${volumesHtml}
                </section>
            </div>
        `;

        await loadAndDisplayTags(seriesId);

        modalBody.querySelectorAll('.missing-volume-card').forEach(card => {
            card.addEventListener('click', (e) => {
                e.stopPropagation();
                searchMissingVolume(data.title, parseInt(card.dataset.volumeNumber));
            });
        });
    } catch (error) {
        modalBody.innerHTML = `<div class="no-data"><h3>Erreur</h3><p>${escapeHtml(error.message)}</p></div>`;
    }
}

// Fonction pour enrichir une série depuis le modal
async function enrichSeriesFromModal(seriesId, seriesTitle, evt) {
    const btn = evt.target;
    btn.disabled = true;
    btn.textContent = 'Enrichissement…';

    try {
        // Importe l'API MangaBaka si disponible
        if (typeof MangaBakaAPI !== 'undefined') {
            const result = await MangaBakaAPI.enrichSeries(seriesId, seriesTitle, 'title');
            
            if (result.success) {
                btn.textContent = 'Enrichie';
                // Mettre à jour la liste : la série peut ne plus correspondre au filtre actif
                loadLibraryData({ quiet: true });
                // Recharger le modal
                setTimeout(() => {
                    viewSeries(seriesId);
                    btn.disabled = false;
                }, 1000);
            } else {
                btn.textContent = '❌ Erreur';
                btn.disabled = false;
            }
        } else {
            btn.textContent = '❌ API non disponible';
            btn.disabled = false;
            console.error('MangaBakaAPI n\'est pas défini');
        }
    } catch (error) {
        btn.textContent = '❌ Erreur';
        btn.disabled = false;
        console.error('Erreur enrichissement:', error);
    }
}

// Champ « lien MangaBaka » de la fiche : associe la série à une fiche précise,
// pour les titres que la recherche ne trouve pas ou pour corriger une erreur
function mangabakaLinkFormHtml(seriesId, label) {
    return `
        <form class="mb-link-form" onsubmit="linkSeriesToMangaBaka(event, ${seriesId})">
            <label for="mb-link-${seriesId}">${escapeHtml(label)}</label>
            <input type="text" id="mb-link-${seriesId}" required
                   placeholder="https://mangabaka.org/manga/12345 ou 12345">
            <button type="submit" class="btn btn-secondary btn-sm">Associer</button>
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
    btn.textContent = 'Association…';
    try {
        const response = await fetch(`/api/mangabaka/enrich/${seriesId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ search_by: 'url', value })
        });
        const result = await response.json();
        if (!result.success) {
            throw new Error(result.error || `Erreur ${response.status}`);
        }
        showMessage(`✅ ${result.message}`, 'success');
        loadLibraryData({ quiet: true });
        viewSeries(seriesId);
    } catch (error) {
        showMessage(`❌ ${error.message}`, 'error', 6000);
        btn.disabled = false;
        btn.textContent = 'Associer';
    }
}

// Fonction pour rechercher manuellement une série sur MangaBaka
async function searchMangaBakaManually(seriesId, libraryId) {
    // Naviguer vers la page MangaBaka avec la bibliothèque et la série pré-sélectionnées
    window.location.href = `/mangabaka?libraryId=${libraryId}&seriesId=${seriesId}`;
}

async function searchMissingVolume(seriesTitle, volumeNumber) {
    const searchModal = document.getElementById('search-ed2k-modal');
    const searchModalBody = document.getElementById('search-modal-body');
    
    searchModal.classList.add('active');
    searchModalBody.innerHTML = '<div class="loading"><div class="spinner"></div><p>Recherche en cours...</p></div>';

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
                    <h2>${escapeHtml(seriesTitle)} — volume ${volumeNumber}</h2>
                </div>
                <div class="no-data">
                    <h3>Aucun résultat</h3>
                    <p>Prowlarr n'a rien trouvé pour ce volume.</p>
                </div>
            `;
        }
    } catch (error) {
        searchModalBody.innerHTML = `
            <div class="no-data">
                <h3>Erreur</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

function displayVolumeSearchResults(seriesTitle, volumeNumber, results) {
    const searchModalBody = document.getElementById('search-modal-body');

    const cards = results.map(result => {
        const publishDate = result.publish_date ? new Date(result.publish_date).toLocaleDateString('fr-FR') : null;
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
                    <div class="result-meta"><span class="result-category">${escapeHtml(result.indexer || 'Prowlarr')}</span>${meta}</div>
                    ${result.description ? `<div class="description">${escapeHtml(result.description)}</div>` : ''}
                </div>
                <div class="result-actions">
                    <button class="copy-button" data-link="${escapeHtml(result.link || result.download_url || '')}"
                            onclick="copyLink(this.dataset.link, this)">Copier le lien</button>
                    ${result.download_url ? `
                        <button class="add-button" data-link="${escapeHtml(result.download_url)}"
                                onclick="addTorrentToQbittorrent(this.dataset.link, this)">qBittorrent</button>
                    ` : ''}
                </div>
            </div>`;
    }).join('');

    searchModalBody.innerHTML = `
        <div class="search-header">
            <h2>${escapeHtml(seriesTitle)} — volume ${volumeNumber}</h2>
            <p>${results.length} résultat${results.length > 1 ? 's' : ''} sur Prowlarr</p>
        </div>
        ${results.length ? `<div class="result-list">${cards}</div>`
            : '<div class="no-data"><h3>Aucun résultat</h3><p>Aucun lien trouvé pour ce volume.</p></div>'}
    `;

    // Vérifier si aMule est activé pour afficher/cacher les boutons
    checkEmuleStatus();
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
        button.textContent = 'Copié';
        button.classList.add('copied');
        setTimeout(() => {
            button.textContent = original;
            button.classList.remove('copied');
        }, 2000);
    } catch (error) {
        alert('Erreur lors de la copie: ' + error);
    }
}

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
        if (!data.success) throw new Error(data.error || 'Erreur inconnue');
        flashButton(button, 'Ajouté', true, originalText);
    } catch (error) {
        flashButton(button, 'Erreur', false, originalText);
        showMessage('Erreur : ' + error.message, 'error', 6000);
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
 * Charge et affiche les tags d'une série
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
                // Construction DOM : le tag n'est jamais interprété comme du HTML/JS
                tagElement.appendChild(document.createTextNode(tag));
                const removeBtn = document.createElement('button');
                removeBtn.type = 'button';
                removeBtn.textContent = '×';
                removeBtn.title = 'Retirer ce tag';
                removeBtn.addEventListener('click', (e) => removeTagFromSeries(seriesId, tag, e));
                tagElement.appendChild(removeBtn);
                tagsList.appendChild(tagElement);
            });
        } else {
            tagsList.innerHTML = '<span class="tags-empty">Aucun tag</span>';
        }
    } catch (error) {
        console.error('Erreur lors du chargement des tags:', error);
    }
}

/**
 * Ajoute un tag à une série
 */
async function addTagToSeries(seriesId) {
    const input = document.getElementById(`new-tag-input-${seriesId}`);
    const tagText = input.value.trim();
    
    if (!tagText) {
        alert('Veuillez entrer un tag');
        return;
    }
    
    try {
        // Charger les tags actuels
        const response = await fetch(`/api/series/${seriesId}/tags`);
        const data = await response.json();
        
        let tags = data.tags || [];
        
        // Vérifier que le tag n'existe pas déjà
        if (tags.includes(tagText)) {
            alert('Ce tag existe déjà');
            input.value = '';
            return;
        }
        
        // Ajouter le nouveau tag
        tags.push(tagText);
        
        // Sauvegarder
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
            // Recharger les données de la bibliothèque pour mettre à jour les filtres
            loadLibraryData();
        } else {
            alert('Erreur lors de l\'ajout du tag');
        }
    } catch (error) {
        console.error('Erreur:', error);
        alert('Erreur lors de l\'ajout du tag');
    }
}

/**
 * Supprime un tag d'une série
 */
async function removeTagFromSeries(seriesId, tag, event) {
    event.preventDefault();
    event.stopPropagation();
    
    try {
        // Charger les tags actuels
        const response = await fetch(`/api/series/${seriesId}/tags`);
        const data = await response.json();
        
        let tags = data.tags || [];
        
        // Supprimer le tag
        tags = tags.filter(t => t !== tag);
        
        // Sauvegarder
        const updateResponse = await fetch(`/api/series/${seriesId}/tags`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ tags: tags })
        });
        
        if (updateResponse.ok) {
            await loadAndDisplayTags(seriesId);
            // Recharger les données de la bibliothèque pour mettre à jour les filtres
            loadLibraryData();
        } else {
            alert('Erreur lors de la suppression du tag');
        }
    } catch (error) {
        console.error('Erreur:', error);
        alert('Erreur lors de la suppression du tag');
    }
}

// ===== qBITTORRENT =====
// Ajouter un torrent à qBittorrent avec la catégorie par défaut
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
        if (!data.success) throw new Error(data.error || 'Erreur inconnue');
        flashButton(button, 'Ajouté', true, originalText);
    } catch (error) {
        flashButton(button, 'Erreur', false, originalText);
        showMessage('Erreur : ' + error.message, 'error', 6000);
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

// ========== RENOMMAGE DE FICHIERS ==========

let currentRenameSeriesId = null;
let currentRenameSeries = null;

async function openRenameModal(seriesId, seriesTitle) {
    currentRenameSeriesId = seriesId;
    currentRenameSeries = {
        id: seriesId,
        title: seriesTitle
    };
    
    // Créer le modal de renommage s'il n'existe pas
    let renameModal = document.getElementById('rename-modal');
    if (!renameModal) {
        renameModal = document.createElement('div');
        renameModal.id = 'rename-modal';
        renameModal.className = 'modal rename-modal';
        document.body.appendChild(renameModal);
    }
    
    renameModal.innerHTML = `
        <div class="modal-content rename-modal-content">
            <button type="button" class="close-modal" onclick="closeRenameModal()" aria-label="Fermer">×</button>
            <div class="rename-modal-header">
                <h2>Renommer les fichiers</h2>
                <p class="rename-modal-subtitle">Série: <strong>${escapeHtml(seriesTitle)}</strong></p>
            </div>
            
            <div class="rename-modal-body">
                <div class="rename-section">
                    <h3>Pattern de renommage</h3>
                    <p class="rename-help-text">Utilisez des tags pour personnaliser les noms de fichiers:</p>
                    
                    <div class="tags-reference">
                        <div class="tag-info">
                            <code>[T]</code> - Titre de la série
                        </div>
                        <div class="tag-info">
                            <code>[V]</code> - Numéro de volume
                        </div>
                        <div class="tag-info">
                            <code>[C:départ:longueur]</code> - Compteur (Ex: [C:01:3] = 001, 002, ...)
                        </div>
                        <div class="tag-info">
                            <code>[E]</code> - Extension du fichier (Ex: pdf, cbz)
                        </div>
                        <div class="tag-info">
                            <code>[N]</code> - Nom du fichier original
                        </div>
                        <div class="tag-info">
                            <code>[P]</code> - Numéro de partie (si applicable)
                        </div>
                    </div>
                    
                    <label>Exemple de patterns:</label>
                    <ul class="rename-examples">
                        <li><code>[T] - Vol [V].[E]</code> → "Mon Manga - Vol 1.pdf"</li>
                        <li><code>[T] [C:01:3].[E]</code> → "Mon Manga 001.pdf"</li>
                        <li><code>[C:01:2] - [N].[E]</code> → "01 - Original Name.pdf"</li>
                    </ul>
                    
                    <div class="form-group" style="margin: 0">
                        <label for="rename-pattern-input">Votre pattern</label>
                        <input 
                            type="text" 
                            id="rename-pattern-input" 
                            class="rename-pattern-input"
                            placeholder="Ex: [T] - Vol [V].[E]"
                            onkeyup="updateRenamePreview()">
                    </div>
                </div>
                
                <div class="rename-section">
                    <h3>Aperçu du renommage</h3>
                    <div id="rename-preview-container" class="rename-preview-container">
                        <p class="rename-preview-empty">Entrez un pattern pour voir l'aperçu du renommage</p>
                    </div>
                </div>
                
                <div class="modal-actions">
                    <button onclick="closeRenameModal()" class="btn btn-secondary">Annuler</button>
                    <button onclick="executeRename(event)" class="btn">Appliquer le renommage</button>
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
            <p class="rename-preview-empty">Entrez un pattern pour voir l'aperçu du renommage</p>
        `;
        return;
    }
    
    previewContainer.innerHTML = `
        <div class="loading" style="padding: 24px">
            <div class="spinner"></div>
            <p>Calcul de l'aperçu...</p>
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
            throw new Error(`Erreur serveur ${response.status}: ${text.substring(0, 100)}`);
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
                                <span class="rename-preview-label">Avant:</span>
                                <code>${escapeHtml(item.old_name)}</code>
                            </div>
                            <div class="rename-preview-arrow">→</div>
                            <div class="rename-preview-new">
                                <span class="rename-preview-label">Après:</span>
                                <code>${escapeHtml(item.new_name)}</code>
                                ${item.error ? `<div class="rename-preview-error">${escapeHtml(item.error)} — non renommé</div>` : ''}
                            </div>
                        </div>
                    `).join('')}
                </div>
            `;
        } else {
            previewContainer.innerHTML = `
                <p class="rename-preview-empty">Aucun fichier à renommer</p>
            `;
        }
    } catch (error) {
        previewContainer.innerHTML = `
            <div class="error-message">
                Erreur : ${escapeHtml(error.message)}
            </div>
        `;
    }
}

async function executeRename(event) {
    const pattern = document.getElementById('rename-pattern-input').value;
    
    if (!pattern.trim()) {
        alert('Veuillez entrer un pattern de renommage');
        return;
    }
    
    if (!confirm('Êtes-vous sûr de vouloir renommer tous les fichiers de cette série?\n\nCette action ne peut pas être annulée.')) {
        return;
    }
    
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = 'Renommage en cours…';
    
    try {
        // D'abord récupérer les fichiers via l'aperçu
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
            throw new Error(`Erreur serveur ${previewResponse.status}: ${text.substring(0, 200)}`);
        }
        
        const previewData = await previewResponse.json();
        
        if (previewData.error) {
            alert(`Erreur: ${previewData.error}`);
            btn.disabled = false;
            btn.textContent = 'Appliquer le renommage';
            return;
        }
        
        // Extraire les noms de fichiers
        const filesToRename = previewData.preview.map(item => item.old_name);
        
        // Exécuter le renommage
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
            throw new Error(`Erreur serveur ${executeResponse.status}: ${text.substring(0, 200)}`);
        }
        
        const executeData = await executeResponse.json();
        
        if (executeData.error) {
            alert(`Erreur: ${executeData.error}`);
            btn.disabled = false;
            btn.textContent = 'Appliquer le renommage';
            return;
        }
        
        // Afficher le résultat
        const successful = executeData.results.filter(r => r.success).length;
        const failed = executeData.results.filter(r => !r.success).length;
        
        let resultMessage = `✅ Renommage terminé!\n\n${successful} fichier(s) renommé(s)`;
        if (failed > 0) {
            resultMessage += `\n⚠️ ${failed} erreur(s)`;
        }
        
        alert(resultMessage);
        
        // Fermer les modals et recharger la liste des séries
        closeRenameModal();
        closeModal();
        loadLibraryData();
        
    } catch (error) {
        alert(`Erreur: ${escapeHtml(error.message)}`);
        btn.disabled = false;
        btn.textContent = 'Appliquer le renommage';
    }
}

// Fermer le modal de renommage quand on clique en dehors
document.addEventListener('click', function(event) {
    const renameModal = document.getElementById('rename-modal');
    if (renameModal && event.target == renameModal) {
        closeRenameModal();
    }
});

// Ne charger les données que si on est sur la page de détails d'une bibliothèque
console.log('Library ID:', libraryId);
if (libraryId) {
    window.addEventListener('load', function() {
        console.log('Chargement des données de la bibliothèque:', libraryId);
        loadLibraryInfo();
        loadLibraryData();
        resumeLibraryTask();
        // Lien direct vers une série (?series=ID), ex. depuis la Surveillance
        const seriesParam = parseInt(new URLSearchParams(window.location.search).get('series'));
        if (seriesParam) viewSeries(seriesParam);
    });
}
function safeUrl(url) {
    // N'autorise que les liens http(s)/magnet (jamais javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}
