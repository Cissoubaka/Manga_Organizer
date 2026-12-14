"""
Small shared security utilities: paths and outgoing URLs.

Module without Flask dependency, importable anywhere.
"""
import ipaddress
import os
import socket
from urllib.parse import urlparse


# ----------------------------------------------------------------- Chemins

def real(path):
    """Canonical absolute path (symbolic links resolved)"""
    return os.path.realpath(os.path.abspath(path))


def is_within(path, root):
    """True if path is root or lies under root (after resolution)"""
    if not path or not root:
        return False
    path, root = real(path), real(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def is_safe_component(name):
    """True if name is a plain file/folder name (no separator, no ..)"""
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
    """True if every address of host is public (no local network)"""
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
    """A .torrent URL may be downloaded on the server side if it uses
    http(s) and targets either a trusted host (e.g. Prowlarr) or a
    public host. Prevents using the server to probe the local network (SSRF).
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
