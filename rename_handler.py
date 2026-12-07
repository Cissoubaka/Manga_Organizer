"""
Module pour gérer le renommage de fichiers avec tags personnalisés
Tags supportés:
  [C] - Compteur (Ex: [C:01:3] pour compteur de 01 avec 3 chiffres)
  [E] - Extension du fichier (Ex: [E] -> .pdf)
  [T] - Titre de la série
  [V] - Numéro de volume
  [P] - Numéro de partie (si applicable)
  [N] - Nom du fichier original (sans extension)
"""
import re
from pathlib import Path
from typing import List, Dict, Tuple
import logging

logger = logging.getLogger(__name__)


class RenamePattern:
    """Classe pour gérer les patterns de renommage avec tags"""
    
    def __init__(self, pattern: str):
        """
        Initialise un pattern de renommage
        
        Args:
            pattern: Pattern avec tags. Ex: "[T] - Vol [V] [E]"
        """
        self.pattern = pattern
        self.tags = self._extract_tags()
    
    def _extract_tags(self) -> List[str]:
        """Extrait tous les tags du pattern"""
        # Match [TAG] ou [TAG:param1:param2:...]
        return re.findall(r'\[([^\]]+)\]', self.pattern)
    
    def validate(self) -> Tuple[bool, str]:
        """
        Valide le pattern
        
        Returns:
            Tuple (is_valid, error_message)
        """
        for tag in self.tags:
            tag_name = tag.split(':')[0].upper()
            
            # Vérifier que le tag est supporté
            if tag_name not in ['C', 'E', 'T', 'V', 'P', 'N']:
                return False, f"Tag non supporté: [{tag}]"
            
            # Validations spécifiques par tag
            if tag_name == 'C':
                parts = tag.split(':')
                if len(parts) < 3:
                    return False, "Format incorrect pour [C]: utilisez [C:départ:longueur]"
                try:
                    int(parts[1])  # départ
                    int(parts[2])  # longueur
                except ValueError:
                    return False, "[C] doit avoir des paramètres numériques"
        
        return True, ""
    
    def apply(self, 
              series_title: str,
              volume_number: int = None,
              part_number: int = None,
              original_filename: str = None,
              counter: int = None) -> str:
        """
        Applique le pattern au fichier
        
        Args:
            series_title: Titre de la série
            volume_number: Numéro de volume
            part_number: Numéro de partie (optionnel)
            original_filename: Nom du fichier original avec extension
            counter: Valeur du compteur (pour tag [C])
        
        Returns:
            Nouveau nom de fichier avec extension
        """
        result = self.pattern
        
        # Extraire l'extension du fichier original
        if original_filename:
            ext = Path(original_filename).suffix
            # Retirer le point de l'extension
            ext_clean = ext.lstrip('.')
        else:
            ext_clean = ""
        
        # Extraire le nom du fichier sans extension
        if original_filename:
            name_only = Path(original_filename).stem
        else:
            name_only = ""
        
        # Remplacer les tags
        for tag in self.tags:
            tag_full = tag
            tag_name = tag.split(':')[0].upper()
            
            if tag_name == 'T':
                # Titre de la série
                result = result.replace(f'[{tag_full}]', series_title)
            
            elif tag_name == 'V':
                # Numéro de volume
                if volume_number is not None:
                    result = result.replace(f'[{tag_full}]', str(volume_number))
            
            elif tag_name == 'P':
                # Numéro de partie
                if part_number is not None:
                    result = result.replace(f'[{tag_full}]', str(part_number))
            
            elif tag_name == 'N':
                # Nom du fichier original
                result = result.replace(f'[{tag_full}]', name_only)
            
            elif tag_name == 'E':
                # Extension
                result = result.replace(f'[{tag_full}]', ext_clean)
            
            elif tag_name == 'C':
                # Compteur: [C:départ:longueur]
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
        Génère un aperçu du renommage pour une liste de fichiers
        
        Args:
            files_info: Liste de dicts avec au moins: 
                       'filename', 'volume_number', 'part_number', 'series_title'
        
        Returns:
            Liste de dicts avec 'old_name', 'new_name', 'volume_number'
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
    """Plan de renommage commun à l'aperçu et à l'exécution.

    volumes : dicts 'filename', 'volume_number', 'part_number', 'series_title',
    dans l'ordre d'affichage (le compteur [C] en dépend).
    Chaque entrée du plan porte 'old_name', 'new_name', 'volume_number',
    'counter' et 'error' (None si le renommage est possible).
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
            error = 'Numéro de volume inconnu pour ce fichier (tag [V])'
        elif 'P' in used_tags and volume.get('part_number') is None:
            error = 'Numéro de partie inconnu pour ce fichier (tag [P])'
        elif (not new_name.strip() or new_name in ('.', '..') or '/' in new_name
              or '\\' in new_name or '\x00' in new_name):
            error = 'Nom de fichier invalide'
        elif counts[new_name.casefold()] > 1:
            error = 'Plusieurs fichiers obtiendraient ce nom'
        item['error'] = error
    return plan


class FileRenamer:
    """Classe pour effectuer le renommage réel des fichiers"""

    @staticmethod
    def execute_plan(series_path: str, plan: List[Dict]) -> List[Dict]:
        """Renomme les fichiers du plan dans series_path.

        Deux passes (vers des noms temporaires, puis vers les noms finaux) pour
        permettre les échanges de noms à l'intérieur du lot. Un fichier dont le
        nom final est déjà pris par un fichier hors du lot n'est pas renommé.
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
                result['error'] = 'Fichier introuvable'
                continue
            if new_path.exists() and item['new_name'] not in batch_old:
                result['error'] = 'Fichier destination existe déjà'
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
                    raise FileExistsError('Fichier destination existe déjà')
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
