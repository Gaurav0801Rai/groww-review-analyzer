import re
import logging
from typing import List, Set
from pulse.ingestion.models import RawReview, Review

logger = logging.getLogger(__name__)

# Regex to detect standard emojis
EMOJI_DETECT_REGEX = re.compile(
    r'[\U00010000-\U0010ffff\u2600-\u27bf\u2300-\u23ff\u2b50\u2b06\u2b07]',
    flags=re.UNICODE
)

# Regex to detect Indian regional language scripts (Devanagari, Tamil, Telugu, Kannada, etc.)
REGIONAL_SCRIPTS_REGEX = re.compile(r'[\u0900-\u0d7f]')

# Clean regex: keeps English letters, digits, spaces, and standard punctuation
CLEAN_REGEX = re.compile(r'[^a-zA-Z0-9\s.,!?\'"\-\(\)]')

def normalize_reviews(raw_reviews: List[RawReview], min_words: int = 8, allowed_language: str = "en") -> List[Review]:
    """
    Filters and cleans raw reviews:
    - Deduplicates reviews based on hash of text, rating, and published date.
    - Discards reviews containing emojis.
    - Discards reviews in another language (non-English/non-Latin scripts).
    - Filters out reviews with fewer than min_words.
    """
    logger.info(f"Starting normalization of {len(raw_reviews)} raw reviews (min_words: {min_words})")
    
    seen_hashes: Set[str] = set()
    normalized_reviews: List[Review] = []
    
    for raw in raw_reviews:
        # Normalize whitespace in raw text
        cleaned_raw_text = " ".join(raw.text.strip().split())
        if not cleaned_raw_text:
            continue
            
        # 1. Deduplication
        dup_key = f"{cleaned_raw_text}_{raw.rating}"
        if dup_key in seen_hashes:
            continue
        seen_hashes.add(dup_key)
        
        # 2. Reject reviews containing emojis
        if EMOJI_DETECT_REGEX.search(raw.text):
            continue
            
        # 3. Reject reviews containing regional scripts (e.g. Hindi, Tamil, etc.)
        if REGIONAL_SCRIPTS_REGEX.search(raw.text):
            continue
            
        # 4. English language/character check (Layer 1 constraint)
        # Discard if less than 90% of characters are standard printable ASCII or common smart quotes.
        if allowed_language == "en" and len(raw.text) > 0:
            ascii_chars = sum(1 for c in raw.text if ord(c) < 128 or c in ['’', '‘', '“', '”', '—', '–'])
            if (ascii_chars / len(raw.text)) < 0.90:
                continue
                
        # 5. Standard cleaning (strip non-standard punctuation and format spacing)
        cleaned_text = CLEAN_REGEX.sub('', raw.text)
        cleaned_text = " ".join(cleaned_text.split())
        
        # 6. Word count filter (>= min_words)
        words = cleaned_text.split()
        if len(words) < min_words:
            continue
            
        normalized_reviews.append(Review(
            text=cleaned_text,
            rating=raw.rating,
            at=raw.at
        ))
        
    logger.info(f"Normalization complete. Kept {len(normalized_reviews)} of {len(raw_reviews)} reviews ({len(normalized_reviews)/len(raw_reviews)*100:.1f}% retention)")
    return normalized_reviews

