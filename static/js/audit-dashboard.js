/**
 * Audit Dashboard JavaScript
 * Manages dashboard initialization, data fetching, and chart updates
 */

// Chart instances
let charts = {};

// Dark theme colours (see app.css)
const THEME = {
    accent: '#8b7cf6',
    accentSoft: 'rgba(139, 124, 246, 0.18)',
    danger: '#f87171',
    success: '#34d399',
    palette: ['#8b7cf6', '#60a5fa', '#34d399', '#fbbf24', '#f87171', '#f472b6', '#2dd4bf']
};

if (window.Chart) {
    Chart.defaults.color = '#9aa1b2';
    Chart.defaults.borderColor = 'rgba(255, 255, 255, 0.06)';
    Chart.defaults.font.family = getComputedStyle(document.documentElement).getPropertyValue('--font') || 'system-ui';
    Chart.defaults.plugins.legend.labels.boxWidth = 12;
    Chart.defaults.maintainAspectRatio = false;
}

// Initialize dashboard on page load
document.addEventListener('DOMContentLoaded', function() {
    
    // Load initial data
    refreshDashboard();
    
    // Auto-refresh every 30 seconds
    setInterval(refreshDashboard, 30000);
});

/**
 * Refresh all dashboard data
 */
function refreshDashboard() {
    showLoadingSpinner(true);
    
    const days = document.getElementById('days-selector').value;
    
    fetch(`/audit/dashboard-data?days=${days}`)
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                updateDashboardContent(data.data);
                updateCharts(data.data);
                updateTables(data.data);
            } else {
                console.error('❌ Dashboard error:', data.error);
                showError(data.error);
            }
        })
        .catch(error => {
            console.error('❌ Fetch error:', error);
            showError(t('Erreur lors du chargement des données'));
        })
        .finally(() => showLoadingSpinner(false));
}

/**
 * Update quick stats cards
 */
function updateDashboardContent(data) {
    const stats = data.quick_stats || {};
    
    document.getElementById('stat-total-events').textContent = stats.total_events || 0;
    document.getElementById('stat-failed-logins').textContent = stats.failed_logins || 0;
    document.getElementById('stat-users').textContent = stats.unique_users || 0;
    document.getElementById('stat-ips').textContent = stats.unique_ips || 0;
    document.getElementById('stat-user-creates').textContent = stats.user_creations || 0;
    document.getElementById('stat-user-deletes').textContent = stats.user_deletions || 0;
}

/**
 * Update all charts
 */
function updateCharts(data) {
    
    // Activity Trend Chart
    updateActivityTrendChart(data.activity_trend || {});
    
    // Failed Login Chart
    updateFailedLoginChart(data.failed_login_trend || {});
    
    // Action Distribution Chart
    updateActionDistributionChart(data.action_distribution || {});
    
    // User Activity Chart
    updateUserActivityChart(data.user_activity || {});
}

/**
 * Update activity trend line chart
 */
function updateActivityTrendChart(trend) {
    const ctx = document.getElementById('activity-trend-chart');
    if (!ctx) return;
    
    const dates = Object.keys(trend).sort();
    const values = dates.map(date => trend[date]);
    
    if (charts.activityTrend) {
        charts.activityTrend.data.labels = dates;
        charts.activityTrend.data.datasets[0].data = values;
        charts.activityTrend.update();
    } else {
        charts.activityTrend = new Chart(ctx, {
            type: 'line',
            data: {
                labels: dates,
                datasets: [{
                    label: t('Événements d\'activité'),
                    data: values,
                    borderColor: THEME.accent,
                    backgroundColor: THEME.accentSoft,
                    pointRadius: 2,
                    tension: 0.3,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false }
                },
                scales: {
                    y: { beginAtZero: true }
                }
            }
        });
    }
}

/**
 * Update failed login chart
 */
function updateFailedLoginChart(trend) {
    const ctx = document.getElementById('failed-login-chart');
    if (!ctx) return;
    
    const dates = Object.keys(trend).sort();
    const values = dates.map(date => trend[date]);
    
    if (charts.failedLogin) {
        charts.failedLogin.data.labels = dates;
        charts.failedLogin.data.datasets[0].data = values;
        charts.failedLogin.update();
    } else {
        charts.failedLogin = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: dates,
                datasets: [{
                    label: t('Tentatives échouées'),
                    data: values,
                    backgroundColor: THEME.danger,
                    borderRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false }
                },
                scales: {
                    y: { beginAtZero: true }
                }
            }
        });
    }
}

/**
 * Update action distribution pie chart
 */
function updateActionDistributionChart(distribution) {
    const ctx = document.getElementById('action-distribution-chart');
    if (!ctx) return;
    
    const labels = Object.keys(distribution).map(label => t(label));
    const values = Object.values(distribution);
    
    const colors = THEME.palette;
    
    if (charts.actionDistribution) {
        charts.actionDistribution.data.labels = labels;
        charts.actionDistribution.data.datasets[0].data = values;
        charts.actionDistribution.update();
    } else {
        charts.actionDistribution = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: values,
                    backgroundColor: colors.slice(0, labels.length),
                    borderColor: '#161920',
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { position: 'right' }
                }
            }
        });
    }
}

/**
 * Update user activity bar chart
 */
function updateUserActivityChart(userActivity) {
    const ctx = document.getElementById('user-activity-chart');
    if (!ctx) return;
    
    const users = Object.keys(userActivity);
    const counts = Object.values(userActivity);
    
    if (charts.userActivity) {
        charts.userActivity.data.labels = users;
        charts.userActivity.data.datasets[0].data = counts;
        charts.userActivity.update();
    } else {
        charts.userActivity = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: users,
                datasets: [{
                    label: t('Nombre d\'événements'),
                    data: counts,
                    backgroundColor: THEME.accent,
                    borderRadius: 4
                }]
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false }
                },
                scales: {
                    x: { beginAtZero: true }
                }
            }
        });
    }
}

/**
 * Update data tables
 */
function updateTables(data) {
    updateIPStatsTable(data.ip_statistics || {});
    updateActivityTable(data.recent_activity || []);
}

/**
 * Update IP statistics table
 */
function updateIPStatsTable(ipStats) {
    const tbody = document.getElementById('ip-stats-body');
    const table = document.getElementById('ip-stats-table');
    
    if (!tbody) return;
    
    const ips = Object.keys(ipStats);
    const total = Object.values(ipStats).reduce((a, b) => a + b, 0);
    
    if (ips.length === 0) {
        tbody.innerHTML = '<tr><td colspan="3" class="no-data">' + t('Aucune donnée') + '</td></tr>';
        return;
    }
    
    tbody.innerHTML = ips.map(ip => {
        const count = ipStats[ip];
        const percentage = ((count / total) * 100).toFixed(1);
        return `
            <tr>
                <td class="mono">${escapeHtml(ip)}</td>
                <td class="num">${count}</td>
                <td>
                    <div class="share">
                        <div class="progress"><div class="progress-fill" style="width: ${percentage}%"></div></div>
                        <span>${percentage} %</span>
                    </div>
                </td>
            </tr>
        `;
    }).join('');
}

/**
 * Update recent activity table
 */
function updateActivityTable(activities) {
    const tbody = document.getElementById('activity-body');
    
    if (!tbody) return;
    
    if (activities.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="no-data">' + t('Aucune activité') + '</td></tr>';
        return;
    }
    
    tbody.innerHTML = activities.slice(0, 50).map(activity => {
        const timestamp = new Date(activity.timestamp).toLocaleString(uiLocale());
        const level = activity.level || 'INFO';
        return `
            <tr>
                <td class="nowrap text-muted">${escapeHtml(timestamp)}</td>
                <td>${escapeHtml(activity.username || '–')}</td>
                <td>${escapeHtml(activity.action ? t(activity.action) : '–')}</td>
                <td class="mono">${escapeHtml(activity.ip_address || '–')}</td>
                <td>${levelBadge(level)}</td>
            </tr>
        `;
    }).join('');
}

/**
 * Update dashboard when period changes
 */
function updateDashboard() {
    refreshDashboard();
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

/**
 * Show error message
 */
function showError(message) {
    showMessage(t('Erreur :') + ' ' + message, 'error', 6000);
}

/**
 * Level badge (INFO, WARNING, ERROR) — shared with the export
 */
function levelBadge(level) {
    const cls = level === 'ERROR' ? 'badge-danger' : level === 'WARNING' ? 'badge-warning' : 'badge-info';
    return `<span class="badge ${cls}">${escapeHtml(level)}</span>`;
}

/**
 * Open export dialog
 */
function openExport() {
    window.location.href = '/audit/export';
}

