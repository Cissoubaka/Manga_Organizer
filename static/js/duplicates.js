/**
 * Duplicates window: volumes present in several files in a library.
 *
 *   showDuplicates({libraryId, title, canEdit, onSeries, onDone})
 *
 * The copy suggested by the import rule (team and resolution) is selected;
 * when no copy is better, "Keep all" is selected and nothing is moved.
 * The copies not kept go to the _old_files folder of the import folder.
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

    async function render(options) {
        const el = modal();
        const body = el.querySelector('.duplicates-body');
        body.innerHTML = `<h2 class="modal-title">${t('Doublons')} · ${esc(options.title || '')}</h2>
            <div class="loading"><div class="spinner"></div></div>`;
        el.classList.add('active');
        let data;
        try {
            const response = await fetch(`/api/library/${options.libraryId}/duplicates`);
            data = await response.json();
            if (!response.ok) throw new Error(data.error || response.status);
        } catch (error) {
            body.innerHTML = `<h2 class="modal-title">${t('Doublons')}</h2><p class="text-danger">${esc(error.message)}</p>`;
            return;
        }
        const groups = data.groups || [];
        const canEdit = options.canEdit && groups.length;
        body.innerHTML = `<h2 class="modal-title">${t('Doublons')} · ${esc(options.title || '')}</h2>
            <p class="text-muted dup-intro">${groups.length
                ? t('{count} volume(s) présents en plusieurs fichiers. Le fichier proposé suit la règle de l\'import (team et résolution, jamais la taille) ; quand aucun n\'est meilleur, tout est gardé par défaut.', {count: groups.length})
                : t('Aucun volume en plusieurs fichiers dans cette bibliothèque.')}</p>
            ${canEdit && !data.import_path_set ? `<p class="text-danger">${t("Indiquez d'abord un répertoire d'import (page Import) : les fichiers retirés vont dans son dossier _old_files")}</p>` : ''}
            <div class="dup-list">${groups.map((g, i) => groupHtml(g, i, canEdit)).join('')}</div>
            ${canEdit ? `<div class="form-actions"><span class="text-muted dup-note">${t('Les fichiers non gardés sont déplacés dans le dossier _old_files du répertoire d\'import, jamais supprimés.')}</span>
                <button type="button" class="btn" id="dup-apply" ${data.import_path_set ? '' : 'disabled'}>${t('Retirer les fichiers non gardés')}</button></div>` : ''}`;

        body.querySelectorAll('.dup-series').forEach(link => link.addEventListener('click', e => {
            e.preventDefault();
            if (options.onSeries) {
                el.classList.remove('active');
                options.onSeries(Number(link.dataset.series));
            }
        }));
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

    window.showDuplicates = render;
})();
