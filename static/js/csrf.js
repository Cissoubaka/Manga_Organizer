/**
 * CSRF protection: adds the token (csrf_token cookie set by the server)
 * to the X-CSRFToken header of every modifying fetch request to
 * the same origin. Load it before any other script of the page.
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
