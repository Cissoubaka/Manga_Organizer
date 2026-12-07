"""
Chemins absolus de l'application, indépendants du répertoire courant.

Module volontairement sans dépendance (pas d'import de config/Flask) pour
pouvoir être importé partout, y compris par les scripts de migration.
"""
import json
import os
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# DATA_DIR peut être surchargé par variable d'environnement (chemin absolu ou
# relatif au répertoire de l'application, jamais au répertoire courant)
DATA_DIR = os.path.join(BASE_DIR, os.environ.get('DATA_DIR', 'data'))
COVERS_DIR = os.path.join(DATA_DIR, 'covers')


def data_path(*parts):
    """Retourne un chemin absolu sous DATA_DIR"""
    return os.path.join(DATA_DIR, *parts)


def atomic_write_json(path, data, indent=2):
    """
    Écrit un fichier JSON de façon atomique : écriture dans un fichier
    temporaire du même répertoire, fsync, puis os.replace(). Un lecteur voit
    soit l'ancien contenu complet, soit le nouveau, jamais un fichier tronqué.
    """
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.tmp-', suffix='.json')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        # mkstemp crée le fichier en 600 : les configurations (mots de passe
        # chiffrés, utilisateurs) restent lisibles par le seul propriétaire
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
