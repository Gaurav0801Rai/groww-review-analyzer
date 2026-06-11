import os
import json
import logging
from typing import List, Tuple, Optional
from pulse.ingestion.models import RawReview, Review

logger = logging.getLogger(__name__)

class ReviewCache:
    def __init__(self, base_dir: str = "."):
        self.base_dir = os.path.abspath(base_dir)
        self.data_dir = os.path.join(self.base_dir, "data")
        self.raw_path = os.path.join(self.data_dir, "reviews_raw.json")
        self.normalized_path = os.path.join(self.data_dir, "reviews_normalized.json")

    def save(self, product: str, date_str: str, raw_reviews: List[RawReview], normalized_reviews: List[Review]) -> None:
        """
        Saves all raw reviews to a single file (data/reviews_raw.json)
        and all normalized reviews to a single file (data/reviews_normalized.json).
        """
        os.makedirs(self.data_dir, exist_ok=True)
        
        # Write raw reviews
        with open(self.raw_path, 'w', encoding='utf-8') as f:
            raw_data = [r.model_dump() for r in raw_reviews]
            json.dump(raw_data, f, ensure_ascii=False, indent=2)
            
        # Write normalized reviews
        with open(self.normalized_path, 'w', encoding='utf-8') as f:
            normalized_data = [n.model_dump() for n in normalized_reviews]
            json.dump(normalized_data, f, ensure_ascii=False, indent=2)
            
        logger.info(f"Saved cache files to {self.data_dir}. Raw: {len(raw_reviews)}, Normalized: {len(normalized_reviews)}")

    def load(self, product: str, date_str: str) -> Optional[Tuple[List[RawReview], List[Review]]]:
        """
        Loads raw and normalized reviews from the cache files.
        """
        if not os.path.exists(self.raw_path) or not os.path.exists(self.normalized_path):
            logger.debug(f"Cache files not found in {self.data_dir}")
            return None
            
        try:
            with open(self.raw_path, 'r', encoding='utf-8') as f:
                raw_data = json.load(f)
                raw_reviews = [RawReview(**item) for item in raw_data]
                    
            with open(self.normalized_path, 'r', encoding='utf-8') as f:
                normalized_data = json.load(f)
                normalized_reviews = [Review(**item) for item in normalized_data]
                
            logger.info(f"Loaded cache files from {self.data_dir}. Raw: {len(raw_reviews)}, Normalized: {len(normalized_reviews)}")
            return raw_reviews, normalized_reviews
        except Exception as e:
            logger.error(f"Error reading cache files at {self.data_dir}: {str(e)}")
            return None

    def exists(self, product: str, date_str: str) -> bool:
        """Checks if both cache files exist."""
        return os.path.exists(self.raw_path) and os.path.exists(self.normalized_path)
