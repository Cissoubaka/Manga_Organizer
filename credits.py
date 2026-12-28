"""Credits shown in Settings › About: libraries, tools and services used.

Every package of requirements.txt must be listed (checked by tests/test_about.py).
"""
from importlib import metadata

from i18n import _

REPOSITORY = 'https://github.com/Cissoubaka/Manga_Organizer'


def _installed_version(package):
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return ''


# Libraries that are not Python packages: version of the copy in static/vendor
BUNDLED_VERSIONS = {'Chart.js': '3.9.1'}


def libraries():
    """[{name, package (PyPI name, if any), version, license, url, role}]"""
    items = [
        # name, PyPI package, license, url, role
        ('Flask', 'Flask', 'BSD-3-Clause', 'https://flask.palletsprojects.com/', _('Serveur web')),
        ('Flask-Login', 'Flask-Login', 'MIT', 'https://github.com/maxcountryman/flask-login', _('Connexion des utilisateurs')),
        ('Flask-WTF', 'Flask-WTF', 'BSD-3-Clause', 'https://github.com/wtforms/flask-wtf', _('Protection des formulaires (CSRF)')),
        ('WTForms', 'WTForms', 'BSD-3-Clause', 'https://github.com/wtforms/wtforms', _('Protection des formulaires (CSRF)')),
        ('Flask-Limiter', 'Flask-Limiter', 'MIT', 'https://github.com/alisaifee/flask-limiter', _('Limite des tentatives de connexion')),
        ('Flask-CORS', 'Flask-CORS', 'MIT', 'https://github.com/corydolphin/flask-cors', _("Accès depuis d'autres sites")),
        ('Waitress', 'waitress', 'ZPL-2.1', 'https://github.com/Pylons/waitress', _('Serveur web')),
        ('APScheduler', 'APScheduler', 'MIT', 'https://github.com/agronholm/apscheduler', _('Tâches programmées')),
        ('Requests', 'requests', 'Apache-2.0', 'https://github.com/psf/requests', _('Appels aux services externes')),
        ('cryptography', 'cryptography', 'Apache-2.0 / BSD-3-Clause', 'https://github.com/pyca/cryptography', _('Chiffrement des mots de passe enregistrés')),
        ('python-dotenv', 'python-dotenv', 'BSD-3-Clause', 'https://github.com/theskumar/python-dotenv', _('Lecture du fichier .env')),
        ('Pillow', 'Pillow', 'MIT-CMU', 'https://python-pillow.github.io/', _('Mesure et lecture des images')),
        ('rarfile', 'rarfile', 'ISC', 'https://github.com/markokr/rarfile', _('Lecture des fichiers CBR')),
        ('pypdf', 'pypdf', 'BSD-3-Clause', 'https://github.com/py-pdf/pypdf', _('Lecture des fichiers PDF')),
        ('EbookLib', 'ebooklib', 'AGPL-3.0', 'https://github.com/aerkalov/ebooklib', _('Lecture des fichiers EPUB')),
        ('ReportLab', 'reportlab', 'BSD-3-Clause', 'https://www.reportlab.com/', _("Export PDF du journal d'audit")),
        ('Chart.js', None, 'MIT', 'https://www.chartjs.org/', _("Graphiques du journal d'audit")),
        ('Lucide', None, 'ISC / MIT', 'https://lucide.dev/', _("Icônes de l'interface")),
    ]
    return [{'name': name, 'package': package, 'license': license_name, 'url': url, 'role': role,
             'version': _installed_version(package) if package else BUNDLED_VERSIONS.get(name, '')}
            for name, package, license_name, url, role in items]


def tools():
    """Programs run by the application (included in the Docker image)"""
    return [{'name': name, 'license': license_name, 'url': url, 'role': role} for name, license_name, url, role in (
        ('Python', 'PSF-2.0', 'https://www.python.org/', _("Langage de l'application")),
        ('SQLite', _('Domaine public'), 'https://www.sqlite.org/', _('Base de données')),
        ('7-Zip', 'LGPL-2.1', 'https://7-zip.org/', _('Lecture des fichiers CB7')),
        ('UnRAR', _('Gratuit, non libre'), 'https://www.rarlab.com/', _('Lecture des fichiers CBR')),
        ('amulecmd (aMule)', 'GPL-2.0', 'https://www.amule.org/', _('Envoi des liens ed2k')),
    )]


def services():
    """[(name, url)]: applications Manga Organizer can work with"""
    return [
        ('Prowlarr', 'https://prowlarr.com/'),
        ('qBittorrent', 'https://www.qbittorrent.org/'),
        ('aMule', 'https://www.amule.org/'),
        ('Komga', 'https://komga.org/'),
        ('Kavita', 'https://www.kavitareader.com/'),
    ]
