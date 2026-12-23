console.log('import.js chargé');
let importFiles = [];
let currentFileIndex = -1;
let allLibraries = [];
let librariesSeriesMap = {};

// ===== HELPER TO NORMALISE TITLES =====
function normalizeTitle(title) {
    // Normalise a title for comparison
    return title
        .toLowerCase()
        .replace(/[._-]/g, ' ')  // Replace dots, underscores, dashes with spaces
        .replace(/\s+/g, ' ')    // Collapse multiple spaces
        .trim();
}

// ===== IMPROVED FUNCTION TO FIND AN EXISTING SERIES =====
function findExistingSeries(libraryId, seriesName) {
    const series = librariesSeriesMap[libraryId] || [];
    const normalizedInput = normalizeTitle(seriesName);
    
    // First look for an exact (normalised) match
    let match = series.find(s => normalizeTitle(s.title) === normalizedInput);
    
    if (match) {
        return match;
    }
    
    // Otherwise, look for a strong partial match (>= 90%)
    let bestMatch = null;
    let bestScore = 0;
    
    for (const s of series) {
        const score = calculateSimilarity(normalizedInput, normalizeTitle(s.title));
        if (score >= 90 && score > bestScore) {
            bestMatch = s;
            bestScore = score;
        }
    }
    
    return bestMatch;
}

async function loadAllLibraries() {
    try {
        const response = await fetch('/api/libraries');
        allLibraries = await response.json();
        
        // Load the series of each library
        for (const lib of allLibraries) {
            const seriesResponse = await fetch(`/api/library/${lib.id}/series`);
            librariesSeriesMap[lib.id] = await seriesResponse.json();
        }
    } catch (error) {
        console.error('Erreur chargement bibliothèques:', error);
    }
}


function handleImportFolderSelect(event) {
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
        
        document.getElementById('import-path').value = folderPath;
        // Save the path
        saveImportPath(folderPath);
    }
}

function saveImportPath(path) {
    try {
        localStorage.setItem('manga_import_path', path);
    } catch (e) {
        console.error('Impossible de sauvegarder le chemin:', e);
    }
}

function loadImportPath() {
    try {
        const savedPath = localStorage.getItem('manga_import_path');
        if (savedPath) {
            document.getElementById('import-path').value = savedPath;
        }
    } catch (e) {
        console.error('Impossible de charger le chemin:', e);
    }
}

async function scanImportDirectory() {
    const importPath = document.getElementById('import-path').value;
    
    if (!importPath) {
        await showAlert('⚠️ ' + t('Veuillez sélectionner un répertoire d\'import'));
        return;
    }

    // Save the path
    saveImportPath(importPath);

    const resultsSection = document.getElementById('scan-results');
    const container = document.getElementById('import-files-container');
    
    resultsSection.style.display = 'block';
    container.innerHTML = '<div class="loading"><div class="spinner"></div><p>' + t('Scan en cours...') + '</p></div>';

    try {
        const response = await fetch('/api/import/scan', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ path: importPath })
        });

        const data = await response.json();

        if (data.success) {
            importFiles = data.files;
            updateImportStats();
            displayImportFiles();
        } else {
            container.innerHTML = `
                <div class="no-data">
                    <h3>${t('Erreur')}</h3>
                    <p>${data.error || t('Erreur inconnue')}</p>
                </div>
            `;
        }
    } catch (error) {
        container.innerHTML = `
            <div class="no-data">
                <h3>${t('Erreur de connexion')}</h3>
                <p>${escapeHtml(error.message)}</p>
            </div>
        `;
    }
}

function updateImportStats() {
    document.getElementById('files-found').textContent = importFiles.length;
    
    const assignedCount = importFiles.filter(f => f.destination).length;
    document.getElementById('matches-found').textContent = assignedCount;
    document.getElementById('unassigned-count').textContent = importFiles.length - assignedCount;
    
    const importBtn = document.getElementById('import-btn');
    importBtn.disabled = assignedCount === 0;
}

function displayImportFiles() {
    const container = document.getElementById('import-files-container');

    if (importFiles.length === 0) {
        container.innerHTML = `
            <div class="no-data">
                <h3>${t('Aucun fichier trouvé')}</h3>
                <p>${t('Le répertoire ne contient aucun fichier manga supporté')}</p>
            </div>
        `;
        return;
    }

    // Group the files by detected title
    const groupedFiles = {};
    importFiles.forEach((file, index) => {
        const seriesKey = file.parsed.title || t('Sans titre');
        if (!groupedFiles[seriesKey]) {
            groupedFiles[seriesKey] = [];
        }
        groupedFiles[seriesKey].push({ file, index });
    });

    // Build the HTML of each group
    const groupsHtml = Object.entries(groupedFiles).map(([seriesTitle, items]) => {
        const allAssigned = items.every(item => item.file.destination);
        const someAssigned = items.some(item => item.file.destination);
        const noneAssigned = !someAssigned;

        let groupStatusClass = 'group-mixed';
        if (allAssigned) groupStatusClass = 'group-assigned';
        else if (noneAssigned) groupStatusClass = 'group-unassigned';

        const totalSize = items.reduce((sum, item) => sum + item.file.file_size, 0);
        const volumes = items.map(item => item.file.parsed.volume).filter(v => v).sort((a, b) => a - b);

        // Generate safe identifiers
        const idSuffix = seriesTitle.replace(/\s+/g, '-').replace(/[^a-zA-Z0-9-_]/g, '');
        const safeGroupId = `group-${idSuffix}`;
        // JSON.stringify may include unicode line separators U+2028/U+2029 which break
        // inline JS string literals in some browsers. Escape them explicitly.
        const safeJsTitle = JSON.stringify(seriesTitle)
            .replace(/\u2028/g, '\\u2028')
            .replace(/\u2029/g, '\\u2029');

        // Check whether every file of the group has the same destination
        const firstDestination = items.find(item => item.file.destination)?.file.destination;
        const sameDestination = allAssigned && items.every(item =>
            item.file.destination?.library_id === firstDestination?.library_id &&
            item.file.destination?.series_title === firstDestination?.series_title
        );

        return `
            <div class="import-group ${groupStatusClass}">
                <div class="import-group-header" onclick="toggleGroup(this,'${safeGroupId}')">
                    <div class="import-group-info">
                        <div class="import-group-title">
                            <span class="group-toggle">▼</span>
                            📚 ${escapeHtml(seriesTitle)}
                        </div>
                        <div class="import-group-meta">
                            <span class="badge">${items.length > 1 ? t('{count} fichiers', {count: items.length}) : t('{count} fichier', {count: items.length})}</span>
                            ${volumes.length > 0 ? `<span class="badge">📗 ${t('Vol. {volumes}', {volumes: volumes.join(', ')})}</span>` : ''}
                            <span class="badge">💾 ${formatBytes(totalSize)}</span>
                            ${allAssigned ? '<span class="badge badge-success">' + t('Tous assignés') + '</span>' :
                                someAssigned ? '<span class="badge badge-warning">' + t('Partiellement assigné') + '</span>' :
                                '<span class="badge badge-danger">' + t('Non assigné') + '</span>'}
                        </div>
                    </div>
                </div>

                ${!allAssigned ? `
                    <div class="import-group-quick-assign">
                        <div class="quick-assign-header">⚡ ${t('Assigner tous les fichiers de cette série :')}</div>
                        <div class="quick-assign-form">
                            <div class="quick-assign-row">
                                <label>${t('Bibliothèque:')}</label>
                                <select id="group-lib-${idSuffix}" class="quick-select"
                                        onchange="updateGroupSeriesOptions('${idSuffix}')">
                                    <option value="">-- ${t('Sélectionner --')}</option>
                                    ${allLibraries.map(lib => `<option value="${lib.id}">${escapeHtml(lib.name)}</option>`).join('')}
                                </select>
                            </div>
                            <div class="quick-assign-row">
                                <label>${t('Série:')}</label>
                                <input type="text"
                                        id="group-series-${idSuffix}"
                                        class="quick-input"
                                        placeholder="${t('Nom de la série')}"
                                        value="${escapeHtml(seriesTitle)}"
                                        list="group-series-list-${idSuffix}">
                                <datalist id="group-series-list-${idSuffix}"></datalist>
                            </div>
                            <div class="quick-assign-row quick-assign-buttons">
                                <button class="btn btn-success quick-assign-btn" data-series-title="${encodeURIComponent(seriesTitle)}">
                                    ✅ ${t('Assigner tous ({count} fichier(s))', {count: items.filter(item => !item.file.destination).length})}
                                </button>
                            </div>
                        </div>
                    </div>
                ` : sameDestination ? `
                    <div class="import-group-destination">
                        <div class="destination-info">
                            <div class="destination-label">📍 ${t('Destination commune:')}</div>
                            <div class="destination-details">
                                <strong>${escapeHtml(firstDestination.library_name)}</strong> →
                                <strong>${escapeHtml(firstDestination.series_title)}</strong>
                                ${firstDestination.is_new_series ? '<span class="badge badge-accent">' + t('Nouvelle série') + '</span>' : '<span class="badge badge-success">' + t('Série existante') + '</span>'}
                            </div>
                        </div>
                        <button class="btn btn-danger remove-group-btn" data-series-title="${encodeURIComponent(seriesTitle)}">
                            ❌ ${t('Retirer tous')}
                        </button>
                    </div>
                ` : ''}

                <div class="import-group-files" id="${safeGroupId}" style="display: none;">
                    ${items.map(({ file, index }) => {
                        const hasDestination = file.destination;
                        const statusClass = hasDestination ? 'assigned' : 'unassigned';

                        return `
                            <div class="import-file-card ${statusClass}">
                                <div class="import-file-info">
                                    <div class="import-file-name" title="${escapeHtml(file.filename)}">
                                        📄 ${escapeHtml(file.filename)}
                                    </div>
                                    <div class="import-file-meta">
                                        ${file.parsed.volume ? `<span class="badge">${t('Vol. {volume}', {volume: file.parsed.volume})}</span>` : ''}
                                        ${releaseBadges(file.release)}
                                        <span class="badge">💾 ${formatBytes(file.file_size)}</span>
                                        <span class="badge">📁 ${escapeHtml(file.relative_path)}</span>
                                    </div>
                                    ${hasDestination ? `
                                        <div class="import-file-destination">
                                            <div class="destination-label">📍 ${t('Destination:')}</div>
                                            <div class="destination-details">
                                                <strong>${escapeHtml(file.destination.library_name)}</strong> →
                                                <strong>${escapeHtml(file.destination.series_title)}</strong>
                                                ${file.destination.is_new_series ?
                                                    '<span class="badge badge-accent">' + t('Nouvelle série') + '</span>' :
                                                    '<span class="badge badge-success">' + t('Série existante') + '</span>'}
                                            </div>
                                        </div>
                                    ` : ''}
                                </div>
                                <div class="import-file-actions">
                                    ${!hasDestination ? `
                                        <button class="btn" onclick="openDestinationModal(${index})">
                                            📌 ${t('Assigner')}
                                        </button>
                                    ` : `
                                        <button class="btn" onclick="openDestinationModal(${index})">
                                            ✏️ ${t('Modifier')}
                                        </button>
                                        <button class="btn btn-danger" onclick="removeDestination(${index})">
                                            ❌
                                        </button>
                                    `}
                                </div>
                            </div>
                        `;
                    }).join('')}
                </div>
            </div>
        `;
    }).join('');

    container.innerHTML = groupsHtml;

    // Attach the listeners to the dynamically created buttons (avoids inline handlers)
    container.querySelectorAll('.quick-assign-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const title = decodeURIComponent(btn.getAttribute('data-series-title'));
            quickAssignGroup(title);
        });
    });

    container.querySelectorAll('.remove-group-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const title = decodeURIComponent(btn.getAttribute('data-series-title'));
            removeGroupDestination(title);
        });
    });
}

function toggleGroup(el, groupId) {
    const group = document.getElementById(groupId);
    const toggle = el.querySelector('.group-toggle');

    if (group.style.display === 'none') {
        group.style.display = 'block';
        toggle.textContent = '▲';
    } else {
        group.style.display = 'none';
        toggle.textContent = '▼';
    }
}

function updateGroupSeriesOptions(groupKey) {
    const libraryId = parseInt(document.getElementById(`group-lib-${groupKey}`).value);
    const datalist = document.getElementById(`group-series-list-${groupKey}`);
    
    if (!libraryId) {
        datalist.innerHTML = '';
        return;
    }
    
    const series = librariesSeriesMap[libraryId] || [];
    datalist.innerHTML = series.map(s => `<option value="${escapeHtml(s.title)}"></option>`).join('');
}

async function quickAssignGroup(seriesTitle) {
    const groupKey = seriesTitle.replace(/\s+/g, '-').replace(/[^a-zA-Z0-9-_]/g, '');
    const libraryId = parseInt(document.getElementById(`group-lib-${groupKey}`).value);
    const seriesName = document.getElementById(`group-series-${groupKey}`).value.trim();
    
    if (!libraryId) {
        await showAlert('⚠️ ' + t('Veuillez sélectionner une bibliothèque'));
        return;
    }
    
    if (!seriesName) {
        await showAlert('⚠️ ' + t('Veuillez entrer un nom de série'));
        return;
    }
    
    const library = allLibraries.find(l => l.id === libraryId);
    
    // ===== USE OF THE IMPROVED FUNCTION =====
    const existingSeries = findExistingSeries(libraryId, seriesName);
    
    let destination;
    if (existingSeries) {
        console.log(`✅ Série existante trouvée: "${existingSeries.title}" (ID: ${existingSeries.id})`);
        destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: existingSeries.id,
            series_title: existingSeries.title,
            is_new_series: false
        };
    } else {
        console.log(`➕ Nouvelle série: "${seriesName}"`);
        destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: null,
            series_title: seriesName,
            is_new_series: true
        };
    }
    
    // Assign every file of the group that has no destination yet
    let assignedCount = 0;
    importFiles.forEach((file, index) => {
        if ((file.parsed.title || t('Sans titre')) === seriesTitle && !file.destination) {
            importFiles[index].destination = { ...destination };
            assignedCount++;
        }
    });
    
    await showAlert('✅ ' + t('{count} fichier(s) assigné(s) à « {seriesName} »', {count: assignedCount, seriesName}) + ' ' + (existingSeries ? t('(série existante)') : t('(nouvelle série)')));
    updateImportStats();
    displayImportFiles();
}

async function removeGroupDestination(seriesTitle) {
    if (!await showConfirm(t('Retirer l\'assignation de tous les fichiers de "{seriesTitle}" ?', {seriesTitle}), {okLabel: t('Retirer')})) {
        return;
    }
    
    const groupKey = seriesTitle.replace(/\s+/g, '-').replace(/[^a-zA-Z0-9-_]/g, '');
    importFiles.forEach((file, index) => {
        if ((file.parsed.title || t('Sans titre')) === seriesTitle) {
            delete importFiles[index].destination;
        }
    });
    
    updateImportStats();
    displayImportFiles();
}

function updateQuickSeriesOptions(fileIndex) {
    const libraryId = parseInt(document.getElementById(`quick-lib-${fileIndex}`).value);
    const datalist = document.getElementById(`series-list-${fileIndex}`);
    
    if (!libraryId) {
        datalist.innerHTML = '';
        return;
    }
    
    const series = librariesSeriesMap[libraryId] || [];
    datalist.innerHTML = series.map(s => `<option value="${escapeHtml(s.title)}"></option>`).join('');
}

async function quickAssign(fileIndex) {
    const libraryId = parseInt(document.getElementById(`quick-lib-${fileIndex}`).value);
    const seriesName = document.getElementById(`quick-series-${fileIndex}`).value.trim();
    
    if (!libraryId) {
        await showAlert('⚠️ ' + t('Veuillez sélectionner une bibliothèque'));
        return;
    }
    
    if (!seriesName) {
        await showAlert('⚠️ ' + t('Veuillez entrer un nom de série'));
        return;
    }
    
    const library = allLibraries.find(l => l.id === libraryId);
    
    // ===== USE OF THE IMPROVED FUNCTION =====
    const existingSeries = findExistingSeries(libraryId, seriesName);
    
    if (existingSeries) {
        // Existing series
        importFiles[fileIndex].destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: existingSeries.id,
            series_title: existingSeries.title,
            is_new_series: false
        };
    } else {
        // New series
        importFiles[fileIndex].destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: null,
            series_title: seriesName,
            is_new_series: true
        };
    }
    
    updateImportStats();
    displayImportFiles();
}

function openDestinationModal(fileIndex) {
    console.debug('openDestinationModal called with index=', fileIndex);
    currentFileIndex = fileIndex;
    const file = importFiles[fileIndex];
    
    document.getElementById('file-to-assign').textContent = t('Fichier: {filename}', {filename: file.filename});
    
    // Fill the library list
    const librarySelect = document.getElementById('destination-library');
    librarySelect.innerHTML = '<option value="">-- ' + t('Sélectionner une bibliothèque --') + '</option>' +
        allLibraries.map(lib => `<option value="${lib.id}">${escapeHtml(lib.name)}</option>`).join('');
    
    // If already assigned, prefill
    if (file.destination) {
        librarySelect.value = file.destination.library_id;
        loadLibrarySeries();
        setTimeout(() => {
            document.getElementById('destination-series').value = file.destination.series_id || '__new__';
            if (file.destination.is_new_series) {
                document.getElementById('new-series-name-group').style.display = 'block';
                document.getElementById('new-series-name').value = file.destination.series_title;
            }
        }, 100);
    }
    
    document.getElementById('select-destination-modal').classList.add('active');
}

function closeDestinationModal() {
    document.getElementById('select-destination-modal').classList.remove('active');
    document.getElementById('destination-library').value = '';
    document.getElementById('destination-series').value = '';
    document.getElementById('new-series-name-group').style.display = 'none';
    document.getElementById('new-series-name').value = '';
    currentFileIndex = -1;
}

function loadLibrarySeries() {
    const libraryId = document.getElementById('destination-library').value;
    const seriesSelect = document.getElementById('destination-series');
    
    if (!libraryId) {
        seriesSelect.innerHTML = '<option value="">-- ' + t('Sélectionner une série --') + '</option>';
        return;
    }
    
    const series = librariesSeriesMap[libraryId] || [];
    seriesSelect.innerHTML = '<option value="">-- ' + t('Sélectionner une série --') + '</option>' +
        '<option value="__new__">➕ ' + t('Créer une nouvelle série') + '</option>' +
        series.map(s => `<option value="${s.id}">${escapeHtml(s.title)}</option>`).join('');
    
    seriesSelect.onchange = function() {
        const newSeriesGroup = document.getElementById('new-series-name-group');
        if (this.value === '__new__') {
            newSeriesGroup.style.display = 'block';
            // Prefill with the parsed title
            const file = importFiles[currentFileIndex];
            document.getElementById('new-series-name').value = file.parsed.title || '';
        } else {
            newSeriesGroup.style.display = 'none';
        }
    };
}

async function assignDestination() {
    console.debug('assignDestination called, currentFileIndex=', currentFileIndex);
    const libraryId = parseInt(document.getElementById('destination-library').value);
    const seriesValue = document.getElementById('destination-series').value;
    
    if (!libraryId || !seriesValue) {
        await showAlert('⚠️ ' + t('Veuillez sélectionner une bibliothèque et une série'));
        return;
    }
    
    let library = allLibraries.find(l => l.id === libraryId);
    if (!library) {
        // tolerate string ids
        library = allLibraries.find(l => parseInt(l.id) === libraryId);
    }
    console.debug('assignDestination: libraryId=', libraryId, 'seriesValue=', seriesValue, 'library=', library);
    let destination;
    
    if (seriesValue === '__new__') {
        const newSeriesName = document.getElementById('new-series-name').value.trim();
        if (!newSeriesName) {
            await showAlert('⚠️ ' + t('Veuillez entrer un nom pour la nouvelle série'));
            return;
        }
        
        destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: null,
            series_title: newSeriesName,
            is_new_series: true
        };
    } else {
        const seriesId = parseInt(seriesValue);
        const seriesList = librariesSeriesMap[libraryId] || librariesSeriesMap[String(libraryId)] || [];
        const series = seriesList.find(s => parseInt(s.id) === seriesId);

        if (!series) {
            await showAlert('⚠️ ' + t('Série introuvable dans la bibliothèque sélectionnée. Vérifiez la bibliothèque choisie.'));
            console.warn('assignDestination: series not found', { libraryId, seriesId, seriesList });
            return;
        }

        destination = {
            library_id: libraryId,
            library_name: library.name,
            library_path: library.path,
            series_id: seriesId,
            series_title: series.title,
            is_new_series: false
        };
    }
    
    importFiles[currentFileIndex].destination = destination;
    
    updateImportStats();
    displayImportFiles();
    closeDestinationModal();
}

function removeDestination(fileIndex) {
    delete importFiles[fileIndex].destination;
    updateImportStats();
    displayImportFiles();
}

function calculateSimilarity(str1, str2) {
    // Compute the similarity between two strings
    if (str1 === str2) return 100;
    
    // If one string contains the other
    const shorter = str1.length < str2.length ? str1 : str2;
    const longer = str1.length >= str2.length ? str1 : str2;
    
    if (longer.includes(shorter)) {
        return (shorter.length / longer.length) * 90;
    }
    
    // Basic distance computation (number of common words)
    const words1 = str1.split(' ').filter(w => w.length > 2);
    const words2 = str2.split(' ').filter(w => w.length > 2);
    
    let commonWords = 0;
    for (const word of words1) {
        if (words2.includes(word)) {
            commonWords++;
        }
    }
    
    if (words1.length === 0 || words2.length === 0) return 0;
    
    // Score based on the ratio of common words
    const ratio = commonWords / Math.max(words1.length, words2.length);
    return ratio * 100;
}

async function autoMatchAll() {
    if (allLibraries.length === 0) {
        await showAlert('⚠️ ' + t('Aucune bibliothèque disponible'));
        return;
    }

    let matchCount = 0;

    for (let file of importFiles) {
        if (file.destination) continue; // Already assigned
        
        const parsedTitle = normalizeTitle(file.parsed.title);
        
        // Look for a match in every library
        let bestMatch = null;
        let bestScore = 0;
        
        for (const lib of allLibraries) {
            const series = librariesSeriesMap[lib.id] || [];
            
            for (const s of series) {
                const seriesTitle = normalizeTitle(s.title);
                
                // Compute the similarity score
                const score = calculateSimilarity(parsedTitle, seriesTitle);
                
                if (score > bestScore) {
                    bestMatch = { library: lib, series: s };
                    bestScore = score;
                }
                
                // On a perfect match, stop
                if (score === 100) break;
            }
            
            if (bestScore === 100) break;
        }
        
        // Assign if the match is >= 70%
        if (bestMatch && bestScore >= 70) {
            file.destination = {
                library_id: bestMatch.library.id,
                library_name: bestMatch.library.name,
                library_path: bestMatch.library.path,
                series_id: bestMatch.series.id,
                series_title: bestMatch.series.title,
                is_new_series: false
            };
            matchCount++;
        }
    }

    await showAlert('✅ ' + t('{matchCount} fichier(s) assigné(s) automatiquement', {matchCount}));
    updateImportStats();
    displayImportFiles();
}

async function executeImport() {
    const filesToImport = importFiles.filter(f => f.destination);
    
    if (filesToImport.length === 0) {
        await showAlert('⚠️ ' + t('Aucun fichier à importer'));
        return;
    }

    const importPath = document.getElementById('import-path').value;

    if (!await showConfirm(t('Voulez-vous importer {count} fichier(s) ?\n\nLes fichiers seront déplacés vers leurs destinations.\n\nRègles de gestion des doublons :\n- Si le nouveau fichier est plus gros : remplacement (ancien → _old_files)\n- Si le nouveau fichier est plus petit : ignoré (→ _doublons)', {count: filesToImport.length}), {okLabel: t('Importer')})) {
        return;
    }

    const importBtn = document.getElementById('import-btn');
    importBtn.disabled = true;
    importBtn.textContent = t('Import en cours…');

    try {
        const response = await fetch('/api/import/execute', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ 
                files: filesToImport,
                import_path: importPath
            })
        });

        const data = await response.json();

        if (data.success) {
            let message = '✅ ' + t('Import terminé !') + '\n\n';
            message += '📥 ' + t('Importés : {imported_count}', {imported_count: data.imported_count}) + '\n';
            if (data.replaced_count > 0) {
                message += '🔄 ' + t('Remplacés : {replaced_count} (anciens → _old_files)', {replaced_count: data.replaced_count}) + '\n';
            }
            if (data.skipped_count > 0) {
                message += '⏭️ ' + t('Ignorés : {skipped_count} (doublons → _doublons)', {skipped_count: data.skipped_count}) + '\n';
            }
            if (data.failed_count > 0) {
                message += '❌ ' + t('Échecs : {failed_count}', {failed_count: data.failed_count}) + '\n';
            }
            if (data.cleaned_directories > 0) {
                message += '🧹 ' + t('Répertoires vides nettoyés : {cleaned_directories}', {cleaned_directories: data.cleaned_directories}) + '\n';
            }
            
            await showAlert(message);
            
            if (data.failed_count > 0) {
                console.log('Échecs:', data.failures);
            }
            
            // Reload the scan
            await scanImportDirectory();
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    } finally {
        importBtn.disabled = false;
        importBtn.textContent = t('Importer les fichiers assignés');
    }
}

async function clearImport() {
    if (!await showConfirm(t('Voulez-vous effacer tous les résultats du scan ?'), {danger: true, okLabel: t('Effacer')})) {
        return;
    }
    
    importFiles = [];
    document.getElementById('scan-results').style.display = 'none';
    document.getElementById('import-path').value = '';
}

async function cleanupEmptyDirectories() {
    const importPath = document.getElementById('import-path').value;
    
    if (!importPath) {
        await showAlert('⚠️ ' + t('Veuillez d\'abord sélectionner un répertoire d\'import'));
        return;
    }

    if (!await showConfirm(t('Nettoyer les répertoires vides du répertoire d\'import ?\n\nLes répertoires _old_files et _doublons ne seront pas touchés.'), {okLabel: t('Nettoyer')})) {
        return;
    }

    try {
        const response = await fetch('/api/import/cleanup', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ path: importPath })
        });

        const data = await response.json();

        if (data.success) {
            if (data.cleaned_directories > 0) {
                await showAlert('🧹 ' + t('Nettoyage terminé !\n\n{cleaned_directories} répertoire(s) vide(s) supprimé(s)', {cleaned_directories: data.cleaned_directories}));
            } else {
                await showAlert('✅ ' + t('Aucun répertoire vide à nettoyer'));
            }
        } else {
            await showAlert('❌ ' + t('Erreur:') + ' ' + (data.error || t('Erreur inconnue')));
        }
    } catch (error) {
        await showAlert('❌ ' + t('Erreur de connexion:') + ' ' + error.message);
    }
}

function formatBytes(bytes) {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return Math.round(bytes / Math.pow(k, i) * 100) / 100 + ' ' + sizes[i];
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

// ===== AUTOMATIC IMPORT FUNCTIONS =====

async function loadAutoImportConfig() {
    try {
        const response = await fetch('/api/import/config');
        const config = await response.json();
        
        document.getElementById('auto-import-enabled').checked = config.auto_import_enabled;
        document.getElementById('auto-assign-enabled').checked = config.auto_assign_enabled;
        document.getElementById('auto-import-path').value = config.import_path || '';
        document.getElementById('auto-import-interval').value = config.auto_import_interval || 60;
        document.getElementById('auto-import-interval-unit').value = config.auto_import_interval_unit || t('minutes');
        document.getElementById('preferred-teams').value = (config.preferred_teams || []).join('\n');
        document.getElementById('upgrade-min-width').value = config.upgrade_min_width || '';
        document.getElementById('upgrade-preferred-team').checked = !!config.upgrade_preferred_team;
        
        showAutoImportStatus(t('Configuration chargée'), 'success');
    } catch (error) {
        console.error('Erreur lors du chargement de la configuration:', error);
        showAutoImportStatus(t('Erreur lors du chargement'), 'error');
    }
}

async function saveQualityConfig() {
    const status = document.getElementById('quality-status');
    status.textContent = '';
    try {
        const response = await fetch('/api/import/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                preferred_teams: document.getElementById('preferred-teams').value.split('\n'),
            })
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || t('Erreur lors de la sauvegarde'));
        }
        document.getElementById('preferred-teams').value = (result.config.preferred_teams || []).join('\n');
        status.textContent = t('Enregistré');
    } catch (error) {
        await showAlert('❌ ' + error.message);
    }
}

async function saveUpgradeConfig() {
    const status = document.getElementById('upgrade-status');
    status.textContent = '';
    try {
        const response = await fetch('/api/import/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                upgrade_min_width: parseInt(document.getElementById('upgrade-min-width').value) || 0,
                upgrade_preferred_team: document.getElementById('upgrade-preferred-team').checked,
            })
        });
        const result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || t('Erreur lors de la sauvegarde'));
        }
        status.textContent = t('Enregistré');
    } catch (error) {
        await showAlert('❌ ' + error.message);
    }
}

function releaseBadges(release) {
    if (!release) return '';
    let html = '';
    if (release.resolution) {
        const title = release.measured ? t('Résolution mesurée sur les premières images') : t('Résolution lue dans le nom du fichier');
        html += `<span class="badge" title="${title}">🖼 ${release.resolution} px${release.measured ? '' : ' ?'}</span>`;
    }
    if (release.team) html += `<span class="badge badge-accent" title="${t('Team')}">👥 ${escapeHtml(release.team)}</span>`;
    return html;
}

async function saveAutoImportConfig() {
    try {
        const config = {
            auto_import_enabled: document.getElementById('auto-import-enabled').checked,
            auto_assign_enabled: document.getElementById('auto-assign-enabled').checked,
            import_path: document.getElementById('auto-import-path').value,
            auto_import_interval: parseInt(document.getElementById('auto-import-interval').value),
            auto_import_interval_unit: document.getElementById('auto-import-interval-unit').value
        };
        
        const response = await fetch('/api/import/config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(config)
        });
        
        if (!response.ok) {
            throw new Error(t('Erreur lors de la sauvegarde'));
        }
        
        const result = await response.json();
        if (result.success) {
            showAutoImportStatus(
                t('Configuration sauvegardée avec succès') + 
                (config.auto_import_enabled ? '. Import automatique activé ✓' : ''),
                'success'
            );
        } else {
            showAutoImportStatus(t('Erreur:') + ' ' + result.error, 'error');
        }
    } catch (error) {
        console.error('Erreur lors de la sauvegarde:', error);
        showAutoImportStatus(t('Erreur lors de la sauvegarde'), 'error');
    }
}

async function testAutoImport() {
    try {
        const btn = document.getElementById('test-auto-import-btn');
        btn.disabled = true;
        btn.textContent = t('Import en cours…');
        
        const config = {
            auto_import_enabled: document.getElementById('auto-import-enabled').checked,
            auto_assign_enabled: document.getElementById('auto-assign-enabled').checked,
            import_path: document.getElementById('auto-import-path').value,
            auto_import_interval: parseInt(document.getElementById('auto-import-interval').value),
            auto_import_interval_unit: document.getElementById('auto-import-interval-unit').value
        };
        
        if (!config.import_path) {
            throw new Error(t('Veuillez spécifier un chemin d\'import'));
        }
        
        // Save the config
        let response = await fetch('/api/import/config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(config)
        });
        
        if (!response.ok) {
            throw new Error(t('Erreur lors de la sauvegarde de la configuration'));
        }
        
        // Use the path from the config to scan instead of the manual path
        document.getElementById('import-path').value = config.import_path;
        
        // Scan the folder (uses the existing function)
        showAutoImportStatus(t('Scan en cours...'), 'info');
        await scanImportDirectory();
        
        // Check whether files were found
        if (importFiles.length === 0) {
            showAutoImportStatus('✓ ' + t('Aucun fichier trouvé à importer'), 'success');
            return;
        }
        
        // Auto-assign the files (uses the existing function)
        if (config.auto_assign_enabled) {
            showAutoImportStatus(t('Auto-assignation en cours...'), 'info');
            await autoMatchAll();
        }
        
        // Check whether there are assigned files
        const assignedFiles = importFiles.filter(f => f.destination);
        if (assignedFiles.length === 0) {
            showAutoImportStatus(
                '⚠️ ' + t('Aucun fichier auto-assignable ({count} détecté(s), 0 assigné(s))', {count: importFiles.length}),
                'error'
            );
            return;
        }
        
        // Run the import (uses the existing function)
        showAutoImportStatus(t('Import en cours...'), 'info');
        await executeImport();
        
        showAutoImportStatus(
            '✅ ' + t('Import automatique terminé!'),
            'success'
        );
        
    } catch (error) {
        console.error('Erreur lors du test:', error);
        showAutoImportStatus(t('Erreur:') + ' ' + error.message, 'error');
    } finally {
        const btn = document.getElementById('test-auto-import-btn');
        btn.disabled = false;
        btn.textContent = t('Lancer l\'import maintenant');
    }
}

function showAutoImportStatus(message, type) {
    const statusDiv = document.getElementById('auto-import-status');
    statusDiv.textContent = message;
    statusDiv.style.display = 'block';
    statusDiv.className = 'alert ' + ({ success: 'alert-success', info: 'alert-info' }[type] || 'alert-danger');

    // Hide after 10 seconds, except the 'info' messages (temporary)
    if (type !== 'info') {
        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, 10000);
    }
}

window.onclick = function(event) {
    const modal = document.getElementById('select-destination-modal');
    if (event.target == modal) {
        closeDestinationModal();
    }
}

// ===== IMPORT HISTORY =====
async function loadImportHistory() {
    try {
        const container = document.getElementById('history-container');
        const loading = document.getElementById('history-loading');
        
        loading.style.display = 'block';
        container.style.display = 'none';
        
        const response = await fetch('/api/import/history?limit=50');
        const data = await response.json();
        
        if (data.success && data.history && data.history.length > 0) {
            displayImportHistory(data.history);
            container.style.display = 'block';
            loading.style.display = 'none';
        } else {
            document.getElementById('history-empty').style.display = 'block';
            document.getElementById('history-table-wrapper').style.display = 'none';
            container.style.display = 'block';
            loading.style.display = 'none';
        }
    } catch (error) {
        console.error('Erreur chargement historique:', error);
        document.getElementById('history-loading').innerHTML = `<p class="error-message">${t('Erreur : {message}', {message: escapeHtml(error.message)})}</p>`;
    }
}

const IMPORT_STATUS = {
    completed: ['badge-success', t('Terminé')],
    started: ['badge-warning', t('En cours')],
    undone: ['', t('Annulé')],
    partially_undone: ['badge-warning', t('Annulé en partie')],
    failed: ['badge-danger', t('Échoué')],
};

function importStatusBadge(status) {
    const [cls, label] = IMPORT_STATUS[status] || ['badge-accent', status];
    return `<span class="badge ${cls}">${escapeHtml(label)}</span>`;
}

function displayImportHistory(history) {
    const tbody = document.getElementById('history-body');
    tbody.innerHTML = '';

    document.getElementById('history-table-wrapper').style.display = 'block';
    document.getElementById('history-empty').style.display = 'none';

    history.forEach(operation => {
        const row = document.createElement('tr');
        row.className = 'clickable';
        row.title = t('Voir le détail de cet import');
        row.onclick = () => showHistoryDetails(operation.operation_id);

        const dateStr = new Date(operation.created_at).toLocaleString(uiLocale(), {
            year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit'
        });
        const opId = escapeHtml(operation.operation_id);
        row.innerHTML = `
            <td>${dateStr}</td>
            <td>${importStatusBadge(operation.status)}</td>
            <td class="num">${operation.files_imported || 0}</td>
            <td class="num">${operation.files_replaced || 0}</td>
            <td class="num">${operation.files_skipped || 0}</td>
            <td class="num${operation.files_failed > 0 ? ' text-danger' : ''}">${operation.files_failed || 0}</td>
            <td class="actions">
                ${['completed', 'partially_undone'].includes(operation.status) ? `
                    <button class="btn btn-danger-ghost btn-sm" onclick="event.stopPropagation(); undoImportOperation('${opId}');">${t('Annuler')}</button>
                ` : ''}
            </td>
        `;
        tbody.appendChild(row);
    });
}

async function showHistoryDetails(operationId) {
    try {
        const response = await fetch(`/api/import/history/${operationId}`);
        const data = await response.json();
        
        if (data.success && data.details) {
            const { operation, files } = data.details;
            
            const fileRows = (files || []).map(f => `
                <tr>
                    <td>
                        <div class="file-cell">${escapeHtml(f.filename)}</div>
                        <div class="path-cell">${escapeHtml(f.source_path || '-')} → ${escapeHtml(f.destination_path || '-')}</div>
                        ${f.message ? `<div class="${f.status === 'error' ? 'text-danger' : 'text-muted'}" style="font-size: 0.8rem">${escapeHtml(f.message)}</div>` : ''}
                    </td>
                    <td>${escapeHtml(f.series_title || '-')}</td>
                    <td><span class="badge badge-info">${escapeHtml(f.action || '-')}</span></td>
                    <td><span class="badge ${f.status === 'success' ? 'badge-success' : 'badge-danger'}">${escapeHtml(f.status || '-')}</span></td>
                </tr>`).join('');

            let detailsHtml = `
                <div class="history-details">
                    <button type="button" class="close-modal" onclick="this.parentElement.remove()" aria-label="${t('Fermer')}">×</button>
                    <h3>${t('Détails de l\'import')}</h3>
                    <dl class="meta-grid">
                        <div class="meta-item"><dt>${t('Date')}</dt><dd>${new Date(operation.created_at).toLocaleString(uiLocale())}</dd></div>
                        <div class="meta-item"><dt>${t('Statut')}</dt><dd>${importStatusBadge(operation.status)}</dd></div>
                        <div class="meta-item"><dt>${t('Importés')}</dt><dd>${operation.files_imported}</dd></div>
                        <div class="meta-item"><dt>${t('Remplacés')}</dt><dd>${operation.files_replaced}</dd></div>
                        <div class="meta-item"><dt>${t('Ignorés')}</dt><dd>${operation.files_skipped}</dd></div>
                        <div class="meta-item"><dt>${t('Erreurs')}</dt><dd>${operation.files_failed}</dd></div>
                        <div class="meta-item wide"><dt>${t('Dossier')}</dt><dd class="mono">${escapeHtml(operation.import_path)}</dd></div>
                    </dl>
                    ${fileRows ? `
                        <table class="table" style="margin-top: 16px">
                            <thead><tr><th>${t('Fichier')}</th><th>${t('Série')}</th><th>${t('Action')}</th><th>${t('Statut')}</th></tr></thead>
                            <tbody>${fileRows}</tbody>
                        </table>
                    ` : '<p class="text-faint" style="margin-top: 12px">' + t('Aucun fichier enregistré') + '</p>'}
                </div>
            `;

            // Insert after the history table or at the start of the container
            let detailsDiv = document.getElementById('history-details');
            if (!detailsDiv) {
                detailsDiv = document.createElement('div');
                detailsDiv.id = 'history-details';
                document.getElementById('history-container').appendChild(detailsDiv);
            }
            
            detailsDiv.innerHTML = detailsHtml;
            
            // Scroll to the details
            detailsDiv.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } else {
            await showAlert(t('Erreur: Impossible de charger les détails'));
        }
    } catch (error) {
        console.error('Erreur:', error);
        await showAlert(t('Erreur:') + ' ' + error.message);
    }
}

async function undoImportOperation(operationId) {
    if (!await showConfirm(t('Êtes-vous sûr de vouloir annuler cette opération d\'import ?\n\nLes fichiers retourneront dans le répertoire d\'import et les fichiers remplacés seront remis dans la bibliothèque.'), {danger: true, okLabel: t('Annuler l\'import'), cancelLabel: t('Fermer')})) {
        return;
    }
    
    try {
        const response = await fetch(`/api/import/history/${operationId}/undo`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        const data = await response.json();
        
        if (data.success) {
            const details = (data.errors && data.errors.length) ? `\n\n${data.errors.join('\n')}` : '';
            await showAlert(`✅ ${data.message}${details}`);
            loadImportHistory(); // Reload the history
        } else {
            await showAlert('❌ ' + t('Erreur: {error}', {error: data.error}));
        }
    } catch (error) {
        console.error('Erreur:', error);
        await showAlert(t('Erreur:') + ' ' + error.message);
    }
}

window.addEventListener('load', function() {
    loadAllLibraries();
    loadImportPath();
    loadAutoImportConfig();
    loadImportHistory();
});