let currentResults = [];
let allResults = [];

function formatBytes(bytes) {
    if (!bytes) return 'N/A';
    const b = parseInt(bytes);
    if (b < 1024) return b + ' B';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
    if (b < 1073741824) return (b / 1048576).toFixed(1) + ' MB';
    return (b / 1073741824).toFixed(2) + ' GB';
}

// Fonction pour décoder les caractères encodés (comme %20)
function decodeFilename(filename) {
    try {
        return decodeURIComponent(filename);
    } catch (e) {
        // Si le décodage échoue, retourner le nom original
        return filename;
    }
}

async function searchProwlarr() {
    const query = document.getElementById('searchInput').value;
    const volume = document.getElementById('volumeInput').value;
    
    if (!query) {
        alert('Veuillez entrer au moins un titre');
        return;
    }

    const resultsDiv = document.getElementById('results');
    resultsDiv.innerHTML = '<div class="loading">⏳ Recherche sur Prowlarr en cours...</div>';
    
    // Cacher la barre de filtrage pendant la recherche
    document.getElementById('filterBox').style.display = 'none';

    try {
        const params = new URLSearchParams();
        params.append('query', query);
        if (volume) params.append('volume', volume);

        const response = await fetch(`/api/prowlarr/search?${params}`);
        const data = await response.json();

        // Vérifier s'il y a une erreur
        if (data.error) {
            resultsDiv.innerHTML = `
                <div class="no-results">
                    <h2>⚠️ ${escapeHtml(data.error)}</h2>
                    <p><a href="/settings">Aller à la configuration pour configurer Prowlarr</a></p>
                </div>
            `;
            return;
        }

        allResults = data.results || [];
        currentResults = allResults;
        displayProwlarrResults(currentResults);
        
        // Afficher la barre de filtrage si on a des résultats
        if (allResults.length > 0) {
            document.getElementById('filterBox').style.display = 'block';
            updateFilterStats();
        }
    } catch (error) {
        resultsDiv.innerHTML = '<div class="no-results"><h2>Erreur</h2><p>' + error + '</p></div>';
    }
}

function filterResults() {
    const filterText = document.getElementById('filterInput').value.toLowerCase();
    
    if (!filterText) {
        currentResults = allResults;
    } else {
        currentResults = allResults.filter(result => {
            const title = result.title.toLowerCase();
            const indexer = result.indexer ? result.indexer.toLowerCase() : '';
            
            return title.includes(filterText) || 
                   indexer.includes(filterText);
        });
    }
    
    displayProwlarrResults(currentResults);
    updateFilterStats();
}

function clearFilter() {
    document.getElementById('filterInput').value = '';
    currentResults = allResults;
    displayProwlarrResults(currentResults);
    updateFilterStats();
}

function updateFilterStats() {
    document.getElementById('filteredCount').textContent = currentResults.length;
    document.getElementById('totalCount').textContent = allResults.length;
}

function displayProwlarrResults(results) {
    const resultsDiv = document.getElementById('results');
    
    if (results.length === 0) {
        resultsDiv.innerHTML = `
            <div class="no-results">
                <h2>😕 Aucun résultat</h2>
                <p>Essayez avec d'autres mots-clés ou ajustez le filtre</p>
            </div>
        `;
        return;
    }

    let html = '';
    if (results.length > 1) {
        html += `<button class="copy-all-button" onclick="copyAllLinks()">📋 Copier tous les liens (${results.length})</button>`;
    }

    results.forEach((result, index) => {
        // Formater la date de publication si disponible
        let publishDate = '';
        if (result.publish_date) {
            const date = new Date(result.publish_date);
            publishDate = date.toLocaleDateString('fr-FR');
        }
        
        // Afficher les seeders/peers si disponibles
        let seedersInfo = '';
        if (result.seeders !== undefined && result.seeders !== null && result.seeders > 0) {
            seedersInfo = `🌱 ${result.seeders}`;
        }
        if (result.peers !== undefined && result.peers !== null && result.peers > 0) {
            seedersInfo += (seedersInfo ? ' | ' : '') + `👥 ${result.peers}`;
        }
        
        // Badge tracker avec lien
        let trackerBadge = '';
        if (result.tracker) {
            if (result.info_url) {
                trackerBadge = `
                    <a href="${safeUrl(result.info_url)}" target="_blank" title="Voir sur ${escapeHtml(result.tracker)}" 
                       style="text-decoration: none; display: inline-block;">
                        <span style="background: #ff9800; color: white; padding: 4px 12px; border-radius: 5px; font-size: 0.9em; font-weight: 600;">
                            🔗 ${escapeHtml(result.tracker)}
                        </span>
                    </a>
                `;
            } else {
                trackerBadge = `
                    <span style="background: #ff9800; color: white; padding: 4px 12px; border-radius: 5px; font-size: 0.9em; font-weight: 600;">
                        🔗 ${escapeHtml(result.tracker)}
                    </span>
                `;
            }
        }
        
        html += `
            <div class="result-card">
                <div class="result-content">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start;">
                        <div style="flex: 1;">
                            <div class="result-title">${escapeHtml(result.title)}</div>
                            <div style="display: flex; gap: 15px; margin-top: 8px; flex-wrap: wrap;">
                                <span class="result-indexer" style="background: #42a5f5; color: white; padding: 4px 12px; border-radius: 5px; font-size: 0.9em; font-weight: 600;">
                                    🔍 ${result.indexer || 'Prowlarr'}
                                </span>
                                ${trackerBadge}
                                ${publishDate ? `
                                    <span style="color: #999; font-size: 0.9em;">
                                        📅 ${publishDate}
                                    </span>
                                ` : ''}
                                ${seedersInfo ? `
                                    <span style="color: #999; font-size: 0.9em;">
                                        ${seedersInfo}
                                    </span>
                                ` : ''}
                            </div>
                        </div>
                    </div>
                    
                    ${result.description ? 
                        `<div class="description" style="margin-top: 10px;">${escapeHtml(result.description)}</div>` 
                        : ''
                    }
                    
                    <div class="file-info" style="margin-top: 15px;">
                        <div class="file-item">
                            <div style="display: flex; align-items: center; gap: 10px; flex: 1;">
                                <div class="file-name" title="${escapeHtml(result.title)}">${escapeHtml(result.title)}</div>
                            </div>
                            ${result.size ? `<div class="file-size">${formatBytes(result.size)}</div>` : ''}
                            <div style="display: flex; gap: 8px;">
                                ${result.download_url ? `
                                    <a href="${safeUrl(result.download_url)}" target="_blank" class="add-button" style="text-decoration: none; background: #28a745;">
                                        � Télécharger torrent
                                    </a>
                                    <button class="add-button" style="background: #f5576c;" onclick="addTorrentToQbittorrent('${escapeForAttribute(result.download_url)}', this)">
                                        ⚡ qBittorrent
                                    </button>
                                ` : ''}
                                ${result.info_url && result.info_url !== result.download_url ? `
                                    <a href="${safeUrl(result.info_url)}" target="_blank" class="add-button" style="text-decoration: none; background: #17a2b8;">
                                        🌐 Page source
                                    </a>
                                ` : ''}
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        `;
    });

    resultsDiv.innerHTML = html;
}

// Fonction pour échapper les caractères spéciaux dans les attributs HTML
function escapeForAttribute(text) {
    return text.replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

async function copyLink(link, button) {
    try {
        await navigator.clipboard.writeText(link);
        button.textContent = '✓ Copié!';
        button.classList.add('copied');
        setTimeout(() => {
            button.textContent = '📋 Copier';
            button.classList.remove('copied');
        }, 2000);
    } catch (error) {
        alert('Erreur lors de la copie: ' + error);
    }
}

async function copyAllLinks() {
    const links = currentResults.map(r => r.download_url || r.link || r.guid).filter(l => l).join('\n');
    try {
        await navigator.clipboard.writeText(links);
        alert(`✓ ${currentResults.length} liens copiés dans le presse-papier!`);
    } catch (error) {
        alert('Erreur lors de la copie: ' + error);
    }
}

async function addToEmule(link, button) {
    const originalText = button.textContent;
    button.textContent = '⏳ Envoi...';
    button.disabled = true;

    try {
        const response = await fetch('/api/emule/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({link: link})
        });

        const data = await response.json();
        
        if (data.success) {
            button.textContent = '✓ Ajouté!';
            button.style.background = '#28a745';
            setTimeout(() => {
                button.textContent = originalText;
                button.disabled = false;
                button.style.background = '';
            }, 3000);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        button.textContent = '✗ Erreur';
        button.style.background = '#dc3545';
        alert('Erreur: ' + error.message);
        setTimeout(() => {
            button.textContent = originalText;
            button.disabled = false;
            button.style.background = '';
        }, 3000);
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

function openSettings() {
    document.getElementById('settingsModal').style.display = 'block';
    loadSettings();
}

function closeSettings() {
    document.getElementById('settingsModal').style.display = 'none';
}

async function loadSettings() {
    try {
        const response = await fetch('/api/emule/config');
        const config = await response.json();
        
        document.getElementById('emuleEnabled').checked = config.enabled;
        document.getElementById('emuleHost').value = config.host;
        document.getElementById('emuleEcPort').value = config.ec_port;
        document.getElementById('emulePassword').value = config.password;
    } catch (error) {
        showMessage('Erreur lors du chargement de la configuration', 'error');
    }
}

async function saveSettings() {
    const config = {
        enabled: document.getElementById('emuleEnabled').checked,
        type: 'amule',
        host: document.getElementById('emuleHost').value,
        ec_port: parseInt(document.getElementById('emuleEcPort').value),
        password: document.getElementById('emulePassword').value
    };

    try {
        const response = await fetch('/api/emule/config', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(config)
        });

        const data = await response.json();
        
        if (data.success) {
            showMessage('✓ Configuration enregistrée avec succès!', 'success');
            checkEmuleStatus();
        } else {
            showMessage('✗ Erreur: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('✗ Erreur: ' + error, 'error');
    }
}

async function testConnection() {
    showMessage('⏳ Test de connexion...', 'success');
    
    try {
        const response = await fetch('/api/emule/test');
        const data = await response.json();
        
        if (data.success) {
            showMessage('✓ Connexion réussie à aMule!', 'success');
        } else {
            showMessage('✗ Échec de la connexion: ' + data.error, 'error');
        }
    } catch (error) {
        showMessage('✗ Erreur: ' + error, 'error');
    }
}

function showMessage(text, type) {
    const msg = document.getElementById('settingsMessage');
    msg.textContent = text;
    msg.className = 'message ' + type;
    msg.style.display = 'block';
    
    setTimeout(() => {
        msg.style.display = 'none';
    }, 5000);
}

// Ajouter un torrent à qBittorrent avec la catégorie par défaut
async function addTorrentToQbittorrent(torrentUrl, button) {
    const originalText = button.textContent;
    button.textContent = '⏳ Envoi...';
    button.disabled = true;

    try {
        // Charger la config pour obtenir la catégorie par défaut
        const configResponse = await fetch('/api/qbittorrent/config');
        const config = await configResponse.json();
        
        const payload = {
            torrent_url: torrentUrl
        };
        
        // Ajouter la catégorie par défaut si elle est configurée
        if (config.default_category) {
            payload.category = config.default_category;
        }
        
        const response = await fetch('/api/qbittorrent/add', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });

        const data = await response.json();
        
        if (data.success) {
            button.textContent = '✓ Ajouté!';
            button.style.background = '#10b981';
            setTimeout(() => {
                button.textContent = originalText;
                button.disabled = false;
                button.style.background = '';
            }, 3000);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        button.textContent = '✗ Erreur';
        button.style.background = '#dc3545';
        alert('Erreur: ' + error.message);
        setTimeout(() => {
            button.textContent = originalText;
            button.disabled = false;
            button.style.background = '';
        }, 3000);
    }
}

// Charge le statut au démarrage
checkEmuleStatus();

function safeUrl(url) {
    // N'autorise que les liens http(s)/magnet (jamais javascript:)
    return /^(https?:\/\/|magnet:)/i.test(url || '') ? escapeHtml(url) : '#';
}
