"""
Rate Limiting Middleware - Protect APIs from abuse & brute force
Implements IP-based tracking, progressive backoff, and security measures
"""
import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import notifications
from paths import data_path, atomic_write_json
import logging

logger = logging.getLogger(__name__)

# Configuration
RATE_LIMIT_STORAGE = Path(data_path('rate_limits'))
RATE_LIMIT_STORAGE.mkdir(parents=True, exist_ok=True)

# IP Blocking configuration
MAX_FAILED_ATTEMPTS = 10
BLOCK_DURATION_MINUTES = 30
FAILED_ATTEMPTS_FILE = RATE_LIMIT_STORAGE / 'failed_attempts.json'

# Read-modify-write of the file under a lock (concurrent requests)
_attempts_lock = threading.RLock()


def _utcnow():
    """Naive UTC (format of the dates already saved in the file)"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _empty_entry():
    return {'count': 0, 'first_attempt': None, 'blocked_until': None}


class IPBlocker:
    """Manage IP blocking for failed login attempts"""

    @staticmethod
    def _load_attempts():
        """Load failed attempts from file"""
        if FAILED_ATTEMPTS_FILE.exists():
            try:
                with open(FAILED_ATTEMPTS_FILE, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError):
                return {}
        return {}

    @staticmethod
    def _save_attempts(attempts):
        """Save failed attempts to file"""
        atomic_write_json(FAILED_ATTEMPTS_FILE, attempts)

    @staticmethod
    def record_failed_attempt(ip_address):
        """Record a failed login attempt for an IP"""
        with _attempts_lock:
            attempts = IPBlocker._load_attempts()
            entry = attempts.setdefault(ip_address, _empty_entry())

            entry['count'] += 1
            if entry['first_attempt'] is None:
                entry['first_attempt'] = _utcnow().isoformat()

            if entry['count'] >= MAX_FAILED_ATTEMPTS:
                entry['blocked_until'] = (_utcnow() + timedelta(minutes=BLOCK_DURATION_MINUTES)).isoformat()
                logger.warning(f"IP BLOCKED: {ip_address} for {BLOCK_DURATION_MINUTES} minutes")
                notifications.ip_blocked(ip_address, BLOCK_DURATION_MINUTES)
            else:
                remaining = MAX_FAILED_ATTEMPTS - entry['count']
                logger.warning(f"Failed attempt #{entry['count']}/{MAX_FAILED_ATTEMPTS} from {ip_address} "
                      f"({remaining} remaining)")

            IPBlocker._save_attempts(attempts)
            return entry['count']

    @staticmethod
    def record_successful_attempt(ip_address):
        """Clear failed attempts after successful login"""
        with _attempts_lock:
            attempts = IPBlocker._load_attempts()
            if ip_address in attempts:
                del attempts[ip_address]
                IPBlocker._save_attempts(attempts)

    @staticmethod
    def is_ip_blocked(ip_address):
        """Check if IP is currently blocked"""
        with _attempts_lock:
            attempts = IPBlocker._load_attempts()
            blocked_until = attempts.get(ip_address, {}).get('blocked_until')
            if not blocked_until:
                return False

            if _utcnow() > datetime.fromisoformat(blocked_until):
                # Blocking period over: start again from zero
                del attempts[ip_address]
                IPBlocker._save_attempts(attempts)
                return False
            return True

    @staticmethod
    def get_block_status(ip_address):
        """Get detailed block status"""
        attempts = IPBlocker._load_attempts()
        data = attempts.get(ip_address)
        if not data:
            return None

        status = {'blocked': False, 'attempts': data['count'], 'max_attempts': MAX_FAILED_ATTEMPTS}
        blocked_until = data.get('blocked_until')
        if blocked_until:
            blocked_until_time = datetime.fromisoformat(blocked_until)
            now = _utcnow()
            if now <= blocked_until_time:
                status.update({
                    'blocked': True,
                    'blocked_until': blocked_until,
                    'minutes_remaining': int((blocked_until_time - now).total_seconds() / 60)
                })
        return status

    @staticmethod
    def clear_all_blocks():
        """Clear all blocks (admin only)"""
        with _attempts_lock:
            if FAILED_ATTEMPTS_FILE.exists():
                atomic_write_json(FAILED_ATTEMPTS_FILE, {})
        logger.info("All IP blocks cleared")


def init_rate_limiter(app):
    """Initialises Flask-Limiter.

    Global per-IP limit configurable through RATE_LIMIT_DEFAULT (separator ";").
    The interface triggers several requests per page: the default value
    stays generous, the anti-bruteforce protection relies on the limit dedicated to
    /auth/login and on IPBlocker.
    """
    default_limits = [limit.strip() for limit in
                      os.environ.get('RATE_LIMIT_DEFAULT', '10000 per day;2000 per hour').split(';')
                      if limit.strip()]
    limiter = Limiter(
        app=app,
        key_func=get_remote_address,
        default_limits=default_limits,
        storage_uri="memory://",
        strategy="fixed-window"
    )
    logger.info(f"Rate limiter initialisé ({', '.join(default_limits)})")
    return limiter
