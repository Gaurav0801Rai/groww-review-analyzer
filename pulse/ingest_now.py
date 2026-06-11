import sys
import os
from datetime import datetime

# Add root directory to python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from pulse.ingestion.play_store import fetch_play_store_reviews
from pulse.ingestion.normalizer import normalize_reviews
from pulse.ingestion.cache import ReviewCache

def main():
    app_id = "com.nextbillion.groww"
    window_weeks = 10
    
    print(f"Scraping live Play Store reviews for '{app_id}' (past {window_weeks} weeks)...")
    try:
        raw_reviews = fetch_play_store_reviews(app_id, window_weeks)
        if not raw_reviews:
            print("No reviews found in this date window!")
            return
            
        print(f"Successfully scraped {len(raw_reviews)} raw reviews.")
        
        normalized_reviews = normalize_reviews(raw_reviews)
        print(f"Successfully normalized {len(normalized_reviews)} reviews (filtered short/non-English/emojis).")
        
        cache = ReviewCache()
        cache.save(product="groww", date_str="latest", raw_reviews=raw_reviews, normalized_reviews=normalized_reviews)
        
        print("\nSuccess! Files populated:")
        print(f" - Raw: {cache.raw_path}")
        print(f" - Normalized: {cache.normalized_path}")
    except Exception as e:
        print(f"\nError occurred: {str(e)}")

if __name__ == "__main__":
    main()
