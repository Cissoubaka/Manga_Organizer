"""
Blueprint for the Komga integration (link to read a series in Komga)
"""
from flask import Blueprint

komga_bp = Blueprint('komga', __name__)

from . import routes  # noqa: E402,F401  (registers the routes)
