"""
Routes for the settings page
"""
from flask import render_template, jsonify
from flask_login import login_required, current_user
from auth import admin_required
from . import settings_bp
from i18n import _


@settings_bp.route('/settings')
@login_required
@admin_required
def settings_page():
    """Page de configuration"""
    return render_template('settings.html')


@settings_bp.route('/users')
@login_required
@admin_required
def users_page():
    """User management page (admin only)"""
    # Check that the user is an admin
    if current_user.id != '1':
        return jsonify({'error': _('Accès refusé - admin requis')}), 403
    
    return render_template('users.html')