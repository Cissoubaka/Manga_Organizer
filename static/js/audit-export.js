/**
 * Export & Reporting JavaScript
 * Handle filtering, preview, and export functionality
 */

// State
const exportState = {
    filters: {
        date_from: '',
        date_to: '',
        username: '',
        action: '',
        ip_address: '',
        level: ''
    },
    previewData: [],
    recentExports: []
};

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    loadFilters();
    loadRecentExports();
    setDefaultDates();
});

/**
 * Set default dates (last 7 days)
 */
function setDefaultDates() {
    const to = new Date();
    const from = new Date(to.getTime() - 7 * 24 * 60 * 60 * 1000);
    
    document.getElementById('date-from').valueAsDate = from;
    document.getElementById('date-to').valueAsDate = to;
}

/**
 * Load available filters from server
 */
function loadFilters() {
    fetch('/audit/filters')
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                populateFilterSelects(data.filters);
            }
        })
        .catch(error => console.error('Filter load error:', error));
}

/**
 * Populate filter dropdown selects
 */
function populateFilterSelects(filters) {
    // Users
    const userSelect = document.getElementById('user-filter');
    filters.usernames.forEach(user => {
        const option = document.createElement('option');
        option.value = user;
        option.textContent = user;
        userSelect.appendChild(option);
    });
    
    // IPs
    const ipSelect = document.getElementById('ip-filter');
    filters.ips.forEach(ip => {
        const option = document.createElement('option');
        option.value = ip;
        option.textContent = ip;
        ipSelect.appendChild(option);
    });
    
    // Actions
    const actionSelect = document.getElementById('action-filter');
    filters.actions.forEach(action => {
        const option = document.createElement('option');
        option.value = action;
        option.textContent = action.substring(0, 50);
        actionSelect.appendChild(option);
    });
}

/**
 * Collect current filters
 */
function collectFilters() {
    exportState.filters = {
        date_from: document.getElementById('date-from').value,
        date_to: document.getElementById('date-to').value,
        username: document.getElementById('user-filter').value,
        action: document.getElementById('action-filter').value,
        ip_address: document.getElementById('ip-filter').value,
        level: document.getElementById('level-filter').value
    };
    
    return exportState.filters;
}

/**
 * Preview data with current filters
 */
function previewData() {
    const filters = collectFilters();
    
    showLoadingSpinner(true);
    
    fetch('/audit/export/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filters: filters, limit: 100 })
    })
    .then(response => response.json())
    .then(data => {
        if (data.success) {
            exportState.previewData = data.data;
            displayPreview(data);
        } else {
            showMessage(t('Erreur :') + ' ' + data.error, 'error', 6000);
        }
    })
    .catch(error => console.error('Preview error:', error))
    .finally(() => showLoadingSpinner(false));
}

/**
 * Display preview
 */
function displayPreview(data) {
    const previewSection = document.getElementById('preview-section');
    const tbody = document.getElementById('preview-body');
    
    document.getElementById('record-count').textContent = data.total_records;
    document.getElementById('preview-count').textContent = data.preview_count;
    
    tbody.innerHTML = data.data.map(record => `
        <tr>
            <td class="nowrap text-muted">${escapeHtml(new Date(record.timestamp).toLocaleString(uiLocale()))}</td>
            <td>${escapeHtml(record.username || '–')}</td>
            <td>${escapeHtml(record.action ? t(record.action) : '–')}</td>
            <td class="mono">${escapeHtml(record.ip_address || '–')}</td>
            <td>${levelBadge(record.level || 'INFO')}</td>
        </tr>
    `).join('');
    
    previewSection.classList.remove('hidden');
    updateStatsDisplay(data);
}

/**
 * Update stats display
 */
function updateStatsDisplay(data) {
    document.getElementById('stat-records').textContent = data.total_records;
    
    // Count unique users and IPs
    const uniqueUsers = new Set(data.data.map(d => d.username));
    const uniqueIPs = new Set(data.data.map(d => d.ip_address));
    
    document.getElementById('stat-users').textContent = uniqueUsers.size;
    document.getElementById('stat-ips').textContent = uniqueIPs.size;
    
    // Calculate timespan
    if (data.data.length > 0) {
        const timestamps = data.data.map(d => new Date(d.timestamp));
        const oldest = new Date(Math.min(...timestamps));
        const newest = new Date(Math.max(...timestamps));
        const hours = Math.ceil((newest - oldest) / (1000 * 60 * 60));
        
        document.getElementById('stat-duration').textContent = 
            hours > 24 ? t('{count} jours', {count: Math.ceil(hours / 24)}) : t('{count} heures', {count: hours});
    }
}

/**
 * Close preview
 */
function closePreview() {
    document.getElementById('preview-section').classList.add('hidden');
}

/**
 * Download report
 */
function downloadReport() {
    const filters = collectFilters();
    const format = document.querySelector('input[name="format"]:checked').value;
    
    showLoadingSpinner(true);
    
    const endpoint = `/audit/export/${format}`;
    
    fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filters: filters })
    })
    .then(async response => {
        const type = response.headers.get('Content-Type') || '';
        if (response.ok && type.includes('application/pdf')) {
            // The PDF arrives as binary: file name in Content-Disposition
            const disposition = response.headers.get('Content-Disposition') || '';
            const match = disposition.match(/filename="?([^";]+)"?/);
            return { success: true, blob: await response.blob(),
                     filename: match ? match[1] : 'audit_report.pdf' };
        }
        return response.json();
    })
    .then(data => {
        if (data.success) {
            if (data.blob) {
                downloadBlob(data.blob, data.filename);
            } else {
                downloadTextFile(data.data, data.filename, format);
            }
            
            addToRecentExports(format, data.filename);
        } else {
            showMessage(t('Erreur :') + ' ' + data.error, 'error', 6000);
        }
    })
    .catch(error => {
        console.error('Download error:', error);
        showMessage(t('Erreur lors du téléchargement'), 'error', 6000);
    })
    .finally(() => showLoadingSpinner(false));
}

/**
 * Download text file (CSV/JSON)
 */
function downloadTextFile(content, filename, format) {
    const mimeType = format === 'csv' ? 'text/csv' : 'application/json';
    const text = typeof content === 'string' ? content : JSON.stringify(content, null, 2);
    downloadBlob(new Blob([text], { type: mimeType }), filename);
}

function downloadBlob(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
}

/**
 * Add to recent exports list
 */
function addToRecentExports(format, filename) {
    const export_item = {
        format: format,
        filename: filename,
        timestamp: new Date().toLocaleString(uiLocale())
    };
    
    exportState.recentExports.unshift(export_item);
    if (exportState.recentExports.length > 10) {
        exportState.recentExports.pop();
    }
    
    // Save to localStorage
    try {
        localStorage.setItem('recentExports', JSON.stringify(exportState.recentExports));
    } catch (e) {
        console.error('localStorage save error:', e);
    }
    
    renderRecentExports();
}

/**
 * Render recent exports
 */
function renderRecentExports() {
    const container = document.getElementById('downloads-list');
    
    if (exportState.recentExports.length === 0) {
        container.innerHTML = '<p class="hint">' + t('Aucun export récent') + '</p>';
        return;
    }
    
    container.innerHTML = exportState.recentExports.map((item, index) => `
        <div class="export-item">
            <span class="badge badge-accent">${escapeHtml(String(item.format).toUpperCase())}</span>
            <span class="export-name mono">${escapeHtml(item.filename)}</span>
            <span class="export-meta">${escapeHtml(item.timestamp)}</span>
        </div>
    `).join('');
}

/**
 * Load recent exports from localStorage
 */
function loadRecentExports() {
    const saved = localStorage.getItem('recentExports');
    if (saved) {
        try {
            exportState.recentExports = JSON.parse(saved);
            renderRecentExports();
        } catch (e) {
            console.error('Load recent exports error:', e);
        }
    }
}

/**
 * Show/hide loading spinner
 */
function showLoadingSpinner(show) {
    const spinner = document.getElementById('loading-spinner');
    if (spinner) {
        spinner.classList.toggle('hidden', !show);
    }
}


function levelBadge(level) {
    const cls = level === 'ERROR' ? 'badge-danger' : level === 'WARNING' ? 'badge-warning' : 'badge-info';
    return `<span class="badge ${cls}">${escapeHtml(level)}</span>`;
}
