"""
Throttling manager limiting the requests to external sources (Prowlarr, etc.)
"""
import time
from typing import Any, Dict, List
from datetime import datetime, timedelta
import threading


class RequestThrottler:
    """Limits the number of requests to external sources"""
    
    def __init__(self, requests_per_minute: int = 6):
        """
        Initialises the throttler

        Args:
            requests_per_minute: Maximum number of requests per minute
        """
        self.requests_per_minute = requests_per_minute
        self.min_interval = 60.0 / requests_per_minute  # Minimum delay between requests
        self.last_request_time = {}  # Per source
        self.request_queue = {}  # Pending requests per source
        self.lock = threading.Lock()
    
    def wait_if_needed(self, source: str):
        """Waits if needed before making a request.

        The slot is reserved under the lock, but the wait happens OUTSIDE the lock:
        a waiting call does not block the other sources.

        Args:
            source: Name of the source (prowlarr, etc.)
        """
        with self.lock:
            now = time.time()
            slot = max(now, self.last_request_time.get(source, 0) + self.min_interval)
            self.last_request_time[source] = slot
        wait_time = slot - time.time()
        if wait_time > 0:
            time.sleep(wait_time)

    def can_request(self, source: str) -> bool:
        """Checks whether a request can be made without throttling

        Args:
            source: Name of the source

        Returns:
            True if a request can be made
        """
        with self.lock:
            current_time = time.time()
            
            if source not in self.last_request_time:
                return True
            
            last_time = self.last_request_time[source]
            time_since_last = current_time - last_time
            
            return time_since_last >= self.min_interval
    
    def set_request_rate(self, source: str, requests_per_minute: int):
        """Sets the request rate for a specific source

        Args:
            source: Name of the source
            requests_per_minute: Rate for this source
        """
        with self.lock:
            if source not in self.request_queue:
                self.request_queue[source] = {
                    'rate': 60.0 / requests_per_minute,
                    'last_time': 0
                }
            else:
                self.request_queue[source]['rate'] = 60.0 / requests_per_minute


class SearchResultCache:
    """Simple cache for the search results"""
    
    def __init__(self, cache_duration_minutes: int = 60):
        """
        Initialises the cache

        Args:
            cache_duration_minutes: Lifetime of the cache in minutes
        """
        self.cache_duration = timedelta(minutes=cache_duration_minutes)
        self.cache = {}  # {cache_key: (results, timestamp)}
        self.lock = threading.Lock()
    
    def generate_key(self, source: str, title: str, volume_num: int) -> str:
        """Generates a cache key

        Args:
            source: Search source
            title: Manga title
            volume_num: Volume number

        Returns:
            Cache key
        """
        return f"{source}:{title.lower()}:vol{volume_num}"
    
    def get(self, key: str) -> Any:
        """Gets a value from the cache

        Args:
            key: Cache key

        Returns:
            Results, or None if expired/not found
        """
        with self.lock:
            if key not in self.cache:
                return None
            
            results, timestamp = self.cache[key]
            
            if datetime.now() - timestamp > self.cache_duration:
                del self.cache[key]
                return None
            
            return results
    
    def set(self, key: str, results: List[Dict]):
        """Stores a value in the cache

        Args:
            key: Cache key
            results: Results to cache
        """
        with self.lock:
            now = datetime.now()
            # Purge the expired entries so the cache does not grow forever
            expired = [k for k, (_, ts) in self.cache.items() if now - ts > self.cache_duration]
            for k in expired:
                del self.cache[k]
            self.cache[key] = (results, now)
    
    def clear(self):
        """Clears the cache"""
        with self.lock:
            self.cache.clear()
    
    def stats(self) -> Dict:
        """Returns stats about the cache"""
        with self.lock:
            return {
                'total_entries': len(self.cache),
                'cache_size_bytes': sum(
                    len(str(results)) for results, _ in self.cache.values()
                )
            }


class SmartSearchOptimizer:
    """Optimises the search queries by grouping similar terms"""
    
    @staticmethod
    def should_prioritize_source(series_count: int, total_volumes: int, preferred_sources: List[str]) -> List[str]:
        """Decides the best order of the sources based on the volume of work

        Args:
            series_count: Number of series to monitor
            total_volumes: Total number of missing volumes
            preferred_sources: Preferred sources

        Returns:
            Sources sorted by priority
        """
        # With few requests, every source can be used
        if total_volumes < 20:
            return preferred_sources
        
        # With many requests, keep only the known download sources
        # and avoid overloading the external services
        priority = []
        
        # Prowlarr : rate-limited
        if 'prowlarr' in preferred_sources:
            priority.append('prowlarr')
        
        return priority
    
    @staticmethod
    def batch_search_queries(series_list: List[Dict]) -> Dict[str, List[Dict]]:
        """Groups the series in ranges to optimise the requests

        Args:
            series_list: List of the series with missing volumes

        Returns:
            Dict: {source: [optimised queries]}
        """
        batches = {
            'series_with_few_volumes': [],  # 1-2 volumes
            'series_with_many_volumes': [],  # 3+ volumes
            'series_missing_entire_range': []  # Full missing range
        }
        
        for series in series_list:
            missing_count = len(series.get('missing_volumes', []))
            
            if missing_count == 0:
                continue
            elif missing_count <= 2:
                batches['series_with_few_volumes'].append(series)
            else:
                # Check whether it is a continuous range
                missing_vols = sorted(series['missing_volumes'])
                is_continuous_range = (
                    missing_vols[-1] - missing_vols[0] + 1 == len(missing_vols)
                )
                
                if is_continuous_range and missing_count >= 3:
                    batches['series_missing_entire_range'].append(series)
                else:
                    batches['series_with_many_volumes'].append(series)
        
        return batches

