/**
 * Live Monitoring JavaScript
 * WebSocket for real-time event monitoring
 */

// Configuration
const CONFIG = {
    MAX_FEED_ITEMS: 500,
    AUTO_SCROLL: true,
    PAUSED: false
};

// State tracking
const state = {
    eventCount: 0,
    loginCount: 0,
    alerts: [],
    userStats: {},
    actionStats: {},
    feed: [],
    initialized: false
};

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    
    // Try to establish WebSocket connection
    setupWebSocketConnection();
    
    // Load initial data
    loadInitialAlerts();
});

/**
 * Setup WebSocket connection
 */
function setupWebSocketConnection() {
    
    try {
        // For now, use polling instead of true WebSocket
        // In a full implementation, use Flask-SocketIO
        pollForNewEvents();
        setInterval(pollForNewEvents, 5000);
        updateConnectionStatus(true);
    } catch (e) {
        console.error('❌ WebSocket error:', e);
        updateConnectionStatus(false);
    }
}

/**
 * Poll for new events every 5 seconds
 */
function pollForNewEvents() {
    if (CONFIG.PAUSED) return;
    
    fetch('/audit/recent-activity?limit=20')
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                // Add new events to feed (reverse chronological)
                data.data.forEach(activity => {
                    addEventToFeed(activity);
                });
                state.initialized = true;
                
                // Check for alerts
                checkForAlerts();
                
                // Update live stats
                updateLiveStats();
            }
        })
        .catch(error => console.error('Poll error:', error));
}

/**
 * Add event to live feed
 */
function addEventToFeed(activity) {
    // Check if event already exists
    if (state.feed.some(e => e.timestamp === activity.timestamp)) {
        return;
    }
    
    state.feed.unshift(activity);
    state.eventCount++;
    
    if (activity.action && activity.action.includes('connexion')) {
        state.loginCount++;
    }
    
    // Update user stats
    if (activity.username) {
        state.userStats[activity.username] = (state.userStats[activity.username] || 0) + 1;
    }
    
    // Update action stats
    if (activity.action) {
        const actionType = simplifyAction(activity.action);
        state.actionStats[actionType] = (state.actionStats[actionType] || 0) + 1;
    }
    
    // Render feed
    rerenderFeed();
    updateLiveStats();
    
    // Only notify the events that arrived after the first load
    if (state.initialized) showNotification(activity);
}

/**
 * Render live feed
 */
function rerenderFeed() {
    const feedContainer = document.getElementById('live-feed');

    if (state.feed.length === 0) {
        feedContainer.innerHTML = '<div class="no-data">' + t('En attente d\'événements…') + '</div>';
        return;
    }

    const displayFeed = state.feed.slice(0, CONFIG.MAX_FEED_ITEMS);

    feedContainer.innerHTML = displayFeed.map(activity => {
        const timestamp = new Date(activity.timestamp).toLocaleTimeString(uiLocale());
        const level = activity.level || 'INFO';

        return `
            <div class="feed-item level-${escapeHtml(level.toLowerCase())}">
                <span class="feed-time mono">${timestamp}</span>
                <span class="feed-action">${escapeHtml(activity.action ? t(activity.action) : t('Inconnu'))}</span>
                <span class="feed-user">${escapeHtml(activity.username || t('système'))}</span>
                <span class="feed-ip mono">${escapeHtml(activity.ip_address || '–')}</span>
                ${levelBadge(level)}
            </div>`;
    }).join('');

    if (CONFIG.AUTO_SCROLL) {
        feedContainer.scrollTop = 0;
    }
}

function levelBadge(level) {
    const cls = level === 'ERROR' ? 'badge-danger' : level === 'WARNING' ? 'badge-warning' : 'badge-info';
    return `<span class="badge ${cls}">${escapeHtml(level)}</span>`;
}

/**
 * Update live statistics
 */
function updateLiveStats() {
    // Update counters
    document.getElementById('event-count').textContent = state.eventCount;
    document.getElementById('login-count').textContent = state.loginCount;
    document.getElementById('alert-count').textContent = state.alerts.length;
    
    // Update user stats
    const userStatsContainer = document.getElementById('user-stats');
    const topUsers = Object.entries(state.userStats)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 5);
    
    userStatsContainer.innerHTML = topUsers.length ? '' : '<p class="hint">' + t('Aucune donnée') + '</p>';
    userStatsContainer.innerHTML += topUsers.map(([user, count]) => `
        <div class="stat-item">
            <span>${escapeHtml(user)}</span>
            <span class="count">${count}</span>
        </div>
    `).join('');
    
    // Update action stats
    const actionStatsContainer = document.getElementById('action-stats');
    const topActions = Object.entries(state.actionStats)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 5);
    
    actionStatsContainer.innerHTML = topActions.length ? '' : '<p class="hint">' + t('Aucune donnée') + '</p>';
    actionStatsContainer.innerHTML += topActions.map(([action, count]) => `
        <div class="stat-item">
            <span>${escapeHtml(action)}</span>
            <span class="count">${count}</span>
        </div>
    `).join('');
}

/**
 * Check for alerts
 */
function checkForAlerts() {
    fetch('/audit/alerts/check')
        .then(response => response.json())
        .then(data => {
            if (data.success && data.has_alerts) {
                state.alerts = data.alerts;
                displayAlerts(data.alerts);
            } else {
                state.alerts = [];
                document.getElementById('alerts-section').classList.add('hidden');
            }
        })
        .catch(error => console.error('Alert check error:', error));
}

/**
 * Display alerts
 */
function displayAlerts(alerts) {
    const section = document.getElementById('alerts-section');
    const container = document.getElementById('alerts-container');
    
    if (alerts.length === 0) {
        section.classList.add('hidden');
        return;
    }
    
    section.classList.remove('hidden');
    
    container.innerHTML = alerts.map(alert => `
        <div class="alert ${String(alert.severity).toUpperCase() === 'CRITICAL' || String(alert.severity).toUpperCase() === 'HIGH' ? 'alert-error' : 'alert-warning'}">
            <strong>${escapeHtml(alert.type)}</strong> · ${escapeHtml(alert.severity)}
            <div>${escapeHtml(alert.message)}</div>
        </div>
    `).join('');
}

/**
 * Load initial alerts
 */
function loadInitialAlerts() {
    checkForAlerts();
    setInterval(checkForAlerts, 10000); // Check every 10 seconds
}

/**
 * Show notification toast
 */
function showNotification(activity) {
    const level = activity.level || 'INFO';
    const type = level === 'ERROR' ? 'error' : level === 'WARNING' ? 'warning' : 'info';
    showMessage(activity.action ? t(activity.action) : t('Nouvel événement'), type);
}

/**
 * Toggle auto-scroll
 */
function toggleAutoScroll() {
    CONFIG.AUTO_SCROLL = !CONFIG.AUTO_SCROLL;
    document.getElementById('auto-scroll-btn').textContent = 
        CONFIG.AUTO_SCROLL ? t('Défilement auto : activé') : t('Défilement auto : désactivé');
}

/**
 * Clear live feed
 */
async function clearFeed() {
    if (await showConfirm(t('Vider le flux ?'), {okLabel: t('Vider')})) {
        state.feed = [];
        state.eventCount = 0;
        state.loginCount = 0;
        state.userStats = {};
        state.actionStats = {};
        rerenderFeed();
        updateLiveStats();
    }
}

/**
 * Pause monitoring
 */
function pauseMonitoring() {
    CONFIG.PAUSED = !CONFIG.PAUSED;
    const btn = document.getElementById('pause-btn');
    btn.textContent = CONFIG.PAUSED ? t('Reprendre') : t('Pause');
}

/**
 * Update connection status
 */
function updateConnectionStatus(connected) {
    const status = document.getElementById('connection-status');
    if (connected) {
        status.classList.remove('disconnected');
        status.classList.add('connected');
        status.textContent = t('En direct');
    } else {
        status.classList.add('disconnected');
        status.classList.remove('connected');
        status.textContent = t('Hors ligne');
    }
}

/**
 * Simplify action name
 */
function simplifyAction(action) {
    if (!action) return 'Unknown';
    
    if (action.includes('connexion')) return t('Tentative connexion');
    if (action.includes('déconnexion')) return t('Déconnexion');
    if (action.includes('Utilisateur')) return t('Gestion utilisateur');
    if (action.includes('mot de passe')) return t('Changement mot de passe');
    
    return action.substring(0, 30);
}

