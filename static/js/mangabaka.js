/**
 * MangaBaka API Integration
 * Functions to interact with MangaBaka API endpoints
 */

function mbEscape(text) {
    return String(text ?? '').replace(/[&<>"']/g, c => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function mbSafeUrl(url) {
    // N'autorise que les liens http(s) (pas de javascript:)
    return /^https?:\/\//i.test(url || '') ? mbEscape(url) : '#';
}

const MangaBakaAPI = {
    /**
     * Search for a manga on MangaBaka
     * @param {string} query - Manga title to search
     * @returns {Promise<Array>} Array of search results
     */
    async searchManga(query) {
        try {
            const response = await fetch(`/api/mangabaka/search?q=${encodeURIComponent(query)}`);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();
            return data.results || [];
        } catch (error) {
            console.error('MangaBaka search error:', error);
            return [];
        }
    },

    /**
     * Get detailed info for a manga
     * @param {string} urlOrTitle - MangaBaka id/URL or manga title
     * @param {boolean} byUrl - If true, treat input as URL, otherwise as title
     * @returns {Promise<Object>} Manga information object
     */
    async getMangaInfo(urlOrTitle, byUrl = false) {
        try {
            const param = byUrl ? `url=${encodeURIComponent(urlOrTitle)}` : `title=${encodeURIComponent(urlOrTitle)}`;
            const response = await fetch(`/api/mangabaka/info?${param}`);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();
            return data.info || null;
        } catch (error) {
            console.error('MangaBaka info error:', error);
            return null;
        }
    },

    /**
     * Enrich a series with MangaBaka data
     * @param {number} seriesId - Series ID to enrich
     * @param {string} searchValue - Title, MangaBaka id or URL
     * @param {string} searchBy - 'title', 'id' or 'url'
     * @returns {Promise<Object>} Enrichment result
     */
    async enrichSeries(seriesId, searchValue, searchBy = 'title') {
        try {
            const response = await fetch(`/api/mangabaka/enrich/${seriesId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    search_by: searchBy,
                    value: searchValue
                })
            });
            // Le serveur renvoie un message d'erreur explicite : le transmettre
            const data = await response.json().catch(() => null);
            if (!data) throw new Error(`HTTP ${response.status}`);
            return data;
        } catch (error) {
            console.error('Series enrichment error:', error);
            return { success: false, error: error.message };
        }
    },

    /**
     * Get series details including MangaBaka data
     * @param {number} seriesId - Series ID
     * @returns {Promise<Object>} Complete series information
     */
    async getSeriesWithMangaBaka(seriesId) {
        try {
            const response = await fetch(`/api/series/${seriesId}`);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return await response.json();
        } catch (error) {
            console.error('Series details error:', error);
            return null;
        }
    },

    /**
     * Batch enrich multiple series
     * @param {Array<number>} seriesIds - Array of series IDs
     * @param {string} searchBy - 'title' or 'url'
     * @returns {Promise<Object>} Batch enrichment result
     */
    async batchEnrichSeries(seriesIds) {
        // Lance la tâche de fond (202) ; 409 si une autre tâche lourde tourne
        try {
            const response = await fetch('/api/mangabaka/batch-enrich', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ series_ids: seriesIds })
            });
            return await response.json();
        } catch (error) {
            console.error('Batch enrichment error:', error);
            return { success: false, error: error.message };
        }
    },

    /**
     * Suit la tâche de fond en cours jusqu'à sa fin
     * @param {Function} onProgress - appelé avec l'état ({done, total, message})
     * @returns {Promise<Object>} état final ({result, error, ...})
     */
    async startScanAndWait(libraryId, onProgress) {
        // Lance le scan (tâche de fond) puis attend sa fin.
        // Retourne {success, series_count} ou {success: false, error}
        const response = await fetch(`/api/scan/${libraryId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({})
        });
        const start = await response.json();
        if (!start.success) return start;
        const state = await this.waitForTask(onProgress);
        if (state.error) return { success: false, error: state.error };
        return { success: true, series_count: (state.result || {}).series_count };
    },

    async waitForTask(onProgress) {
        while (true) {
            await new Promise(resolve => setTimeout(resolve, 2000));
            let state;
            try {
                const response = await fetch('/api/tasks/status');
                if (response.status === 401) {
                    // Session expirée : inutile de boucler indéfiniment
                    return { running: false, error: 'Session expirée, reconnectez-vous' };
                }
                if (!response.ok) continue; // erreur passagère : on réessaie
                state = await response.json();
            } catch (error) {
                continue; // coupure réseau passagère : on réessaie
            }
            if (onProgress) onProgress(state);
            if (!state.running) return state;
        }
    },

    /**
     * Display MangaBaka info card
     * @param {Object} mangabakaData - MangaBaka data object
     * @param {HTMLElement} container - Container to insert into
     */
    displayInfoCard(mangabakaData, container) {
        if (!mangabakaData || !mangabakaData.url) {
            container.innerHTML = '<p class="no-data">MangaBaka data not available</p>';
            return;
        }

        const html = `
            <div class="mangabaka-card">
                <h3>📚 MangaBaka Information</h3>
                <div class="info-grid">
                    ${mangabakaData.total_volumes ? `
                        <div class="info-item">
                            <span class="label">Total Volumes:</span>
                            <span class="value">${mbEscape(mangabakaData.total_volumes)}</span>
                        </div>
                    ` : ''}
                    ${mangabakaData.editor ? `
                        <div class="info-item">
                            <span class="label">Publisher:</span>
                            <span class="value">${mbEscape(mangabakaData.editor)}</span>
                        </div>
                    ` : ''}
                    ${mangabakaData.status ? `
                        <div class="info-item">
                            <span class="label">Status:</span>
                            <span class="value status-${mbEscape(mangabakaData.status.toLowerCase())}">${mbEscape(mangabakaData.status)}</span>
                        </div>
                    ` : ''}
                    ${mangabakaData.mangaka ? `
                        <div class="info-item">
                            <span class="label">Mangaka:</span>
                            <span class="value">${mbEscape(mangabakaData.mangaka)}</span>
                        </div>
                    ` : ''}
                    ${mangabakaData.year_start ? `
                        <div class="info-item">
                            <span class="label">Years:</span>
                            <span class="value">${mbEscape(mangabakaData.year_start)}${mangabakaData.year_end ? ` - ${mbEscape(mangabakaData.year_end)}` : ''}</span>
                        </div>
                    ` : ''}
                </div>
                <div class="action-buttons">
                    <a href="${mbSafeUrl(mangabakaData.url)}" target="_blank" rel="noopener noreferrer" class="btn btn-primary">
                        View on MangaBaka ↗️
                    </a>
                </div>
                ${mangabakaData.updated_at ? `
                    <small class="updated-at">Last updated: ${new Date(mangabakaData.updated_at).toLocaleDateString()}</small>
                ` : ''}
            </div>
        `;

        container.innerHTML = html;
    },

    /**
     * Show enrichment progress modal
     * @param {Array<number>} seriesIds - Series being enriched
     * @returns {Promise<Object>} Enrichment results
     */
    async showEnrichmentProgress(seriesIds) {
        // Create progress modal
        const modal = document.createElement('div');
        modal.className = 'modal active mangabaka-progress';
        modal.innerHTML = `
            <div class="modal-content" style="max-width: 520px">
                <div class="modal-header"><h2>Enrichissement MangaBaka</h2></div>
                <div class="progress"><div class="progress-fill" style="width: 0%"></div></div>
                <p class="progress-text text-muted" style="margin-top: 12px">Démarrage… <span class="count">0/${seriesIds.length}</span></p>
                <div class="modal-actions"></div>
            </div>
        `;
        document.body.appendChild(modal);

        const progressText = modal.querySelector('.progress-text');
        const progressFill = modal.querySelector('.progress-fill');

        // Lancer la tâche de fond puis suivre sa progression
        const start = await this.batchEnrichSeries(seriesIds);
        let results;
        if (!start.success) {
            progressText.textContent = start.error || 'Erreur inconnue';
            results = { success: false, error: start.error };
        } else {
            const state = await this.waitForTask(st => {
                if (st.total) {
                    progressFill.style.width = `${Math.round((st.done / st.total) * 100)}%`;
                    progressText.textContent = `${st.done}/${st.total}${st.message ? ` — ${st.message}` : ''}`;
                }
            });
            results = state.result || {};
            progressFill.style.width = '100%';
            progressText.innerHTML = state.error
                ? `<span class="text-danger">Erreur : ${mbEscape(state.error)}</span>`
                : `Terminé : <strong>${results.enriched_count}/${results.total}</strong> séries enrichies
                   ${results.failed_count > 0 ? `<br><span class="text-warning">${results.failed_count} non trouvée(s)</span>` : ''}`;
        }

        // Add close button
        const closeBtn = document.createElement('button');
        closeBtn.textContent = 'Fermer';
        closeBtn.className = 'btn btn-secondary';
        closeBtn.onclick = () => modal.remove();
        modal.querySelector('.modal-actions').appendChild(closeBtn);

        return results;
    },

    /**
     * Get search results for a series with preview info
     * @param {number} seriesId - Series ID
     * @param {string} overrideTitle - Optional title to search instead of series title
     * @returns {Promise<Object>} Search results with preview data
     */
    async getSearchResultsForSeries(seriesId, overrideTitle = null) {
        try {
            let url = `/api/mangabaka/search-results/${seriesId}`;
            if (overrideTitle) {
                url += `?title=${encodeURIComponent(overrideTitle)}`;
            }
            const response = await fetch(url);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return await response.json();
        } catch (error) {
            console.error('Search results error:', error);
            return { success: false, error: error.message, results: [] };
        }
    }
};

// Make available globally
window.MangaBakaAPI = MangaBakaAPI;
