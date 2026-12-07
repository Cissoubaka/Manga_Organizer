#!/usr/bin/env python3
"""
Script d'entrée pour l'application Manga Organizer en mode production
Usage: python run.py
"""
import os
from dotenv import load_dotenv

# Charger les variables d'environnement depuis .env (dans le répertoire de l'app)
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
        # Serveur WSGI de production, mono-processus multi-threads : compatible
        # avec l'état en mémoire des tâches de fond (tasks.py) et des schedulers
        from waitress import serve
        serve(app, host=host, port=port, threads=int(os.environ.get('THREADS', 8)))
    except ImportError:
        print("⚠️ waitress non installé : serveur de développement utilisé (pip install waitress)")
        app.run(debug=False, host=host, port=port, use_reloader=False)
