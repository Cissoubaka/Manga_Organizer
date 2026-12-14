"""
Module handling file renaming with custom tags
Supported tags:
  [C] - Counter (e.g. [C:01:3] for a counter from 01 with 3 digits)
  [E] - File extension (e.g. [E] -> .pdf)
  [T] - Series title
  [V] - Volume number
  [P] - Part number (if applicable)
  [N] - Original file name (without extension)
"""
import re
from pathlib import Path
from typing import List, Dict, Tuple
import logging
from i18n import _

logger = logging.getLogger(__name__)


class RenamePattern:
    """Class handling the renaming patterns with tags"""
    
    def __init__(self, pattern: str):
        """
        Initialises a renaming pattern

        Args:
            pattern: Pattern with tags. E.g. "[T] - Vol [V] [E]"
        """
        self.pattern = pattern
        self.tags = self._extract_tags()
    
    def _extract_tags(self) -> List[str]:
        """Extracts every tag of the pattern"""
        # Match [TAG] or [TAG:param1:param2:...]
        return re.findall(r'\[([^\]]+)\]', self.pattern)
    
    def validate(self) -> Tuple[bool, str]:
        """
        Validates the pattern

        Returns:
            Tuple (is_valid, error_message)
        """
        for tag in self.tags:
            tag_name = tag.split(':')[0].upper()
            
            # Check that the tag is supported
            if tag_name not in ['C', 'E', 'T', 'V', 'P', 'N']:
                return False, _('Tag non supporté: [{tag}]', tag=tag)
            
            # Tag-specific validations
            if tag_name == 'C':
                parts = tag.split(':')
                if len(parts) < 3:
                    return False, _('Format incorrect pour [C]: utilisez [C:départ:longueur]')
                try:
                    int(parts[1])  # start
                    int(parts[2])  # length
                except ValueError:
                    return False, _('[C] doit avoir des paramètres numériques')
        
        return True, ""
    
    def apply(self, 
              series_title: str,
              volume_number: int = None,
              part_number: int = None,
              original_filename: str = None,
              counter: int = None) -> str:
        """
        Applies the pattern to the file

        Args:
            series_title: Series title
            volume_number: Volume number
            part_number: Part number (optional)
            original_filename: Original file name with extension
            counter: Counter value (for the [C] tag)

        Returns:
            New file name with extension
        """
        result = self.pattern
        
        # Extract the extension of the original file
        if original_filename:
            ext = Path(original_filename).suffix
            # Remove the dot from the extension
            ext_clean = ext.lstrip('.')
        else:
            ext_clean = ""
        
        # Extract the file name without extension
        if original_filename:
            name_only = Path(original_filename).stem
        else:
            name_only = ""
        
        # Replace the tags
        for tag in self.tags:
            tag_full = tag
            tag_name = tag.split(':')[0].upper()
            
            if tag_name == 'T':
                # Series title
                result = result.replace(f'[{tag_full}]', series_title)
            
            elif tag_name == 'V':
                # Volume number
                if volume_number is not None:
                    result = result.replace(f'[{tag_full}]', str(volume_number))
            
            elif tag_name == 'P':
                # Part number
                if part_number is not None:
                    result = result.replace(f'[{tag_full}]', str(part_number))
            
            elif tag_name == 'N':
                # Original file name
                result = result.replace(f'[{tag_full}]', name_only)
            
            elif tag_name == 'E':
                # Extension
                result = result.replace(f'[{tag_full}]', ext_clean)
            
            elif tag_name == 'C':
                # Counter: [C:start:length]
                parts = tag.split(':')
                if len(parts) >= 3 and counter is not None:
                    try:
                        start = int(parts[1])
                        length = int(parts[2])
                        counter_value = start + counter
                        formatted = str(counter_value).zfill(length)
                        result = result.replace(f'[{tag_full}]', formatted)
                    except (ValueError, IndexError):
                        pass
        
        return result
    
    def preview(self,
                files_info: List[Dict]) -> List[Dict]:
        """
        Generates a preview of the renaming for a list of files

        Args:
            files_info: List of dicts with at least:
                       'filename', 'volume_number', 'part_number', 'series_title'

        Returns:
            List of dicts with 'old_name', 'new_name', 'volume_number'
        """
        preview = []
        for idx, file_info in enumerate(files_info):
            new_name = self.apply(
                series_title=file_info.get('series_title', ''),
                volume_number=file_info.get('volume_number'),
                part_number=file_info.get('part_number'),
                original_filename=file_info.get('filename'),
                counter=idx
            )
            
            preview.append({
                'old_name': file_info.get('filename'),
                'new_name': new_name,
                'volume_number': file_info.get('volume_number'),
                'counter': idx
            })
        
        return preview


def build_rename_plan(pattern: str, volumes: List[Dict]) -> List[Dict]:
    """Renaming plan shared by the preview and the execution.

    volumes: dicts 'filename', 'volume_number', 'part_number', 'series_title',
    in display order (the [C] counter depends on it).
    Each plan entry carries 'old_name', 'new_name', 'volume_number',
    'counter' and 'error' (None if the renaming is possible).
    """
    rename_pattern = RenamePattern(pattern)
    plan = rename_pattern.preview(volumes)
    used_tags = {tag.split(':')[0].upper() for tag in rename_pattern.tags}

    counts = {}
    for item in plan:
        counts[item['new_name'].casefold()] = counts.get(item['new_name'].casefold(), 0) + 1

    for item, volume in zip(plan, volumes):
        new_name = item['new_name']
        error = None
        if 'V' in used_tags and volume.get('volume_number') is None:
            error = _('Numéro de volume inconnu pour ce fichier (tag [V])')
        elif 'P' in used_tags and volume.get('part_number') is None:
            error = _('Numéro de partie inconnu pour ce fichier (tag [P])')
        elif (not new_name.strip() or new_name in ('.', '..') or '/' in new_name
              or '\\' in new_name or '\x00' in new_name):
            error = _('Nom de fichier invalide')
        elif counts[new_name.casefold()] > 1:
            error = _('Plusieurs fichiers obtiendraient ce nom')
        item['error'] = error
    return plan


class FileRenamer:
    """Class performing the actual renaming of the files"""

    @staticmethod
    def execute_plan(series_path: str, plan: List[Dict]) -> List[Dict]:
        """Renames the files of the plan in series_path.

        Two passes (to temporary names, then to the final names) to
        allow name swaps inside the batch. A file whose final
        name is already taken by a file outside the batch is not renamed.
        """
        base = Path(series_path)
        results = []
        batch_old = {item['old_name'] for item in plan if not item.get('error')}
        staged = []

        for idx, item in enumerate(plan):
            result = {'old_name': item['old_name'], 'new_name': item['new_name'], 'success': False}
            results.append(result)
            if item.get('error'):
                result['error'] = item['error']
                continue
            if item['old_name'] == item['new_name']:
                result.update(success=True, unchanged=True)
                continue
            old_path = base / item['old_name']
            new_path = base / item['new_name']
            if not old_path.is_file():
                result['error'] = _('Fichier introuvable')
                continue
            if new_path.exists() and item['new_name'] not in batch_old:
                result['error'] = _('Fichier destination existe déjà')
                continue
            tmp_path = base / f".renaming-{idx}-{item['old_name']}"
            try:
                old_path.rename(tmp_path)
            except OSError as e:
                result['error'] = str(e)
                continue
            staged.append((result, old_path, tmp_path, new_path))

        for result, old_path, tmp_path, new_path in staged:
            try:
                if new_path.exists():
                    raise FileExistsError(_('Fichier destination existe déjà'))
                tmp_path.rename(new_path)
                result['success'] = True
                logger.info(f"Fichier renommé: {result['old_name']} -> {result['new_name']}")
            except OSError as e:
                result['error'] = str(e)
                try:
                    tmp_path.rename(old_path)
                except OSError as restore_error:
                    result['error'] += f" (fichier resté sous le nom {tmp_path.name} : {restore_error})"
                logger.error(f"Erreur renommage {result['old_name']}: {e}")

        return results
