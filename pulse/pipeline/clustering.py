import logging
import numpy as np
import umap
import hdbscan
from typing import List, Dict, Any, Tuple
from pulse.ingestion.models import Review
from pulse.pipeline.embeddings import generate_embeddings

logger = logging.getLogger(__name__)

def cluster_reviews(
    reviews: List[Review],
    umap_params: Dict[str, Any],
    hdbscan_params: Dict[str, Any],
    max_themes: int = 5,
    max_samples_per_cluster: int = 8
) -> List[Dict[str, Any]]:
    """
    Groups reviews into semantic clusters using UMAP + HDBSCAN:
    - Generates embeddings locally.
    - Reduces dimensions with UMAP.
    - Identifies clusters with HDBSCAN.
    - Ranks clusters by score = size * (6 - average_rating).
    - Selects representative reviews based on cluster probability core proximity.
    """
    review_count = len(reviews)
    
    # ML Floor enforcement (Layer 2 reasoning concern)
    if review_count < 20:
        logger.warning(f"Review count {review_count} is below ML floor threshold of 20. Aborting clustering.")
        raise ValueError(f"Insufficient reviews for clustering. Minimum required is 20, got {review_count}.")
        
    logger.info(f"Extracting embeddings for {review_count} reviews...")
    texts = [r.text for r in reviews]
    embeddings = generate_embeddings(texts)
    embeddings_arr = np.array(embeddings)
    
    # Apply UMAP dimensionality reduction
    logger.info("Applying UMAP dimensionality reduction...")
    reducer = umap.UMAP(
        n_neighbors=umap_params.get("n_neighbors", 15),
        n_components=umap_params.get("n_components", 5),
        metric=umap_params.get("metric", "cosine"),
        random_state=umap_params.get("random_state", 42),
        n_jobs=1  # Required for deterministic random_state behavior
    )
    reduced_embeddings = reducer.fit_transform(embeddings_arr)
    
    # Helper to fit HDBSCAN
    def run_hdbscan(min_size: int, min_samp: int) -> Tuple[np.ndarray, np.ndarray]:
        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=min_size,
            min_samples=min_samp,
            prediction_data=True
        )
        labels = clusterer.fit_predict(reduced_embeddings)
        return labels, clusterer.probabilities_
        
    min_cluster_size = hdbscan_params.get("min_cluster_size", 5)
    min_samples = hdbscan_params.get("min_samples", 3)
    
    logger.info(f"Clustering with HDBSCAN (min_cluster_size={min_cluster_size}, min_samples={min_samples})...")
    labels, probabilities = run_hdbscan(min_cluster_size, min_samples)
    
    unique_labels = set(labels)
    
    # Fallback 1: If all points are categorized as noise (-1), try decreasing min_cluster_size once
    if len(unique_labels) == 1 and -1 in unique_labels:
        logger.warning("Clustering resulted in 100% noise. Trying fallback with lower min_cluster_size=3.")
        if min_cluster_size > 3:
            min_cluster_size = 3
            labels, probabilities = run_hdbscan(min_cluster_size, min_samples)
            unique_labels = set(labels)
            
    # Compile clusters
    clusters_data = []
    
    # Fallback 2: If everything is still noise, wrap the dataset into a single flat general feedback cluster
    if len(unique_labels) == 1 and -1 in unique_labels:
        logger.warning("Clustering still resulted in 100% noise. Compiling single general fallback cluster.")
        avg_rating = sum(r.rating for r in reviews) / review_count
        fallback_cluster = {
            "cluster_id": -1,
            "reviews": reviews,
            "size": review_count,
            "avg_rating": avg_rating,
            "score": float(review_count * (6.0 - avg_rating)),
            "representative_reviews": reviews[:max_samples_per_cluster]
        }
        return [fallback_cluster]
        
    # Standard processing of identified clusters
    for label in unique_labels:
        if label == -1:
            # Skip noise cluster
            continue
            
        cluster_indices = [i for i, l in enumerate(labels) if l == label]
        cluster_reviews = [reviews[i] for i in cluster_indices]
        cluster_probs = [probabilities[i] for i in cluster_indices]
        
        avg_rating = sum(r.rating for r in cluster_reviews) / len(cluster_reviews)
        score = len(cluster_reviews) * (6.0 - avg_rating)
        
        # Sort cluster indices by probability descending (closes to medoid core)
        sorted_indices = [idx for _, idx in sorted(zip(cluster_probs, cluster_indices), reverse=True)]
        
        # Slice top N representative samples
        rep_reviews = [reviews[i] for i in sorted_indices[:max_samples_per_cluster]]
        
        clusters_data.append({
            "cluster_id": int(label),
            "reviews": cluster_reviews,
            "size": len(cluster_reviews),
            "avg_rating": avg_rating,
            "score": float(score),
            "representative_reviews": rep_reviews
        })
        
    # Rank clusters by score descending (size * negative weight)
    clusters_data.sort(key=lambda x: x["score"], reverse=True)
    
    # Filter to top N themes
    logger.info(f"Formed {len(clusters_data)} valid clusters. Returning top {min(len(clusters_data), max_themes)} ranked themes.")
    return clusters_data[:max_themes]
