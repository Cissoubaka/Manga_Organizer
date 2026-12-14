"""
Monitoring of missing volumes and automatic sending to the download clients
"""
from flask import Blueprint

missing_monitor_bp = Blueprint('missing_monitor', __name__)

# Import the routes
from . import routes  # noqa: F401  (registers the routes)
