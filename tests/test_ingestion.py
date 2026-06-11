import os
import pytest
from pulse.ingestion.models import RawReview, Review
from pulse.ingestion.normalizer import normalize_reviews
from pulse.ingestion.cache import ReviewCache

def test_normalize_reviews_filtering():
    # Setup mock reviews with only text and rating
    raw_reviews = [
        # Standard valid review
        RawReview(
            text="This app is absolutely amazing for managing my trades and investing.",
            rating=5,
            at="2026-06-12T01:00:00+00:00"
        ),
        # Duplicate review (same content and rating)
        RawReview(
            text="This app is absolutely amazing for managing my trades and investing.",
            rating=5,
            at="2026-06-12T01:00:00+00:00"
        ),
        # Review too short (< 8 words)
        RawReview(
            text="Bad app, do not download this.", # 6 words
            rating=1,
            at="2026-06-12T01:05:00+00:00"
        ),
        # Review with emoji (should be skipped under new rules)
        RawReview(
            text="Awesome trading application! Best UI ever built 🚀🔥📈 interface is fast.", 
            rating=5,
            at="2026-06-12T01:10:00+00:00"
        ),
        # Non-English review (Hindi text, should be skipped)
        RawReview(
            text="यह ऐप बहुत अच्छा है और मुझे इसका उपयोग करना पसंद है।",
            rating=5,
            at="2026-06-12T01:15:00+00:00"
        ),
        # Second valid review without emojis
        RawReview(
            text="The customer support resolved my issue quickly and very professionally.",
            rating=4,
            at="2026-06-12T01:20:00+00:00"
        ),
    ]

    normalized = normalize_reviews(raw_reviews, min_words=8)

    # We expect exactly 2 reviews to survive: the first one and the last one.
    assert len(normalized) == 2
    
    # Verify content
    assert normalized[0].rating == 5
    assert "amazing" in normalized[0].text
    assert normalized[0].at == "2026-06-12T01:00:00+00:00"
    
    assert normalized[1].rating == 4
    assert "support" in normalized[1].text
    assert "professionally" in normalized[1].text
    assert normalized[1].at == "2026-06-12T01:20:00+00:00"

def test_review_cache(tmp_path):
    # Setup cache directory in pytest temp path
    cache = ReviewCache(base_dir=str(tmp_path))
    product = "groww_test"
    date_str = "2026-06-08"

    raw_reviews = [
        RawReview(
            text="Valid review message detailing platform portfolio investments.",
            rating=4,
            at="2026-06-12T01:00:00+00:00"
        )
    ]
    normalized_reviews = [
        Review(
            text="Valid review message detailing platform portfolio investments.",
            rating=4,
            at="2026-06-12T01:00:00+00:00"
        )
    ]

    # Verify cache starts empty
    assert not cache.exists(product, date_str)
    assert cache.load(product, date_str) is None

    # Save to cache
    cache.save(product, date_str, raw_reviews, normalized_reviews)

    # Verify cache files exist
    assert cache.exists(product, date_str)
    assert os.path.exists(os.path.join(str(tmp_path), "data", "reviews_raw.json"))
    assert os.path.exists(os.path.join(str(tmp_path), "data", "reviews_normalized.json"))

    # Load from cache
    loaded = cache.load(product, date_str)
    assert loaded is not None
    loaded_raw, loaded_norm = loaded

    assert len(loaded_raw) == 1
    assert loaded_raw[0].text == "Valid review message detailing platform portfolio investments."
    assert loaded_raw[0].rating == 4
    assert loaded_raw[0].at == "2026-06-12T01:00:00+00:00"
    
    assert len(loaded_norm) == 1
    assert loaded_norm[0].text == "Valid review message detailing platform portfolio investments."
    assert loaded_norm[0].rating == 4
    assert loaded_norm[0].at == "2026-06-12T01:00:00+00:00"
