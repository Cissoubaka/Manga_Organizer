"""
Blueprint for the Kavita integration (link to read a series in Kavita)
"""
from flask import Blueprint

kavita_bp = Blueprint('kavita', __name__)

from . import routes  # noqa: E402,F401  (registers the routes)
