<<<<<<< HEAD
"""
Advanced RAG System Configuration
Customize these settings for optimal performance based on your needs
"""

import os
from typing import Dict, Any

class RAGConfig:
    """Configuration class for the Advanced RAG System"""
    
    # Model Configuration
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # Fast, good balance
    # Alternative options:
    # "all-mpnet-base-v2"  # Slower but more accurate
    # "all-distilroberta-v1"  # Good middle ground
    
    RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-12-v2"
    LLM_TEMPERATURE = 0.1
    
    # Chunking Configuration
    CHUNK_SIZE = 512
    CHUNK_OVERLAP = 100
    SEMANTIC_CHUNKING = True
    
    # Retrieval Configuration
    DENSE_RETRIEVAL_K = 15  # Number of documents to retrieve initially
    FINAL_RETRIEVAL_K = 5   # Final number after reranking
    
    # Scoring Weights
    DENSE_WEIGHT = 0.7      # Weight for semantic similarity
    SPARSE_WEIGHT = 0.3     # Weight for keyword matching
    
    # Performance Settings
    ENABLE_CACHING = True
    MAX_CACHE_SIZE = 1000
    ASYNC_PROCESSING = True
    
    # GPU Settings
    USE_GPU = True          # Auto-detect and use GPU if available
    FORCE_CPU = False       # Force CPU usage even if GPU available
    
    # Advanced Features
    ENABLE_QUERY_EXPANSION = True
    ENABLE_RERANKING = True
    ENABLE_CONFIDENCE_SCORING = True
    
    # Response Generation
    MAX_CONTEXT_LENGTH = 4000
    INCLUDE_SOURCES = True
    CHAIN_OF_THOUGHT = True
    
    # File Processing
    SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.md']
    MAX_FILE_SIZE_MB = 10
    OCR_ENABLED = False     # Enable for scanned documents
    
    # Database Settings
    VECTOR_DB = "chromadb"  # Options: chromadb, faiss, pinecone
    PERSIST_INDEX = False   # Save index to disk
    
    # Logging
    LOG_LEVEL = "INFO"
    LOG_PERFORMANCE = True
    
    @classmethod
    def get_model_config(cls) -> Dict[str, Any]:
        """Get model-specific configuration"""
        return {
            'embedding_model': cls.EMBEDDING_MODEL,
            'reranker_model': cls.RERANKER_MODEL,
            'temperature': cls.LLM_TEMPERATURE,
            'use_gpu': cls.USE_GPU and not cls.FORCE_CPU
        }
    
    @classmethod
    def get_retrieval_config(cls) -> Dict[str, Any]:
        """Get retrieval-specific configuration"""
        return {
            'dense_k': cls.DENSE_RETRIEVAL_K,
            'final_k': cls.FINAL_RETRIEVAL_K,
            'dense_weight': cls.DENSE_WEIGHT,
            'sparse_weight': cls.SPARSE_WEIGHT,
            'enable_reranking': cls.ENABLE_RERANKING,
            'enable_query_expansion': cls.ENABLE_QUERY_EXPANSION
        }
    
    @classmethod
    def get_chunking_config(cls) -> Dict[str, Any]:
        """Get chunking-specific configuration"""
        return {
            'chunk_size': cls.CHUNK_SIZE,
            'chunk_overlap': cls.CHUNK_OVERLAP,
            'semantic_chunking': cls.SEMANTIC_CHUNKING
        }

# Environment-specific configurations
class DevelopmentConfig(RAGConfig):
    """Development environment settings"""
    LOG_LEVEL = "DEBUG"
    CHUNK_SIZE = 256        # Smaller for faster testing
    DENSE_RETRIEVAL_K = 10
    FINAL_RETRIEVAL_K = 3
    ENABLE_CACHING = True

class ProductionConfig(RAGConfig):
    """Production environment settings"""
    LOG_LEVEL = "WARNING"
    CHUNK_SIZE = 768        # Larger for better context
    DENSE_RETRIEVAL_K = 20
    FINAL_RETRIEVAL_K = 7
    ENABLE_CACHING = True
    MAX_CACHE_SIZE = 5000

class SpeedOptimizedConfig(RAGConfig):
    """Optimized for speed (<20ms response time)"""
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"
    CHUNK_SIZE = 256
    DENSE_RETRIEVAL_K = 8
    FINAL_RETRIEVAL_K = 3
    ENABLE_RERANKING = False  # Disable for speed
    ENABLE_QUERY_EXPANSION = False
    DENSE_WEIGHT = 1.0
    SPARSE_WEIGHT = 0.0

class AccuracyOptimizedConfig(RAGConfig):
    """Optimized for accuracy (>95%)"""
    EMBEDDING_MODEL = "all-mpnet-base-v2"
    CHUNK_SIZE = 768
    CHUNK_OVERLAP = 150
    DENSE_RETRIEVAL_K = 25
    FINAL_RETRIEVAL_K = 10
    ENABLE_RERANKING = True
    ENABLE_QUERY_EXPANSION = True
    CHAIN_OF_THOUGHT = True

# Auto-select configuration based on environment
def get_config():
    """Auto-select configuration based on environment variable"""
    env = os.getenv('RAG_ENV', 'development').lower()
    
    config_map = {
        'development': DevelopmentConfig,
        'production': ProductionConfig,
        'speed': SpeedOptimizedConfig,
        'accuracy': AccuracyOptimizedConfig
    }
    
=======
"""
Advanced RAG System Configuration
Customize these settings for optimal performance based on your needs
"""

import os
from typing import Dict, Any

class RAGConfig:
    """Configuration class for the Advanced RAG System"""
    
    # Model Configuration
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"  # Fast, good balance
    # Alternative options:
    # "all-mpnet-base-v2"  # Slower but more accurate
    # "all-distilroberta-v1"  # Good middle ground
    
    RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-12-v2"
    LLM_TEMPERATURE = 0.1
    
    # Chunking Configuration
    CHUNK_SIZE = 512
    CHUNK_OVERLAP = 100
    SEMANTIC_CHUNKING = True
    
    # Retrieval Configuration
    DENSE_RETRIEVAL_K = 15  # Number of documents to retrieve initially
    FINAL_RETRIEVAL_K = 5   # Final number after reranking
    
    # Scoring Weights
    DENSE_WEIGHT = 0.7      # Weight for semantic similarity
    SPARSE_WEIGHT = 0.3     # Weight for keyword matching
    
    # Performance Settings
    ENABLE_CACHING = True
    MAX_CACHE_SIZE = 1000
    ASYNC_PROCESSING = True
    
    # GPU Settings
    USE_GPU = True          # Auto-detect and use GPU if available
    FORCE_CPU = False       # Force CPU usage even if GPU available
    
    # Advanced Features
    ENABLE_QUERY_EXPANSION = True
    ENABLE_RERANKING = True
    ENABLE_CONFIDENCE_SCORING = True
    
    # Response Generation
    MAX_CONTEXT_LENGTH = 4000
    INCLUDE_SOURCES = True
    CHAIN_OF_THOUGHT = True
    
    # File Processing
    SUPPORTED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.md']
    MAX_FILE_SIZE_MB = 10
    OCR_ENABLED = False     # Enable for scanned documents
    
    # Database Settings
    VECTOR_DB = "chromadb"  # Options: chromadb, faiss, pinecone
    PERSIST_INDEX = False   # Save index to disk
    
    # Logging
    LOG_LEVEL = "INFO"
    LOG_PERFORMANCE = True
    
    @classmethod
    def get_model_config(cls) -> Dict[str, Any]:
        """Get model-specific configuration"""
        return {
            'embedding_model': cls.EMBEDDING_MODEL,
            'reranker_model': cls.RERANKER_MODEL,
            'temperature': cls.LLM_TEMPERATURE,
            'use_gpu': cls.USE_GPU and not cls.FORCE_CPU
        }
    
    @classmethod
    def get_retrieval_config(cls) -> Dict[str, Any]:
        """Get retrieval-specific configuration"""
        return {
            'dense_k': cls.DENSE_RETRIEVAL_K,
            'final_k': cls.FINAL_RETRIEVAL_K,
            'dense_weight': cls.DENSE_WEIGHT,
            'sparse_weight': cls.SPARSE_WEIGHT,
            'enable_reranking': cls.ENABLE_RERANKING,
            'enable_query_expansion': cls.ENABLE_QUERY_EXPANSION
        }
    
    @classmethod
    def get_chunking_config(cls) -> Dict[str, Any]:
        """Get chunking-specific configuration"""
        return {
            'chunk_size': cls.CHUNK_SIZE,
            'chunk_overlap': cls.CHUNK_OVERLAP,
            'semantic_chunking': cls.SEMANTIC_CHUNKING
        }

# Environment-specific configurations
class DevelopmentConfig(RAGConfig):
    """Development environment settings"""
    LOG_LEVEL = "DEBUG"
    CHUNK_SIZE = 256        # Smaller for faster testing
    DENSE_RETRIEVAL_K = 10
    FINAL_RETRIEVAL_K = 3
    ENABLE_CACHING = True

class ProductionConfig(RAGConfig):
    """Production environment settings"""
    LOG_LEVEL = "WARNING"
    CHUNK_SIZE = 768        # Larger for better context
    DENSE_RETRIEVAL_K = 20
    FINAL_RETRIEVAL_K = 7
    ENABLE_CACHING = True
    MAX_CACHE_SIZE = 5000

class SpeedOptimizedConfig(RAGConfig):
    """Optimized for speed (<20ms response time)"""
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"
    CHUNK_SIZE = 256
    DENSE_RETRIEVAL_K = 8
    FINAL_RETRIEVAL_K = 3
    ENABLE_RERANKING = False  # Disable for speed
    ENABLE_QUERY_EXPANSION = False
    DENSE_WEIGHT = 1.0
    SPARSE_WEIGHT = 0.0

class AccuracyOptimizedConfig(RAGConfig):
    """Optimized for accuracy (>95%)"""
    EMBEDDING_MODEL = "all-mpnet-base-v2"
    CHUNK_SIZE = 768
    CHUNK_OVERLAP = 150
    DENSE_RETRIEVAL_K = 25
    FINAL_RETRIEVAL_K = 10
    ENABLE_RERANKING = True
    ENABLE_QUERY_EXPANSION = True
    CHAIN_OF_THOUGHT = True

# Auto-select configuration based on environment
def get_config():
    """Auto-select configuration based on environment variable"""
    env = os.getenv('RAG_ENV', 'development').lower()
    
    config_map = {
        'development': DevelopmentConfig,
        'production': ProductionConfig,
        'speed': SpeedOptimizedConfig,
        'accuracy': AccuracyOptimizedConfig
    }
    
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
    return config_map.get(env, DevelopmentConfig)