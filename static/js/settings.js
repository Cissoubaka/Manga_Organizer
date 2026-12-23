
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
        showSettingsMessage('settingsMessage', t('Erreur lors du chargement de la configuration'), 'error');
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
        showSettingsMessage('settingsMessage', t('Veuillez entrer un mot de passe EC'), 'warning');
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
            showSettingsMessage('settingsMessage', t('Configuration enregistrée avec succès !'), 'success');
        } else {
            showSettingsMessage('settingsMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('settingsMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function testConnection() {
    showSettingsMessage('settingsMessage', t('Test de connexion en cours...'), 'info');
    try {
        const response = await fetch('/api/emule/test');
        const data = await response.json();
        if (data.success) {
            showSettingsMessage('settingsMessage', t('Connexion réussie à aMule/eMule !'), 'success');
        } else {
            showSettingsMessage('settingsMessage', t('Échec de la connexion:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('settingsMessage', t('Erreur:') + ' ' + error.message, 'error');
    }
}

async function resetSettings() {
    if (!await showConfirm(t('Voulez-vous réinitialiser la configuration aMule/eMule ?'), {danger: true, okLabel: t('Réinitialiser')})) return;
    document.getElementById('emuleEnabled').checked = false;
    document.getElementById('emuleType').value = 'amule';
    document.getElementById('emuleHost').value = '127.0.0.1';
    document.getElementById('emuleEcPort').value = '4712';
    document.getElementById('emulePassword').value = '';
    showSettingsMessage('settingsMessage', t('Configuration réinitialisée'), 'info');
}

function togglePassword() {
    const passwordInput = document.getElementById('emulePassword');
    const toggleButton = passwordInput.closest('.password-input-group').querySelector('.btn-toggle-password');
    passwordVisible = !passwordVisible;
    passwordInput.type = passwordVisible ? 'text' : 'password';
    toggleButton.textContent = passwordVisible ? t('Masquer') : t('Afficher');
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
        showSettingsMessage('prowlarrMessage', t('Erreur lors du chargement de la configuration Prowlarr'), 'error');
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
        showSettingsMessage('prowlarrMessage', t('Veuillez entrer l\'URL du serveur Prowlarr'), 'warning');
        return;
    }

    if (config.enabled && !config.api_key) {
        showSettingsMessage('prowlarrMessage', t('Veuillez entrer la clé API Prowlarr'), 'warning');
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
            showSettingsMessage('prowlarrMessage', t('Configuration Prowlarr enregistrée avec succès !'), 'success');
        } else {
            showSettingsMessage('prowlarrMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('prowlarrMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function testProwlarrConnection() {
    showSettingsMessage('prowlarrMessage', t('Test de connexion en cours...'), 'info');
    try {
        const response = await fetch('/api/prowlarr/test');
        const data = await response.json();
        if (data.success) {
            showSettingsMessage('prowlarrMessage', t('Connexion réussie à Prowlarr !'), 'success');
        } else {
            showSettingsMessage('prowlarrMessage', t('Échec de la connexion:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('prowlarrMessage', t('Erreur:') + ' ' + error.message, 'error');
    }
}

async function resetProwlarrSettings() {
    if (!await showConfirm(t('Voulez-vous réinitialiser la configuration Prowlarr ?'), {danger: true, okLabel: t('Réinitialiser')})) return;
    document.getElementById('prowlarrEnabled').checked = false;
    document.getElementById('prowlarrUrl').value = '';
    document.getElementById('prowlarrPort').value = '9696';
    document.getElementById('prowlarrApiKey').value = '';
    showSettingsMessage('prowlarrMessage', t('Configuration réinitialisée'), 'info');
}

function toggleProwlarrPassword() {
    const input = document.getElementById('prowlarrApiKey');
    const btn = input.closest('.password-input-group').querySelector('.btn-toggle-password');
    prowlarrPasswordVisible = !prowlarrPasswordVisible;
    input.type = prowlarrPasswordVisible ? 'text' : 'password';
    btn.textContent = prowlarrPasswordVisible ? t('Masquer') : t('Afficher');
}

// ===== PROWLARR INDEXERS =====
async function loadProwlarrIndexers() {
    showSettingsMessage('indexersMessage', t('Récupération des indexeurs en cours...'), 'info');
    try {
        const response = await fetch('/api/prowlarr/indexers');
        const data = await response.json();
        
        if (!data.success) {
            // Show the error message in a readable way
            let errorMsg = data.error || t('Erreur inconnue');
            if (errorMsg.includes('URLs essayées')) {
                // The message contains debug info, show it in full
                showSettingsMessage('indexersMessage', '' + errorMsg, 'error');
            } else {
                showSettingsMessage('indexersMessage', t('Erreur:') + ' ' + errorMsg, 'error');
            }
            return;
        }
        
        if (!data.indexers || data.indexers.length === 0) {
            showSettingsMessage('indexersMessage', t('Aucun indexeur trouvé dans Prowlarr'), 'warning');
        }
        
        displayIndexers(data.indexers || []);
        showSettingsMessage('indexersMessage', t('Indexeurs chargés avec succès !'), 'success');
    } catch (error) {
        showSettingsMessage('indexersMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

function displayIndexers(indexers) {
    const list = document.getElementById('indexersList');

    if (indexers.length === 0) {
        list.innerHTML = '<p class="hint">' + t('Aucun indexeur trouvé') + '</p>';
        return;
    }

    list.innerHTML = indexers.map(indexer => {
        const categories = (indexer.categories || []).map(category => {
            const isSub = category.name.startsWith('  ↳');
            return `
                <label class="checkbox-label${isSub ? ' sub' : ''}">
                    <input type="checkbox" class="category-checkbox" data-indexer-id="${indexer.id}"
                           data-category-id="${category.id}" ${category.selected ? 'checked' : ''}>
                    <span>${escapeHtml(category.name.replace(/^\s*↳\s*/, ''))}</span>
                </label>`;
        }).join('');

        return `
            <div class="indexer-item">
                <label class="indexer-head checkbox-label">
                    <input type="checkbox" id="indexer-${indexer.id}" class="indexer-checkbox" value="${indexer.id}" ${indexer.selected ? 'checked' : ''}>
                    <strong>${escapeHtml(indexer.name)}</strong>
                    <span class="text-faint">#${indexer.id}</span>
                    ${indexer.language ? `<span class="badge">${escapeHtml(indexer.language)}</span>` : ''}
                </label>
                ${categories
                    ? `<div class="indexer-categories">${categories}</div>`
                    : '<p class="hint">' + t('Aucune catégorie trouvée pour cet indexeur') + '</p>'}
            </div>`;
    }).join('');
}

async function saveProwlarrIndexers() {
    const selected = [];
    const selectedCategories = {};
    
    // Get the selected indexers
    document.querySelectorAll('.indexer-checkbox:checked').forEach(checkbox => {
        selected.push(parseInt(checkbox.value));
        selectedCategories[checkbox.value.toString()] = [];
    });
    
    // Get the selected categories of each indexer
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
            showSettingsMessage('indexersMessage', t('Indexeurs et catégories enregistrés !'), 'success');
        } else {
            showSettingsMessage('indexersMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('indexersMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}


// ===== TABS =====
function switchTab(tabName) {
    // Remove the active classes from every button and content
    document.querySelectorAll('.tab-button').forEach(btn => btn.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(content => content.classList.remove('active'));
    
    // Add the active class to the clicked button using data-tab
    const activeBtn = document.querySelector(`.tab-button[data-tab="${tabName}"]`);
    if (activeBtn) {
        activeBtn.classList.add('active');
    }
    
    // Show the tab content
    const tabElement = document.getElementById('tab-' + tabName);
    if (tabElement) {
        tabElement.classList.add('active');
        // Update the URL with the hash
        window.history.replaceState(null, null, '#' + tabName);
    }
    
    // Load the data specific to each tab
    if (tabName === 'amule') {
        loadSettings();
    } else if (tabName === 'prowlarr') {
        loadProwlarrSettings();
    } else if (tabName === 'qbittorrent') {
        loadQbittorrentSettings();
    } else if (tabName === 'komga') {
        loadKomgaSettings();
    } else if (tabName === 'kavita') {
        loadKavitaSettings();
    } else if (tabName === 'ebdz') {
        loadEbdzSettings();
    } else if (tabName === 'deepscan') {
        loadDeepScan();
    } else if (tabName === 'comicinfo') {
        loadComicInfo();
    } else if (tabName === 'badges') {
        initBadgeColorPickers();
    } else if (tabName === 'monitoring') {
        loadMonitoringConfig();
    } else if (tabName === 'logging') {
        loadLogLevel();
    } else if (tabName === 'notifications') {
        loadNotifications();
    }
}

// ===== JOURNALISATION =====
async function loadLogLevel() {
    try {
        const response = await fetch('/api/logs/level');
        const data = await response.json();
        if (!data.success) throw new Error(data.error || t('Erreur'));
        document.querySelectorAll('input[name="logLevel"]').forEach(radio => {
            radio.checked = radio.value === data.level;
        });
    } catch (error) {
        showSettingsMessage('loggingMessage', t('Impossible de lire le niveau :') + ' ' + error.message, 'error');
    }
}

async function saveLogLevel() {
    const selected = document.querySelector('input[name="logLevel"]:checked');
    if (!selected) return;
    try {
        const response = await fetch('/api/logs/level', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ level: selected.value })
        });
        const data = await response.json();
        if (!data.success) throw new Error(data.error || t('Erreur'));
        showSettingsMessage('loggingMessage',
            data.level === 'DEBUG' ? t('Journal détaillé activé') : t('Journal normal activé'), 'success');
    } catch (error) {
        showSettingsMessage('loggingMessage', t('Erreur :') + ' ' + error.message, 'error');
    }
}

// ===== NOTIFICATIONS =====
function showNotificationsConfig(data) {
    document.getElementById('notifyEnabled').checked = data.enabled;
    document.querySelectorAll('input[name="notifyEvent"]').forEach(box => {
        box.checked = !!data.events[box.value];
    });
    const webhook = document.getElementById('notifyWebhook');
    webhook.value = '';
    // The saved URL is never sent back: only whether there is one
    webhook.placeholder = data.webhook_configured
        ? t('Adresse enregistrée (laisser vide pour la conserver)')
        : 'https://discord.com/api/webhooks/…';
    document.getElementById('notifyForget').hidden = !data.webhook_configured;
}

async function loadNotifications() {
    try {
        const response = await fetch('/api/notifications');
        const data = await response.json();
        if (!data.success) throw new Error(data.error || t('Erreur'));
        showNotificationsConfig(data);
    } catch (error) {
        showSettingsMessage('notificationsMessage', t('Erreur :') + ' ' + error.message, 'error');
    }
}

async function postNotifications(body) {
    const response = await fetch('/api/notifications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
    });
    const data = await response.json();
    if (!data.success) throw new Error(data.error || t('Erreur'));
    showNotificationsConfig(data);
}

function chosenNotificationEvents() {
    const events = {};
    document.querySelectorAll('input[name="notifyEvent"]').forEach(box => {
        events[box.value] = box.checked;
    });
    return events;
}

async function saveNotifications() {
    try {
        await postNotifications({
            enabled: document.getElementById('notifyEnabled').checked,
            webhook_url: document.getElementById('notifyWebhook').value.trim(),
            events: chosenNotificationEvents()
        });
        showSettingsMessage('notificationsMessage', t('Notifications enregistrées'), 'success');
    } catch (error) {
        showSettingsMessage('notificationsMessage', t('Erreur :') + ' ' + error.message, 'error');
    }
}

async function testNotifications() {
    showSettingsMessage('notificationsMessage', t('Envoi du message de test…'), 'info');
    try {
        const response = await fetch('/api/notifications/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ webhook_url: document.getElementById('notifyWebhook').value.trim() })
        });
        const data = await response.json();
        if (!data.success) throw new Error(data.error || t('Erreur'));
        showSettingsMessage('notificationsMessage', data.message, 'success');
    } catch (error) {
        showSettingsMessage('notificationsMessage', t('Erreur :') + ' ' + error.message, 'error');
    }
}

async function forgetWebhook() {
    if (!await showConfirm(t("Oublier l'adresse du webhook ? Les notifications seront désactivées."),
                           {danger: true, okLabel: t('Oublier')})) return;
    try {
        await postNotifications({ enabled: false, clear_webhook: true, events: chosenNotificationEvents() });
        showSettingsMessage('notificationsMessage', t('Adresse du webhook oubliée'), 'success');
    } catch (error) {
        showSettingsMessage('notificationsMessage', t('Erreur :') + ' ' + error.message, 'error');
    }
}

// ===== BADGES =====
function initBadgeColorPickers() {
    // Load the saved colours or use the defaults
    const savedColors = JSON.parse(localStorage.getItem('badgeColors')) || {
        complete: '#10b981',
        ongoing: '#ef4444',
        incomplete: '#f59e0b',
        missing: '#3b82f6'
    };
    
    // Apply the colours to the pickers
    document.getElementById('badgeColorComplete').value = savedColors.complete;
    document.getElementById('badgeColorOngoing').value = savedColors.ongoing;
    document.getElementById('badgeColorIncomplete').value = savedColors.incomplete;
    document.getElementById('badgeColorMissing').value = savedColors.missing;
    
    // Initialise the texts
    const badges = ['Complete', 'Ongoing', 'Incomplete', 'Missing'];
    
    badges.forEach(badge => {
        const colorInput = document.getElementById(`badgeColor${badge}`);
        const textInput = document.getElementById(`badgeColor${badge}Text`);
        
        if (colorInput && textInput) {
            // Initialise the text with the colour
            textInput.value = colorInput.value;
            
            // Update the text when the colour changes
            colorInput.addEventListener('input', () => {
                textInput.value = colorInput.value;
            });
        }
    });
}

async function saveBadgeColors() {
    const colors = {
        complete: document.getElementById('badgeColorComplete')?.value || '#10b981',
        ongoing: document.getElementById('badgeColorOngoing')?.value || '#ef4444',
        incomplete: document.getElementById('badgeColorIncomplete')?.value || '#f59e0b',
        missing: document.getElementById('badgeColorMissing')?.value || '#3b82f6'
    };
    
    // Save in localStorage
    localStorage.setItem('badgeColors', JSON.stringify(colors));
    
    // Show a confirmation message
    try {
        if (document.getElementById('settingsMessage')) {
            showSettingsMessage('settingsMessage', t('Couleurs des badges sauvegardées !'), 'success');
        } else {
            await showAlert(t('Couleurs des badges sauvegardées !'));
        }
    } catch (e) {
        await showAlert(t('Couleurs des badges sauvegardées !'));
    }
    
    // Refresh the page to apply the changes
    setTimeout(() => {
        window.location.reload();
    }, 1000);
}

async function resetBadgeColors() {
    if (!await showConfirm(t('Êtes-vous sûr de vouloir réinitialiser les couleurs aux valeurs par défaut ?'), {danger: true, okLabel: t('Réinitialiser')})) {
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
    
    // Update the texts
    document.getElementById('badgeColorCompleteText').value = defaultColors.complete;
    document.getElementById('badgeColorOngoingText').value = defaultColors.ongoing;
    document.getElementById('badgeColorIncompleteText').value = defaultColors.incomplete;
    document.getElementById('badgeColorMissingText').value = defaultColors.missing;
    
    // Save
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
        
        // Load the decrypted password
        if (config.password) {
            document.getElementById('qbittorrentPassword').value = config.password;
        }
        
        // Load the available categories FIRST
        await loadQbittorrentCategories();
        
        // THEN set the saved category once the options are loaded
        if (config.default_category) {
            document.getElementById('qbittorrentDefaultCategory').value = config.default_category;
        }
    } catch (error) {
        showSettingsMessage('qbittorrentMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
}

async function loadQbittorrentCategories() {
    try {
        const response = await fetch('/api/qbittorrent/categories_and_tags');
        const data = await response.json();
        
        if (data.success && data.categories.length > 0) {
            const select = document.getElementById('qbittorrentDefaultCategory');
            const currentValue = select.value;
            
            // Add the categories
            const optionsHtml = data.categories
                .map(cat => {
                    const safe = String(cat).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
                    return `<option value="${safe}">${safe}</option>`;
                })
                .join('');
            
            select.innerHTML = `<option value="">-- ${t('Aucune catégorie --')}</option>` + optionsHtml;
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
            showSettingsMessage('qbittorrentMessage', t('Configuration qBittorrent enregistrée !'), 'success');
        } else {
            showSettingsMessage('qbittorrentMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('qbittorrentMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function testQbittorrentConnection() {
    showSettingsMessage('qbittorrentMessage', t('Test de connexion en cours...'), 'info');
    
    // Prepare the form settings
    const config = {
        enabled: true,  // Force enabled to true for the test
        url: document.getElementById('qbittorrentUrl').value.trim(),
        port: parseInt(document.getElementById('qbittorrentPort').value),
        username: document.getElementById('qbittorrentUsername').value.trim(),
        password_decrypted: document.getElementById('qbittorrentPassword').value  // Plain text from the form
    };
    
    // Check that the URL is filled in
    if (!config.url) {
        showSettingsMessage('qbittorrentMessage', t('Veuillez entrer une URL'), 'error');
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
            showSettingsMessage('qbittorrentMessage', '' + data.message, 'success');
            // Load the available categories after a successful test
            setTimeout(() => loadQbittorrentCategories(), 500);
        } else {
            showSettingsMessage('qbittorrentMessage', t('Échec:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('qbittorrentMessage', t('Erreur:') + ' ' + error.message, 'error');
    }
}

async function resetQbittorrentSettings() {
    if (!await showConfirm(t('Voulez-vous réinitialiser la configuration qBittorrent ?'), {danger: true, okLabel: t('Réinitialiser')})) return;
    document.getElementById('qbittorrentEnabled').checked = false;
    document.getElementById('qbittorrentUrl').value = 'http://localhost';
    document.getElementById('qbittorrentPort').value = '8080';
    document.getElementById('qbittorrentUsername').value = '';
    document.getElementById('qbittorrentPassword').value = '';
    showSettingsMessage('qbittorrentMessage', t('Configuration réinitialisée'), 'info');
}

function toggleQbittorrentPassword() {
    const passwordInput = document.getElementById('qbittorrentPassword');
    const toggleButton = passwordInput.closest('.password-input-group').querySelector('.btn-toggle-password');
    qbittorrentPasswordVisible = !qbittorrentPasswordVisible;
    passwordInput.type = qbittorrentPasswordVisible ? 'text' : 'password';
    toggleButton.textContent = qbittorrentPasswordVisible ? t('Masquer') : t('Afficher');
}

// ===== INIT =====
window.addEventListener('load', () => {
    // Check whether a tab is given in the URL (e.g. #monitoring)
    if (window.location.hash) {
        const tabName = window.location.hash.substring(1); // Remove the '#'
        switchTab(tabName);
    } else {
    }
    
    try {
        loadSettings();
    } catch (e) {
        console.error('Erreur loadSettings:', e);
    }
});

// Handle hash changes (navigation without reload)
window.addEventListener('hashchange', () => {
    if (window.location.hash) {
        const tabName = window.location.hash.substring(1);
        switchTab(tabName);
    }
});

// ===== SURVEILLANCE =====

async function loadMonitoringConfig() {
    try {
        const response = await fetch('/api/missing-monitor/config');
        const config = await response.json();
        
        // Missing volume settings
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
        const settingsMissingUpgrade = document.getElementById('settingsMissingUpgrade');
        if (settingsMissingUpgrade) settingsMissingUpgrade.checked = missingConfig.upgrade_enabled || false;
        
        // Load the frequencies for the missing volumes
        if (missingCheckInterval) missingCheckInterval.value = missingConfig.check_interval || 12;
        if (missingCheckUnit) missingCheckUnit.value = missingConfig.check_interval_unit || 'hours';
        
        // Load the search sources
        const missingSources = missingConfig.search_sources || ['prowlarr'];
        if (settingsMissingProwlarr) settingsMissingProwlarr.checked = missingSources.includes('prowlarr');
        
        // New volume settings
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
        
        // Load the frequencies for the new volumes
        if (newCheckInterval) newCheckInterval.value = newConfig.check_interval || 6;
        if (newCheckUnit) newCheckUnit.value = newConfig.check_interval_unit || 'hours';
        
        // Load the search sources
        const newSources = newConfig.search_sources || ['prowlarr'];
        if (settingsNewProwlarr) settingsNewProwlarr.checked = newSources.includes('prowlarr');
        
        // Add the events to show/hide the sections
        if (settingsMonitorNew) {
            settingsMonitorNew.addEventListener('change', function() {
                if (newVolumesSettings) {
                    newVolumesSettings.style.display = this.checked ? 'block' : 'none';
                }
            });
        }

        // Initialise the display
        if (newVolumesSettings && settingsMonitorNew) {
            newVolumesSettings.style.display = settingsMonitorNew.checked ? 'block' : 'none';
        }
        
        // Compute and show the next check
        updateNextMissingCheck();
        updateNextNewCheck();
    } catch (error) {
        console.error('Erreur chargement config surveillance:', error);
    }
}

async function saveMonitoringConfig() {
    try {
        // Check that every element exists before reading its value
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
        
        // Search sources (only Prowlarr is available)
        const missingSources = settingsMissingProwlarr && settingsMissingProwlarr.checked ? ['prowlarr'] : [];
        const newSources = settingsNewProwlarr && settingsNewProwlarr.checked ? ['prowlarr'] : [];
        
        // Get the frequencies
        const missingInterval = parseInt(missingCheckInterval?.value || 12) || 12;
        const missingUnit = missingCheckUnit?.value || 'hours';
        const newInterval = parseInt(newCheckInterval?.value || 6) || 6;
        const newUnit = newCheckUnit?.value || 'hours';
        
        const config = {
            monitor_missing_volumes: {
                enabled: settingsMonitorMissing.checked,
                search_enabled: settingsMissingSearch.checked,
                auto_download_enabled: settingsMissingAutoDownload.checked,
                upgrade_enabled: document.getElementById('settingsMissingUpgrade')?.checked || false,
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
            showSettingsMessage('monitoringMessage', t('Configuration de surveillance sauvegardée avec succès !'), 'success');
        } else {
            showSettingsMessage('monitoringMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        console.error('Erreur sauvegarde config surveillance:', error);
        showSettingsMessage('monitoringMessage', t('Erreur de connexion'), 'error');
    }
}

function showSettingsMessage(elementId, message, type) {
    const element = document.getElementById(elementId);
    if (!element) return;
    element.className = 'message ' + type;
    element.textContent = message;
    element.style.display = 'block';

    clearTimeout(element._hideTimer);
    if (type !== 'error') {
        element._hideTimer = setTimeout(() => { element.style.display = 'none'; }, 6000);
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
    
    const dayName = date.toLocaleDateString(uiLocale(), dayOptions);
    const timeName = date.toLocaleTimeString(uiLocale(), timeOptions);
    
    let prefix = '';
    if (diffDays === 0) {
        prefix = t('Aujourd\'hui');
    } else if (diffDays === 1) {
        prefix = t('Demain');
    } else if (diffDays > 1 && diffDays <= 7) {
        prefix = t('Dans {diffDays} jours', {diffDays});
    } else {
        return t('Prochaine vérification: {dayName} à {timeName}', {dayName, timeName});
    }
    
    return t('Prochaine vérification: {prefix} à {timeName}', {prefix, timeName});
}


// ---------------------------------------------------------------- Komga
async function loadKomgaSettings() {
    try {
        const response = await fetch('/api/komga/config');
        const config = await response.json();
        document.getElementById('komgaEnabled').checked = Boolean(config.enabled);
        document.getElementById('komgaUrl').value = config.url || '';
        // The saved key is never sent back: '****' means "keep it"
        document.getElementById('komgaApiKey').value = config.api_key || '';
    } catch (error) {
        showSettingsMessage('komgaMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
}

function komgaForm() {
    return {
        enabled: document.getElementById('komgaEnabled').checked,
        url: document.getElementById('komgaUrl').value.trim(),
        api_key: document.getElementById('komgaApiKey').value.trim()
    };
}

async function saveKomgaSettings() {
    try {
        const response = await fetch('/api/komga/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(komgaForm())
        });
        const data = await response.json();
        if (data.success) {
            showSettingsMessage('komgaMessage', t('Configuration Komga enregistrée !'), 'success');
            loadKomgaSettings();
        } else {
            showSettingsMessage('komgaMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('komgaMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function testKomgaConnection() {
    showSettingsMessage('komgaMessage', t('Test de connexion en cours...'), 'info');
    try {
        const response = await fetch('/api/komga/test', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(komgaForm())
        });
        const data = await response.json();
        showSettingsMessage('komgaMessage', data.success ? data.message : data.error,
                            data.success ? 'success' : 'error');
    } catch (error) {
        showSettingsMessage('komgaMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}


// ---------------------------------------------------------------- Kavita
async function loadKavitaSettings() {
    try {
        const response = await fetch('/api/kavita/config');
        const config = await response.json();
        document.getElementById('kavitaEnabled').checked = Boolean(config.enabled);
        document.getElementById('kavitaUrl').value = config.url || '';
        // The saved key is never sent back: '****' means "keep it"
        document.getElementById('kavitaApiKey').value = config.api_key || '';
    } catch (error) {
        showSettingsMessage('kavitaMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
}

function kavitaForm() {
    return {
        enabled: document.getElementById('kavitaEnabled').checked,
        url: document.getElementById('kavitaUrl').value.trim(),
        api_key: document.getElementById('kavitaApiKey').value.trim()
    };
}

async function saveKavitaSettings() {
    try {
        const response = await fetch('/api/kavita/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(kavitaForm())
        });
        const data = await response.json();
        if (data.success) {
            showSettingsMessage('kavitaMessage', t('Configuration Kavita enregistrée !'), 'success');
            loadKavitaSettings();
        } else {
            showSettingsMessage('kavitaMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('kavitaMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function testKavitaConnection() {
    showSettingsMessage('kavitaMessage', t('Test de connexion en cours...'), 'info');
    try {
        const response = await fetch('/api/kavita/test', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(kavitaForm())
        });
        const data = await response.json();
        showSettingsMessage('kavitaMessage', data.success ? data.message : data.error,
                            data.success ? 'success' : 'error');
    } catch (error) {
        showSettingsMessage('kavitaMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}


// ----------------------------------------------------------------- ebdz
async function loadEbdzSettings() {
    try {
        const response = await fetch('/api/ebdz/config');
        const config = await response.json();
        document.getElementById('ebdzEnabled').checked = Boolean(config.enabled);
        document.getElementById('ebdzSearchUrl').value = config.search_url || '';
        document.getElementById('ebdzSearchUrl').placeholder = config.default_search_url || '';
    } catch (error) {
        showSettingsMessage('ebdzMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
}

async function saveEbdzSettings() {
    try {
        const response = await fetch('/api/ebdz/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                enabled: document.getElementById('ebdzEnabled').checked,
                search_url: document.getElementById('ebdzSearchUrl').value.trim()
            })
        });
        const data = await response.json();
        if (data.success) {
            showSettingsMessage('ebdzMessage', t('Configuration ebdz enregistrée !'), 'success');
            loadEbdzSettings();
        } else {
            showSettingsMessage('ebdzMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('ebdzMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}


// ----------------------------------------------------------------- Deep scan
let deepScanPolling = false;

async function loadDeepScan() {
    try {
        const [config, stats] = await Promise.all([
            fetch('/api/deep-scan/config').then(r => r.json()),
            fetch('/api/deep-scan/stats').then(r => r.json()),
        ]);
        document.getElementById('deepScanPages').value = config.measure_pages;
        const select = document.getElementById('deepScanLibrary');
        const chosen = select.value;
        select.innerHTML = `<option value="">${t('Toutes les bibliothèques')}</option>` +
            stats.libraries.map(lib => `<option value="${lib.id}">${escapeHtml(lib.name)}</option>`).join('');
        select.value = chosen;
        renderDeepScanStats(stats.libraries);
    } catch (error) {
        showSettingsMessage('deepScanMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
    followDeepScan();
}

function renderDeepScanStats(libraries) {
    const fmt = n => Number(n || 0).toLocaleString(uiLocale());
    document.getElementById('deepScanStats').innerHTML = libraries.map(lib => `
        <tr>
            <td>${escapeHtml(lib.name)}</td>
            <td class="num">${fmt(lib.files)}</td>
            <td class="num">${fmt(lib.measured)}</td>
            <td class="num">${fmt(lib.under_1000)}</td>
            <td class="num">${fmt(lib.from_1000)}</td>
            <td class="num">${fmt(lib.from_1500)}</td>
            <td class="num">${lib.min_width ? `${lib.min_width} / ${lib.max_width} px` : '–'}</td>
            <td><button class="btn btn-ghost btn-sm" data-report="${lib.id}" data-name="${escapeHtml(lib.name)}">${t('Détails')}</button></td>
        </tr>`).join('');
    document.querySelectorAll('#deepScanStats [data-report]').forEach(button => button.addEventListener('click', () =>
        showDeepScanReport({libraryId: Number(button.dataset.report), title: button.dataset.name})));
}

async function saveDeepScanSettings() {
    try {
        const response = await fetch('/api/deep-scan/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ measure_pages: document.getElementById('deepScanPages').value })
        });
        const data = await response.json();
        if (data.success) {
            document.getElementById('deepScanPages').value = data.measure_pages;
            showSettingsMessage('deepScanMessage', t('Configuration enregistrée'), 'success');
        } else {
            showSettingsMessage('deepScanMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('deepScanMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function startDeepScan() {
    const libraryId = document.getElementById('deepScanLibrary').value;
    try {
        const response = await fetch('/api/deep-scan/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                library_id: libraryId ? Number(libraryId) : null,
                force: document.getElementById('deepScanForce').checked,
            })
        });
        const data = await response.json();
        if (!data.success) {
            showSettingsMessage('deepScanRunMessage', t('Erreur:') + ' ' + data.error, 'error');
            return;
        }
        followDeepScan();
    } catch (error) {
        showSettingsMessage('deepScanRunMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function cancelDeepScan() {
    await fetch('/api/deep-scan/cancel', { method: 'POST' });
    document.getElementById('deepScanProgressText').textContent = t('Arrêt en cours…');
}

function showDeepScanState(state) {
    const running = state.running && state.name === 'deep_scan';
    document.getElementById('deepScanStart').disabled = state.running;
    document.getElementById('deepScanCancel').style.display = running ? '' : 'none';
    document.getElementById('deepScanProgress').style.display = running ? '' : 'none';
    if (running) {
        const percent = state.total ? Math.floor(100 * state.done / state.total) : 0;
        document.getElementById('deepScanBar').style.width = percent + '%';
        document.getElementById('deepScanProgressText').textContent = state.cancel_requested
            ? t('Arrêt en cours…')
            : t('{done} / {total} fichiers ({percent} %) — {file}',
                {done: state.done, total: state.total || '?', percent, file: state.message || ''});
    } else if (state.running) {
        showSettingsMessage('deepScanRunMessage', t('Une tâche est déjà en cours : {label}. Réessayez quand elle sera terminée.', {label: state.label}), 'info');
    }
}

function deepScanSummary(result) {
    const message = t('{measured} fichier(s) analysé(s), {already} déjà à jour, {unreadable} illisible(s), {damaged} avec des pages abîmées, {skipped} non analysable(s) (PDF, EPUB), {missing} absent(s) du disque', {missing: 0, damaged: 0, ...result});
    return result.cancelled ? t('Analyse arrêtée.') + ' ' + message : t('Analyse terminée.') + ' ' + message;
}

async function followDeepScan() {
    if (deepScanPolling) return;
    deepScanPolling = true;
    try {
        let wasRunning = false;
        while (true) {
            let state;
            try {
                const response = await fetch('/api/tasks/status');
                if (!response.ok) break;
                state = await response.json();
            } catch (error) {
                break;
            }
            showDeepScanState(state);
            if (state.running && state.name === 'deep_scan') {
                wasRunning = true;
            } else {
                if (wasRunning && state.name === 'deep_scan') {
                    if (state.error) {
                        showSettingsMessage('deepScanRunMessage', t('Erreur:') + ' ' + state.error, 'error');
                    } else {
                        showSettingsMessage('deepScanRunMessage', deepScanSummary(state.result || {}), 'success');
                        const libraryId = (state.context || {}).library_id;
                        const select = document.getElementById('deepScanLibrary');
                        const option = libraryId ? [...select.options].find(o => Number(o.value) === libraryId) : null;
                        showDeepScanReport({libraryId, title: option ? option.text : '', result: state.result});
                    }
                    const stats = await fetch('/api/deep-scan/stats').then(r => r.json());
                    renderDeepScanStats(stats.libraries);
                }
                break;
            }
            await new Promise(resolve => setTimeout(resolve, 2000));
        }
    } finally {
        deepScanPolling = false;
    }
}


// ----------------------------------------------------------------- ComicInfo
let comicInfoPolling = false;

async function loadComicInfo() {
    try {
        const [config, stats] = await Promise.all([
            fetch('/api/comicinfo/config').then(r => r.json()),
            fetch('/api/deep-scan/stats').then(r => r.json()),
        ]);
        document.getElementById('comicInfoLanguage').value = config.language || '';
        const select = document.getElementById('comicInfoLibrary');
        const chosen = select.value;
        select.innerHTML = `<option value="">${t('Toutes les bibliothèques')}</option>` +
            stats.libraries.map(lib => `<option value="${lib.id}">${escapeHtml(lib.name)}</option>`).join('');
        select.value = chosen;
    } catch (error) {
        showSettingsMessage('comicInfoMessage', t('Erreur lors du chargement de la configuration'), 'error');
    }
    followComicInfo();
}

async function saveComicInfoSettings() {
    try {
        const response = await fetch('/api/comicinfo/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ language: document.getElementById('comicInfoLanguage').value })
        });
        const data = await response.json();
        if (data.success) {
            document.getElementById('comicInfoLanguage').value = data.language;
            showSettingsMessage('comicInfoMessage', t('Configuration enregistrée'), 'success');
        } else {
            showSettingsMessage('comicInfoMessage', t('Erreur:') + ' ' + data.error, 'error');
        }
    } catch (error) {
        showSettingsMessage('comicInfoMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function startComicInfo() {
    const select = document.getElementById('comicInfoLibrary');
    const name = select.value ? select.options[select.selectedIndex].text : t('Toutes les bibliothèques');
    if (!await showConfirm(t('Écrire un ComicInfo.xml dans chaque CBZ de « {name} » ? Les fichiers sont réécrits (les pages ne changent pas). Cela peut prendre du temps.', {name}),
                           {okLabel: t('Écrire les métadonnées')})) {
        return;
    }
    try {
        const response = await fetch('/api/comicinfo/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ library_id: select.value ? Number(select.value) : null })
        });
        const data = await response.json();
        if (!data.success) {
            showSettingsMessage('comicInfoRunMessage', t('Erreur:') + ' ' + data.error, 'error');
            return;
        }
        followComicInfo();
    } catch (error) {
        showSettingsMessage('comicInfoRunMessage', t('Erreur de connexion:') + ' ' + error.message, 'error');
    }
}

async function cancelComicInfo() {
    await fetch('/api/comicinfo/cancel', { method: 'POST' });
    document.getElementById('comicInfoProgressText').textContent = t('Arrêt en cours…');
}

async function followComicInfo() {
    if (comicInfoPolling) return;
    comicInfoPolling = true;
    try {
        let wasRunning = false;
        while (true) {
            let state;
            try {
                const response = await fetch('/api/tasks/status');
                if (!response.ok) break;
                state = await response.json();
            } catch (error) {
                break;
            }
            const running = state.running && state.name === 'comicinfo';
            document.getElementById('comicInfoStart').disabled = state.running;
            document.getElementById('comicInfoCancel').style.display = running ? '' : 'none';
            document.getElementById('comicInfoProgress').style.display = running ? '' : 'none';
            if (running) {
                wasRunning = true;
                const percent = state.total ? Math.floor(100 * state.done / state.total) : 0;
                document.getElementById('comicInfoBar').style.width = percent + '%';
                document.getElementById('comicInfoProgressText').textContent = state.cancel_requested
                    ? t('Arrêt en cours…')
                    : t('{done} / {total} fichiers ({percent} %) — {file}',
                        {done: state.done, total: state.total || '?', percent, file: state.message || ''});
            } else {
                if (wasRunning && state.name === 'comicinfo') {
                    const r = state.result || {};
                    const message = state.error ? t('Erreur:') + ' ' + state.error
                        : (r.cancelled ? t('Écriture arrêtée.') + ' ' : '') +
                          t('{written} fichier(s) mis à jour, {unchanged} déjà à jour, {skipped} ignoré(s) (CBR, CB7, PDF, EPUB ou absents), {failed} en erreur', r) +
                          (r.errors || []).slice(0, 5).map(e => ` — ${e.file} : ${e.error}`).join('');
                    showSettingsMessage('comicInfoRunMessage', message, state.error || r.failed ? 'error' : 'success');
                }
                break;
            }
            await new Promise(resolve => setTimeout(resolve, 2000));
        }
    } finally {
        comicInfoPolling = false;
    }
}
