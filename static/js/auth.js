/**
 * 🔐 CSRF Token & Auth Helper
 * Gère les tokens CSRF et les appels API sécurisés
 */

// ============================================================================
// CSRF TOKEN MANAGEMENT
// ============================================================================

/**
 * Récupère le token CSRF depuis la meta tag
 * @returns {string} Le token CSRF ou vide si absent
 */
function getCsrfToken() {
    try {
        // Chercher la meta tag csrf-token
        const csrfMeta = document.querySelector('meta[name="csrf-token"]')
        if (csrfMeta && csrfMeta.content) {
            return csrfMeta.content
        }
        // Alternative: chercher dans les données du DOM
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
 * Récupère l'utilisateur actuellement connecté
 * @returns {Promise<Object|null>} Les infos de l'utilisateur ou null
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
 * Vérifie si l'utilisateur est connecté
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
 * Effectue un appel API sécurisé avec gestion CSRF et 401
 * @param {string} url - L'URL à appeler
 * @param {Object} options - Options fetch (method, body, etc.)
 * @returns {Promise<Response>}
 */
async function apiCall(url, options = {}) {
    // Fusionner avec les options par défaut
    const config = {
        method: 'GET',
        headers: {
            'Content-Type': 'application/json',
            ...options.headers
        },
        ...options
    }

    // Ajouter le token CSRF pour les requêtes non-GET
    if (config.method !== 'GET') {
        const csrfToken = getCsrfToken()
        if (csrfToken) {
            config.headers['X-CSRFToken'] = csrfToken
        }
    }

    // Effectuer la requête
    const response = await fetch(url, config)

    // Gérer les erreurs d'authentification
    if (response.status === 401) {
        console.warn('Authentification requise!')
        handleUnauthorized()
        throw new Error('Authentification requise')
    }

    return response
}

/**
 * Appelé quand l'utilisateur n'est pas authentifié (401)
 */
function handleUnauthorized() {
    showMessage(
        'Votre session a expiré. Veuillez vous reconnecter.',
        'warning'
    )
    // Rediriger vers la page de login après 2s
    setTimeout(() => {
        window.location.href = '/auth/login?next=' + encodeURIComponent(window.location.pathname)
    }, 2000)
}

// ============================================================================
// UTILITY FUNCTIONS
// ============================================================================

/**
 * Affiche un message temporaire à l'utilisateur
 * @param {string} message - Le message to afficher
 * @param {string} type - Type: 'success', 'error', 'warning', 'info'
 * @param {number} duration - Durée en millisecondes (0 = permanent)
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
 * Affiche le menu utilisateur dans le header
 * @param {Object} user - Objet utilisateur avec propriété 'username'
 */
function setupSidebarToggle() {
    const toggle = document.getElementById('sidebar-toggle')
    if (!toggle || toggle.dataset.bound) return
    toggle.dataset.bound = '1'
    const root = document.documentElement
    const links = document.querySelectorAll('.sidebar .nav-link[data-label]')

    function apply(collapsed) {
        root.classList.toggle('sidebar-collapsed', collapsed)
        const label = collapsed ? 'Déplier le menu' : 'Réduire le menu'
        toggle.title = label
        toggle.setAttribute('aria-label', label)
        toggle.setAttribute('aria-expanded', String(!collapsed))
        // Infobulle avec le nom de la page quand seul l'icône est visible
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
 * Effectue la déconnexion
 */
async function logout() {
    try {
        const response = await apiCall('/auth/logout', {
            method: 'POST'
        })
        
        if (response.ok) {
            console.log('✓ Déconnexion réussie')
            showMessage('Vous avez été déconnecté', 'success', 2000)
            
            // Rediriger vers la page de login après 1s
            setTimeout(() => {
                window.location.href = '/auth/login'
            }, 1000)
        } else {
            showMessage('Erreur lors de la déconnexion', 'error')
        }
    } catch (error) {
        console.error('Erreur lors de la déconnexion:', error)
        showMessage('Erreur serveur', 'error')
    }
}

/**
 * Icône SVG du jeu défini dans templates/_icons.html
 */
function uiIcon(name, cls = 'icon') {
    return `<svg class="${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`
}

/**
 * Échappe les caractères HTML pour éviter les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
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
// CSRF TOKEN SETUP (À l'initialisation de la page)
// ============================================================================

/**
 * Conservé pour compatibilité : le menu utilisateur est rendu par le serveur
 */
function initAuthSystem() {
    showUserMenu()
}

// Le bouton de déconnexion de la barre latérale
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', showUserMenu)
} else {
    showUserMenu()
}
