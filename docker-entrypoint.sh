#!/bin/bash
set -e

# Container startup script

# Check that amulecmd is available
if ! command -v amulecmd &> /dev/null; then
    echo "⚠️ Avertissement : amulecmd n'a pas pu être installé"
    echo "L'intégration aMule ne sera pas disponible"
fi

# Start the Flask application
exec python3 run.py
