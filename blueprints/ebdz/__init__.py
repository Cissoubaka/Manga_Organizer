"""
Blueprint for the links to the ebdz forum
"""
from flask import Blueprint

ebdz_bp = Blueprint('ebdz', __name__)

from . import routes  # noqa: E402,F401  (registers the routes)
