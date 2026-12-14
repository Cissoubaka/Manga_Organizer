"""
MangaBaka blueprint - metadata source for the series (replaces Nautiljon)
"""
from flask import Blueprint

mangabaka_bp = Blueprint('mangabaka', __name__)

from . import routes  # noqa: F401  (registers the routes)
