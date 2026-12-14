"""
Technical log blueprint: viewing page and API (admin only)
"""
from flask import Blueprint

logs_bp = Blueprint('logs', __name__)

from . import routes  # noqa: E402,F401  (registers the routes)
