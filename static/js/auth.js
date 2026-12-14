/**
 * 🔐 CSRF Token & Auth Helper
 * Handles the CSRF tokens and the secured API calls
 */

// ============================================================================
// CSRF TOKEN MANAGEMENT
// ============================================================================

/**
 * Gets the CSRF token from the meta tag
 * @returns {string} The CSRF token, or empty if absent
 */
function getCsrfToken() {
    try {
        // Look for the csrf-token meta tag
        const csrfMeta = document.querySelector('meta[name="csrf-token"]')
        if (csrfMeta && csrfMeta.content) {
            return csrfMeta.content
        }
        // Alternative: look in the DOM data
        const csrfDiv = document.getElementById('csrf-token')
        if (csrfDiv && csrfDiv.textContent) {
            return csrfDiv.textContent
        }
        return ''
    } catch (e) {
        console.warn('Could not get CSRF token:', e)
        return ''
    }
}

// ============================================================================
// AUTH STATE MANAGEMENT  
// ============================================================================

let currentUser = null

/**
 * Gets the currently logged-in user
 * @returns {Promise<Object|null>} The user info or null
 */
async function getCurrentUser() {
    try {
        const response = await fetch('/auth/current-user')
        const data = await response.json()
        if (data.success && data.user) {
            currentUser = data.user
            return currentUser
        }
        currentUser = null
        return null
    } catch (e) {
        console.error('Error fetching current user:', e)
        currentUser = null
        return null
    }
}

/**
 * Checks whether the user is logged in
 * @returns {Promise<boolean>}
 */
async function isAuthenticated() {
    const user = await getCurrentUser()
    return user !== null
}

// ============================================================================
// SECURE API CALLS WITH CSRF
// ============================================================================

/**
 * Makes a secured API call handling CSRF and 401
 * @param {string} url - The URL to call
 * @param {Object} options - fetch options (method, body, etc.)
 * @returns {Promise<Response>}
 */
async function apiCall(url, options = {}) {
    // Merge with the default options
    const config = {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            ...options.headers
        },
        ...options
    }

    // Add the CSRF token to non-GET requests
    if (config.method !== 'GET') {
        const csrfToken = getCsrfToken()
        if (csrfToken) {
            config.headers['X-CSRFToken'] = csrfToken
        }
    }

    // Make the request
    const response = await fetch(url, config)

    // Handle authentication errors
    if (response.status === 401) {
        console.warn('Authentification requise!')
        handleUnauthorized()
        throw new Error(t('Authentification requise'))
    }

    return response
}

/**
 * Called when the user is not authenticated (401)
 */
function handleUnauthorized() {
    showMessage(
        t('Votre session a expiré. Veuillez vous reconnecter.'),
        'warning'
    )
    // Redirect to the login page after 2s
    setTimeout(() => {
        window.location.href = '/auth/login?next=' + encodeURIComponent(window.location.pathname)
    }, 2000)
}

// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================

/**
 * Shows a temporary message to the user
 * @param {string} message - The message to show
 * @param {string} type - Type: 'success', 'error', 'warning', 'info'
 * @param {number} duration - Duration in milliseconds (0 = permanent)
 */
function showMessage(message, type = 'info', duration = 3000) {
    let container = document.getElementById('message-container-auth')
    if (!container) {
        container = document.createElement('div')
        container.id = 'message-container-auth'
        document.body.appendChild(container)
    }

    const messageEl = document.createElement('div')
    const kind = ['success', 'error', 'warning', 'info'].includes(type) ? type : 'info'
    messageEl.className = `toast toast-${kind}`
    messageEl.setAttribute('role', kind === 'error' ? 'alert' : 'status')
    messageEl.textContent = message
    container.appendChild(messageEl)

    if (duration > 0) {
        setTimeout(() => {
            messageEl.classList.add('leaving')
            setTimeout(() => messageEl.remove(), 250)
        }, duration)
    }
}

// ============================================================================
// USER MENU DISPLAY
// ============================================================================

/**
 * Shows the user menu in the header
 * @param {Object} user - User object with a 'username' property
 */
function setupSidebarToggle() {
    const toggle = document.getElementById('sidebar-toggle')
    if (!toggle || toggle.dataset.bound) return
    toggle.dataset.bound = '1'
    const root = document.documentElement
    const links = document.querySelectorAll('.sidebar .nav-link[data-label]')

    function apply(collapsed) {
        root.classList.toggle('sidebar-collapsed', collapsed)
        const label = collapsed ? t('Déplier le menu') : t('Réduire le menu')
        toggle.title = label
        toggle.setAttribute('aria-label', label)
        toggle.setAttribute('aria-expanded', String(!collapsed))
        // Tooltip with the page name when only the icon is visible
        links.forEach(link => {
            if (collapsed) link.title = link.dataset.label
            else link.removeAttribute('title')
        })
    }

    apply(root.classList.contains('sidebar-collapsed'))
    toggle.addEventListener('click', () => {
        const collapsed = !root.classList.contains('sidebar-collapsed')
        apply(collapsed)
        document.cookie = `sidebar=${collapsed ? 'collapsed' : 'expanded'}; path=/; max-age=31536000; SameSite=Lax`
    })
}

function showUserMenu() {
    setupSidebarToggle()
    const logoutBtn = document.getElementById('logout-btn')
    if (logoutBtn && !logoutBtn.dataset.bound) {
        logoutBtn.dataset.bound = '1'
        logoutBtn.addEventListener('click', logout)
    }
}

/**
 * Logs out
 */
async function logout() {
    try {
        const response = await apiCall('/auth/logout', {
            method: 'POST'
        })
        
        if (response.ok) {
            console.log('✓ Déconnexion réussie')
            showMessage(t('Vous avez été déconnecté'), 'success', 2000)
            
            // Redirect to the login page after 1s
            setTimeout(() => {
                window.location.href = '/auth/login'
            }, 1000)
        } else {
            showMessage(t('Erreur lors de la déconnexion'), 'error')
        }
    } catch (error) {
        console.error('Erreur lors de la déconnexion:', error)
        showMessage(t('Erreur serveur'), 'error')
    }
}

/**
 * SVG icon from the set defined in templates/_icons.html
 */
function uiIcon(name, cls = 'icon') {
    return `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`
}

/**
 * Escapes HTML characters to avoid XSS injections
 * @param {string} text - Text to escape
 * @returns {string} Escaped text
 */
function escapeHtml(text) {
    const map = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;'
    }
    return String(text ?? '').replace(/[&<>"']/g, m => map[m])
}

// ============================================================================
// CSRF TOKEN SETUP (on page initialisation)
// ============================================================================

/**
 * Kept for compatibility: the user menu is rendered by the server
 */
function initAuthSystem() {
    showUserMenu()
}

// The logout button of the sidebar
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', showUserMenu)
} else {
    showUserMenu()
}
