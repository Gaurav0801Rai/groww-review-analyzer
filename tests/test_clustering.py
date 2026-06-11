import pytest
import numpy as np
from pulse.ingestion.models import Review
from pulse.pipeline.embeddings import generate_embeddings
from pulse.pipeline.clustering import cluster_reviews

def test_embeddings_generation():
    texts = [
        "This is a test review about transaction issues.",
        "App crash during trading execution is highly annoying."
    ]
    
    embeddings = generate_embeddings(texts)
    
    assert len(embeddings) == 2
    assert isinstance(embeddings[0], list)
    assert isinstance(embeddings[0][0], float)
    # Dimension for BAAI/bge-small-en-v1.5 is 384
    assert len(embeddings[0]) == 384

def test_clustering_floor_limit():
    # Setup reviews under the ML floor limit (19 reviews)
    reviews = [Review(text=f"Sample review text content number {i}", rating=4) for i in range(19)]
    
    umap_params = {"n_neighbors": 15, "n_components": 5, "metric": "cosine", "random_state": 42}
    hdbscan_params = {"min_cluster_size": 5, "min_samples": 3}
    
    with pytest.raises(ValueError) as excinfo:
        cluster_reviews(reviews, umap_params, hdbscan_params)
        
    assert "Insufficient reviews for clustering" in str(excinfo.value)

def test_clustering_success():
    # Setup 26 mock reviews:
    # 13 are related to crashes (low rating, should form cluster A)
    # 13 are related to slow support (low rating, should form cluster B)
    crash_reviews = [
        Review(text=f"The app keeps crashing and hanging during peak trading hours, lost my profit {i}.", rating=1)
        for i in range(13)
    ]
    support_reviews = [
        Review(text=f"Customer support is extremely slow to reply and chat help is completely useless {i}.", rating=1)
        for i in range(13)
    ]
    
    all_reviews = crash_reviews + support_reviews
    
    umap_params = {"n_neighbors": 10, "n_components": 3, "metric": "cosine", "random_state": 42}
    hdbscan_params = {"min_cluster_size": 5, "min_samples": 2}
    
    clusters = cluster_reviews(all_reviews, umap_params, hdbscan_params, max_themes=2)
    
    # We expect clusters to be formed
    assert len(clusters) > 0
    
    # Check structure of the top cluster
    top_cluster = clusters[0]
    assert "cluster_id" in top_cluster
    assert "reviews" in top_cluster
    assert "size" in top_cluster
    assert "avg_rating" in top_cluster
    assert "score" in top_cluster
    assert "representative_reviews" in top_cluster
    
    # Check that scores are ordered descending
    if len(clusters) > 1:
        assert clusters[0]["score"] >= clusters[1]["score"]

def test_clustering_fallback_all_noise():
    # Setup 20 reviews that are highly random/dissimilar to simulate all-noise scenario
    reviews = [
        Review(text=f"Completely random disjoint review content number {i} containing words that don't match.", rating=3)
        for i in range(20)
    ]
    
    # Restrict clustering to high min size to trigger fallback
    umap_params = {"n_neighbors": 15, "n_components": 5, "metric": "cosine", "random_state": 42}
    hdbscan_params = {"min_cluster_size": 15, "min_samples": 10}
    
    clusters = cluster_reviews(reviews, umap_params, hdbscan_params, max_themes=2)
    
    # Fallback should result in a single pseudo-cluster containing reviews
    assert len(clusters) == 1
    assert clusters[0]["cluster_id"] == -1
    assert clusters[0]["size"] == 20
