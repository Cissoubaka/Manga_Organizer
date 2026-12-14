/**
 * Message and confirmation windows in the site theme, centred on the page.
 * They replace the browser's alert() and confirm():
 *
 *   await showAlert('✅ ' + message);     // resolves when closed
 *   if (!await showConfirm(question, {danger: true, okLabel: label})) return;
 *
 * A leading ❌ ✅ ⚠️ ℹ️ 🧹 sets the kind of message (colour and icon) and is
 * removed from the text. Windows opened while another one is shown wait
 * for it to close.
 */
(function () {
    const KINDS = [
        ['❌', 'error'], ['✅', 'success'], ['🧹', 'success'],
        ['⚠️', 'warning'], ['⚠', 'warning'], ['ℹ️', 'info'], ['ℹ', 'info'],
    ];
    // Line icons, same style as templates/_icons.html
    const ICONS = {
        success: '<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>',
        error: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
        warning: '<path d="M12 3.5 2.5 20h19L12 3.5z"/><path d="M12 10v4.5M12 17.5v.01"/>',
        danger: '<path d="M12 3.5 2.5 20h19L12 3.5z"/><path d="M12 10v4.5M12 17.5v.01"/>',
        info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.01"/>',
        question: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17v.01"/>',
    };

    let queue = Promise.resolve();

    function splitKind(message) {
        let text = String(message ?? '');
        for (const [emoji, kind] of KINDS) {
            if (text.startsWith(emoji)) {
                return [kind, text.slice(emoji.length).replace(/^️?\s*/, '')];
            }
        }
        return [null, text];
    }

    function open(message, options, isConfirm) {
        const [detected, text] = splitKind(message);
        const kind = options.kind || detected
            || (options.danger ? 'danger' : isConfirm ? 'question' : 'info');

        return new Promise(resolve => {
            const overlay = document.createElement('div');
            overlay.className = 'modal active app-dialog';
            overlay.innerHTML = `
                <div class="modal-content app-dialog-box app-dialog-${kind}" role="${isConfirm ? 'alertdialog' : 'dialog'}" aria-modal="true">
                    <div class="app-dialog-body">
                        <svg class="app-dialog-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                             stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[kind] || ICONS.info}</svg>
                        <p class="app-dialog-message"></p>
                    </div>
                    <div class="modal-actions app-dialog-actions"></div>
                </div>`;
            const box = overlay.querySelector('.app-dialog-box');
            const messageEl = overlay.querySelector('.app-dialog-message');
            messageEl.textContent = text;
            messageEl.id = 'app-dialog-message-' + Date.now();
            box.setAttribute('aria-describedby', messageEl.id);

            const actions = overlay.querySelector('.app-dialog-actions');
            const button = (label, cls, value) => {
                const b = document.createElement('button');
                b.type = 'button';
                b.className = 'btn ' + cls;
                b.textContent = label;
                b.addEventListener('click', () => close(value));
                actions.appendChild(b);
                return b;
            };
            const cancelButton = isConfirm
                ? button(options.cancelLabel || t('Annuler'), 'btn-secondary', false) : null;
            const okButton = button(options.okLabel || (isConfirm ? t('Confirmer') : 'OK'),
                                    options.danger ? 'btn-danger' : 'btn-primary', true);

            const previousFocus = document.activeElement;
            function onKey(e) {
                if (e.key === 'Escape') { e.preventDefault(); close(!isConfirm); }
                else if (e.key === 'Tab') {
                    // Keep the focus inside the window
                    const buttons = [cancelButton, okButton].filter(Boolean);
                    const i = buttons.indexOf(document.activeElement);
                    e.preventDefault();
                    buttons[(i + (e.shiftKey ? buttons.length - 1 : 1)) % buttons.length].focus();
                }
                e.stopPropagation();
            }
            function close(value) {
                document.removeEventListener('keydown', onKey, true);
                overlay.remove();
                if (previousFocus && previousFocus.focus) previousFocus.focus();
                resolve(isConfirm ? value : undefined);
            }
            overlay.addEventListener('mousedown', e => {
                if (e.target === overlay) close(!isConfirm);
            });
            document.addEventListener('keydown', onKey, true);
            document.body.appendChild(overlay);
            // Dangerous action: the focus starts on Cancel
            (options.danger && cancelButton ? cancelButton : okButton).focus();
        });
    }

    function enqueue(message, options, isConfirm) {
        const result = queue.then(() => open(message, options || {}, isConfirm));
        queue = result.catch(() => {});
        return result;
    }

    window.showAlert = (message, options) => enqueue(message, options, false);
    window.showConfirm = (message, options) => enqueue(message, options, true);
})();
