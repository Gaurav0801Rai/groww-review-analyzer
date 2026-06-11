import logging
from datetime import datetime, timedelta, timezone
from typing import List
from google_play_scraper import reviews, Sort
from pulse.ingestion.models import RawReview

logger = logging.getLogger(__name__)

def fetch_play_store_reviews(app_id: str, window_weeks: int) -> List[RawReview]:
    """
    Fetches reviews from Google Play Store for the specified app_id
    up to window_weeks ago, paginating until the date boundary is reached.
    """
    logger.info(f"Starting Play Store ingestion for app: {app_id}, window: {window_weeks} weeks")
    
    cutoff_date = datetime.now(timezone.utc) - timedelta(weeks=window_weeks)
    raw_reviews: List[RawReview] = []
    continuation_token = None
    
    # Track metrics
    pages_fetched = 0
    
    try:
        while True:
            # Fetch reviews. Lang 'en', country 'in' (India context for Groww)
            results, continuation_token = reviews(
                app_id,
                lang='en',
                country='in',
                sort=Sort.NEWEST,
                count=100,
                continuation_token=continuation_token
            )
            pages_fetched += 1
            logger.debug(f"Fetched page {pages_fetched}, count: {len(results)}")
            
            if not results:
                break
                
            reached_cutoff = False
            for r in results:
                # Convert naive datetime from play scraper to UTC aware
                published_at = r.get('at')
                if published_at:
                    if published_at.tzinfo is None:
                        published_at = published_at.replace(tzinfo=timezone.utc)
                else:
                    published_at = datetime.now(timezone.utc)
                    
                if published_at < cutoff_date:
                    reached_cutoff = True
                    break
                    
                published_at_str = None
                if published_at:
                    published_at_str = published_at.isoformat()
                raw_reviews.append(RawReview(
                    text=r.get('content') or "",
                    rating=r.get('score', 5),
                    at=published_at_str
                ))
                
            if reached_cutoff or not continuation_token:
                logger.info(f"Pagination stopped. Reached cutoff date: {reached_cutoff}, No token: {not continuation_token}")
                break
                
    except Exception as e:
        logger.error(f"Error fetching Google Play Store reviews for {app_id}: {str(e)}")
        raise e
        
    logger.info(f"Ingested {len(raw_reviews)} raw reviews across {pages_fetched} pages.")
    return raw_reviews
