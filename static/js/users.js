// User management
// Handles CRUD operations for user management interface

let currentDeleteUserId = null;
let currentEditUserId = null;
let currentResetPwdUserId = null;

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    loadUsers();
});

/**
 * Load all users from API
 */
async function loadUsers() {
    try {
        const response = await usersApi('/auth/users', 'GET');
        
        if (!response.success) {
            showError(t('Erreur lors du chargement des utilisateurs'));
            return;
        }

        const users = response.users || [];
        renderUsersTable(users);
        updateStats(users);

    } catch (error) {
        console.error('Error loading users:', error);
        showError(t('Impossible de charger les utilisateurs'));
    }
}

/**
 * Render users table with data
 */
function renderUsersTable(users) {
    const tbody = document.getElementById('users-tbody');

    if (users.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" class="no-data">' + t('Aucun utilisateur') + '</td></tr>';
        return;
    }

    tbody.innerHTML = users.map(user => {
        const isMainAdmin = String(user.id) === '1';
        const lock = isMainAdmin ? 'disabled title="' + t('Le compte administrateur principal ne peut pas être modifié') + '"' : '';
        const data = `data-id="${escapeHtml(user.id)}" data-username="${escapeHtml(user.username)}"`;
        return `
        <tr>
            <td>
                <div class="user-cell">
                    <span class="user-avatar">${escapeHtml((user.username || '?').charAt(0).toUpperCase())}</span>
                    <span class="user-name">${escapeHtml(user.username)}</span>
                    <span class="user-id">#${escapeHtml(user.id)}</span>
                </div>
            </td>
            <td>
                <span class="badge ${user.is_admin ? 'badge-accent' : ''}">${user.is_admin ? t('Administrateur') : t('Utilisateur')}</span>
            </td>
            <td class="text-muted">${user.is_admin ? t('Accès complet') : t('Accès limité')}</td>
            <td>
                <div class="user-actions">
                    <button class="btn btn-ghost btn-sm" ${data} data-admin="${user.is_admin ? 1 : 0}"
                            onclick="openEditModal(this.dataset.id, this.dataset.username, this.dataset.admin === '1')" ${lock}>
                        ${t('Modifier')}
                    </button>
                    <button class="btn btn-ghost btn-sm" ${data}
                            onclick="openResetPwdModal(this.dataset.id, this.dataset.username)">
                        ${t('Mot de passe')}
                    </button>
                    <button class="btn btn-danger-ghost btn-sm" ${data}
                            onclick="openDeleteModal(this.dataset.id, this.dataset.username)" ${lock}>
                        ${t('Supprimer')}
                    </button>
                </div>
            </td>
        </tr>`;
    }).join('');
}

/**
 * Update statistics cards
 */
function updateStats(users) {
    const totalUsers = users.length;
    const adminUsers = users.filter(u => u.is_admin).length;

    document.getElementById('total-users').textContent = totalUsers;
    document.getElementById('admin-users').textContent = adminUsers;
    document.getElementById('normal-users').textContent = totalUsers - adminUsers;
}

/**
 * Modal Management
 */
function openCreateModal() {
    document.getElementById('createForm').reset();
    document.getElementById('create-error').style.display = 'none';
    document.getElementById('createModal').classList.add('active');
}

function closeCreateModal() {
    document.getElementById('createModal').classList.remove('active');
    document.getElementById('create-error').innerHTML = '';
}

function openEditModal(userId, username, isAdmin) {
    document.getElementById('edit-user-id').value = userId;
    document.getElementById('edit-username').textContent = username;
    document.getElementById('edit-is-admin').checked = isAdmin;
    document.getElementById('edit-error').style.display = 'none';
    document.getElementById('editModal').classList.add('active');
}

function closeEditModal() {
    document.getElementById('editModal').classList.remove('active');
    document.getElementById('edit-error').innerHTML = '';
}

function openResetPwdModal(userId, username) {
    document.getElementById('reset-user-id').value = userId;
    document.getElementById('reset-username').textContent = username;
    document.getElementById('new-password').value = '';
    document.getElementById('reset-error').style.display = 'none';
    document.getElementById('resetPwdModal').classList.add('active');
}

function closeResetPwdModal() {
    document.getElementById('resetPwdModal').classList.remove('active');
    document.getElementById('reset-error').innerHTML = '';
}

function openDeleteModal(userId, username) {
    currentDeleteUserId = userId;
    document.getElementById('delete-message').innerHTML = `
        ${t('Supprimer l\'utilisateur')} <strong>${escapeHtml(username)}</strong> ?
        <span class="text-danger delete-warning">${t('Cette action est irréversible.')}</span>
    `;
    document.getElementById('deleteModal').classList.add('active');
}

function closeDeleteModal() {
    document.getElementById('deleteModal').classList.remove('active');
    currentDeleteUserId = null;
}

/**
 * Handle Create User Form
 */
async function handleCreateUser(event) {
    event.preventDefault();

    const username = document.getElementById('username').value.trim().toLowerCase();
    const password = document.getElementById('password').value;
    const isAdmin = document.getElementById('is_admin').checked;

    // Client-side validation
    if (username.length < 3) {
        showCreateError(t('Username doit avoir au moins 3 caractères'));
        return;
    }
    if (username.length > 32) {
        showCreateError(t('Username doit avoir au maximum 32 caractères'));
        return;
    }
    if (password.length < 8) {
        showCreateError(t('Mot de passe doit avoir au moins 8 caractères'));
        return;
    }

    try {
        const response = await usersApi('/auth/users', 'POST', {
            username,
            password,
            is_admin: isAdmin
        });

        if (response.success) {
            showSuccess(t('Utilisateur {username} créé avec succès', {username}));
            closeCreateModal();
            setTimeout(loadUsers, 500);
        } else {
            showCreateError(response.error || t('Erreur lors de la création'));
        }
    } catch (error) {
        console.error('Error creating user:', error);
        showCreateError(t('Erreur lors de la création de l\'utilisateur'));
    }
}

/**
 * Handle Edit User Form
 */
async function handleEditUser(event) {
    event.preventDefault();

    const userId = document.getElementById('edit-user-id').value;
    const isAdmin = document.getElementById('edit-is-admin').checked;

    // Prevent removing admin status from main admin
    if (userId === '1' && !isAdmin) {
        showEditError(t('Cannot remove admin status from main admin'));
        return;
    }

    try {
        const response = await usersApi(`/auth/users/${userId}`, 'PUT', {
            is_admin: isAdmin
        });

        if (response.success) {
            showSuccess(t('Utilisateur modifié avec succès'));
            closeEditModal();
            setTimeout(loadUsers, 500);
        } else {
            showEditError(response.error || t('Erreur lors de la modification'));
        }
    } catch (error) {
        console.error('Error editing user:', error);
        showEditError(t('Erreur lors de la modification'));
    }
}

/**
 * Handle Reset Password
 */
async function handleResetPassword(event) {
    event.preventDefault();

    const userId = document.getElementById('reset-user-id').value;
    const password = document.getElementById('new-password').value;

    if (password.length < 8) {
        showResetError(t('Mot de passe doit avoir au moins 8 caractères'));
        return;
    }

    try {
        const response = await usersApi(`/auth/users/${userId}/reset-password`, 'POST', {
            password
        });

        if (response.success) {
            showSuccess(t('Mot de passe réinitialisé avec succès'));
            closeResetPwdModal();
            setTimeout(loadUsers, 500);
        } else {
            showResetError(response.error || t('Erreur lors de la réinitialisation'));
        }
    } catch (error) {
        console.error('Error resetting password:', error);
        showResetError(t('Erreur lors de la réinitialisation du mot de passe'));
    }
}

/**
 * Confirm and Execute Delete
 */
async function confirmDelete() {
    if (!currentDeleteUserId) return;

    // Prevent deleting main admin
    if (currentDeleteUserId === '1') {
        showError(t('Impossible de supprimer l\'administrateur principal'));
        closeDeleteModal();
        return;
    }

    try {
        const response = await usersApi(`/auth/users/${currentDeleteUserId}`, 'DELETE');

        if (response.success) {
            showSuccess(t('Utilisateur supprimé avec succès'));
            closeDeleteModal();
            setTimeout(loadUsers, 500);
        } else {
            showError(response.error || t('Erreur lors de la suppression'));
            closeDeleteModal();
        }
    } catch (error) {
        console.error('Error deleting user:', error);
        showError(t('Erreur lors de la suppression de l\'utilisateur'));
        closeDeleteModal();
    }
}

/**
 * Error/Success Message Handlers
 */
function showError(message) {
    showMessage(message, 'error', 6000);
}

function showSuccess(message) {
    showMessage(message, 'success');
}

function showCreateError(message) {
    const errorDiv = document.getElementById('create-error');
    errorDiv.innerHTML = escapeHtml(message);
    errorDiv.style.display = 'block';
}

function showEditError(message) {
    const errorDiv = document.getElementById('edit-error');
    errorDiv.innerHTML = escapeHtml(message);
    errorDiv.style.display = 'block';
}

function showResetError(message) {
    const errorDiv = document.getElementById('reset-error');
    errorDiv.innerHTML = escapeHtml(message);
    errorDiv.style.display = 'block';
}

/**
 * Utility: API Call Wrapper with CSRF Token
 */
async function usersApi(endpoint, method = 'GET', data = null) {
    const options = {
        method,
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrf_token') || ''
        }
    };

    if (data) {
        options.body = JSON.stringify(data);
    }

    const response = await fetch(endpoint, options);
    return await response.json();
}

/**
 * Utility: Get CSRF Token from Cookie
 */
function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(';').shift();
    return '';
}

// Allow closing modals by clicking outside
window.onclick = function(event) {
    const createModal = document.getElementById('createModal');
    const editModal = document.getElementById('editModal');
    const resetPwdModal = document.getElementById('resetPwdModal');
    const deleteModal = document.getElementById('deleteModal');

    if (event.target === createModal) {
        closeCreateModal();
    } else if (event.target === editModal) {
        closeEditModal();
    } else if (event.target === resetPwdModal) {
        closeResetPwdModal();
    } else if (event.target === deleteModal) {
        closeDeleteModal();
    }
}
