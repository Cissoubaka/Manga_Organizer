/**
 * Transfer of series between libraries
 */

let leftLibraryId = null;
let rightLibraryId = null;
let leftSelectedSeries = new Set();
let rightSelectedSeries = new Set();
let transferCount = 0;
let leftBadgeFilter = 'all';
let rightBadgeFilter = 'all';
let leftSeriesData = [];
let rightSeriesData = [];

// Initialisation when the page loads
document.addEventListener('DOMContentLoaded', () => {
    loadLibraries();
});

/**
 * Loads the list of available libraries
 */
async function loadLibraries() {
    try {
        const response = await fetch('/api/libraries');
        const libraries = await response.json();

        const leftSelect = document.getElementById('left-library-select');
        const rightSelect = document.getElementById('right-library-select');

        // Fill the selectors
        libraries.forEach(lib => {
            const option1 = document.createElement('option');
            option1.value = lib.id;
            option1.textContent = t('{name} ({series_count} séries)', {name: lib.name, series_count: lib.series_count || 0});
            leftSelect.appendChild(option1);

            const option2 = document.createElement('option');
            option2.value = lib.id;
            option2.textContent = t('{name} ({series_count} séries)', {name: lib.name, series_count: lib.series_count || 0});
            rightSelect.appendChild(option2);
        });
    } catch (error) {
        console.error('Erreur lors du chargement des bibliothèques:', error);
        showNotification(t('Erreur lors du chargement des bibliothèques'), 'error');
    }
}

/**
 * Loads the series of the left library
 */
async function loadLeftLibrary() {
    const select = document.getElementById('left-library-select');
    const libraryId = parseInt(select.value);

    if (!libraryId) {
        clearPanelLeft();
        return;
    }

    leftLibraryId = libraryId;
    leftSelectedSeries.clear();
    leftBadgeFilter = 'all';
    updateBadgeFilterButtons('left');
    await loadLibrarySeries(libraryId, 'left');
    updateMoveButtons();
}

/**
 * Loads the series of the right library
 */
async function loadRightLibrary() {
    const select = document.getElementById('right-library-select');
    const libraryId = parseInt(select.value);

    if (!libraryId) {
        clearPanelRight();
        return;
    }

    rightLibraryId = libraryId;
    rightSelectedSeries.clear();
    rightBadgeFilter = 'all';
    updateBadgeFilterButtons('right');
    await loadLibrarySeries(libraryId, 'right');
    updateMoveButtons();
}

/**
 * Loads the series of a given library
 */
async function loadLibrarySeries(libraryId, side) {
    try {
        const response = await fetch(`/api/transfer/series/${libraryId}`);
        const data = await response.json();

        // Add the isComplete property to each series
        data.series.forEach(series => {
            // Handle missing_volumes, which can be an array or a JSON string
            let missingVolumes = [];
            if (series.missing_volumes) {
                if (Array.isArray(series.missing_volumes)) {
                    missingVolumes = series.missing_volumes;
                } else if (typeof series.missing_volumes === 'string') {
                    try {
                        missingVolumes = JSON.parse(series.missing_volumes);
                    } catch {
                        missingVolumes = [];
                    }
                }
            }
            series.missing_volumes = missingVolumes;
            series.isComplete = !series.missing_volumes || series.missing_volumes.length === 0;
            
            // Make sure tags is an array
            if (!series.tags) {
                series.tags = [];
            } else if (typeof series.tags === 'string') {
                try {
                    series.tags = JSON.parse(series.tags);
                } catch {
                    series.tags = [];
                }
            }
        });

        // Store the raw data
        if (side === 'left') {
            leftSeriesData = data.series;
        } else {
            rightSeriesData = data.series;
        }

        // Show the filtered series
        displayFilteredSeries(side);
    } catch (error) {
        console.error(`Erreur lors du chargement des séries du côté ${side}:`, error);
        showNotification(t('Erreur lors du chargement des séries'), 'error');
    }
}

/**
 * Computes the badge of a series (same logic as in library.js)
 */
function calculateSeriesBadge(series) {
    const colors = {
        complete: '#10b981',    // vert
        ongoing: '#ef4444',     // rouge
        incomplete: '#f59e0b',  // orange
        missing: '#3b82f6'      // bleu
    };
    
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
    
    // Badge logic - IMPORTANT: check "Missing" BEFORE "Finished" to give priority to missing volumes
    // 2. "Missing": series finished on MangaBaka AND missing volumes
    if (isMangaBakaComplete && hasMissingVolumes) {
        return 'missing';
    }
    
    // 1. "Finished": local volumes = MangaBaka volumes AND series finished on MangaBaka AND nothing missing
    if (volumesMatch && isMangaBakaComplete && !hasMissingVolumes) {
        return 'complete';
    }
    
    // 3. "Incomplete": missing volumes AND series not finished on MangaBaka
    if (hasMissingVolumes && !isMangaBakaComplete) {
        return 'incomplete';
    }
    
    // 4. "Ongoing": (volumes do not match) OR (series ongoing on MangaBaka)
    if (volumesDontMatch || isMangaBakaOngoing) {
        return 'ongoing';
    }
    
    // No badge without MangaBaka info
    return 'none';
}

/**
 * Shows the filtered series of a given panel
 */
function displayFilteredSeries(side) {
    const seriesData = side === 'left' ? leftSeriesData : rightSeriesData;
    const currentBadgeFilter = side === 'left' ? leftBadgeFilter : rightBadgeFilter;
    const containerId = `${side}-series-container`;
    const container = document.getElementById(containerId);

    if (seriesData.length === 0) {
        container.innerHTML = '<p class="placeholder">' + t('Aucune série dans cette bibliothèque') + '</p>';
        return;
    }

    // Apply the badge filter
    let filteredSeries = seriesData;
    if (currentBadgeFilter !== 'all') {
        filteredSeries = filteredSeries.filter(s => calculateSeriesBadge(s) === currentBadgeFilter);
    }

    if (filteredSeries.length === 0) {
        container.innerHTML = '<p class="placeholder">' + t('Aucune série avec ce statut') + '</p>';
        return;
    }

    // Build the series list
    const list = document.createElement('ul');
    list.className = 'series-list';

    filteredSeries.forEach(series => {
        const item = document.createElement('li');
        item.className = 'series-item';
        item.id = `${side}-series-${series.id}`;

        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.value = series.id;
        checkbox.checked = (side === 'left' ? leftSelectedSeries : rightSelectedSeries).has(series.id);
        checkbox.onchange = (e) => handleSeriesSelection(series.id, side, e.target.checked);

        const info = document.createElement('div');
        info.className = 'series-info';

        const title = document.createElement('div');
        title.className = 'series-title';
        title.textContent = series.title;

        const details = document.createElement('div');
        details.className = 'series-details';
        const volumes = series.total_volumes || '?';
        const missingList = Array.isArray(series.missing_volumes) ? series.missing_volumes : [];
        const missing = missingList.length ? ' · ' + t('manquants : {missingList}', {missingList: missingList.join(', ')}) : '';
        details.textContent = (volumes > 1 ? t('{count} volumes', {count: volumes}) : t('{count} volume', {count: volumes})) + missing;

        info.appendChild(title);
        info.appendChild(details);

        // Add the badge
        const badgeType = calculateSeriesBadge(series);
        if (badgeType !== 'none') {
            const badgeTexts = {
                complete: t('Finie'),
                ongoing: t('En cours'),
                incomplete: t('Incomplet'),
                missing: t('Manquant')
            };
            const badge = document.createElement('span');
            badge.className = `status-badge status-${badgeType}`;
            badge.textContent = badgeTexts[badgeType];
            title.appendChild(badge);
        }

        // Add the tags if any
        if (series.tags && series.tags.length > 0) {
            const tagsDiv = document.createElement('div');
            tagsDiv.className = 'series-tags';
            
            series.tags.forEach(tag => {
                const tagBadge = document.createElement('span');
                tagBadge.className = 'tag-badge';
                tagBadge.textContent = tag;
                
                // Add a class based on the tag for the colours
                const tagClass = tag.toLowerCase().replace(/\s+/g, '-') + '-tag';
                tagBadge.classList.add(tagClass);
                
                tagsDiv.appendChild(tagBadge);
            });
            
            info.appendChild(tagsDiv);
        }

        // The whole row is clickable
        item.addEventListener('click', (e) => {
            if (e.target === checkbox) return;
            checkbox.checked = !checkbox.checked;
            checkbox.dispatchEvent(new Event('change'));
        });

        item.appendChild(checkbox);
        item.appendChild(info);

        list.appendChild(item);
    });

    container.innerHTML = '';
    container.appendChild(list);
}

/**
 * Handles selecting/deselecting a series
 */
function handleSeriesSelection(seriesId, side, isSelected) {
    const selectedSet = side === 'left' ? leftSelectedSeries : rightSelectedSeries;
    const itemId = `${side}-series-${seriesId}`;
    const item = document.getElementById(itemId);

    if (isSelected) {
        selectedSet.add(seriesId);
        if (item) item.classList.add('selected');
    } else {
        selectedSet.delete(seriesId);
        if (item) item.classList.remove('selected');
    }

    updateSelectionCount(side);
    updateMoveButtons();
}

/**
 * Updates the counter of selected series
 */
function updateSelectionCount(side) {
    const selectedSet = side === 'left' ? leftSelectedSeries : rightSelectedSeries;
    const countId = side === 'left' ? 'left-selected-count' : 'right-selected-count';
    document.getElementById(countId).textContent = selectedSet.size;
}

/**
 * Updates the state of the transfer buttons
 */
function updateMoveButtons() {
    const rightBtn = document.getElementById('move-right-btn');
    const leftBtn = document.getElementById('move-left-btn');

    rightBtn.disabled = leftSelectedSeries.size === 0 || !rightLibraryId;
    leftBtn.disabled = rightSelectedSeries.size === 0 || !leftLibraryId;
}

/**
 * Moves the selected series from left to right
 */
async function moveSelectedRight() {
    if (leftSelectedSeries.size === 0 || !rightLibraryId) return;

    const seriesIds = Array.from(leftSelectedSeries);
    await transferSeries(seriesIds, leftLibraryId, rightLibraryId, 'left', 'right');
}

/**
 * Moves the selected series from right to left
 */
async function moveSelectedLeft() {
    if (rightSelectedSeries.size === 0 || !leftLibraryId) return;

    const seriesIds = Array.from(rightSelectedSeries);
    await transferSeries(seriesIds, rightLibraryId, leftLibraryId, 'right', 'left');
}

/**
 * Transfers one or more series
 */
async function transferSeries(seriesIds, fromLibraryId, toLibraryId, fromSide, toSide) {
    try {
        let successCount = 0;
        let failureCount = 0;

        for (const seriesId of seriesIds) {
            try {
                const response = await fetch('/api/transfer/move', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({
                        series_id: seriesId,
                        from_library_id: fromLibraryId,
                        to_library_id: toLibraryId
                    })
                });

                if (response.ok) {
                    successCount++;
                    transferCount++;
                    
                    // Remove the element from the display
                    const itemId = `${fromSide}-series-${seriesId}`;
                    const item = document.getElementById(itemId);
                    if (item) {
                        item.style.animation = 'slideOut 0.3s ease-out';
                        setTimeout(() => item.remove(), 300);
                    }
                    
                    // Update the selections
                    if (fromSide === 'left') {
                        leftSelectedSeries.delete(seriesId);
                    } else {
                        rightSelectedSeries.delete(seriesId);
                    }
                } else {
                    failureCount++;
                    const errorData = await response.json();
                    console.error(`Erreur transfert série ${seriesId}:`, errorData.error);
                }
            } catch (error) {
                failureCount++;
                console.error(`Erreur lors du transfert de la série ${seriesId}:`, error);
            }
        }

        // Show the result
        if (successCount > 0) {
            showNotification(
                t('{successCount} série(s) transférée(s) avec succès!', {successCount}),
                'success'
            );
            updateCompletionStat();
        }

        if (failureCount > 0) {
            showNotification(
                t('{failureCount} série(s) n\'ont pas pu être transférée(s)', {failureCount}),
                'error'
            );
        }

        // Update the display
        updateSelectionCount(fromSide);
        updateMoveButtons();

        // Reload both libraries to synchronise
        if (leftLibraryId) {
            await loadLibrarySeries(leftLibraryId, 'left');
        }
        if (rightLibraryId) {
            await loadLibrarySeries(rightLibraryId, 'right');
        }
    } catch (error) {
        console.error('Erreur lors du transfert:', error);
        showNotification(t('Erreur lors du transfert de séries'), 'error');
    }
}

/**
 * Updates the counter of successful transfers
 */
function updateCompletionStat() {
    document.getElementById('transfer-success-count').textContent = transferCount;
}

/**
 * Toggles the filter of the left panel
 */
/**
 * Toggles the badge filter of the left panel
 */
function toggleLeftBadgeFilter(badgeType) {
    leftBadgeFilter = badgeType;
    updateBadgeFilterButtons('left');
    displayFilteredSeries('left');
}

/**
 * Toggles the badge filter of the right panel
 */
function toggleRightBadgeFilter(badgeType) {
    rightBadgeFilter = badgeType;
    updateBadgeFilterButtons('right');
    displayFilteredSeries('right');
}

/**
 * Updates the visual state of the badge filter buttons
 */
function updateBadgeFilterButtons(side) {
    const panelClass = side === 'left' ? '.left-panel' : '.right-panel';
    const panel = document.querySelector(panelClass);
    
    if (!panel) return;
    
    const buttons = panel.querySelectorAll('.badge-filter-btn');
    const currentBadgeFilter = side === 'left' ? leftBadgeFilter : rightBadgeFilter;
    
    buttons.forEach(btn => {
        if (btn.getAttribute('data-badge') === currentBadgeFilter) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });
}


/**
 * Shows a temporary notification
 */
function showNotification(message, type = 'info') {
    showMessage(message, type);
}

/**
 * Clears the content of the left panel
 */
function clearPanelLeft() {
    document.getElementById('left-series-container').innerHTML = 
        '<p class="placeholder">' + t('Sélectionnez une bibliothèque source') + '</p>';
    leftLibraryId = null;
    leftSelectedSeries.clear();
    leftSeriesData = [];
    leftBadgeFilter = 'all';
    updateSelectionCount('left');
    updateBadgeFilterButtons('left');
    updateMoveButtons();
}

/**
 * Clears the content of the right panel
 */
function clearPanelRight() {
    document.getElementById('right-series-container').innerHTML = 
        '<p class="placeholder">' + t('Sélectionnez une bibliothèque destination') + '</p>';
    rightLibraryId = null;
    rightSelectedSeries.clear();
    rightSeriesData = [];
    rightBadgeFilter = 'all';
    updateSelectionCount('right');
    updateBadgeFilterButtons('right');
    updateMoveButtons();
}

/**
 * Selects every filtered item of the given side
 */
function selectAllFiltered(side) {
    const seriesData = side === 'left' ? leftSeriesData : rightSeriesData;
    const currentBadgeFilter = side === 'left' ? leftBadgeFilter : rightBadgeFilter;
    const selectedSet = side === 'left' ? leftSelectedSeries : rightSelectedSeries;
    const containerId = `${side}-series-container`;
    const container = document.getElementById(containerId);

    // Filter the series with the current filter
    let filteredSeries = seriesData;
    if (currentBadgeFilter !== 'all') {
        filteredSeries = filteredSeries.filter(s => calculateSeriesBadge(s) === currentBadgeFilter);
    }

    // Select every filtered series
    filteredSeries.forEach(series => {
        selectedSet.add(series.id);
        const itemId = `${side}-series-${series.id}`;
        const item = document.getElementById(itemId);
        if (item) {
            item.classList.add('selected');
            const checkbox = item.querySelector('input[type="checkbox"]');
            if (checkbox) {
                checkbox.checked = true;
            }
        }
    });

    updateSelectionCount(side);
    updateMoveButtons();
}

// Animation de sortie
const style = document.createElement('style');
style.textContent = `
    @keyframes slideOut {
        from {
            opacity: 1;
            transform: translateX(0);
        }
        to {
            opacity: 0;
            transform: translateX(-20px);
        }
    }
`;
document.head.appendChild(style);
