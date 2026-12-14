"""
🔍 Audit Logging - traceability of sensitive actions
Records every security action in an audit log file
"""

import json
import logging
from datetime import datetime, timezone
from functools import wraps
from flask import request, has_request_context
from pathlib import Path

from paths import data_path

# Create the log directory if it does not exist
LOG_DIR = Path(data_path('audit_logs'))
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Configure the audit logger
audit_logger = logging.getLogger('audit')
audit_logger.setLevel(logging.INFO)
# The audit log has its own file: no copy in the technical log
audit_logger.propagate = False

# Create a handler writing to a JSON file
log_file = LOG_DIR / 'audit.log'

class AuditLogHandler(logging.FileHandler):
    """Custom handler for JSON audit logs"""
    
    def emit(self, record):
        """Emit a record formatted as JSON"""
        try:
            log_entry = {
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'action': record.name.replace('audit.', ''),
                'level': record.levelname,
                'message': record.getMessage(),
                # Extra information is in record.__dict__
            }
            
            # Add the extra fields
            if hasattr(record, 'user'):
                log_entry['user'] = record.user
            if hasattr(record, 'ip_address'):
                log_entry['ip_address'] = record.ip_address
            if hasattr(record, 'endpoint'):
                log_entry['endpoint'] = record.endpoint
            if hasattr(record, 'status_code'):
                log_entry['status_code'] = record.status_code
            if hasattr(record, 'details'):
                log_entry['details'] = record.details
            
            # Write the JSON
            with open(log_file, 'a') as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + '\n')
        except Exception:
            self.handleError(record)

# Add the custom handler
handler = AuditLogHandler(str(log_file))
formatter = logging.Formatter('%(message)s')
handler.setFormatter(formatter)
audit_logger.addHandler(handler)

# ============================================================================
# FUNCTIONS UTILITAIRES
# ============================================================================

def get_request_info():
    """Gets the information of the current request"""
    if not has_request_context():
        return {}
    
    from flask_login import current_user
    
    return {
        'user': current_user.username if current_user and current_user.is_authenticated else 'anonymous',
        'ip_address': request.remote_addr,
        'endpoint': request.endpoint or 'unknown',
        'method': request.method
    }

def log_audit(action, message, level='INFO', **details):
    """
    Records an audit event
    
    Args:
        action: action type (e.g., 'AUTH', 'USER', 'DATA', 'ERROR')
        message: descriptive message
        level: log level (INFO, WARNING, ERROR, CRITICAL)
        **details: extra information to record
    """
    if not has_request_context():
        return
    
    info = get_request_info()
    info['details'] = details
    
    # Create a log record
    record = logging.LogRecord(
        name=f'audit.{action}',
        level=getattr(logging, level, logging.INFO),
        pathname='',
        lineno=0,
        msg=message,
        args=(),
        exc_info=None
    )
    
    # Add the extra attributes
    for key, value in info.items():
        setattr(record, key, value)
    
    # Emit the record
    audit_logger.handle(record)

# ============================================================================
# DECORATORS
# ============================================================================

def audit_action(action_type, message_template=None):
    """
    Decorator recording an action in the audit log automatically
    
    Usage:
        @audit_action('USER', 'Connexion utilisateur: {username}')
        def login():
            ...
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            try:
                result = f(*args, **kwargs)
                
                # Determine the message
                if message_template:
                    if has_request_context():
                        from flask_login import current_user
                        msg = message_template.format(
                            username=current_user.username if current_user and current_user.is_authenticated else 'unknown'
                        )
                    else:
                        msg = message_template
                else:
                    msg = f'Action: {f.__name__}'
                
                # Log success
                log_audit(action_type, msg, level='INFO', function=f.__name__)
                
                return result
            except Exception as e:
                # Log erreur
                log_audit(action_type, f'Erreur: {str(e)}', level='ERROR', 
                         function=f.__name__, error=str(e))
                raise
        
        return decorated_function
    return decorator

# ============================================================================
# TYPES D'ACTIONS D'AUDIT
# ============================================================================

class AuditActions:
    """Audit event categories and types"""
    
    # Authentification
    LOGIN_SUCCESS = ('AUTH', 'Connexion réussie')
    LOGIN_FAILED = ('AUTH', 'Tentative de connexion échouée')
    LOGOUT_SUCCESS = ('AUTH', 'Déconnexion réussie')
    SESSION_EXPIRED = ('AUTH', 'Session expirée')
    UNAUTHORIZED_ACCESS = ('AUTH', 'Accès non autorisé à ressource protégée')
    
    # User management
    USER_CREATED = ('USER', 'Utilisateur créé')
    USER_MODIFIED = ('USER', 'Utilisateur modifié')
    USER_DELETED = ('USER', 'Utilisateur supprimé')
    PASSWORD_CHANGED = ('USER', 'Mot de passe changé')
    
    # Data
    DATA_IMPORTED = ('DATA', 'Données importées')
    DATA_EXPORTED = ('DATA', 'Données exportées')
    DATA_MODIFIED = ('DATA', 'Données modifiées')
    DATA_DELETED = ('DATA', 'Données supprimées')
    
    # Security
    CSRF_VALIDATION_FAILED = ('SECURITY', 'Validation CSRF échouée')
    SUSPICIOUS_ACTIVITY = ('SECURITY', 'Activité suspecte détectée')
    RATE_LIMIT_EXCEEDED = ('SECURITY', 'Limite de taux dépassée')
    
    # Erreurs
    ERROR_OCCURRED = ('ERROR', 'Erreur applicative')

# ============================================================================
# HELPERS FOR AUDIT CALLS
# ============================================================================

def log_login(username, success=True, ip_address=None, attempt_count=None):
    """Records a login attempt"""
    action, msg = AuditActions.LOGIN_SUCCESS if success else AuditActions.LOGIN_FAILED
    
    # Prepare the details to record
    audit_details = {'username': username}
    if ip_address is not None:
        audit_details['ip_address'] = ip_address
    if attempt_count is not None:
        audit_details['attempt_count'] = attempt_count
    
    log_audit(action, msg, **audit_details)

def log_logout(username):
    """Records a logout"""
    action, msg = AuditActions.LOGOUT_SUCCESS
    log_audit(action, msg, username=username)

def log_unauthorized_access(resource):
    """Records an unauthorised access attempt"""
    action, msg = AuditActions.UNAUTHORIZED_ACCESS
    log_audit(action, msg, resource=resource)

def log_csrf_failure(reason=''):
    """Records a failed CSRF validation"""
    action, msg = AuditActions.CSRF_VALIDATION_FAILED
    log_audit(action, msg, reason=reason)

def log_data_import(count, source):
    """Records a data import"""
    action, msg = AuditActions.DATA_IMPORTED
    log_audit(action, msg, count=count, source=source)

def log_data_modification(resource, old_value, new_value):
    """Records a data modification"""
    action, msg = AuditActions.DATA_MODIFIED
    log_audit(action, msg, resource=resource, old=old_value, new=new_value)

def log_rate_limit_exceeded(endpoint, ip_address):
    """Records a rate limit overrun"""
    action, msg = AuditActions.RATE_LIMIT_EXCEEDED
    log_audit(action, msg, endpoint=endpoint, ip=ip_address)

# ============================================================================
# READING THE AUDIT LOGS
# ============================================================================

def _normalize_entry(entry):
    """Makes an entry usable by the audit screens.

    - 'username': entries store the user under 'user';
    - 'timestamp': stored in UTC (old entries without a time zone), returned in
      local time without a time zone to be compared with datetime.now().
    """
    if 'username' not in entry:
        entry['username'] = entry.get('user')
    timestamp = entry.get('timestamp')
    if timestamp:
        try:
            dt = datetime.fromisoformat(timestamp)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            entry['timestamp'] = dt.astimezone().replace(tzinfo=None).isoformat()
        except ValueError:
            pass
    return entry


def read_audit_logs(limit=100, action_filter=None, user_filter=None):
    """
    Reads the audit logs
    
    Args:
        limit: maximum number of lines to return
        action_filter: filter by action type (e.g. 'AUTH', 'USER')
        user_filter: filter by user
    
    Returns:
        List of dictionaries with the log entries
    """
    logs = []
    
    if not log_file.exists():
        return logs
    
    with open(log_file, 'r') as f:
        lines = f.readlines()
    
    # Process the last lines (the most recent ones)
    for line in reversed(lines[-limit:]):
        try:
            entry = _normalize_entry(json.loads(line))
            
            # Apply the filters
            if action_filter and entry.get('action') != action_filter:
                continue
            if user_filter and entry.get('user') != user_filter:
                continue
            
            logs.append(entry)
        except json.JSONDecodeError:
            continue
    
    return list(reversed(logs))

def get_user_activity(username, limit=50):
    """Gets the activity of a specific user"""
    return read_audit_logs(limit=limit, user_filter=username)

def get_action_count(action, start_date=None, end_date=None):
    """Counts the number of actions of a given type"""
    count = 0
    
    if not log_file.exists():
        return count
    
    with open(log_file, 'r') as f:
        for line in f:
            try:
                entry = json.loads(line)
                if entry.get('action') == action:
                    count += 1
            except json.JSONDecodeError:
                continue
    
    return count
