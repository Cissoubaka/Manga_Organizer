"""
Scanner pour analyser les bibliothèques de mangas
"""
import database
import os
import re
import shutil
import subprocess
from zipfile import ZipFile
import rarfile
import ebooklib
from ebooklib import epub
from pypdf import PdfReader
from collections import defaultdict
import json
from flask import current_app
import logging

logger = logging.getLogger(__name__)


# Formats de volumes reconnus (scan et import)
SUPPORTED_EXTENSIONS = {'.cbz', '.cbr', '.cb7', '.zip', '.rar', '.7z', '.pdf', '.epub'}

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif')

# Outil 7-Zip en ligne de commande (paquet p7zip-full / 7zip)
SEVEN_ZIP = next((shutil.which(name) for name in ('7z', '7za', '7zz') if shutil.which(name)), None)


def list_7z(filepath):
    """Noms des fichiers d'une archive 7z (via l'outil 7z, comme unrar pour le RAR)"""
    if not SEVEN_ZIP:
        raise RuntimeError("outil 7z introuvable : installez p7zip-full pour lire les .cb7/.7z")
    output = subprocess.run([SEVEN_ZIP, 'l', '-slt', '-ba', '--', filepath],
                            capture_output=True, text=True, timeout=120, check=True).stdout
    # Une entrée par bloc « Path = ... » ; les dossiers sont ignorés par count_images
    return [line[len('Path = '):] for line in output.splitlines() if line.startswith('Path = ')]


def count_images(names):
    """Nombre d'images d'une archive (hors métadonnées macOS __MACOSX/ et ._*)"""
    count = 0
    for name in names:
        normalized = name.replace('\\', '/')
        if normalized.startswith('__MACOSX/') or '/__MACOSX/' in normalized:
            continue
        if normalized.rsplit('/', 1)[-1].startswith('._'):
            continue
        if normalized.lower().endswith(IMAGE_EXTENSIONS):
            count += 1
    return count


class LibraryScanner:
    def __init__(self, db_path=None):
        if db_path is None:
            db_path = current_app.config['DATABASE']
        self.db_path = db_path

    @staticmethod
    def parse_filename(filename):
        """Parse le nom de fichier pour extraire les métadonnées"""
        info = {
            'title': '',
            'part_number': None,
            'part_name': None,
            'volume': None,
            'author': None,
            'year': None,
            'resolution': None,
            'format': filename.split('.')[-1].lower()
        }

        # Retirer l'extension pour faciliter le parsing
        name_without_ext = os.path.splitext(filename)[0]

        # AVANT la normalisation: Extraire les résolutions depuis les crochets
        # Patterns: [Digital-XXX], [XXX] où XXX >= 300, etc.
        excluded_numbers = set()  # Nombres à exclure de la détection de volume (résolutions)
        
        # Pattern 1: [Digital-XXX] ou [ePub-XXX] (Digital/ePub resolution)
        digital_match = re.search(r'\[(?:Digital|ePub|[0-9]p)-(\d+)\]', name_without_ext, re.IGNORECASE)
        if digital_match:
            excluded_numbers.add(int(digital_match.group(1)))
            info['resolution'] = f"Digital-{digital_match.group(1)}"
        
        # Pattern 2: [XXX] où XXX est un nombre >= 300 (typique pour résolutions)
        bracket_match = re.search(r'\[(\d{3,4})\]', name_without_ext)
        if bracket_match:
            bracket_num = int(bracket_match.group(1))
            if bracket_num >= 300:  # Seuil: les résolutions commencent généralement à 300+
                excluded_numbers.add(bracket_num)
                if not info['resolution']:
                    info['resolution'] = str(bracket_num)

        # AMÉLIORATION: Normaliser le nom en remplaçant les points, underscores et caractères spéciaux par des espaces
        # Sauf pour les points dans les nombres (comme 1.5)
        # On garde aussi les points dans les patterns spéciaux comme "Vol." ou "T.01"
        normalized_name = name_without_ext

        # Remplacer les points par des espaces, sauf si précédés/suivis d'un chiffre
        normalized_name = re.sub(r'\.(?!\d)', ' ', normalized_name)  # Point non suivi d'un chiffre
        normalized_name = re.sub(r'(?<!\d)\.', ' ', normalized_name)  # Point non précédé d'un chiffre
        
        # Remplacer underscores et caractères spéciaux par des espaces
        normalized_name = re.sub(r'[_!,;:?\[\]{}()«»„""]', ' ', normalized_name)
        
        # Nettoyer les espaces multiples
        normalized_name = re.sub(r'\s+', ' ', normalized_name).strip()

        # Extraire la partie/arc (Part XX, Arc XX, Partie XX)
        part_match = re.search(r'(?:Part|Arc|Partie)\s+(\d+)', normalized_name, re.IGNORECASE)
        if part_match:
            info['part_number'] = int(part_match.group(1))
            # Essayer d'extraire le nom de la partie
            part_name_match = re.search(r'(?:Part|Arc|Partie)\s+\d+\s*-\s*([^T]+?)(?=\s+T\d+)', normalized_name, re.IGNORECASE)
            if part_name_match:
                info['part_name'] = part_name_match.group(1).strip()

        # Extraire le numéro de tome avec patterns améliorés
        # Si on a une partie, chercher d'abord un volume explicite APRÈS la partie
        if info['part_number']:
            # Chercher après "Part X" ou "Part X - Nom" un pattern "T Y" ou "- T Y"
            after_part = re.search(r'(?:Part|Arc|Partie)\s+\d+(?:\s*-\s*[^T-]*?)?\s*-?\s*T[\s\.]?(\d+)', normalized_name, re.IGNORECASE)
            if after_part:
                info['volume'] = int(after_part.group(1))

        # Si pas encore trouvé de volume, utiliser les patterns standard
        if not info['volume']:
            volume_patterns = [
                r'Tome[\s\.](\d+)',               # Tome 09, Tome.09
                r'T[\s\.]?(\d+)',                 # T04, T.04, T 4
                r'Vol\.?\s*(\d+)',                # Vol. 4, Vol 4, Vol.4
                r'Volume[\s\.](\d+)',             # Volume 4, Volume.4
                r'v[\s\.]?(\d+)',                 # v4, v.4
                r'#(\d+)',                        # #4
                r'-\s*(\d+)(?:\s|$)',             # - 08 (à la fin ou suivi d'espace)
                r'\s(\d{1,2})\s+(?=[A-Za-z])',   # 08 Noda - nombre suivi d'espace(s) et d'une lettre (ex: Golden kamui 08 Noda)
                r'\s(\d+)\s*(?:FR|EN|VF|VO)',    # 09 FR (nombre avant langue)
                r'\s(\d{1,3})$'                   # 08 (nombre de 1-3 chiffres à la fin, évite les années)
            ]

            for pattern in volume_patterns:
                match = re.search(pattern, normalized_name, re.IGNORECASE)
                if match:
                    potential_volume = int(match.group(1))
                    # Filtrer les fausses détections :
                    # - Années (entre 1800-2099)
                    # - Nombres trop grands pour être des volumes (> 999)
                    # - Nombres qui sont des résolutions
                    if not (1800 <= potential_volume <= 2099 or potential_volume > 999 or potential_volume in excluded_numbers):
                        info['volume'] = potential_volume
                        break

        # Extraire le titre (avant Part/Arc ou avant le numéro de tome)
        if info['part_number']:
            title_match = re.match(r'^(.+?)\s+(?:Part|Arc|Partie)\s*\d+', normalized_name, re.IGNORECASE)
        else:
            # Essayer progressivement différents patterns pour extraire le titre
            title_patterns = [
                r'^(.+?)\s+(?:Tome|T[\s\.]?\d+|Vol|Volume|v[\s\.]?\d+|#\d+|-\s*\d+)',  # Patterns explicites
                r'^(.+?)\s+(\d{1,2})\s*(?:\(|\[)',  # Titre avant nombre + parenthèse/crochet (ex: "Golden kamui 01 (Noda)")
                r'^(.+?)\s+\d{1,2}\s+(?=[A-Za-z])',  # Titre avant nombre + mot (ex: "Golden kamui 08 Noda")
            ]
            title_match = None
            for pattern in title_patterns:
                title_match = re.match(pattern, normalized_name, re.IGNORECASE)
                if title_match:
                    break

        if title_match:
            info['title'] = title_match.group(1).strip()
        else:
            # Si aucun pattern de tome trouvé, essayer de nettoyer le titre
            # Retirer les tags courants à la fin
            clean_title = re.sub(r'\s*\b(?:FR|EN|VF|VO|FRENCH|ENGLISH)\b.*$', '', normalized_name, flags=re.IGNORECASE)
            clean_title = re.sub(r'\s*-\s*[A-Za-z0-9]+$', '', clean_title)  # Retirer les tags de release
            info['title'] = clean_title.strip() if clean_title else normalized_name

        # Sans préfixe (T, Vol...), le numéro de tome reste collé au titre :
        # « Gantz 2 » -> titre « Gantz », sinon l'import ne retrouve pas la série
        if info['volume'] is not None and not info['part_number']:
            stripped = re.sub(rf'\s+0*{info["volume"]}$', '', info['title'])
            if stripped:
                info['title'] = stripped

        # Nettoyer le titre (retirer les tirets multiples, espaces superflus)
        info['title'] = re.sub(r'\s*-\s*$', '', info['title'])
        info['title'] = re.sub(r'\s+', ' ', info['title']).strip()

        # Extraire l'auteur (cherche dans le nom complet avec extension)
        author_match = re.search(r'\(([^)]+?)\)', filename)
        if author_match:
            potential_author = author_match.group(1)
            # Éviter de prendre l'année comme auteur
            if not re.match(r'^\d{4}$', potential_author):
                info['author'] = potential_author

        # Chercher aussi l'auteur après un tiret (format: titre - auteur)
        if not info['author']:
            author_dash_match = re.search(r'-\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s*(?:T\d+|Tome|Vol)', normalized_name)
            if author_dash_match:
                info['author'] = author_dash_match.group(1).strip()

        # Extraire l'année
        year_match = re.search(r'\b(19\d{2}|20\d{2})\b', filename)
        if year_match:
            info['year'] = int(year_match.group(1))

        # Extraire la résolution (1920x1080, etc.)
        # Ne pas écraser la résolution déjà extraite depuis les crochets
        if not info['resolution']:
            resolution_match = re.search(r'(\d{3,4}x\d{3,4})', filename)
            if resolution_match:
                info['resolution'] = resolution_match.group(1)

        return info

    def get_page_count(self, filepath, format_type):
        """Récupère le nombre de pages d'un fichier"""
        try:
            format_type = format_type.lower()

            if format_type in ['cbz', 'zip']:
                with ZipFile(filepath, 'r') as zip_file:
                    return count_images(zip_file.namelist())

            elif format_type in ['cbr', 'rar']:
                with rarfile.RarFile(filepath) as rar_file:
                    return count_images(rar_file.namelist())

            elif format_type in ['cb7', '7z']:
                return count_images(list_7z(filepath))

            elif format_type == 'pdf':
                with open(filepath, 'rb') as f:
                    pdf = PdfReader(f)
                    return len(pdf.pages)

            elif format_type == 'epub':
                book = epub.read_epub(filepath)
                # Compte les chapitres/documents
                return len(list(book.get_items_of_type(ebooklib.ITEM_DOCUMENT)))

        except Exception as e:
            logger.warning(f"Erreur lecture {filepath}: {e}")
            return 0

        return 0

    def _load_page_count_cache(self, cursor, where_sql, params):
        """Nombre de pages déjà connus, par chemin : {filepath: (taille, pages)}"""
        cursor.execute(
            'SELECT v.filepath, v.file_size, v.page_count '
            'FROM volumes v JOIN series s ON v.series_id = s.id '
            f'WHERE {where_sql}', params)
        return {row[0]: (row[1], row[2]) for row in cursor.fetchall() if row[0]}

    def _fill_page_counts(self, volumes, cache):
        """Calcule le nombre de pages HORS transaction, en réutilisant le cache.

        Ouvrir chaque archive/PDF coûte cher en I/O et en mémoire (surtout sur
        Raspberry Pi) : un fichier dont le chemin et la taille n'ont pas changé
        garde son nombre de pages précédent. Retourne le nombre de réutilisations.
        """
        reused = 0
        for volume in volumes:
            cached = cache.get(volume['filepath'])
            if cached and cached[0] == volume['file_size'] and cached[1] is not None:
                volume['page_count'] = cached[1]
                reused += 1
            else:
                volume['page_count'] = self.get_page_count(volume['filepath'], volume['parsed']['format'])
        return reused

    def scan_directory(self, library_id, library_path, auto_enrich=False):
        """Scanne un répertoire pour détecter les séries et volumes
        
        CORRECTION DU BUG:
        - Les sous-répertoires directs de library_path sont les séries
        - Les fichiers dans chaque sous-répertoire sont les volumes de cette série
        
        Args:
            library_id: ID de la bibliothèque
            library_path: Chemin du répertoire à scanner
            auto_enrich: Obsolète (toujours False). L'enrichissement se fait via un bouton séparé
        """
        logger.info(f"Scan du répertoire: {library_path}")

        # Vérifier que le chemin existe et est bien un répertoire
        if not os.path.exists(library_path):
            raise Exception(f"Le chemin n'existe pas: '{library_path}'")
        
        if not os.path.isdir(library_path):
            raise Exception(f"Le chemin n'est pas un répertoire: '{library_path}'")

        # Extensions supportées
        supported_extensions = SUPPORTED_EXTENSIONS

        # Structure pour grouper les fichiers par série
        # Clé = nom du sous-répertoire (= nom de la série)
        series_data = defaultdict(lambda: {
            'volumes': [],
            'path': None
        })

        # Parcourir le répertoire de la bibliothèque
        try:
            # Lister tous les éléments dans le répertoire de la bibliothèque
            items = os.listdir(library_path)
        except PermissionError as e:
            raise Exception(f"Permission refusée pour accéder à: '{library_path}'") from e
        except OSError as e:
            raise Exception(f"Impossible d'accéder au répertoire '{library_path}': {e}") from e
        
        unreadable = set()  # séries présentes mais illisibles : on ne touche pas à leurs volumes

        for item in items:
            item_path = os.path.join(library_path, item)
            
            # Si c'est un répertoire, c'est une série
            if os.path.isdir(item_path):
                series_title = item  # Le nom du dossier EST le nom de la série
                series_data[series_title]['path'] = item_path
                
                # Scanner tous les fichiers dans ce répertoire de série
                try:
                    for filename in os.listdir(item_path):
                        filepath = os.path.join(item_path, filename)
                        
                        # Ignorer les sous-répertoires
                        if os.path.isdir(filepath):
                            continue
                        
                        ext = os.path.splitext(filename)[1].lower()
                        
                        if ext in supported_extensions:
                            parsed = self.parse_filename(filename)
                            
                            series_data[series_title]['volumes'].append({
                                'filename': filename,
                                'filepath': filepath,
                                'parsed': parsed,
                                'file_size': os.path.getsize(filepath)
                            })
                except (PermissionError, OSError) as e:
                    logger.warning(f"Impossible d'accéder à la série '{series_title}' ('{item_path}'): {str(e)}")
                    unreadable.add(series_title)
                    continue
            
            # Si c'est un fichier directement dans la bibliothèque (pas dans un sous-dossier)
            elif os.path.isfile(item_path):
                ext = os.path.splitext(item)[1].lower()
                
                if ext in supported_extensions:
                    # Parser le nom de fichier pour extraire le titre
                    parsed = self.parse_filename(item)
                    
                    # Utiliser le titre extrait comme nom de série
                    # (fallback si fichiers pas organisés en dossiers)
                    if parsed['title']:
                        series_title = parsed['title']
                    else:
                        # Si pas de titre détecté, utiliser le nom du fichier sans extension
                        series_title = os.path.splitext(item)[0]
                    
                    # Le path de la série sera la bibliothèque elle-même
                    if not series_data[series_title]['path']:
                        series_data[series_title]['path'] = library_path
                    
                    series_data[series_title]['volumes'].append({
                        'filename': item,
                        'filepath': item_path,
                        'parsed': parsed,
                        'file_size': os.path.getsize(item_path)
                    })

        logger.info(f"{len(series_data)} séries détectées")

        # Insérer/mettre à jour dans la base de données
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()

        # Bibliothèque vide alors que la base connaît des séries : disque non
        # monté ou partage réseau absent. Ne rien supprimer.
        cursor.execute('SELECT COUNT(*) FROM series WHERE library_id = ?', (library_id,))
        known_series = cursor.fetchone()[0]
        if not series_data and known_series:
            conn.close()
            raise Exception(
                f"Le répertoire '{library_path}' est vide alors que {known_series} série(s) sont "
                "connues : disque non monté ? Scan annulé, rien n'a été supprimé."
            )

        page_cache = self._load_page_count_cache(cursor, 's.library_id = ?', (library_id,))
        reused_total = 0

        for series_title, data in series_data.items():
            volumes = data['volumes']
            series_path = data['path']

            if series_title in unreadable:
                continue

            try:
                # Lire les fichiers AVANT d'ouvrir la transaction d'écriture,
                # pour ne pas verrouiller la base pendant les I/O disque
                reused_total += self._fill_page_counts(volumes, page_cache)

                # Vérifier si la série existe déjà
                cursor.execute('''
                    SELECT id, is_oneshot FROM series
                    WHERE library_id = ? AND title = ?
                ''', (library_id, series_title))

                result = cursor.fetchone()
                is_oneshot = bool(result and result[1])

                if result:
                    # Mettre à jour la série existante
                    series_id = result[0]
                    
                    # Mettre à jour le path de la série
                    if series_path:
                        cursor.execute('UPDATE series SET path = ? WHERE id = ?', (series_path, series_id))

                    # Supprimer les anciens volumes pour cette série
                    cursor.execute('DELETE FROM volumes WHERE series_id = ?', (series_id,))
                else:
                    # Créer une nouvelle série
                    if not series_path:
                        series_path = os.path.join(library_path, series_title)
                    
                    cursor.execute('''
                        INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, has_parts)
                        VALUES (?, ?, ?, 0, '[]', 0)
                    ''', (library_id, series_title, series_path))

                    series_id = cursor.lastrowid

                # Ajouter tous les volumes
                for volume in volumes:
                    try:
                        parsed = volume['parsed']
                        page_count = volume['page_count']

                        cursor.execute('''
                            INSERT INTO volumes
                            (series_id, part_number, part_name, volume_number, filename, filepath,
                             author, year, resolution, file_size, page_count, format)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            series_id,
                            parsed['part_number'],
                            parsed['part_name'],
                            None if is_oneshot else parsed['volume'],
                            volume['filename'],
                            volume['filepath'],
                            parsed['author'],
                            parsed['year'],
                            parsed['resolution'],
                            volume['file_size'],
                            page_count,
                            parsed['format']
                        ))
                    except Exception as vol_error:
                        # Log l'erreur mais continue avec les autres volumes
                        logger.warning(f"Erreur sur volume {volume.get('filename', '?')}: {vol_error}")
                        continue

                # Statistiques : même calcul qu'après un import ou un scan de série
                total_volumes = self.update_series_stats(series_id, conn)

                # Une transaction courte par série : le verrou d'écriture est
                # relâché aussitôt et les autres tâches peuvent écrire entre deux séries
                conn.commit()

                # Affichage sécurisé avec gestion des caractères spéciaux
                try:
                    logger.debug(f"{series_title}: {total_volumes} volumes")
                except UnicodeEncodeError:
                    # Si le print échoue à cause de l'encodage, essayer en ASCII
                    safe_title = series_title.encode('ascii', 'ignore').decode('ascii')
                    logger.debug(f"{safe_title}: {total_volumes} volumes")
                
            except Exception as series_error:
                # Annuler la série en erreur (sans perdre les séries déjà validées)
                conn.rollback()
                try:
                    logger.error(f"Erreur sur série '{series_title}': {series_error}")
                except UnicodeEncodeError:
                    logger.exception(f"Erreur sur une série: {series_error}")
                continue

        # ===== FIX: Supprimer les séries qui ne sont plus sur le disque =====
        # Récupérer toutes les séries actuellement en base de données pour cette bibliothèque
        cursor.execute('''
            SELECT id, title FROM series WHERE library_id = ?
        ''', (library_id,))
        
        series_in_db = {row[1]: row[0] for row in cursor.fetchall()}  # {title: id}
        series_on_disk = set(series_data.keys())  # Titres des séries trouvées sur disque
        
        # Trouver les séries en base de données qui n'existent plus sur disque
        orphaned_series = set(series_in_db.keys()) - series_on_disk
        
        # Supprimer les séries orphelines (les volumes seront supprimés en cascade)
        for orphaned_title in orphaned_series:
            series_id = series_in_db[orphaned_title]
            try:
                cursor.execute('DELETE FROM series WHERE id = ?', (series_id,))
                logger.info(f"Série supprimée (répertoire absent): {orphaned_title}")
            except Exception as e:
                logger.exception(f"Erreur lors de la suppression de '{orphaned_title}': {e}")
        # ====================================================================

        # Mettre à jour la date de scan de la bibliothèque
        cursor.execute('''
            UPDATE libraries
            SET last_scanned = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (library_id,))

        conn.commit()

        conn.close()

        logger.info(f"Nombre de pages réutilisé pour {reused_total} fichier(s) inchangé(s)")
        return len(series_data)
    
    def scan_single_series(self, series_id):
        """Scanne une seule série (met à jour ses volumes)
        
        Args:
            series_id: ID de la série à scanner
            
        Returns:
            Nombre de volumes détectés
        """
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()
        
        # Récupérer les infos de la série
        cursor.execute('''
            SELECT id, library_id, title, path, is_oneshot FROM series WHERE id = ?
        ''', (series_id,))
        
        result = cursor.fetchone()
        if not result:
            conn.close()
            raise Exception(f"Série {series_id} non trouvée")
        
        series_id, library_id, series_title, series_path, is_oneshot = result
        
        # Vérifier si c'est un one-shot - si oui, ne pas scanner
        if is_oneshot:
            conn.close()
            logger.info(f"Série one-shot, pas de scan des volumes: {series_title}")
            return 0
        
        # Vérifier que le chemin existe
        if not series_path or not os.path.exists(series_path):
            conn.close()
            raise Exception(f"Le répertoire de la série n'existe pas: {series_path}")
        
        logger.info(f"Scan de la série: {series_title}")
        
        # Extensions supportées
        supported_extensions = SUPPORTED_EXTENSIONS
        
        # Lister les fichiers dans le répertoire de la série
        volumes_data = []
        
        try:
            for filename in os.listdir(series_path):
                filepath = os.path.join(series_path, filename)
                
                # Ignorer les sous-répertoires
                if os.path.isdir(filepath):
                    continue
                
                ext = os.path.splitext(filename)[1].lower()
                
                if ext in supported_extensions:
                    parsed = self.parse_filename(filename)
                    volumes_data.append({
                        'filename': filename,
                        'filepath': filepath,
                        'parsed': parsed,
                        'file_size': os.path.getsize(filepath)
                    })
        except (PermissionError, OSError) as e:
            conn.close()
            raise Exception(f"Impossible d'accéder au répertoire: {e}") from e
        
        # Nombre de pages : lire les fichiers avant la transaction d'écriture
        page_cache = self._load_page_count_cache(cursor, 's.id = ?', (series_id,))
        self._fill_page_counts(volumes_data, page_cache)

        # Supprimer les anciens volumes de cette série
        cursor.execute('DELETE FROM volumes WHERE series_id = ?', (series_id,))

        # Insérer les nouveaux volumes
        for volume in volumes_data:
            parsed = volume['parsed']
            page_count = volume['page_count']
            
            try:
                cursor.execute('''
                    INSERT INTO volumes (
                        series_id, part_number, part_name, volume_number,
                        filename, filepath, author, year, resolution,
                        file_size, page_count, format
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    series_id,
                    parsed['part_number'],
                    parsed['part_name'],
                    parsed['volume'],
                    volume['filename'],
                    volume['filepath'],
                    parsed['author'] or None,
                    parsed['year'] or None,
                    parsed['resolution'] or None,
                    volume['file_size'],
                    page_count,
                    parsed['format']
                ))
            except Exception as e:
                logger.exception(f"Erreur lors du traitement de {volume['filename']}: {e}")
                continue
        
        conn.commit()
        
        # Mettre à jour les stats de la série
        self.update_series_stats(series_id, conn)
        
        conn.commit()
        conn.close()
        
        logger.info(f"{series_title}: {len(volumes_data)} volumes")
        
        return len(volumes_data)
        
        
    def update_series_stats(self, series_id, conn=None):
        """Met à jour les statistiques d'une série (total, volumes manquants, parties).

        Calcul unique utilisé par le scan complet, le scan d'une série et l'import :
        - total_volumes : nombre de numéros de volume distincts (ou de fichiers
          si aucun n'est numéroté, ex. one-shot) ;
        - missing_volumes : numéros absents entre 1 et le plus grand présent
          (toujours vide pour un one-shot) ;
        - has_parts : au moins un fichier rattaché à une partie.

        Ne valide pas la transaction si conn est fournie. Retourne total_volumes.
        """
        close_conn = conn is None
        if close_conn:
            conn = database.connect(self.db_path, timeout=30.0)
        try:
            cursor = conn.cursor()
            cursor.execute('SELECT is_oneshot FROM series WHERE id = ?', (series_id,))
            row = cursor.fetchone()
            is_oneshot = bool(row and row[0])

            cursor.execute('''
                SELECT DISTINCT volume_number FROM volumes
                WHERE series_id = ? AND volume_number IS NOT NULL
                ORDER BY volume_number
            ''', (series_id,))
            volume_numbers = [r[0] for r in cursor.fetchall()]

            if volume_numbers:
                total_volumes = len(volume_numbers)
            else:
                cursor.execute('SELECT COUNT(*) FROM volumes WHERE series_id = ?', (series_id,))
                total_volumes = cursor.fetchone()[0]

            missing_volumes = []
            if volume_numbers and not is_oneshot:
                present = set(volume_numbers)
                missing_volumes = [n for n in range(1, max(volume_numbers) + 1) if n not in present]

            cursor.execute('''
                SELECT COUNT(*) FROM volumes WHERE series_id = ? AND part_number IS NOT NULL
            ''', (series_id,))
            has_parts = cursor.fetchone()[0] > 0

            cursor.execute('''
                UPDATE series
                SET total_volumes = ?, missing_volumes = ?, has_parts = ?,
                    last_scanned = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (total_volumes, json.dumps(missing_volumes), 1 if has_parts else 0, series_id))

            if close_conn:
                conn.commit()
            return total_volumes
        finally:
            if close_conn:
                conn.close()

    def get_library_stats(self, library_id):
        """Récupère les statistiques d'une bibliothèque"""
        conn = database.connect(self.db_path)
        cursor = conn.cursor()

        # Nombre de séries
        cursor.execute('SELECT COUNT(*) FROM series WHERE library_id = ?', (library_id,))
        series_count = cursor.fetchone()[0]

        # Nombre total de volumes
        cursor.execute('''
            SELECT COUNT(*)
            FROM volumes v
            JOIN series s ON v.series_id = s.id
            WHERE s.library_id = ?
        ''', (library_id,))
        volumes_count = cursor.fetchone()[0]

        conn.close()

        return {
            'series_count': series_count,
            'volumes_count': volumes_count
        }
