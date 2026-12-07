"""
Recherche de volumes manquants sur les sources configurées
"""
import logging
import re
from typing import List, Dict, Optional

from .request_throttler import RequestThrottler, SearchResultCache, SmartSearchOptimizer

logger = logging.getLogger(__name__)


def clean_series_name(name):
    """Normalise un titre pour la recherche (minuscules, sans ponctuation inutile)"""
    if not name:
        return ''
    cleaned = name.lower().strip()
    for char in ',;:\'"`.':
        cleaned = cleaned.replace(char, '')
    return re.sub(r'\s+', ' ', cleaned).strip()


def result_volume(result_title):
    """Numéro de volume détecté dans le titre d'un résultat (None si absent/ambigu)"""
    from blueprints.library.scanner import LibraryScanner
    title = result_title or ''
    # Les packs (« T01-10 », « T01 à T10 ») ne correspondent pas à un volume précis
    if re.search(r'\d+\s*(?:-|à|a|to)\s*T?\d+', title, re.IGNORECASE):
        return None
    # Ajouter une fausse extension : parse_filename coupe après le dernier point
    return LibraryScanner.parse_filename(title + '.x').get('volume')


def matches_volume(result_title, volume_num):
    """True si le résultat correspond exactement au volume demandé"""
    return volume_num is not None and result_volume(result_title) == int(volume_num)


class MissingVolumeSearcher:
    """Recherche les volumes manquants sur les sources disponibles"""

    # Instance partagée du throttler et du cache (global)
    _throttler = RequestThrottler(requests_per_minute=30)
    _cache = SearchResultCache(cache_duration_minutes=60)
    _optimizer = SmartSearchOptimizer()

    def __init__(self):
        self.sources = {
            'prowlarr': self._search_prowlarr,
        }

    def search_for_volume(self, title: str, volume_num: int, sources: List[str] = None) -> List[Dict]:
        """Recherche un volume spécifique sur les sources.

        Chaque résultat porte 'volume_match' : True si son titre désigne
        exactement ce numéro de volume. Les correspondances exactes sont en tête.
        """
        # Ignorer les sources retirées (ex. 'ebdz' dans d'anciennes surveillances)
        sources = [s for s in (sources or []) if s in self.sources] or list(self.sources.keys())

        all_results = []
        for source in sources:
            cache_key = self._cache.generate_key(source, title, volume_num)
            cached_results = self._cache.get(cache_key)
            if cached_results is not None:
                all_results.extend(cached_results)
                continue

            try:
                self._throttler.wait_if_needed(source)
                results = self.sources[source](title, volume_num)
            except Exception as e:
                # Erreur visible : ne PAS la confondre avec « aucun résultat »
                logger.error(f"Erreur recherche {source} pour {title} vol {volume_num}: {e}")
                raise

            self._cache.set(cache_key, results)
            all_results.extend(results)

        return self._deduplicate_and_rank(all_results)

    def check_new_volume_on_mangabaka(self, title: str, current_max: int,
                                      mangabaka_id: Optional[int] = None) -> tuple:
        """Vérifie sur MangaBaka si un volume plus récent que current_max existe.

        Returns:
            (has_new_volume: bool, mangabaka_total: int)
        """
        try:
            from blueprints.mangabaka.client import MangaBakaClient

            client = MangaBakaClient()
            info = client.get_series(mangabaka_id) if mangabaka_id else client.search_best_match(title)

            if info and info.get('total_volumes'):
                mangabaka_total = int(info['total_volumes'])
                return (mangabaka_total > current_max, mangabaka_total)
        except Exception as e:
            logger.warning(f"Erreur vérification MangaBaka pour {title}: {e}")

        return (False, current_max)

    def search_for_new_volumes(self, title: str, new_volume_num: int, sources: List[str] = None) -> List[Dict]:
        """Recherche un nouveau volume détecté sur MangaBaka"""
        return self.search_for_volume(title, new_volume_num, sources)

    def _search_prowlarr(self, title: str, volume_num: int) -> List[Dict]:
        """Recherche via Prowlarr (même configuration que la recherche manuelle)"""
        from blueprints.prowlarr.client import load_prowlarr_config, get_connection, raw_search, format_results

        config = load_prowlarr_config()
        if not get_connection(config)[0]:
            return []

        clean_title = clean_series_name(title)
        query = f'{clean_title} {volume_num}' if volume_num else clean_title
        items = raw_search(query, timeout=20, config=config)

        results = format_results(clean_title, items, source='prowlarr')
        for result in results:
            # Pour l'envoi automatique : lien direct de téléchargement en priorité
            result['link'] = result.get('download_url') or result.get('link', '')
            result['volume_match'] = matches_volume(result['title'], volume_num)
        return results

    def _deduplicate_and_rank(self, results: List[Dict]) -> List[Dict]:
        """Déduplique par lien et met les correspondances exactes de volume en tête
        (l'ordre de pertinence/seeders fourni par la source est conservé)"""
        seen_links = set()
        unique_results = []
        for result in results:
            link = (result.get('link') or '').lower()
            if link and link not in seen_links:
                seen_links.add(link)
                unique_results.append(result)

        # Tri stable : les volume_match d'abord, l'ordre d'origine ensuite
        return sorted(unique_results, key=lambda r: not r.get('volume_match'))
