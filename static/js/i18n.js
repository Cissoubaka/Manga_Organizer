/**
 * Interface translation (see i18n.py).
 * t('Texte {nom}', {nom: value}): the French text is the key in the
 * catalog loaded by /i18n/<lang>.js, before this script.
 */
(function () {
    const messages = window.I18N_MESSAGES || {};

    window.t = function (text, params) {
        let result = Object.prototype.hasOwnProperty.call(messages, text) ? messages[text] : text;
        if (params) {
            result = result.replace(/\{(\w+)\}/g, (match, name) =>
                Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match);
        }
        return result;
    };

    // Language of the dates and numbers (toLocaleString)
    window.uiLocale = function () {
        return window.I18N_LOCALE || 'en-GB';
    };

    window.currentLanguage = function () {
        return window.I18N_LANG || 'en';
    };

    // Changes the language (cookie valid for one year) and reloads the page
    window.setLanguage = function (lang) {
        document.cookie = 'lang=' + encodeURIComponent(lang) + '; path=/; max-age=31536000; SameSite=Lax';
        window.location.reload();
    };
})();
