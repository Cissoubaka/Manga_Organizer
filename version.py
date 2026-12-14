"""Version number of Manga Organizer.

Lookup order:
1. APP_VERSION environment variable (set in the Docker image from the git tag);
2. `git describe --tags` for an installation from the repository (e.g. 0.2.3 or 0.2.3-1-g6f7e3ec);
3. "dev".
"""
import os
import subprocess
from functools import lru_cache

_ROOT = os.path.dirname(os.path.abspath(__file__))


@lru_cache(maxsize=1)
def get_version():
    version = os.environ.get('APP_VERSION', '').strip()
    if version and version != 'dev':
        return version.lstrip('v')
    try:
        result = subprocess.run(['git', 'describe', '--tags', '--always'], cwd=_ROOT,
                                capture_output=True, text=True, timeout=5)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().lstrip('v')
    except (OSError, subprocess.SubprocessError):
        pass
    return 'dev'
