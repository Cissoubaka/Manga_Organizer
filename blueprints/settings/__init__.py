"""
Blueprint for the application settings
"""
from flask import Blueprint

settings_bp = Blueprint('settings', __name__)

from . import routes  # noqa: F401  (registers the routes)
