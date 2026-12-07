/**
 * Protection CSRF : ajoute le jeton (cookie csrf_token posé par le serveur)
 * dans l'en-tête X-CSRFToken de toutes les requêtes fetch modifiantes vers
 * la même origine. À charger avant tout autre script de la page.
 */
(function () {
    const SAFE_METHODS = ['GET', 'HEAD', 'OPTIONS', 'TRACE'];
    const originalFetch = window.fetch.bind(window);

    function readCsrfToken() {
        const match = document.cookie.match(/(?:^|;\s*)csrf_token=([^;]+)/);
        return match ? decodeURIComponent(match[1]) : null;
    }

    window.fetch = function (input, init) {
        init = init || {};
        const method = (init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
        const url = new URL(input instanceof Request ? input.url : input, window.location.href);

        if (!SAFE_METHODS.includes(method) && url.origin === window.location.origin) {
            const token = readCsrfToken();
            if (token) {
                const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
                headers.set('X-CSRFToken', token);
                init = Object.assign({}, init, { headers: headers, credentials: init.credentials || 'same-origin' });
            }
        }
        return originalFetch(input, init);
    };
})();
