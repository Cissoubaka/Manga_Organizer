"""
Blueprint for the Prowlarr integration
"""
from flask import Blueprint

prowlarr_bp = Blueprint('prowlarr', __name__)

from . import routes  # noqa: F401  (registers the routes)
