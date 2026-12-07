
let passwordVisible = false;

// ===== AMULE =====
async function loadSettings() {
    try {
        const response = await fetch('/api/emule/config');
        const config = await response.json();
        
        document.getElementById('emuleEnabled').checked = config.enabled;
        document.getElementById('emuleType').value = config.type || 'amule';
        document.getElementById('emuleHost').value = config.host;
        document.getElementById('emuleEcPort').value = config.ec_port;
        
        if (config.password && config.password !== '****') {
            document.getElementById('emulePassword').value = config.password;
        }
    } catch (error) {
        showMessage('settingsMessage', '❌ Erreur lors du chargement de la configuration', 'error');
    }
}

async function saveSettings() {
    const config = {
        enabled: document.getElementById('emuleEnabled').checked,
        type: document.getElementById('emuleType').value,
        host: document.getElementById('emuleHost').value,
        ec_port: parseInt(document.getElementById('emuleEcPort').value),
        password: document.getElementById('emulePassword').value
    };

    if (config.enabled && !config.password) {
        showMessage('settingsMessage', '⚠️ Veuillez entrer un mot de passe EC', 'warning');
        return;
    }

    try {
        const response = await fetch('/api/emule/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(config)
        });
        const data = await response.json();
        
        if (data.success) {
            showMessage('settingsMessage', '✅ Configuration enregistrée avec succès !', 'success');
        } else {
            showMessage('settingsMessage', '❌ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('settingsMessage', '❌ Erreur de connexion: ' + error.message, 'error');
    }
}

async function testConnection() {
    showMessage('settingsMessage', '⏳ Test de connexion en cours...', 'info');
    try {
        const response = await fetch('/api/emule/test');
        const data = await response.json();
        if (data.success) {
            showMessage('settingsMessage', '✅ Connexion réussie à aMule/eMule !', 'success');
        } else {
            showMessage('settingsMessage', '❌ Échec de la connexion: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('settingsMessage', '❌ Erreur: ' + error.message, 'error');
    }
}

function resetSettings() {
    if (!confirm('Voulez-vous réinitialiser la configuration aMule/eMule ?')) return;
    document.getElementById('emuleEnabled').checked = false;
    document.getElementById('emuleType').value = 'amule';
    document.getElementById('emuleHost').value = '127.0.0.1';
    document.getElementById('emuleEcPort').value = '4712';
    document.getElementById('emulePassword').value = '';
    showMessage('settingsMessage', '🔄 Configuration réinitialisée', 'info');
}

function togglePassword() {
    const passwordInput = document.getElementById('emulePassword');
    const toggleButton = passwordInput.closest('.password-input-group').querySelector('.btn-toggle-password');
    passwordVisible = !passwordVisible;
    passwordInput.type = passwordVisible ? 'text' : 'password';
    toggleButton.textContent = passwordVisible ? '🙈 Masquer' : '👁️ Afficher';
}

// ===== PROWLARR =====
let prowlarrPasswordVisible = false;

async function loadProwlarrSettings() {
    try {
        const response = await fetch('/api/prowlarr/config');
        const config = await response.json();
        
        document.getElementById('prowlarrEnabled').checked = config.enabled;
        document.getElementById('prowlarrUrl').value = config.url || '';
        document.getElementById('prowlarrPort').value = config.port || 9696;
        
        if (config.api_key && config.api_key !== '****') {
            document.getElementById('prowlarrApiKey').value = config.api_key;
        }
    } catch (error) {
        showMessage('prowlarrMessage', '❌ Erreur lors du chargement de la configuration Prowlarr', 'error');
    }
}

async function saveProwlarrSettings() {
    const config = {
        enabled: document.getElementById('prowlarrEnabled').checked,
        url: document.getElementById('prowlarrUrl').value.trim(),
        port: parseInt(document.getElementById('prowlarrPort').value),
        api_key: document.getElementById('prowlarrApiKey').value
    };

    if (config.enabled && !config.url) {
        showMessage('prowlarrMessage', '⚠️ Veuillez entrer l\'URL du serveur Prowlarr', 'warning');
        return;
    }

    if (config.enabled && !config.api_key) {
        showMessage('prowlarrMessage', '⚠️ Veuillez entrer la clé API Prowlarr', 'warning');
        return;
    }

    try {
        const response = await fetch('/api/prowlarr/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(config)
        });
        const data = await response.json();
        
        if (data.success) {
            showMessage('prowlarrMessage', '✅ Configuration Prowlarr enregistrée avec succès !', 'success');
        } else {
            showMessage('prowlarrMessage', '❌ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('prowlarrMessage', '❌ Erreur de connexion: ' + error.message, 'error');
    }
}

async function testProwlarrConnection() {
    showMessage('prowlarrMessage', '⏳ Test de connexion en cours...', 'info');
    try {
        const response = await fetch('/api/prowlarr/test');
        const data = await response.json();
        if (data.success) {
            showMessage('prowlarrMessage', '✅ Connexion réussie à Prowlarr !', 'success');
        } else {
            showMessage('prowlarrMessage', '❌ Échec de la connexion: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('prowlarrMessage', '❌ Erreur: ' + error.message, 'error');
    }
}

function resetProwlarrSettings() {
    if (!confirm('Voulez-vous réinitialiser la configuration Prowlarr ?')) return;
    document.getElementById('prowlarrEnabled').checked = false;
    document.getElementById('prowlarrUrl').value = '';
    document.getElementById('prowlarrPort').value = '9696';
    document.getElementById('prowlarrApiKey').value = '';
    showMessage('prowlarrMessage', '🔄 Configuration réinitialisée', 'info');
}

function toggleProwlarrPassword() {
    const input = document.getElementById('prowlarrApiKey');
    const btn = input.closest('.password-input-group').querySelector('.btn-toggle-password');
    prowlarrPasswordVisible = !prowlarrPasswordVisible;
    input.type = prowlarrPasswordVisible ? 'text' : 'password';
    btn.textContent = prowlarrPasswordVisible ? '🙈 Masquer' : '👁️ Afficher';
}

// ===== PROWLARR INDEXERS =====
async function loadProwlarrIndexers() {
    showMessage('indexersMessage', '⏳ Récupération des indexeurs en cours...', 'info');
    try {
        const response = await fetch('/api/prowlarr/indexers');
        const data = await response.json();
        
        if (!data.success) {
            // Afficher le message d'erreur de manière lisible
            let errorMsg = data.error || 'Erreur inconnue';
            if (errorMsg.includes('URLs essayées')) {
                // Le message contient des infos de debug, l'afficher complètement
                showMessage('indexersMessage', '❌ ' + errorMsg, 'error');
            } else {
                showMessage('indexersMessage', '❌ Erreur: ' + errorMsg, 'error');
            }
            return;
        }
        
        if (!data.indexers || data.indexers.length === 0) {
            showMessage('indexersMessage', '⚠️ Aucun indexeur trouvé dans Prowlarr', 'warning');
        }
        
        displayIndexers(data.indexers || []);
        showMessage('indexersMessage', '✅ Indexeurs chargés avec succès !', 'success');
    } catch (error) {
        showMessage('indexersMessage', '❌ Erreur de connexion: ' + error.message, 'error');
    }
}

function displayIndexers(indexers) {
    const list = document.getElementById('indexersList');
    
    if (indexers.length === 0) {
        list.innerHTML = '<p style="color: #999;">Aucun indexeur trouvé</p>';
        return;
    }
    
    let html = '';
    indexers.forEach(indexer => {
        let categoriesHtml = '';
        
        if (indexer.categories && indexer.categories.length > 0) {
            categoriesHtml = '<div style="margin-top: 12px; padding-top: 12px; border-top: 1px solid #e0e0e0;">';
            categoriesHtml += '<strong style="display: block; margin-bottom: 8px; font-size: 0.9em;">Catégories:</strong>';
            categoriesHtml += '<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 8px;">';
            
            indexer.categories.forEach(category => {
                const isSubcategory = category.name.startsWith('  ↳');
                categoriesHtml += `
                    <label style="display: flex; align-items: center; gap: 8px; cursor: pointer; font-size: 0.85em; padding: ${isSubcategory ? '2px 0 2px 10px' : '0'};">
                        <input type="checkbox" class="category-checkbox" data-indexer-id="${indexer.id}" data-category-id="${category.id}" ${category.selected ? 'checked' : ''}>
                        <span>${escapeHtml(category.name)}</span>
                    </label>
                `;
            });
            
            categoriesHtml += '</div></div>';
        } else {
            categoriesHtml = '<div style="margin-top: 10px; padding: 10px; background: #f9f9f9; border-radius: 3px; border-left: 3px solid #ffc107; font-size: 0.85em; color: #666;">⚠️ Pas de catégories trouvées pour cet indexeur</div>';
        }
        
        html += `
            <div style="padding: 15px; border: 1px solid #e0e0e0; border-radius: 5px; margin-bottom: 15px; background: #fafafa;">
                <div style="display: flex; align-items: center; gap: 15px; margin-bottom: 8px;">
                    <input type="checkbox" id="indexer-${indexer.id}" class="indexer-checkbox" value="${indexer.id}" ${indexer.selected ? 'checked' : ''}>
                    <div style="flex: 1;">
                        <label for="indexer-${indexer.id}" style="cursor: pointer; margin: 0;">
                            <strong>${escapeHtml(indexer.name)}</strong>
                            <span style="color: #999; font-size: 0.9em; margin-left: 10px;">(ID: ${indexer.id})</span>
                        </label>
                        ${indexer.language ? `<div style="font-size: 0.85em; color: #666;">🌐 ${escapeHtml(indexer.language)}</div>` : ''}
                    </div>
                </div>
                ${categoriesHtml}
            </div>
        `;
    });
    
    list.innerHTML = html;
}

async function saveProwlarrIndexers() {
    const selected = [];
    const selectedCategories = {};
    
    // Récupérer les indexeurs sélectionnés
    document.querySelectorAll('.indexer-checkbox:checked').forEach(checkbox => {
        selected.push(parseInt(checkbox.value));
        selectedCategories[checkbox.value.toString()] = [];
    });
    
    // Récupérer les catégories sélectionnées pour chaque indexeur
    document.querySelectorAll('.category-checkbox:checked').forEach(checkbox => {
        const indexerId = checkbox.getAttribute('data-indexer-id');
        const categoryId = parseInt(checkbox.getAttribute('data-category-id'));
        
        if (selectedCategories[indexerId]) {
            if (!Array.isArray(selectedCategories[indexerId])) {
                selectedCategories[indexerId] = [];
            }
            selectedCategories[indexerId].push(categoryId);
        }
    });
    
    try {
        const response = await fetch('/api/prowlarr/indexers', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ 
                selected_indexers: selected,
                selected_categories: selectedCategories
            })
        });
        const data = await response.json();
        
        if (data.success) {
            showMessage('indexersMessage', '✅ Indexeurs et catégories enregistrés !', 'success');
        } else {
            showMessage('indexersMessage', '❌ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('indexersMessage', '❌ Erreur de connexion: ' + error.message, 'error');
    }
}


// ===== TABS =====
function switchTab(tabName) {
    // Supprimer les classes active de tous les boutons et contenus
    document.querySelectorAll('.tab-button').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));
    
    // Ajouter la classe active au bouton cliqué en utilisant data-tab
    const activeBtn = document.querySelector(`.tab-button[data-tab="${tabName}"]`);
    if (activeBtn) {
        activeBtn.classList.add('active');
    }
    
    // Afficher le contenu de l'onglet
    const tabElement = document.getElementById('tab-' + tabName);
    if (tabElement) {
        tabElement.classList.add('active');
        // Mettre à jour l'URL avec le hash
        window.history.replaceState(null, null, '#' + tabName);
    }
    
    // Charger les données spécifiques à chaque onglet
    if (tabName === 'amule') {
        loadSettings();
    } else if (tabName === 'prowlarr') {
        loadProwlarrSettings();
    } else if (tabName === 'qbittorrent') {
        loadQbittorrentSettings();
    } else if (tabName === 'badges') {
        initBadgeColorPickers();
    } else if (tabName === 'monitoring') {
        loadMonitoringConfig();
    }
}

// ===== BADGES =====
function initBadgeColorPickers() {
    // Charger les couleurs sauvegardées ou utiliser les défauts
    const savedColors = JSON.parse(localStorage.getItem('badgeColors')) || {
        complete: '#10b981',
        ongoing: '#ef4444',
        incomplete: '#f59e0b',
        missing: '#3b82f6'
    };
    
    // Appliquer les couleurs aux pickers
    document.getElementById('badgeColorComplete').value = savedColors.complete;
    document.getElementById('badgeColorOngoing').value = savedColors.ongoing;
    document.getElementById('badgeColorIncomplete').value = savedColors.incomplete;
    document.getElementById('badgeColorMissing').value = savedColors.missing;
    
    // Initialiser les textes
    const badges = ['Complete', 'Ongoing', 'Incomplete', 'Missing'];
    
    badges.forEach(badge => {
        const colorInput = document.getElementById(`badgeColor${badge}`);
        const textInput = document.getElementById(`badgeColor${badge}Text`);
        
        if (colorInput && textInput) {
            // Initialiser le texte avec la couleur
            textInput.value = colorInput.value;
            
            // Mettre à jour le texte quand la couleur change
            colorInput.addEventListener('input', () => {
                textInput.value = colorInput.value;
            });
        }
    });
}

function saveBadgeColors() {
    const colors = {
        complete: document.getElementById('badgeColorComplete')?.value || '#10b981',
        ongoing: document.getElementById('badgeColorOngoing')?.value || '#ef4444',
        incomplete: document.getElementById('badgeColorIncomplete')?.value || '#f59e0b',
        missing: document.getElementById('badgeColorMissing')?.value || '#3b82f6'
    };
    
    // Sauvegarder dans le localStorage
    localStorage.setItem('badgeColors', JSON.stringify(colors));
    
    // Afficher un message de confirmation
    try {
        if (document.getElementById('settingsMessage')) {
            showMessage('settingsMessage', '✅ Couleurs des badges sauvegardées !', 'success');
        } else {
            alert('✅ Couleurs des badges sauvegardées !');
        }
    } catch (e) {
        alert('✅ Couleurs des badges sauvegardées !');
    }
    
    // Rafraîchir la page pour appliquer les changements
    setTimeout(() => {
        window.location.reload();
    }, 1000);
}

function resetBadgeColors() {
    if (!confirm('Êtes-vous sûr de vouloir réinitialiser les couleurs aux valeurs par défaut ?')) {
        return;
    }
    
    const defaultColors = {
        complete: '#10b981',
        ongoing: '#ef4444',
        incomplete: '#f59e0b',
        missing: '#3b82f6'
    };
    
    document.getElementById('badgeColorComplete').value = defaultColors.complete;
    document.getElementById('badgeColorOngoing').value = defaultColors.ongoing;
    document.getElementById('badgeColorIncomplete').value = defaultColors.incomplete;
    document.getElementById('badgeColorMissing').value = defaultColors.missing;
    
    // Mettre à jour les textes
    document.getElementById('badgeColorCompleteText').value = defaultColors.complete;
    document.getElementById('badgeColorOngoingText').value = defaultColors.ongoing;
    document.getElementById('badgeColorIncompleteText').value = defaultColors.incomplete;
    document.getElementById('badgeColorMissingText').value = defaultColors.missing;
    
    // Sauvegarder
    saveBadgeColors();
}

// ===== QBITTORRENT =====
let qbittorrentPasswordVisible = false;

async function loadQbittorrentSettings() {
    try {
        const response = await fetch('/api/qbittorrent/config');
        const config = await response.json();
        
        document.getElementById('qbittorrentEnabled').checked = config.enabled;
        document.getElementById('qbittorrentUrl').value = config.url || '';
        document.getElementById('qbittorrentPort').value = config.port || 8080;
        document.getElementById('qbittorrentUsername').value = config.username || '';
        
        // Charger le mot de passe déchiffré
        if (config.password) {
            document.getElementById('qbittorrentPassword').value = config.password;
        }
        
        // Charger les catégories disponibles D'ABORD
        await loadQbittorrentCategories();
        
        // PUIS mettre la catégorie sauvegardée après que les options soient chargées
        if (config.default_category) {
            document.getElementById('qbittorrentDefaultCategory').value = config.default_category;
        }
    } catch (error) {
        showMessage('qbittorrentMessage', '❌ Erreur lors du chargement de la configuration', 'error');
    }
}

async function loadQbittorrentCategories() {
    try {
        const response = await fetch('/api/qbittorrent/categories_and_tags');
        const data = await response.json();
        
        if (data.success && data.categories.length > 0) {
            const select = document.getElementById('qbittorrentDefaultCategory');
            const currentValue = select.value;
            
            // Ajouter les catégories
            const optionsHtml = data.categories
                .map(cat => {
                    const safe = String(cat).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
                    return `<option value="${safe}">${safe}</option>`;
                })
                .join('');
            
            select.innerHTML = `<option value="">-- Aucune catégorie --</option>` + optionsHtml;
            select.value = currentValue;
        }
    } catch (error) {
        console.warn('Erreur lors du chargement des catégories:', error);
    }
}

async function saveQbittorrentSettings() {
    const config = {
        enabled: document.getElementById('qbittorrentEnabled').checked,
        url: document.getElementById('qbittorrentUrl').value.trim(),
        port: parseInt(document.getElementById('qbittorrentPort').value),
        username: document.getElementById('qbittorrentUsername').value.trim(),
        password: document.getElementById('qbittorrentPassword').value,
        default_category: document.getElementById('qbittorrentDefaultCategory').value.trim()
    };

    try {
        const response = await fetch('/api/qbittorrent/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(config)
        });
        const data = await response.json();
        
        if (data.success) {
            showMessage('qbittorrentMessage', '✅ Configuration qBittorrent enregistrée !', 'success');
        } else {
            showMessage('qbittorrentMessage', '❌ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('qbittorrentMessage', '❌ Erreur de connexion: ' + error.message, 'error');
    }
}

async function testQbittorrentConnection() {
    showMessage('qbittorrentMessage', '⏳ Test de connexion en cours...', 'info');
    
    // Préparer la configuration du formulaire
    const config = {
        enabled: true,  // Forcer enabled à true pour le test
        url: document.getElementById('qbittorrentUrl').value.trim(),
        port: parseInt(document.getElementById('qbittorrentPort').value),
        username: document.getElementById('qbittorrentUsername').value.trim(),
        password_decrypted: document.getElementById('qbittorrentPassword').value  // Texte clair du formulaire
    };
    
    // Vérifier que l'URL est remplie
    if (!config.url) {
        showMessage('qbittorrentMessage', '❌ Veuillez entrer une URL', 'error');
        return;
    }
    
    try {
        const response = await fetch('/api/qbittorrent/test', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(config)
        });
        const data = await response.json();
        if (data.success) {
            showMessage('qbittorrentMessage', '✅ ' + data.message, 'success');
            // Charger les catégories disponibles après un test réussi
            setTimeout(() => loadQbittorrentCategories(), 500);
        } else {
            showMessage('qbittorrentMessage', '❌ Échec: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('qbittorrentMessage', '❌ Erreur: ' + error.message, 'error');
    }
}

function resetQbittorrentSettings() {
    if (!confirm('Voulez-vous réinitialiser la configuration qBittorrent ?')) return;
    document.getElementById('qbittorrentEnabled').checked = false;
    document.getElementById('qbittorrentUrl').value = 'http://localhost';
    document.getElementById('qbittorrentPort').value = '8080';
    document.getElementById('qbittorrentUsername').value = '';
    document.getElementById('qbittorrentPassword').value = '';
    showMessage('qbittorrentMessage', '🔄 Configuration réinitialisée', 'info');
}

function toggleQbittorrentPassword() {
    const passwordInput = document.getElementById('qbittorrentPassword');
    const toggleButton = passwordInput.closest('.password-input-group').querySelector('.btn-toggle-password');
    qbittorrentPasswordVisible = !qbittorrentPasswordVisible;
    passwordInput.type = qbittorrentPasswordVisible ? 'text' : 'password';
    toggleButton.textContent = qbittorrentPasswordVisible ? '🙈 Masquer' : '👁️ Afficher';
}

// ===== MESSAGES =====
function showMessage(elementId, text, type) {
    try {
        const msg = document.getElementById(elementId);
        if (msg) {
            msg.textContent = text;
            msg.className = 'message ' + type;
            msg.style.display = 'block';
            setTimeout(() => { msg.style.display = 'none'; }, 6000);
        }
    } catch (error) {
        console.error('Erreur showMessage:', error);
    }
}

// ===== INIT =====
window.addEventListener('load', () => {
    // Vérifier si une tab est spécifiée dans l'URL (ex: #monitoring)
    if (window.location.hash) {
        const tabName = window.location.hash.substring(1); // Enlever le '#'
        console.log('Hash détecté au load:', tabName);
        switchTab(tabName);
        console.log('switchTab exécuté pour:', tabName);
    } else {
        console.log('Pas de hash dans l\'URL');
    }
    
    try {
        loadSettings();
    } catch (e) {
        console.error('Erreur loadSettings:', e);
    }
});

// Gérer les changements de hash (navigation sans rechargement)
window.addEventListener('hashchange', () => {
    if (window.location.hash) {
        const tabName = window.location.hash.substring(1);
        console.log('Hash changé vers:', tabName);
        switchTab(tabName);
    }
});

// ===== SURVEILLANCE =====

async function loadMonitoringConfig() {
    try {
        const response = await fetch('/api/missing-monitor/config');
        const config = await response.json();
        
        // Configuration des volumes manquants
        const missingConfig = config.monitor_missing_volumes || {};
        
        const settingsMonitorMissing = document.getElementById('settingsMonitorMissing');
        const settingsMissingSearch = document.getElementById('settingsMissingSearch');
        const settingsMissingAutoDownload = document.getElementById('settingsMissingAutoDownload');
        const settingsMissingProwlarr = document.getElementById('settingsMissingProwlarr');
        const missingCheckInterval = document.getElementById('missingCheckInterval');
        const missingCheckUnit = document.getElementById('missingCheckUnit');
        
        if (settingsMonitorMissing) settingsMonitorMissing.checked = missingConfig.enabled !== false;
        if (settingsMissingSearch) settingsMissingSearch.checked = missingConfig.search_enabled !== false;
        if (settingsMissingAutoDownload) settingsMissingAutoDownload.checked = missingConfig.auto_download_enabled || false;
        
        // Charger les fréquences pour les volumes manquants
        if (missingCheckInterval) missingCheckInterval.value = missingConfig.check_interval || 12;
        if (missingCheckUnit) missingCheckUnit.value = missingConfig.check_interval_unit || 'hours';
        
        // Charger les sources de recherche
        const missingSources = missingConfig.search_sources || ['prowlarr'];
        if (settingsMissingProwlarr) settingsMissingProwlarr.checked = missingSources.includes('prowlarr');
        
        // Configuration des nouveaux volumes
        const newConfig = config.monitor_new_volumes || {};
        
        const settingsMonitorNew = document.getElementById('settingsMonitorNew');
        const settingsNewSearch = document.getElementById('settingsNewSearch');
        const settingsNewAutoDownload = document.getElementById('settingsNewAutoDownload');
        const settingsMangaBakaCheck = document.getElementById('settingsMangaBakaCheck');
        const settingsNewProwlarr = document.getElementById('settingsNewProwlarr');
        const newVolumesSettings = document.getElementById('newVolumesSettings');
        const newCheckInterval = document.getElementById('newCheckInterval');
        const newCheckUnit = document.getElementById('newCheckUnit');
        
        if (settingsMonitorNew) settingsMonitorNew.checked = newConfig.enabled || false;
        if (settingsNewSearch) settingsNewSearch.checked = newConfig.search_enabled !== false;
        if (settingsNewAutoDownload) settingsNewAutoDownload.checked = newConfig.auto_download_enabled || false;
        if (settingsMangaBakaCheck) settingsMangaBakaCheck.checked = newConfig.check_mangabaka_updates !== false;
        
        // Charger les fréquences pour les nouveaux volumes
        if (newCheckInterval) newCheckInterval.value = newConfig.check_interval || 6;
        if (newCheckUnit) newCheckUnit.value = newConfig.check_interval_unit || 'hours';
        
        // Charger les sources de recherche
        const newSources = newConfig.search_sources || ['prowlarr'];
        if (settingsNewProwlarr) settingsNewProwlarr.checked = newSources.includes('prowlarr');
        
        // Ajouter les événements pour afficher/masquer les sections
        if (settingsMonitorNew) {
            settingsMonitorNew.addEventListener('change', function() {
                if (newVolumesSettings) {
                    newVolumesSettings.style.display = this.checked ? 'block' : 'none';
                }
            });
        }

        // Initialiser l'affichage
        if (newVolumesSettings && settingsMonitorNew) {
            newVolumesSettings.style.display = settingsMonitorNew.checked ? 'block' : 'none';
        }
        
        // Calculer et afficher la prochaine vérification
        updateNextMissingCheck();
        updateNextNewCheck();
    } catch (error) {
        console.error('Erreur chargement config surveillance:', error);
    }
}

async function saveMonitoringConfig() {
    try {
        // Vérifier que tous les éléments existent avant d'accéder à leurs valeurs
        const settingsMonitorMissing = document.getElementById('settingsMonitorMissing');
        const settingsMissingSearch = document.getElementById('settingsMissingSearch');
        const settingsMissingAutoDownload = document.getElementById('settingsMissingAutoDownload');
        const settingsMissingProwlarr = document.getElementById('settingsMissingProwlarr');
        const missingCheckInterval = document.getElementById('missingCheckInterval');
        const missingCheckUnit = document.getElementById('missingCheckUnit');
        
        const settingsMonitorNew = document.getElementById('settingsMonitorNew');
        const settingsNewSearch = document.getElementById('settingsNewSearch');
        const settingsNewAutoDownload = document.getElementById('settingsNewAutoDownload');
        const settingsMangaBakaCheck = document.getElementById('settingsMangaBakaCheck');
        const settingsNewProwlarr = document.getElementById('settingsNewProwlarr');
        const newCheckInterval = document.getElementById('newCheckInterval');
        const newCheckUnit = document.getElementById('newCheckUnit');
        
        if (!settingsMonitorMissing || !settingsMissingSearch || !settingsMissingAutoDownload) {
            console.error('Éléments manquants pour la section volumes manquants');
            return;
        }
        
        if (!settingsMonitorNew || !settingsNewSearch || !settingsNewAutoDownload || !settingsMangaBakaCheck) {
            console.error('Éléments manquants pour la section nouveaux volumes');
            return;
        }
        
        // Sources de recherche (seul Prowlarr est disponible)
        const missingSources = settingsMissingProwlarr && settingsMissingProwlarr.checked ? ['prowlarr'] : [];
        const newSources = settingsNewProwlarr && settingsNewProwlarr.checked ? ['prowlarr'] : [];
        
        // Récupérer les fréquences
        const missingInterval = parseInt(missingCheckInterval?.value || 12) || 12;
        const missingUnit = missingCheckUnit?.value || 'hours';
        const newInterval = parseInt(newCheckInterval?.value || 6) || 6;
        const newUnit = newCheckUnit?.value || 'hours';
        
        const config = {
            monitor_missing_volumes: {
                enabled: settingsMonitorMissing.checked,
                search_enabled: settingsMissingSearch.checked,
                auto_download_enabled: settingsMissingAutoDownload.checked,
                search_sources: missingSources,
                check_interval: missingInterval,
                check_interval_unit: missingUnit
            },
            monitor_new_volumes: {
                enabled: settingsMonitorNew.checked,
                search_enabled: settingsNewSearch.checked,
                auto_download_enabled: settingsNewAutoDownload.checked,
                check_mangabaka_updates: settingsMangaBakaCheck.checked,
                search_sources: newSources,
                check_interval: newInterval,
                check_interval_unit: newUnit
            }
        };

        const response = await fetch('/api/missing-monitor/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(config)
        });

        const data = await response.json();

        if (data.success) {
            showSettingsMessage('monitoringMessage', '✅ Configuration de surveillance sauvegardée avec succès !', 'success');
        } else {
            showSettingsMessage('monitoringMessage', '❌ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur sauvegarde config surveillance:', error);
        showSettingsMessage('monitoringMessage', '❌ Erreur de connexion', 'error');
    }
}

function showSettingsMessage(elementId, message, type) {
    const element = document.getElementById(elementId);
    if (element) {
        element.className = 'message ' + type;
        element.textContent = message;
        element.style.display = 'block';
        
        // Masquer après 5 secondes
        if (type === 'success') {
            setTimeout(() => {
                element.style.display = 'none';
            }, 5000);
        }
    }
}

function updateNextMissingCheck() {
    const interval = parseInt(document.getElementById('missingCheckInterval')?.value || 12) || 12;
    const unit = document.getElementById('missingCheckUnit')?.value || 'hours';
    
    const nextDate = new Date();
    if (unit === 'hours') {
        nextDate.setHours(nextDate.getHours() + interval);
    } else if (unit === 'days') {
        nextDate.setDate(nextDate.getDate() + interval);
    }
    
    const displayText = formatNextCheck(nextDate);
    const elem = document.getElementById('nextMissingCheck');
    if (elem) {
        elem.textContent = displayText;
    }
}

function updateNextNewCheck() {
    const interval = parseInt(document.getElementById('newCheckInterval')?.value || 6) || 6;
    const unit = document.getElementById('newCheckUnit')?.value || 'hours';
    
    const nextDate = new Date();
    if (unit === 'hours') {
        nextDate.setHours(nextDate.getHours() + interval);
    } else if (unit === 'days') {
        nextDate.setDate(nextDate.getDate() + interval);
    }
    
    const displayText = formatNextCheck(nextDate);
    const elem = document.getElementById('nextNewCheck');
    if (elem) {
        elem.textContent = displayText;
    }
}

function formatNextCheck(date) {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    
    const checkDate = new Date(date);
    checkDate.setHours(0, 0, 0, 0);
    
    const diffTime = checkDate - today;
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    
    const dayOptions = { weekday: 'long', month: 'long', day: 'numeric' };
    const timeOptions = { hour: '2-digit', minute: '2-digit' };
    
    const dayName = date.toLocaleDateString('fr-FR', dayOptions);
    const timeName = date.toLocaleTimeString('fr-FR', timeOptions);
    
    let prefix = '';
    if (diffDays === 0) {
        prefix = 'Aujourd\'hui';
    } else if (diffDays === 1) {
        prefix = 'Demain';
    } else if (diffDays > 1 && diffDays <= 7) {
        prefix = `Dans ${diffDays} jours`;
    } else {
        return `Prochaine vérification: ${dayName} à ${timeName}`;
    }
    
    return `Prochaine vérification: ${prefix} à ${timeName}`;
}


function escapeHtml(text) {
    return String(text ?? '').replace(/[&<>"']/g, c => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
