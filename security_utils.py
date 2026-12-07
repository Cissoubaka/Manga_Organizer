"""
Petits utilitaires de sécurité partagés : chemins et URL sortantes.

Module sans dépendance Flask, importable partout.
"""
import ipaddress
import os
import socket
from urllib.parse import urlparse


# ----------------------------------------------------------------- Chemins

def real(path):
    """Chemin absolu canonique (liens symboliques résolus)"""
    return os.path.realpath(os.path.abspath(path))


def is_within(path, root):
    """True si path est root ou se trouve sous root (après résolution)"""
    if not path or not root:
        return False
    path, root = real(path), real(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def is_safe_component(name):
    """True si name est un nom de fichier/dossier simple (pas de séparateur, pas de ..)"""
    if not name or not isinstance(name, str):
        return False
    if name in ('.', '..') or '/' in name or '\\' in name or '\x00' in name:
        return False
    return True


# ------------------------------------------------------------ URL sortantes

def _host_ips(host):
    try:
        return {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        return set()


def is_public_host(host):
    """True si toutes les adresses de host sont publiques (pas de réseau local)"""
    ips = _host_ips(host)
    if not ips:
        return False
    for ip in ips:
        addr = ipaddress.ip_address(ip.split('%')[0])
        if (addr.is_private or addr.is_loopback or addr.is_link_local
                or addr.is_reserved or addr.is_multicast or addr.is_unspecified):
            return False
    return True


def is_allowed_download_url(url, trusted_hosts=()):
    """Une URL de .torrent peut être téléchargée côté serveur si elle est en
    http(s) et vise soit un hôte de confiance (ex. Prowlarr), soit un hôte
    public. Empêche d'utiliser le serveur pour sonder le réseau local (SSRF).
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in {h.lower() for h in trusted_hosts if h}:
        return True
    return is_public_host(host)
