"""
Blueprint for the ED2K link search
"""
from flask import Blueprint

search_bp = Blueprint('search', __name__)

from . import routes  # noqa: F401  (registers the routes)
