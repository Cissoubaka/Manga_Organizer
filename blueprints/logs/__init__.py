"""
Blueprint du journal technique : page de consultation et API (admin seulement)
"""
from flask import Blueprint

logs_bp = Blueprint('logs', __name__)

from . import routes  # noqa: E402,F401  (enregistre les routes)
