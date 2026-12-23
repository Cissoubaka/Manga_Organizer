"""
Search for missing volumes on the configured sources
"""
import logging
import re
import unicodedata
from typing import List, Dict, Optional

from .request_throttler import RequestThrottler, SearchResultCache, SmartSearchOptimizer

logger = logging.getLogger(__name__)


def clean_series_name(name):
    """Normalises a title for searching (lowercase, without useless punctuation)"""
    if not name:
        return ''
    cleaned = name.lower().strip()
    for char in ',;:\'"`.':
        cleaned = cleaned.replace(char, '')
    return re.sub(r'\s+', ' ', cleaned).strip()


def _name_key(name):
    """Comparison key of a series name: without accents, punctuation or case"""
    text = unicodedata.normalize('NFKD', name or '')
    text = ''.join(c for c in text if not unicodedata.combining(c)).lower()
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def parse_result(result_title):
    """(series name, volume number) detected in the title of a result.

    The volume is None for a pack ("T01-10", "T01 à T10") or if no
    number is found. Leading team tags ("[Team]") are ignored.
    """
    from blueprints.library.scanner import LibraryScanner
    title = re.sub(r'^(\s*[\[(][^\])]*[\])])+', '', result_title or '')
    if re.search(r'\d+\s*(?:-|à|a|to)\s*T?\d+', title, re.IGNORECASE):
        return _name_key(title), None
    # Add a fake extension: parse_filename cuts after the last dot
    parsed = LibraryScanner.parse_filename(title + '.x')
    return _name_key(parsed.get('title')), parsed.get('volume')


def result_volume(result_title):
    """Volume number detected in the title of a result (None if absent/ambiguous)"""
    return parse_result(result_title)[1]


def matches_volume(result_title, volume_num, series_title=None):
    """True if the result matches the requested volume exactly.

    With series_title, the series name of the result must also be the same:
    "Goblin Slayer Year One T10" does not match volume 10 of "Goblin Slayer".
    """
    if volume_num is None:
        return False
    name, volume = parse_result(result_title)
    if volume != int(volume_num):
        return False
    return series_title is None or name == _name_key(series_title)


class MissingVolumeSearcher:
    """Searches the missing volumes on the available sources"""

    # Shared throttler and cache instance (global)
    _throttler = RequestThrottler(requests_per_minute=30)
    _cache = SearchResultCache(cache_duration_minutes=60)
    _optimizer = SmartSearchOptimizer()

    def __init__(self):
        self.sources = {
            'prowlarr': self._search_prowlarr,
        }

    def search_for_volume(self, title: str, volume_num: int, sources: List[str] = None) -> List[Dict]:
        """Searches a specific volume on the sources.

        Each result carries 'volume_match': True if its title designates
        exactly this volume number. Exact matches come first.
        """
        # Skip removed sources (e.g. 'ebdz' in old monitoring settings)
        sources = [s for s in (sources or []) if s in self.sources] or list(self.sources.keys())

        all_results = []
        for source in sources:
            cache_key = self._cache.generate_key(source, title, volume_num)
            cached_results = self._cache.get(cache_key)
            if cached_results is not None:
                all_results.extend(cached_results)
                continue

            try:
                results = self.sources[source](title, volume_num)
            except Exception as e:
                # Visible error: do NOT mistake it for "no result"
                logger.error(f"Erreur recherche {source} pour {title} vol {volume_num}: {e}")
                raise

            self._cache.set(cache_key, results)
            all_results.extend(results)

        return self._deduplicate_and_rank(all_results)

    def check_new_volume_on_mangabaka(self, title: str, current_max: int,
                                      mangabaka_id: Optional[int] = None) -> tuple:
        """Checks on MangaBaka whether a volume newer than current_max exists.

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
        """Searches a new volume detected on MangaBaka"""
        return self.search_for_volume(title, new_volume_num, sources)

    @staticmethod
    def prowlarr_queries(clean_title: str, volume_num) -> List[str]:
        """Queries tried in order for a volume.

        Indexers compare whole words: "title 3" does not find
        "Title.T03". The title alone (cached for the whole series) usually
        finds every volume; the "T03" and "3" variants are used
        when the volume is not there (long series, truncated results).
        """
        if not volume_num:
            return [clean_title]
        n = int(volume_num)
        return [clean_title, f'{clean_title} T{n:02d}', f'{clean_title} {n}']

    def _prowlarr_items(self, query: str, config) -> List[Dict]:
        """Raw results of a Prowlarr query, cached (the title alone is
        shared by every volume of a series)"""
        from blueprints.prowlarr.client import raw_search

        cache_key = self._cache.generate_key('prowlarr-query', query, 0)
        items = self._cache.get(cache_key)
        if items is None:
            self._throttler.wait_if_needed('prowlarr')
            items = raw_search(query, timeout=20, config=config)
            self._cache.set(cache_key, items)
        return items

    def _search_prowlarr(self, title: str, volume_num: int) -> List[Dict]:
        """Search through Prowlarr (same settings as the manual search)"""
        from blueprints.prowlarr.client import load_prowlarr_config, get_connection, format_results

        config = load_prowlarr_config()
        if not get_connection(config)[0]:
            return []

        clean_title = clean_series_name(title)
        results = []
        for query in self.prowlarr_queries(clean_title, volume_num):
            found = format_results(clean_title, self._prowlarr_items(query, config), source='prowlarr')
            for result in found:
                # For automatic sending: direct download link first
                result['link'] = result.get('download_url') or result.get('link', '')
                result['volume_match'] = matches_volume(result['title'], volume_num, title)
            results.extend(found)
            if any(r['volume_match'] for r in found):
                break
        if volume_num and not any(r['volume_match'] for r in results):
            logger.info(f"Aucun résultat pour {title} vol. {volume_num}")
        return results

    def _deduplicate_and_rank(self, results: List[Dict]) -> List[Dict]:
        """Deduplicates by link and puts the exact volume matches first, the
        preferred teams first among them (otherwise the relevance/seeders
        order given by the source is kept)"""
        seen_links = set()
        unique_results = []
        for result in results:
            link = (result.get('link') or '').lower()
            if link and link not in seen_links:
                seen_links.add(link)
                unique_results.append(result)

        def team_rank(result):
            # Preferred team (import settings) first, if anyone shares the file
            rank = (result.get('quality') or {}).get('team_rank')
            if rank is None or result.get('seeders') == 0:
                return float('inf')
            return rank

        # Stable sort: volume_match first, then the preferred team, then the original order
        return sorted(unique_results, key=lambda r: (not r.get('volume_match'), team_rank(r)))
