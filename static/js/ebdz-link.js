// Page opened by the forum button (user script): links an ebdz topic to a series

function ebdzCandidatesBox() {
    return document.getElementById('ebdz-candidates');
}

async function loadEbdzCandidates(title) {
    const box = ebdzCandidatesBox();
    if (!box) return;
    const params = new URLSearchParams({ title: title || '' });
    const last = localStorage.getItem('ebdzLastSeries');
    if (last) params.set('last', last);
    try {
        const response = await fetch(`/api/ebdz/candidates?${params}`);
        const data = await response.json();
        const series = data.series || [];
        if (!series.length) {
            box.innerHTML = `<p class="text-faint">${t('Aucune série de la bibliothèque ne correspond : modifiez le titre ci-dessus.')}</p>`;
            return;
        }
        box.innerHTML = series.map(s => `
            <div class="ebdz-candidate">
                <div>
                    <strong>${escapeHtml(s.title)}</strong>
                    <span class="text-faint">· ${escapeHtml(s.library)}</span>
                    ${s.last ? `<span class="badge badge-info">${t('Dernière recherche ebdz')}</span>` : ''}
                    ${s.ebdz_url ? `<div class="text-faint ebdz-current">${t('Sujet actuel :')} ${escapeHtml(s.ebdz_url)}</div>` : ''}
                </div>
                <button type="button" class="btn btn-primary btn-sm" data-series-id="${s.id}" data-library-id="${s.library_id}">
                    ${s.ebdz_url ? t('Remplacer') : t('Associer')}
                </button>
            </div>`).join('');
        box.querySelectorAll('button[data-series-id]').forEach(btn =>
            btn.addEventListener('click', () => linkEbdzTopic(btn)));
    } catch (error) {
        box.innerHTML = `<p class="text-danger">❌ ${escapeHtml(error.message)}</p>`;
    }
}

async function linkEbdzTopic(btn) {
    const box = ebdzCandidatesBox();
    const seriesId = btn.dataset.seriesId;
    btn.disabled = true;
    try {
        const response = await fetch(`/api/ebdz/series/${seriesId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url: box.dataset.topicUrl })
        });
        const result = await response.json();
        if (!result.success) {
            throw new Error(result.error || t('Erreur {status}', {status: response.status}));
        }
        localStorage.removeItem('ebdzLastSeries');
        const sheet = `/library/${btn.dataset.libraryId}?series=${seriesId}`;
        box.innerHTML = `<p>✅ ${t('Sujet ebdz associé')}</p>
            <a class="btn btn-secondary btn-sm" href="${sheet}">${t('Ouvrir la fiche de la série')}</a>`;
    } catch (error) {
        btn.disabled = false;
        await showAlert(`❌ ${error.message}`);
    }
}

document.addEventListener('DOMContentLoaded', () => {
    const box = ebdzCandidatesBox();
    if (box) loadEbdzCandidates(box.dataset.topicTitle);
});
