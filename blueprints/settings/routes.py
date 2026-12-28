"""
Routes for the settings page
"""
from flask import render_template, jsonify, request
from flask_login import login_required, current_user
from audit_log import log_audit
from auth import admin_required
from . import settings_bp
from i18n import _
import credits
import notifications


@settings_bp.route('/settings')
@login_required
@admin_required
def settings_page():
    """Settings page"""
    return render_template('settings.html', repository=credits.REPOSITORY,
                           libraries=credits.libraries(), tools=credits.tools(),
                           services=credits.services())


@settings_bp.route('/users')
@login_required
@admin_required
def users_page():
    """User management page (admin only)"""
    # Check that the user is an admin
    if current_user.id != '1':
        return jsonify({'error': _('Accès refusé - admin requis')}), 403
    
    return render_template('users.html')


@settings_bp.route('/api/notifications', methods=['GET', 'POST'])
@login_required
@admin_required
def notifications_config():
    """Discord notification settings (the webhook URL is never sent back)"""
    if request.method == 'GET':
        return jsonify({'success': True, **notifications.public_config()})
    data = request.get_json(silent=True) or {}
    events = data.get('events') if isinstance(data.get('events'), dict) else {}
    try:
        notifications.save_config(bool(data.get('enabled')), events,
                                  webhook_url=str(data.get('webhook_url') or '').strip() or None,
                                  clear_webhook=bool(data.get('clear_webhook')))
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    chosen = [event for event, on in events.items() if on and event in notifications.EVENTS]
    log_audit('USER', f"Notifications Discord : {'activées' if data.get('enabled') else 'désactivées'} "
                      f"({', '.join(chosen) or 'aucun événement'})")
    return jsonify({'success': True, **notifications.public_config()})


@settings_bp.route('/api/notifications/test', methods=['POST'])
@login_required
@admin_required
def notifications_test():
    """Sends a test message (URL typed in the form, otherwise the saved one)"""
    data = request.get_json(silent=True) or {}
    success, message = notifications.send_test(str(data.get('webhook_url') or ''))
    return jsonify({'success': success, 'message' if success else 'error': message}), (200 if success else 400)
