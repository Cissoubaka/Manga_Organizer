"""
Blueprint for managing manga libraries
"""
from flask import Blueprint

library_bp = Blueprint('library', __name__)

from . import routes  # noqa: F401  (registers the routes)
