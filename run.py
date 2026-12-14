#!/usr/bin/env python3
"""
Entry script for the Manga Organizer application in production mode
Usage: python run.py
"""
import os
from dotenv import load_dotenv

# Load the environment variables from .env (in the app folder)
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
load_dotenv(env_path)

if __name__ == '__main__':
    os.environ['FLASK_ENV'] = 'production'
    from app import create_app

    app = create_app('production')

    # Port configurable via variable d'environnement
    port = int(os.environ.get('PORT', 5000))
    host = os.environ.get('HOST', '0.0.0.0')

    print("=" * 60)
    print("Gestionnaire Multi-Bibliothèques Manga - PRODUCTION")
    print("=" * 60)
    print(f"Accédez à http://localhost:{port}")
    print("=" * 60)

    try:
        # Production WSGI server, single process with several threads: compatible
        # with the in-memory state of the background tasks (tasks.py) and schedulers
        from waitress import serve
        serve(app, host=host, port=port, threads=int(os.environ.get('THREADS', 8)))
    except ImportError:
        print("⚠️ waitress non installé : serveur de développement utilisé (pip install waitress)")
        app.run(debug=False, host=host, port=port, use_reloader=False)
