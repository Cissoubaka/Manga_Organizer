"""
Scanner that analyses the manga libraries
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
from i18n import _
from .release_tags import bracket_tags, resolution_from_tag

logger = logging.getLogger(__name__)


# Recognised volume formats (scan and import)
SUPPORTED_EXTENSIONS = {'.cbz', '.cbr', '.cb7', '.zip', '.rar', '.7z', '.pdf', '.epub'}

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.avif')

# 7-Zip command line tool (p7zip-full / 7zip package)
SEVEN_ZIP = next((shutil.which(name) for name in ('7z', '7za', '7zz') if shutil.which(name)), None)


def list_7z(filepath):
    """File names of a 7z archive (through the 7z tool, like unrar for RAR)"""
    if not SEVEN_ZIP:
        raise RuntimeError(_('outil 7z introuvable : installez p7zip-full pour lire les .cb7/.7z'))
    output = subprocess.run([SEVEN_ZIP, 'l', '-slt', '-ba', '--', filepath],
                            capture_output=True, text=True, timeout=120, check=True).stdout
    # One entry per "Path = ..." block; folders are ignored by count_images
    return [line[len('Path = '):] for line in output.splitlines() if line.startswith('Path = ')]


def count_images(names):
    """Number of images in an archive (excluding macOS metadata __MACOSX/ and ._*)"""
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
        """Parses the file name to extract the metadata"""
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

        # Remove the extension to make parsing easier
        name_without_ext = os.path.splitext(filename)[0]

        # BEFORE normalisation: extract the resolutions from the brackets
        # Patterns: [Digital-XXX], [XXX] where XXX >= 300, etc.
        excluded_numbers = set()  # Numbers to exclude from volume detection (resolutions)
        
        # Every [...] tag giving a resolution: [Digital-1900px], [1600], [HD-1920]...
        for tag in bracket_tags(name_without_ext):
            px = resolution_from_tag(tag)
            if px:
                excluded_numbers.add(px)
                excluded_numbers.update(int(n) for n in re.findall(r'\d+', tag))
                if not info['resolution']:
                    info['resolution'] = tag

        # The [...] tags (language, resolution, team) are not part of the title
        # nor of the volume number
        without_tags = re.sub(r'\[[^\[\]]*\]', ' ', name_without_ext).strip() or name_without_ext

        # IMPROVEMENT: normalise the name by replacing dots, underscores and special characters with spaces
        # Except for dots inside numbers (like 1.5)
        # Dots are also kept in special patterns like "Vol." or "T.01"
        normalized_name = without_tags

        # Replace dots with spaces, unless preceded/followed by a digit
        normalized_name = re.sub(r'\.(?!\d)', ' ', normalized_name)  # Dot not followed by a digit
        normalized_name = re.sub(r'(?<!\d)\.', ' ', normalized_name)  # Dot not preceded by a digit
        
        # Replace underscores and special characters with spaces
        normalized_name = re.sub(r'[_!,;:?\[\]{}()«»„""]', ' ', normalized_name)
        
        # Collapse multiple spaces
        normalized_name = re.sub(r'\s+', ' ', normalized_name).strip()

        # Extract the part/arc (Part XX, Arc XX, Partie XX)
        part_match = re.search(r'(?:Part|Arc|Partie)\s+(\d+)', normalized_name, re.IGNORECASE)
        if part_match:
            info['part_number'] = int(part_match.group(1))
            # Try to extract the part name
            part_name_match = re.search(r'(?:Part|Arc|Partie)\s+\d+\s*-\s*([^T]+?)(?=\s+T\d+)', normalized_name, re.IGNORECASE)
            if part_name_match:
                info['part_name'] = part_name_match.group(1).strip()

        # Extract the volume number with improved patterns
        # If there is a part, first look for an explicit volume AFTER the part
        if info['part_number']:
            # Look after "Part X" or "Part X - Name" for a "T Y" or "- T Y" pattern
            after_part = re.search(r'(?:Part|Arc|Partie)\s+\d+(?:\s*-\s*[^T-]*?)?\s*-?\s*T[\s\.]?(\d+)', normalized_name, re.IGNORECASE)
            if after_part:
                info['volume'] = int(after_part.group(1))

        # If no volume found yet, use the standard patterns
        if not info['volume']:
            volume_patterns = [
                r'Tome[\s\.](\d+)',               # Tome 09, Tome.09
                r'\bINT[\s\.]?(\d+)',              # INT03 (intégrale)
                r'T[\s\.]?(\d+)',                 # T04, T.04, T 4
                r'Vol\.?\s*(\d+)',                # Vol. 4, Vol 4, Vol.4
                r'Volume[\s\.](\d+)',             # Volume 4, Volume.4
                r'v[\s\.]?(\d+)',                 # v4, v.4
                r'#(\d+)',                        # #4
                r'-\s*(\d+)(?:\s|$)',             # - 08 (at the end or followed by a space)
                r'\s(\d{1,2})\s+(?=[A-Za-z])',   # 08 Noda - number followed by space(s) and a letter (e.g. Golden kamui 08 Noda)
                r'\s(\d+)\s*(?:FR|EN|VF|VO)',    # 09 FR (nombre avant langue)
                r'\s(\d{1,3})$'                   # 08 (1-3 digit number at the end, avoids years)
            ]

            for pattern in volume_patterns:
                match = re.search(pattern, normalized_name, re.IGNORECASE)
                if match:
                    potential_volume = int(match.group(1))
                    # Filter out false detections:
                    # - Years (between 1800-2099)
                    # - Numbers too large to be volumes (> 999)
                    # - Numbers that are resolutions
                    if not (1800 <= potential_volume <= 2099 or potential_volume > 999 or potential_volume in excluded_numbers):
                        info['volume'] = potential_volume
                        break

        # Extract the title (before Part/Arc or before the volume number)
        if info['part_number']:
            title_match = re.match(r'^(.+?)\s+(?:Part|Arc|Partie)\s*\d+', normalized_name, re.IGNORECASE)
        else:
            # Progressively try different patterns to extract the title
            title_patterns = [
                r'^(.+?)\s+(?:Tome|INT[\s\.]?\d+|T[\s\.]?\d+|Vol|Volume|v[\s\.]?\d+|#\d+|-\s*\d+)',  # Patterns explicites
                r'^(.+?)\s+(\d{1,2})\s*(?:\(|\[)',  # Title before number + parenthesis/bracket (e.g. "Golden kamui 01 (Noda)")
                r'^(.+?)\s+\d{1,2}\s+(?=[A-Za-z])',  # Title before number + word (e.g. "Golden kamui 08 Noda")
            ]
            title_match = None
            for pattern in title_patterns:
                title_match = re.match(pattern, normalized_name, re.IGNORECASE)
                if title_match:
                    break

        if title_match:
            info['title'] = title_match.group(1).strip()
        else:
            # If no volume pattern was found, try to clean the title
            # Remove the usual tags at the end
            clean_title = re.sub(r'\s*\b(?:FR|EN|VF|VO|FRENCH|ENGLISH)\b.*$', '', normalized_name, flags=re.IGNORECASE)
            clean_title = re.sub(r'\s*-\s*[A-Za-z0-9]+$', '', clean_title)  # Remove the release tags
            info['title'] = clean_title.strip() if clean_title else normalized_name

        # Without a prefix (T, Vol...), the volume number stays attached to the title:
        # "Gantz 2" -> title "Gantz", otherwise the import does not find the series
        if info['volume'] is not None and not info['part_number']:
            stripped = re.sub(rf'\s+0*{info["volume"]}$', '', info['title'])
            if stripped:
                info['title'] = stripped

        # Clean the title (remove repeated dashes, extra spaces)
        info['title'] = re.sub(r'\s*-\s*$', '', info['title'])
        info['title'] = re.sub(r'\s+', ' ', info['title']).strip()

        # Extract the author (searches the full name with extension)
        author_match = re.search(r'\(([^)]+?)\)', filename)
        if author_match:
            potential_author = author_match.group(1)
            # Avoid taking the year as the author
            if not re.match(r'^\d{4}$', potential_author):
                info['author'] = potential_author

        # Also look for the author after a dash (format: title - author)
        if not info['author']:
            author_dash_match = re.search(r'-\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s*(?:T\d+|Tome|Vol)', normalized_name)
            if author_dash_match:
                info['author'] = author_dash_match.group(1).strip()

        # Extract the year
        # (outside the [...] tags, where 1920 is a resolution, unless a tag is only a year)
        year_match = (re.search(r'\b(19\d{2}|20\d{2})\b', without_tags)
                      or re.search(r'\[\s*(19\d{2}|20\d{2})\s*\]', name_without_ext))
        if year_match:
            info['year'] = int(year_match.group(1))

        # Extract the resolution (1920x1080, etc.)
        # Do not overwrite the resolution already extracted from the brackets
        if not info['resolution']:
            resolution_match = re.search(r'(\d{3,4}x\d{3,4})', filename)
            if resolution_match:
                info['resolution'] = resolution_match.group(1)

        return info

    def get_page_count(self, filepath, format_type):
        """Gets the number of pages of a file"""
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
                # Counts the chapters/documents
                return len(list(book.get_items_of_type(ebooklib.ITEM_DOCUMENT)))

        except Exception as e:
            logger.warning(f"Erreur lecture {filepath}: {e}")
            return 0

        return 0

    def _load_page_count_cache(self, cursor, where_sql, params):
        """Page counts already known, by path: {filepath: (size, pages)}"""
        cursor.execute(
            'SELECT v.filepath, v.file_size, v.page_count '
            'FROM volumes v JOIN series s ON v.series_id = s.id '
            f'WHERE {where_sql}', params)
        return {row[0]: (row[1], row[2]) for row in cursor.fetchall() if row[0]}

    def _fill_page_counts(self, volumes, cache):
        """Computes the page counts OUTSIDE the transaction, reusing the cache.

        Opening every archive/PDF is costly in I/O and memory (especially on
        a Raspberry Pi): a file whose path and size have not changed
        keeps its previous page count. Returns the number of reuses.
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
        """Scans a folder to detect the series and volumes

        BUG FIX:
        - The direct subfolders of library_path are the series
        - The files in each subfolder are the volumes of that series

        Args:
            library_id: ID of the library
            library_path: Path of the folder to scan
            auto_enrich: Obsolete (always False). Enrichment is done through a separate button
        """
        logger.info(f"Scan du répertoire: {library_path}")

        # Check that the path exists and is a folder
        if not os.path.exists(library_path):
            raise Exception(_("Le chemin n'existe pas: '{library_path}'", library_path=library_path))
        
        if not os.path.isdir(library_path):
            raise Exception(_("Le chemin n'est pas un répertoire: '{library_path}'", library_path=library_path))

        # Supported extensions
        supported_extensions = SUPPORTED_EXTENSIONS

        # Structure grouping the files by series
        # Key = subfolder name (= series name)
        series_data = defaultdict(lambda: {
            'volumes': [],
            'path': None
        })

        # Walk the library folder
        try:
            # List every item in the library folder
            items = os.listdir(library_path)
        except PermissionError as e:
            raise Exception(_("Permission refusée pour accéder à: '{library_path}'", library_path=library_path)) from e
        except OSError as e:
            raise Exception(_("Impossible d'accéder au répertoire '{library_path}': {error}", library_path=library_path, error=e)) from e
        
        unreadable = set()  # series present but unreadable: leave their volumes alone

        for item in items:
            item_path = os.path.join(library_path, item)
            
            # A folder is a series
            if os.path.isdir(item_path):
                series_title = item  # The folder name IS the series name
                series_data[series_title]['path'] = item_path
                
                # Scan every file in this series folder
                try:
                    for filename in os.listdir(item_path):
                        filepath = os.path.join(item_path, filename)
                        
                        # Skip subfolders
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
            
            # A file directly in the library (not in a subfolder)
            elif os.path.isfile(item_path):
                ext = os.path.splitext(item)[1].lower()
                
                if ext in supported_extensions:
                    # Parse the file name to extract the title
                    parsed = self.parse_filename(item)
                    
                    # Use the extracted title as the series name
                    # (fallback when files are not organised in folders)
                    if parsed['title']:
                        series_title = parsed['title']
                    else:
                        # If no title was detected, use the file name without extension
                        series_title = os.path.splitext(item)[0]
                    
                    # The series path is the library itself
                    if not series_data[series_title]['path']:
                        series_data[series_title]['path'] = library_path
                    
                    series_data[series_title]['volumes'].append({
                        'filename': item,
                        'filepath': item_path,
                        'parsed': parsed,
                        'file_size': os.path.getsize(item_path)
                    })

        logger.info(f"{len(series_data)} séries détectées")

        # Insert/update in the database
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()

        # Empty library while the database knows series: disk not
        # mounted or network share missing. Delete nothing.
        cursor.execute('SELECT COUNT(*) FROM series WHERE library_id = ?', (library_id,))
        known_series = cursor.fetchone()[0]
        if not series_data and known_series:
            conn.close()
            raise Exception(
                _("Le répertoire '{library_path}' est vide alors que {known_series} série(s) sont connues : disque non monté ? Scan annulé, rien n'a été supprimé.", library_path=library_path, known_series=known_series)
            )

        page_cache = self._load_page_count_cache(cursor, 's.library_id = ?', (library_id,))
        reused_total = 0

        for series_title, data in series_data.items():
            volumes = data['volumes']
            series_path = data['path']

            if series_title in unreadable:
                continue

            try:
                # Read the files BEFORE opening the write transaction,
                # so the database is not locked during disk I/O
                reused_total += self._fill_page_counts(volumes, page_cache)

                # Check whether the series already exists
                cursor.execute('''
                    SELECT id, is_oneshot FROM series
                    WHERE library_id = ? AND title = ?
                    ORDER BY id
                ''', (library_id, series_title))

                result = cursor.fetchone()
                is_oneshot = bool(result and result[1])

                if result:
                    # Update the existing series
                    series_id = result[0]
                    
                    # Update the series path
                    if series_path:
                        cursor.execute('UPDATE series SET path = ? WHERE id = ?', (series_path, series_id))

                    # Delete the old volumes of this series
                    cursor.execute('DELETE FROM volumes WHERE series_id = ?', (series_id,))
                else:
                    # Create a new series
                    if not series_path:
                        series_path = os.path.join(library_path, series_title)
                    
                    cursor.execute('''
                        INSERT INTO series (library_id, title, path, total_volumes, missing_volumes, has_parts)
                        VALUES (?, ?, ?, 0, '[]', 0)
                    ''', (library_id, series_title, series_path))

                    series_id = cursor.lastrowid

                # Add every volume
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
                        # Log the error but go on with the other volumes
                        logger.warning(f"Erreur sur volume {volume.get('filename', '?')}: {vol_error}")
                        continue

                # Statistics: same computation as after an import or a series scan
                total_volumes = self.update_series_stats(series_id, conn)

                # One short transaction per series: the write lock is
                # released at once and other tasks can write between two series
                conn.commit()

                # Safe display handling special characters
                try:
                    logger.debug(f"{series_title}: {total_volumes} volumes")
                except UnicodeEncodeError:
                    # If print fails because of the encoding, try in ASCII
                    safe_title = series_title.encode('ascii', 'ignore').decode('ascii')
                    logger.debug(f"{safe_title}: {total_volumes} volumes")
                
            except Exception as series_error:
                # Roll back the failing series (without losing the series already committed)
                conn.rollback()
                try:
                    logger.error(f"Erreur sur série '{series_title}': {series_error}")
                except UnicodeEncodeError:
                    logger.exception(f"Erreur sur une série: {series_error}")
                continue

        # ===== FIX: delete the series no longer on disk =====
        # Get every series currently in the database for this library
        cursor.execute('''
            SELECT id, title FROM series WHERE library_id = ?
        ''', (library_id,))
        
        # Delete the series no longer on disk, and the extra records of a
        # series recorded several times: only the first one is updated above
        # (volumes are deleted in cascade)
        kept = set()
        for series_id, orphaned_title in sorted(cursor.fetchall()):
            if orphaned_title in series_data and orphaned_title not in kept:
                kept.add(orphaned_title)
                continue
            try:
                cursor.execute('DELETE FROM series WHERE id = ?', (series_id,))
                reason = 'fiche en double' if orphaned_title in kept else 'répertoire absent'
                logger.info(f"Série supprimée ({reason}): {orphaned_title}")
            except Exception as e:
                logger.exception(f"Erreur lors de la suppression de '{orphaned_title}': {e}")
        # ====================================================================

        # Update the scan date of the library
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
        """Scans a single series (updates its volumes)

        Args:
            series_id: ID of the series to scan

        Returns:
            Number of detected volumes
        """
        conn = database.connect(self.db_path, timeout=30.0)
        cursor = conn.cursor()
        
        # Get the series info
        cursor.execute('''
            SELECT id, library_id, title, path, is_oneshot FROM series WHERE id = ?
        ''', (series_id,))
        
        result = cursor.fetchone()
        if not result:
            conn.close()
            raise Exception(_('Série {series_id} non trouvée', series_id=series_id))
        
        series_id, library_id, series_title, series_path, is_oneshot = result
        
        # Check whether it is a one-shot - if so, do not scan
        if is_oneshot:
            conn.close()
            logger.info(f"Série one-shot, pas de scan des volumes: {series_title}")
            return 0
        
        # Check that the path exists
        if not series_path or not os.path.exists(series_path):
            conn.close()
            raise Exception(_("Le répertoire de la série n'existe pas: {series_path}", series_path=series_path))
        
        logger.info(f"Scan de la série: {series_title}")
        
        # Supported extensions
        supported_extensions = SUPPORTED_EXTENSIONS
        
        # List the files in the series folder
        volumes_data = []
        
        try:
            for filename in os.listdir(series_path):
                filepath = os.path.join(series_path, filename)
                
                # Skip subfolders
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
            raise Exception(_("Impossible d'accéder au répertoire: {error}", error=e)) from e
        
        # Page counts: read the files before the write transaction
        page_cache = self._load_page_count_cache(cursor, 's.id = ?', (series_id,))
        self._fill_page_counts(volumes_data, page_cache)

        # Delete the old volumes of this series
        cursor.execute('DELETE FROM volumes WHERE series_id = ?', (series_id,))

        # Insert the new volumes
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
        
        # Update the series stats
        self.update_series_stats(series_id, conn)
        
        conn.commit()
        conn.close()
        
        logger.info(f"{series_title}: {len(volumes_data)} volumes")
        
        return len(volumes_data)
        
        
    def update_series_stats(self, series_id, conn=None):
        """Updates the statistics of a series (total, missing volumes, parts).

        Single computation used by the full scan, the series scan and the import:
        - total_volumes: number of distinct volume numbers (or of files
          if none is numbered, e.g. one-shot);
        - missing_volumes: numbers absent between 1 and the highest present
          (always empty for a one-shot);
        - has_parts: at least one file belongs to a part.

        Does not commit the transaction if conn is given. Returns total_volumes.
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
        """Gets the statistics of a library"""
        conn = database.connect(self.db_path)
        cursor = conn.cursor()

        # Number of series
        cursor.execute('SELECT COUNT(*) FROM series WHERE library_id = ?', (library_id,))
        series_count = cursor.fetchone()[0]

        # Total number of volumes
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
