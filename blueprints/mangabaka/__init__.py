"""
Blueprint MangaBaka - Source de métadonnées des séries (remplace Nautiljon)
"""
from flask import Blueprint

mangabaka_bp = Blueprint('mangabaka', __name__)

from . import routes  # noqa: F401  (enregistre les routes)
