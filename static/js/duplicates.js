/**
 * Duplicates window of a library, in two tabs: the volumes present in
 * several files, and the series present several times under different names
 * (matched with the same MangaBaka series).
 *
 *   showDuplicates({libraryId, title, canEdit, onSeries, onDone})
 *
 * The copy suggested by the import rule (team and resolution) is selected;
 * when no copy is better, "Keep all" is selected and nothing is moved.
 * The copies not kept go to the _old_files folder of the import folder.
 * In the series tab, a group can be merged into one of its series (the plan
 * is shown first) or hidden when its series are not duplicates.
 */
(function () {
    const esc = text => String(text ?? '').replace(/[&<>"']/g, c => (
        {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const size = bytes => (typeof formatBytes === 'function' ? formatBytes(bytes) : `${bytes} B`);
    const TYPE_LABELS = {digital: 'Digital', 'scan-sp': 'Scan SP', 'scan-dp': 'Scan DP', scan: 'Scan'};

    function modal() {
        let el = document.getElementById('duplicates-modal');
        if (!el) {
            el = document.createElement('div');
            el.className = 'modal';
            el.id = 'duplicates-modal';
            el.innerHTML = `<div class="modal-content duplicates-window">
                <button type="button" class="close-modal" aria-label="${t('Fermer')}">×</button>
                <div class="duplicates-body"></div></div>`;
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

    function qualityText(q) {
        return [q.team, TYPE_LABELS[q.type], q.resolution ? t('{width} px', {width: q.resolution}) : '']
            .filter(Boolean).map(esc).join(' · ') || `<span class="text-faint">${t('inconnue')}</span>`;
    }

    function groupHtml(group, index, canEdit) {
        const name = `dup-${index}`;
        const volume = group.part_number
            ? t('Partie {part}, volume {volume}', {part: group.part_number, volume: group.volume_number})
            : t('Volume {volume}', {volume: group.volume_number});
        const rows = group.files.map(file => `<tr class="${file.keep && group.decided ? 'dup-keep' : ''}">
            ${canEdit ? `<td><input type="radio" name="${name}" value="${file.id}"
                ${file.keep && group.decided ? 'checked' : ''} aria-label="${t('Garder ce fichier')}"></td>` : ''}
            <td class="dup-file" title="${esc(file.filename)}">${esc(file.filename)}
                ${file.reason ? `<div class="text-faint dup-reason">${esc(file.reason)}</div>` : ''}</td>
            <td>${qualityText(file.quality)}</td>
            <td class="num">${esc(size(file.file_size))}</td>
            <td><span class="badge">${esc((file.format || '').toUpperCase())}</span></td>
        </tr>`).join('');
        return `<div class="dup-group" data-group="${index}">
            <div class="dup-head">
                <a href="#" class="dup-series" data-series="${group.series_id}">${esc(group.series_title)}</a>
                <span class="text-muted">${esc(volume)}</span>
                ${group.decided ? '' : `<span class="badge badge-warning">${t('À départager')}</span>`}
            </div>
            <div class="table-scroll"><table class="table dup-table"><tbody>${rows}
                ${canEdit ? `<tr><td><input type="radio" name="${name}" value="" ${group.decided ? '' : 'checked'}
                    aria-label="${t('Tout garder')}"></td><td colspan="4" class="text-muted">${t('Tout garder')}</td></tr>` : ''}
            </tbody></table></div>
        </div>`;
    }

    function seriesGroupHtml(group, index, canEdit) {
        const several = group.series.length > 2;
        const rows = group.series.map((s, i) => {
            const r = s.release || {};
            const width = !r.width_min ? '' : t('{width} px', {
                width: r.width_min === r.width_max ? r.width_min : `${r.width_min}-${r.width_max}`});
            const quality = [(r.teams || []).join(', '), (r.types || []).map(k => TYPE_LABELS[k]).join(', '), width]
                .filter(Boolean).map(esc).join(' · ');
            return `<tr>
                ${canEdit && !group.ignored ? `<td class="dup-pick"><label><input type="radio" name="merge-${index}" value="${s.id}" ${i ? '' : 'checked'}>
                    ${t('Garder')}</label>${several ? `<label><input type="checkbox" value="${s.id}" checked>
                    ${t('Inclure')}</label>` : ''}</td>` : ''}
                <td class="dup-file"><a href="#" class="dup-series" data-series="${s.id}">${esc(s.title)}</a>
                    ${s.matched ? '' : `<div class="text-faint dup-reason">${t('Sans fiche MangaBaka : rapprochée par son titre')}</div>`}</td>
                <td>${esc(s.library_name)}</td>
                <td>${t('{count} fichier(s)', {count: s.files})}
                    ${s.volumes ? `<div class="text-faint dup-reason">${t('Volumes : {list}', {list: esc(s.volumes)})}</div>` : ''}</td>
                <td>${quality || `<span class="text-faint">${t('inconnue')}</span>`}</td>
                <td class="num">${esc(size(s.size))}</td>
            </tr>`;
        }).join('');
        const url = /^https?:\/\//.test(group.mangabaka_url || '') ? group.mangabaka_url : '';
        const buttons = !canEdit ? '' : group.ignored
            ? `<button type="button" class="btn btn-secondary btn-sm" data-ignore="${index}">${t('Remettre dans la liste')}</button>`
            : `<button type="button" class="btn btn-secondary btn-sm" data-ignore="${index}">${t('Ce ne sont pas des doublons')}</button>
               <button type="button" class="btn btn-sm" data-merge="${index}">${t('Fusionner…')}</button>`;
        return `<div class="dup-group" data-series-group="${index}">
            <div class="dup-head">
                <span class="badge">${group.same_mangabaka ? t('Même fiche MangaBaka') : t('Titres équivalents')}</span>
                <span class="text-muted">${group.common_volumes
                    ? t('{count} volume(s) en commun', {count: group.common_volumes})
                    : t('Aucun volume en commun')}</span>
                ${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">MangaBaka</a>` : ''}
            </div>
            <div class="table-scroll"><table class="table dup-table dup-series-table${canEdit && !group.ignored ? ' dup-editable' : ''}"><tbody>${rows}</tbody></table></div>
            ${buttons ? `<div class="dup-actions">${buttons}</div>` : ''}
            <div class="dup-plan"></div>
        </div>`;
    }

    const ACTION_TITLES = {
        move: () => t('Déplacés dans le dossier gardé'),
        replace: () => t('Meilleurs que le fichier du dossier gardé, qui part dans _old_files'),
        set_aside: () => t('Pas meilleurs que le fichier du dossier gardé : partent dans _old_files'),
        keep_both: () => t('Même numéro mais contenu peut-être différent (chapitres, autre édition) : les deux sont gardés'),
    };

    function planHtml(plan) {
        const sections = Object.keys(ACTION_TITLES).map(kind => {
            const actions = plan.actions.filter(a => a.action === kind);
            if (!actions.length) return '';
            const rows = actions.map(a => `<li>${esc(a.file.filename)} <span class="text-faint">${qualityText(a.file.quality)}</span>
                ${a.other ? `<div class="text-faint dup-reason">${t('Dossier gardé : {file}', {file: esc(a.other.filename)})} — ${esc(a.reason)}</div>` : ''}</li>`).join('');
            return `<details ${actions.length <= 5 ? 'open' : ''}><summary>${ACTION_TITLES[kind]()} : <strong>${actions.length}</strong></summary><ul>${rows}</ul></details>`;
        }).join('');
        return `<h3>${t('Fusion dans « {title} »', {title: esc(plan.target.title)})}</h3>
            ${sections || `<p class="text-muted">${t('Aucun fichier à déplacer : seules les fiches vides sont retirées.')}</p>`}
            <p class="text-muted dup-reason">${t('Les fichiers gardent leur nom. Les dossiers vidés et leurs fiches sont retirés ; ce qu\'il y reste (image, notes…) va dans _old_files. Rien n\'est supprimé.')}</p>
            <div class="dup-actions"><button type="button" class="btn btn-secondary btn-sm" data-plan-cancel>${t('Annuler')}</button>
                <button type="button" class="btn btn-sm" data-plan-apply>${t('Fusionner')}</button></div>`;
    }

    async function post(url, payload) {
        const response = await fetch(url, {
            method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
        // An HTML error page (unknown route, proxy...) is not JSON
        const result = await response.json().catch(() => null);
        if (!response.ok || !result) {
            throw new Error((result && result.error) || t('Erreur serveur {status}: {text}', {status: response.status, text: response.statusText}));
        }
        return result;
    }

    // Series chosen in a group: the one kept and those merged into it
    function mergeChoice(element) {
        const keep = Number(element.querySelector('input[type=radio]:checked').value);
        const boxes = [...element.querySelectorAll('input[type=checkbox]')];
        const chosen = boxes.length ? boxes.filter(b => b.checked)
            : [...element.querySelectorAll('input[type=radio]')];
        return {keep, series: [...new Set([keep, ...chosen.map(input => Number(input.value))])]};
    }

    async function previewMerge(options, element) {
        const url = `/api/library/${options.libraryId}/duplicate-series/merge`;
        const choice = mergeChoice(element);
        const area = element.querySelector('.dup-plan');
        if (choice.series.length < 2) {
            await showAlert(t('Cochez au moins une autre série à fusionner.'));
            return;
        }
        const button = element.querySelector('[data-merge]');
        button.disabled = true;
        try {
            area.innerHTML = planHtml(await post(url, {...choice, preview: true}));
        } catch (error) {
            area.innerHTML = '';
            await showAlert('❌ ' + error.message);
            return;
        } finally {
            button.disabled = false;
        }
        // The plan shown is the plan applied: another choice needs a new plan
        element.querySelectorAll('.dup-pick input').forEach(input => { input.onchange = () => { area.innerHTML = ''; }; });
        area.querySelector('[data-plan-cancel]').addEventListener('click', () => { area.innerHTML = ''; });
        area.querySelector('[data-plan-apply]').addEventListener('click', () => applyMerge(options, element, url, choice));
        area.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    }

    async function applyMerge(options, element, url, choice) {
        const apply = element.querySelector('[data-plan-apply]');
        element.querySelectorAll('button, input').forEach(control => { control.disabled = true; });
        try {
            await post(url, choice);
            const state = await MangaBakaAPI.waitForTask(st => {
                if (st.total) apply.textContent = t('Fusion {done}/{total}…', {done: st.done, total: st.total});
            });
            if (typeof markTaskSeen === 'function') markTaskSeen(state);
            if (state.error) throw new Error(state.error);
            const r = state.result || {};
            const errors = r.errors || [];
            let message = (errors.length ? '⚠️ ' : '✅ ') + t('{moved} fichier(s) déplacé(s) dans le dossier gardé, {aside} mis dans _old_files.',
                {moved: r.moved || 0, aside: r.set_aside || 0});
            if (errors.length) message += '\n' + t('Erreurs :') + '\n' + errors.join('\n');
            await showAlert(message);
        } catch (error) {
            await showAlert('❌ ' + error.message);
        }
        if (options.onDone) options.onDone();
        if (modal().classList.contains('active')) render(options, 'series');
    }

    function bindSeriesTab(options, groups, body) {
        body.querySelectorAll('[data-merge]').forEach(button =>
            button.addEventListener('click', () => previewMerge(options, button.closest('.dup-group'))));
        body.querySelectorAll('[data-ignore]').forEach(button => button.addEventListener('click', async () => {
            const group = groups[Number(button.dataset.ignore)];
            button.disabled = true;
            try {
                await post(`/api/library/${options.libraryId}/duplicate-series/ignore`,
                    {series: group.series.map(s => s.id), ignored: !group.ignored});
                render(options, 'series');
            } catch (error) {
                button.disabled = false;
                await showAlert('❌ ' + error.message);
            }
        }));
    }

    function seriesTabHtml(data, canEdit) {
        const all = (data.groups || []).map((group, index) => ({group, html: seriesGroupHtml(group, index, canEdit)}));
        const groups = all.filter(item => !item.group.ignored);
        const hidden = all.filter(item => item.group.ignored);
        return `<p class="text-muted dup-intro">${groups.length
                ? t('{count} œuvre(s) présentes dans plusieurs dossiers, dans cette bibliothèque ou une autre, quel que soit leur titre (français, japonais, avec des points…). Plusieurs éditions d\'une même œuvre peuvent partager une fiche MangaBaka : vérifiez avant de fusionner.', {count: groups.length})
                : t('Aucune série en double dans cette bibliothèque.')}</p>
            ${data.unmatched ? `<p class="text-faint dup-intro">${t('{count} série(s) sans fiche MangaBaka : elles sont comparées seulement par leur titre. Le bouton Enrichir peut leur en trouver une.', {count: data.unmatched})}</p>` : ''}
            ${canEdit && groups.length && !data.import_path_set ? `<p class="text-danger">${t("Indiquez d'abord un répertoire d'import (page Import) : les fichiers retirés vont dans son dossier _old_files")}</p>` : ''}
            <div class="dup-list">${groups.map(item => item.html).join('')}</div>
            ${hidden.length ? `<details class="dup-hidden"><summary>${t('{count} groupe(s) masqué(s) : pas des doublons', {count: hidden.length})}</summary>
                <div class="dup-list">${hidden.map(item => item.html).join('')}</div></details>` : ''}`;
    }

    let lastRequest = 0;

    async function render(options, tab = 'volumes') {
        const el = modal();
        const body = el.querySelector('.duplicates-body');
        const request = ++lastRequest;
        const tabButton = (key, label) => `<button type="button" class="tab ${tab === key ? 'active' : ''}"
            role="tab" aria-selected="${tab === key}" data-tab="${key}">${label}</button>`;
        const header = `<h2 class="modal-title">${t('Doublons')} · ${esc(options.title || '')}</h2>
            <div class="tabs dup-tabs" role="tablist">${tabButton('volumes', t('Volumes en double'))}${tabButton('series', t('Séries en double'))}</div>`;
        const show = html => {
            body.innerHTML = header + html;
            body.querySelectorAll('[data-tab]').forEach(button =>
                button.addEventListener('click', () => render(options, button.dataset.tab)));
            body.querySelectorAll('.dup-series').forEach(link => link.addEventListener('click', e => {
                e.preventDefault();
                if (options.onSeries) {
                    el.classList.remove('active');
                    options.onSeries(Number(link.dataset.series));
                }
            }));
        };
        show('<div class="loading"><div class="spinner"></div></div>');
        el.classList.add('active');
        let data;
        try {
            const response = await fetch(`/api/library/${options.libraryId}/${tab === 'series' ? 'duplicate-series' : 'duplicates'}`);
            data = await response.json();
            if (!response.ok) throw new Error(data.error || response.status);
        } catch (error) {
            if (request === lastRequest) show(`<p class="text-danger">${esc(error.message)}</p>`);
            return;
        }
        if (request !== lastRequest) return;  // another tab was opened meanwhile
        if (tab === 'series') {
            show(seriesTabHtml(data, options.canEdit));
            bindSeriesTab(options, data.groups || [], body);
            return;
        }
        const groups = data.groups || [];
        const canEdit = options.canEdit && groups.length;
        show(`<p class="text-muted dup-intro">${groups.length
                ? t('{count} volume(s) présents en plusieurs fichiers. Le fichier proposé suit la règle de l\'import (team et résolution, jamais la taille) ; quand aucun n\'est meilleur, tout est gardé par défaut.', {count: groups.length})
                : t('Aucun volume en plusieurs fichiers dans cette bibliothèque.')}</p>
            ${canEdit && !data.import_path_set ? `<p class="text-danger">${t("Indiquez d'abord un répertoire d'import (page Import) : les fichiers retirés vont dans son dossier _old_files")}</p>` : ''}
            <div class="dup-list">${groups.map((g, i) => groupHtml(g, i, canEdit)).join('')}</div>
            ${canEdit ? `<div class="form-actions"><span class="text-muted dup-note">${t('Les fichiers non gardés sont déplacés dans le dossier _old_files du répertoire d\'import, jamais supprimés.')}</span>
                <button type="button" class="btn" id="dup-apply" ${data.import_path_set ? '' : 'disabled'}>${t('Retirer les fichiers non gardés')}</button></div>` : ''}`);
        const apply = body.querySelector('#dup-apply');
        if (apply) apply.addEventListener('click', () => resolve(options, groups, body));
    }

    async function resolve(options, groups, body) {
        const keep = groups.map((g, i) => body.querySelector(`input[name="dup-${i}"]:checked`)?.value)
            .filter(Boolean).map(Number);
        if (!keep.length) {
            await showAlert(t('Aucun fichier à retirer : choisissez le fichier à garder pour au moins un volume.'));
            return;
        }
        const others = groups.reduce((n, g, i) =>
            n + (body.querySelector(`input[name="dup-${i}"]:checked`)?.value ? g.files.length - 1 : 0), 0);
        if (!await showConfirm(t('Retirer {count} fichier(s) de la bibliothèque ? Ils sont déplacés dans le dossier _old_files du répertoire d\'import.', {count: others}))) return;
        try {
            const response = await fetch(`/api/library/${options.libraryId}/duplicates/resolve`, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({keep}),
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || response.status);
            let message = t('{count} fichier(s) déplacé(s) dans {folder}', {count: result.moved, folder: result.folder});
            if ((result.errors || []).length) message += '\n' + t('Erreurs :') + '\n' + result.errors.join('\n');
            await showAlert(message);
        } catch (error) {
            await showAlert('❌ ' + error.message);
        }
        if (options.onDone) options.onDone();
        render(options);
    }

    window.showDuplicates = options => render(options);
})();
