/**
 * Results window of the deep scan: counts by file format and the files
 * that could not be measured (unreadable, PDF/EPUB, not analysed yet).
 *
 *   showDeepScanReport({libraryId, title, result})
 *
 * result: optional result of the scan that just ended (shown on top).
 * onSeries: optional function(seriesId) to open a series sheet (otherwise
 *   the series name links to its library page).
 * onReplace: optional function(file) to search a replacement on Prowlarr.
 */
(function () {
    const esc = text => String(text ?? '').replace(/[&<>"']/g, c => (
        {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const fmt = n => Number(n || 0).toLocaleString(uiLocale());

    function modal() {
        let el = document.getElementById('deep-scan-report-modal');
        if (!el) {
            el = document.createElement('div');
            el.className = 'modal';
            el.id = 'deep-scan-report-modal';
            el.innerHTML = `<div class="modal-content deep-scan-report">
                <button type="button" class="close-modal" aria-label="${t('Fermer')}">×</button>
                <div class="deep-scan-report-body"></div></div>`;
            el.addEventListener('click', e => {
                if (e.target === el || e.target.classList.contains('close-modal')) el.classList.remove('active');
            });
            document.addEventListener('keydown', e => {
                if (e.key === 'Escape') el.classList.remove('active');
            });
            document.body.appendChild(el);
        }
        return el;
    }

    function summaryHtml(result) {
        if (!result) return '';
        const parts = [
            [t('analysés'), result.measured], [t('déjà à jour'), result.already],
            [t('illisibles'), result.unreadable], [t('avec des pages abîmées'), result.damaged],
            [t('non analysables'), result.skipped],
            [t('absents du disque'), result.missing],
        ].filter(([, n]) => n);
        return `<p class="deep-scan-report-summary ${result.cancelled ? 'warn' : ''}">
            ${result.cancelled ? t('Analyse arrêtée.') : t('Analyse terminée.')}
            ${parts.map(([label, n]) => `<strong>${fmt(n)}</strong> ${esc(label)}`).join(' · ')}</p>`;
    }

    function formatsHtml(formats) {
        if (!formats.length) return `<p class="text-muted">${t('Aucun fichier')}</p>`;
        const cell = (n, cls = '') => `<td class="num ${n ? cls : 'text-faint'}">${fmt(n)}</td>`;
        return `<div class="table-scroll"><table class="table">
            <thead><tr><th>${t('Format')}</th><th class="num">${t('Fichiers')}</th>
                <th class="num">${t('Analysés')}</th><th class="num">${t('Illisibles')}</th>
                <th class="num">${t('Pages abîmées')}</th>
                <th class="num">${t('Non analysables')}</th><th class="num">${t('Pas encore analysés')}</th></tr></thead>
            <tbody>${formats.map(f => `<tr>
                <td><span class="badge">${esc(f.format.toUpperCase())}</span></td>
                ${cell(f.files)}${cell(f.measured)}${cell(f.unreadable, 'text-danger')}${cell(f.damaged, 'text-danger')}
                ${cell(f.not_measurable, 'text-warning')}${cell(f.pending)}</tr>`).join('')}</tbody>
        </table></div>`;
    }

    function filesHtml(files, total, limit, withError, onSeries, onReplace) {
        if (!total) return '';
        const more = total > files.length
            ? `<p class="text-faint">${t('{shown} premiers fichiers sur {total}', {shown: fmt(files.length), total: fmt(total)})}</p>` : '';
        return `<ul class="deep-scan-files">${files.map(f => `
            <li>
                <div class="deep-scan-file-name" title="${esc(f.filepath)}">${esc(f.filename)}</div>
                <div class="deep-scan-file-meta">
                    ${onSeries ? `<a href="#" data-series="${f.series_id}">${esc(f.series_title)}</a>`
                        : `<a href="/library/${f.library_id}?series=${f.series_id}">${esc(f.series_title)}</a>`}
                    · ${esc(f.library)}
                    <span class="mono">${esc(f.filepath)}</span>
                </div>
                ${withError && f.error ? `<div class="deep-scan-file-error">${esc(f.error)}</div>` : ''}
                ${withError && (f.damaged_pages || []).length ? `<div class="deep-scan-file-error">${
                    esc(t('Pages illisibles : {pages}', {pages: f.damaged_pages.join(', ')}))}</div>` : ''}
                ${withError && onReplace && f.volume_number != null ? `<button type="button" class="btn btn-secondary btn-sm"
                    data-replace="${files.indexOf(f)}">${t('Chercher un remplaçant')}</button>` : ''}
            </li>`).join('')}</ul>${more}`;
    }

    function section(title, help, body, open = false) {
        if (!body) return '';
        return `<details class="deep-scan-section" ${open ? 'open' : ''}>
            <summary>${title}</summary><p class="text-muted">${help}</p>${body}</details>`;
    }

    window.showDeepScanReport = async function ({libraryId = null, title = '', result = null,
                                                 onSeries = null, onReplace = null} = {}) {
        const el = modal();
        const body = el.querySelector('.deep-scan-report-body');
        body.innerHTML = `<div class="loading"><div class="spinner"></div></div>`;
        el.classList.add('active');
        let data;
        try {
            const response = await fetch('/api/deep-scan/report' + (libraryId ? `?library_id=${libraryId}` : ''));
            data = await response.json();
            if (!response.ok || !data.success) throw new Error(data.error || response.statusText);
        } catch (error) {
            body.innerHTML = `<p class="text-danger">${t('Erreur : {message}', {message: esc(error.message)})}</p>`;
            return;
        }
        const totals = data.totals;
        body.innerHTML = `
            <div class="modal-header">
                <h2 class="modal-title">${t('Résultats du scan approfondi')}</h2>
                <p class="modal-subtitle">${esc(title || t('Toutes les bibliothèques'))}</p>
            </div>
            ${summaryHtml(result)}
            <h3 class="deep-scan-report-h">${t('Par format')}</h3>
            ${formatsHtml(data.formats)}
            ${section(t('Fichiers illisibles ({count})', {count: fmt(totals.unreadable)}),
                t("L'archive n'a pas pu être ouverte, ou ses images n'ont pas pu être lues. Le fichier est peut-être abîmé ou incomplet."),
                totals.unreadable ? `<div data-list="unreadable">${filesHtml(data.unreadable, totals.unreadable, data.limit, true, onSeries, onReplace)}</div>` : '', true)}
            ${section(t('Pages abîmées ({count})', {count: fmt(totals.damaged)}),
                t("Certaines des premières pages n'ont pas pu être lues (image abîmée, page d'erreur enregistrée comme image…) : la résolution a été mesurée sur les autres. Seules les pages regardées par le scan sont vérifiées."),
                totals.damaged ? `<div data-list="damaged">${filesHtml(data.damaged, totals.damaged, data.limit, true, onSeries, onReplace)}</div>` : '', true)}
            ${section(t('Formats non analysables ({count})', {count: fmt(totals.not_measurable)}),
                t("PDF et EPUB ne sont pas des archives d'images : leur résolution vient seulement du tag du nom."),
                filesHtml(data.not_measurable, totals.not_measurable, data.limit, false, onSeries))}
            ${section(t('Pas encore analysés ({count})', {count: fmt(totals.pending)}),
                t('Fichiers ajoutés depuis le dernier scan approfondi, ou scan arrêté avant eux.'),
                filesHtml(data.pending, totals.pending, data.limit, false, onSeries))}
            ${!totals.unreadable && !totals.damaged && !totals.not_measurable && !totals.pending
                ? `<p class="deep-scan-report-ok">✅ ${t('Tous les fichiers ont été analysés.')}</p>` : ''}`;
        if (onReplace) {
            body.querySelectorAll('[data-list]').forEach(list => {
                const files = data[list.dataset.list];
                list.querySelectorAll('[data-replace]').forEach(button => button.addEventListener('click', () => {
                    el.classList.remove('active');
                    onReplace(files[Number(button.dataset.replace)]);
                }));
            });
        }
        if (onSeries) {
            body.querySelectorAll('a[data-series]').forEach(a => a.addEventListener('click', e => {
                e.preventDefault();
                el.classList.remove('active');
                onSeries(Number(a.dataset.series));
            }));
        }
    };
})();
