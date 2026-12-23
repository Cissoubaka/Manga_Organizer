"""ComicInfo.xml written into the CBZ files, for Komga, Kavita and readers.

The metadata comes from the series sheet (MangaBaka) and from the file
name (volume number, year, team). A ComicInfo.xml already in the archive
is kept and updated: only the fields this application knows are set,
the others stay as they are.

The archive is rebuilt next to the original (pages copied as they are)
and replaces it only once complete, so an interruption never leaves a
half-written file. CBR and CB7 archives cannot be written and are skipped.
"""
import json
import logging
import os
import tempfile
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile

import database
import tasks
from i18n import _
from .release_tags import parse_release

logger = logging.getLogger(__name__)

COMICINFO_NAME = 'ComicInfo.xml'
WRITABLE_FORMATS = ('cbz', 'zip')
XSI = 'http://www.w3.org/2001/XMLSchema-instance'
XSD = 'http://www.w3.org/2001/XMLSchema'

# Order of the fields in the ComicInfo schema (v2.0)
FIELD_ORDER = [
    'Title', 'Series', 'Number', 'Count', 'Volume', 'Summary', 'Notes', 'Year', 'Month', 'Day',
    'Writer', 'Penciller', 'Inker', 'Colorist', 'Letterer', 'CoverArtist', 'Editor', 'Translator',
    'Publisher', 'Imprint', 'Genre', 'Tags', 'Web', 'PageCount', 'LanguageISO', 'Format',
    'BlackAndWhite', 'Manga', 'Characters', 'Teams', 'Locations', 'ScanInformation',
    'StoryArc', 'StoryArcNumber', 'SeriesGroup', 'AgeRating', 'Pages', 'CommunityRating',
    'MainCharacterOrTeam', 'Review', 'GTIN',
]

# MangaBaka type -> reading direction
MANGA_VALUES = {'manga': 'YesAndRightToLeft', 'manhwa': 'Yes', 'manhua': 'Yes',
                'oel': 'Yes', 'novel': 'No'}
AGE_RATINGS = {'erotica': 'Mature 17+', 'pornographic': 'Adults Only 18+'}


def _json_list(text):
    try:
        value = json.loads(text) if text else []
    except ValueError:
        return []
    return [str(v) for v in value] if isinstance(value, list) else []


def series_fields(row, language=''):
    """Fields shared by every volume of a series (row: see SERIES_COLUMNS)"""
    (title, mangaka, editor, genres, themes, mb_type, content_rating, total, url, mb_id) = row
    fields = {
        'Series': title,
        'Count': str(total) if total else None,
        'Writer': mangaka,
        'Publisher': editor,
        'Genre': ', '.join(_json_list(genres)) or None,
        'Tags': ', '.join(_json_list(themes)) or None,
        'Web': url,
        'LanguageISO': language or None,
        'Manga': MANGA_VALUES.get((mb_type or '').lower()),
        'AgeRating': AGE_RATINGS.get((content_rating or '').lower()),
        'Notes': _('Métadonnées de Manga Organizer (MangaBaka {id})', id=mb_id) if mb_id
                 else _('Métadonnées de Manga Organizer'),
    }
    return fields


def volume_fields(base, volume):
    """Fields of one file: base fields + number, year, pages, team"""
    filename, volume_number, year, page_count, part_name = volume
    fields = dict(base)
    if volume_number is not None:
        fields['Number'] = str(volume_number)
    if part_name:
        fields['StoryArc'] = part_name
    if year:
        fields['Year'] = str(year)
    if page_count:
        fields['PageCount'] = str(page_count)
    team = parse_release(filename or '')['team']
    if team:
        fields['ScanInformation'] = team
    return {k: v for k, v in fields.items() if v not in (None, '')}


def merge_xml(existing, fields):
    """ComicInfo.xml with these fields set; the other fields of `existing` are kept"""
    root = None
    if existing:
        try:
            root = ET.fromstring(existing)
            if root.tag != 'ComicInfo':
                root = None
        except ET.ParseError:
            root = None
    if root is None:
        root = ET.Element('ComicInfo')
    for name, value in fields.items():
        element = root.find(name)
        if element is None:
            element = ET.SubElement(root, name)
        element.text = str(value)
    # Schema order (readers are tolerant, but keep it tidy)
    rank = {name: i for i, name in enumerate(FIELD_ORDER)}
    children = sorted(list(root), key=lambda e: rank.get(e.tag, len(rank)))
    for child in list(root):
        root.remove(child)
    root.extend(children)
    root.attrib.clear()
    root.set('xmlns:xsi', XSI)
    root.set('xmlns:xsd', XSD)
    ET.indent(root, space='  ')
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding='utf-8') + b'\n'


def _comicinfo_entry(archive):
    for info in archive.infolist():
        if info.filename.replace('\\', '/').lower() == COMICINFO_NAME.lower():
            return info
    return None


def write_comicinfo(filepath, fields):
    """Writes (or updates) ComicInfo.xml in a CBZ. Returns 'written' or 'unchanged'."""
    with ZipFile(filepath) as source:
        entry = _comicinfo_entry(source)
        existing = source.read(entry) if entry else None
        content = merge_xml(existing, fields)
        if existing == content:
            return 'unchanged'
        directory = os.path.dirname(filepath)
        handle, temp_path = tempfile.mkstemp(prefix='.comicinfo-', suffix='.tmp', dir=directory)
        os.close(handle)
        try:
            with ZipFile(temp_path, 'w') as target:
                for info in source.infolist():
                    if info is entry:
                        continue
                    # Same compression as in the original (images usually stored)
                    target.writestr(info, source.read(info))
                target.writestr(COMICINFO_NAME, content, compress_type=ZIP_DEFLATED)
            os.chmod(temp_path, os.stat(filepath).st_mode & 0o7777)
            os.replace(temp_path, filepath)
        except BaseException:
            try:
                os.remove(temp_path)
            except OSError:
                pass
            raise
    return 'written'


def read_comicinfo(filepath):
    """Fields of the ComicInfo.xml of a CBZ ({} if none)"""
    with ZipFile(filepath) as archive:
        entry = _comicinfo_entry(archive)
        if not entry:
            return {}
        root = ET.fromstring(archive.read(entry))
    return {child.tag: child.text for child in root}


SERIES_COLUMNS = '''s.title, s.mangabaka_mangaka, s.mangabaka_editor, s.mangabaka_genres,
    s.mangabaka_themes, s.mangabaka_type, s.mangabaka_content_rating,
    s.mangabaka_total_volumes, s.mangabaka_url, s.mangabaka_id'''


def run_comicinfo(db_path, library_id=None, series_id=None, language=''):
    """Writes ComicInfo.xml in the CBZ of one series, one library or all. Background task."""
    conn = database.connect(db_path, timeout=120.0)
    try:
        cursor = conn.cursor()
        where, params = '', ()
        if series_id:
            where, params = 'WHERE s.id = ?', (series_id,)
        elif library_id:
            where, params = 'WHERE s.library_id = ?', (library_id,)
        cursor.execute(f'''
            SELECT s.id, {SERIES_COLUMNS}, v.id, v.filepath, LOWER(COALESCE(v.format, '')),
                   v.filename, v.volume_number, v.year, v.page_count, v.part_name
            FROM volumes v JOIN series s ON v.series_id = s.id
            {where} ORDER BY s.title, v.part_number, v.volume_number
        ''', params)
        rows = cursor.fetchall()
        counts = {'total': len(rows), 'written': 0, 'unchanged': 0, 'skipped': 0,
                  'failed': 0, 'cancelled': False, 'errors': []}
        tasks.progress(done=0, total=len(rows))
        base_cache = {}
        for index, row in enumerate(rows, 1):
            if tasks.cancelled():
                counts['cancelled'] = True
                break
            sid, series_row = row[0], row[1:11]
            volume_id, filepath, fmt = row[11], row[12], row[13]
            tasks.progress(done=index, message=os.path.basename(filepath or ''))
            if fmt not in WRITABLE_FORMATS or not filepath or not os.path.isfile(filepath):
                counts['skipped'] += 1
                continue
            if sid not in base_cache:
                base_cache[sid] = series_fields(series_row, language)
            try:
                status = write_comicinfo(filepath, volume_fields(base_cache[sid], row[14:19]))
            except (OSError, BadZipFile, RuntimeError, ValueError) as e:
                counts['failed'] += 1
                if len(counts['errors']) < 50:
                    counts['errors'].append({'file': os.path.basename(filepath), 'error': str(e)[:200]})
                logger.warning(f"ComicInfo non écrit dans {filepath} : {e}")
                continue
            counts[status] += 1
            if status == 'written':
                # The file changed: keep its size and the deep scan measure
                # (the pages are the same)
                stat = os.stat(filepath)
                cursor.execute('UPDATE volumes SET file_size = ? WHERE id = ?', (stat.st_size, volume_id))
                cursor.execute('UPDATE file_measurements SET file_size = ?, mtime = ? WHERE filepath = ?',
                               (stat.st_size, stat.st_mtime, filepath))
                if counts['written'] % 20 == 0:
                    conn.commit()
        conn.commit()
        logger.info(f"ComicInfo : {dict((k, v) for k, v in counts.items() if k != 'errors')}")
        return counts
    finally:
        conn.close()
