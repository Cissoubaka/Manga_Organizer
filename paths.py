"""
Absolute paths of the application, independent of the current directory.

Module deliberately without dependencies (no config/Flask import) so it
can be imported anywhere, including by the migration scripts.
"""
import json
import os
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# DATA_DIR can be overridden by an environment variable (absolute path or
# relative to the application folder, never to the current directory)
DATA_DIR = os.path.join(BASE_DIR, os.environ.get('DATA_DIR', 'data'))
COVERS_DIR = os.path.join(DATA_DIR, 'covers')


def data_path(*parts):
    """Returns an absolute path under DATA_DIR"""
    return os.path.join(DATA_DIR, *parts)


def atomic_write_json(path, data, indent=2):
    """
    Writes a JSON file atomically: write into a temporary file
    in the same folder, fsync, then os.replace(). A reader sees
    either the full old content or the new one, never a truncated file.
    """
    directory = os.path.dirname(path) or '.'
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.tmp-', suffix='.json')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=indent)
            f.flush()
            os.fsync(f.fileno())
        # mkstemp creates the file with mode 600: the settings (encrypted
        # passwords, users) stay readable by the owner only
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
