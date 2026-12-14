"""
Blueprint for the eMule/aMule integration
"""
from flask import Blueprint

emule_bp = Blueprint('emule', __name__)

from . import routes  # noqa: F401  (registers the routes)
