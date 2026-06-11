import logging
from typing import List
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

# Cache model instance to avoid reloading
_model_instance: SentenceTransformer = None

def get_model(model_name: str = "BAAI/bge-small-en-v1.5") -> SentenceTransformer:
    global _model_instance
    if _model_instance is None:
        logger.info(f"Loading local SentenceTransformer model: {model_name}...")
        _model_instance = SentenceTransformer(model_name)
        logger.info("SentenceTransformer model loaded successfully.")
    return _model_instance

def generate_embeddings(texts: List[str], model_name: str = "BAAI/bge-small-en-v1.5", batch_size: int = 64) -> List[List[float]]:
    """
    Generates text embeddings locally using the BAAI/bge-small-en-v1.5 model.
    """
    if not texts:
        return []
        
    model = get_model(model_name)
    logger.info(f"Encoding {len(texts)} texts in batches of {batch_size}...")
    
    # Generate embeddings (returns np.ndarray)
    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True
    )
    
    # Convert numpy array to list of lists of floats
    return embeddings.tolist()
