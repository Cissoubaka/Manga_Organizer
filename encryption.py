"""
Encryption module for sensitive data
"""
import os
from cryptography.fernet import Fernet

from paths import DATA_DIR, data_path
import logging

logger = logging.getLogger(__name__)

# File storing the encryption key
ENCRYPTION_KEY_FILE = data_path('.encryption_key')


def ensure_encryption_key():
    """Makes sure an encryption key exists (readable by the owner only)"""
    os.makedirs(DATA_DIR, exist_ok=True)
    
    if not os.path.exists(ENCRYPTION_KEY_FILE):
        key = Fernet.generate_key()
        fd = os.open(ENCRYPTION_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(key)
        logger.info("Clé de chiffrement générée et sauvegardée")
    else:
        logger.debug("Clé de chiffrement existante trouvée")
    
    # Restrict the permissions of sensitive files created before this rule
    for sensitive in (ENCRYPTION_KEY_FILE, data_path('users.json')):
        try:
            if os.path.exists(sensitive) and os.stat(sensitive).st_mode & 0o077:
                os.chmod(sensitive, 0o600)
        except OSError:
            pass


def load_encryption_key():
    """Loads the encryption key"""
    if not os.path.exists(ENCRYPTION_KEY_FILE):
        raise FileNotFoundError("Clé de chiffrement non trouvée. Exécutez ensure_encryption_key()")
    
    with open(ENCRYPTION_KEY_FILE, 'rb') as f:
        return f.read()


def encrypt(plaintext):
    """Encrypts a string"""
    if not plaintext:
        return None
    
    key = load_encryption_key()
    cipher = Fernet(key)
    encrypted = cipher.encrypt(plaintext.encode())
    return encrypted.decode()


def decrypt(ciphertext):
    """Decrypts a string"""
    if not ciphertext:
        return None
    
    try:
        key = load_encryption_key()
        cipher = Fernet(key)
        decrypted = cipher.decrypt(ciphertext.encode())
        return decrypted.decode()
    except Exception as e:
        logger.warning(f"Déchiffrement impossible ({type(e).__name__}) : la clé de chiffrement a-t-elle changé "
                       "depuis l'enregistrement de ce mot de passe ?")
        return None
