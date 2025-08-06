<<<<<<< HEAD
"""
Utility functions for the Advanced RAG System
"""

import time
import hashlib
import json
import logging
import asyncio
from typing import List, Dict, Any, Optional, Tuple
from functools import wraps
import numpy as np
from datetime import datetime, timedelta
import re
import unicodedata

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class PerformanceMonitor:
    """Monitor and track system performance"""
    
    def __init__(self):
        self.metrics = {
            'query_times': [],
            'retrieval_times': [],
            'generation_times': [],
            'accuracy_scores': [],
            'cache_hits': 0,
            'cache_misses': 0
        }
        self.start_time = time.time()
    
    def log_query_time(self, duration: float):
        """Log query processing time"""
        self.metrics['query_times'].append(duration)
    
    def log_retrieval_time(self, duration: float):
        """Log retrieval time"""
        self.metrics['retrieval_times'].append(duration)
    
    def log_generation_time(self, duration: float):
        """Log response generation time"""
        self.metrics['generation_times'].append(duration)
    
    def log_accuracy(self, score: float):
        """Log accuracy score"""
        self.metrics['accuracy_scores'].append(score)
    
    def cache_hit(self):
        """Record cache hit"""
        self.metrics['cache_hits'] += 1
    
    def cache_miss(self):
        """Record cache miss"""
        self.metrics['cache_misses'] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        """Get comprehensive performance statistics"""
        total_queries = len(self.metrics['query_times'])
        
        if total_queries == 0:
            return {'message': 'No queries processed yet'}
        
        cache_total = self.metrics['cache_hits'] + self.metrics['cache_misses']
        cache_hit_rate = self.metrics['cache_hits'] / cache_total if cache_total > 0 else 0
        
        return {
            'total_queries': total_queries,
            'avg_query_time_ms': np.mean(self.metrics['query_times']) * 1000,
            'avg_retrieval_time_ms': np.mean(self.metrics['retrieval_times']) * 1000,
            'avg_generation_time_ms': np.mean(self.metrics['generation_times']) * 1000,
            'avg_accuracy': np.mean(self.metrics['accuracy_scores']) if self.metrics['accuracy_scores'] else 0,
            'cache_hit_rate': cache_hit_rate,
            'uptime_seconds': time.time() - self.start_time,
            'p95_query_time_ms': np.percentile(self.metrics['query_times'], 95) * 1000 if total_queries > 0 else 0,
            'queries_per_second': total_queries / (time.time() - self.start_time)
        }

def timer(func):
    """Decorator to time function execution"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = time.time()
        result = func(*args, **kwargs)
        duration = time.time() - start
        logger.debug(f"{func.__name__} took {duration:.4f} seconds")
        return result
    return wrapper

def async_timer(func):
    """Decorator to time async function execution"""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        start = time.time()
        result = await func(*args, **kwargs)
        duration = time.time() - start
        logger.debug(f"{func.__name__} took {duration:.4f} seconds")
        return result
    return wrapper

class LRUCache:
    """Simple LRU Cache implementation"""
    
    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self.cache = {}
        self.access_order = []
    
    def get(self, key: str) -> Optional[Any]:
        """Get item from cache"""
        if key in self.cache:
            # Move to end (most recently used)
            self.access_order.remove(key)
            self.access_order.append(key)
            return self.cache[key]
        return None
    
    def put(self, key: str, value: Any):
        """Put item in cache"""
        if key in self.cache:
            # Update existing
            self.access_order.remove(key)
        elif len(self.cache) >= self.max_size:
            # Remove least recently used
            oldest = self.access_order.pop(0)
            del self.cache[oldest]
        
        self.cache[key] = value
        self.access_order.append(key)
    
    def clear(self):
        """Clear cache"""
        self.cache.clear()
        self.access_order.clear()
    
    def size(self) -> int:
        """Get cache size"""
        return len(self.cache)

def create_hash(text: str) -> str:
    """Create a hash for text"""
    return hashlib.md5(text.encode('utf-8')).hexdigest()

def clean_text(text: str) -> str:
    """Clean and normalize text"""
    # Remove extra whitespace
    text = re.sub(r'\s+', ' ', text.strip())
    
    # Normalize unicode
    text = unicodedata.normalize('NFKC', text)
    
    # Remove control characters
    text = ''.join(char for char in text if unicodedata.category(char)[0] != 'C')
    
    return text

def extract_keywords(text: str, max_keywords: int = 10) -> List[str]:
    """Extract keywords from text using simple heuristics"""
    # Convert to lowercase and split
    words = text.lower().split()
    
    # Remove common stop words
    stop_words = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 
        'of', 'with', 'by', 'is', 'are', 'was', 'were', 'be', 'been', 'have',
        'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should',
        'this', 'that', 'these', 'those', 'i', 'you', 'he', 'she', 'it', 'we', 'they'
    }
    
    # Filter and count words
    word_freq = {}
    for word in words:
        word = re.sub(r'[^\w]', '', word)  # Remove punctuation
        if len(word) > 2 and word not in stop_words:
            word_freq[word] = word_freq.get(word, 0) + 1
    
    # Sort by frequency and return top keywords
    sorted_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)
    return [word for word, freq in sorted_words[:max_keywords]]

def calculate_text_similarity(text1: str, text2: str) -> float:
    """Calculate simple text similarity using word overlap"""
    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())
    
    if not words1 or not words2:
        return 0.0
    
    intersection = words1.intersection(words2)
    union = words1.union(words2)
    
    return len(intersection) / len(union) if union else 0.0

def chunk_text_semantically(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    """Chunk text semantically by preserving sentence boundaries"""
    sentences = re.split(r'[.!?]+', text)
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
            
        # Check if adding this sentence would exceed chunk size
        if len(current_chunk) + len(sentence) > chunk_size and current_chunk:
            chunks.append(current_chunk.strip())
            # Start new chunk with overlap
            if overlap > 0:
                words = current_chunk.split()
                overlap_text = ' '.join(words[-overlap:]) if len(words) > overlap else current_chunk
                current_chunk = overlap_text + " " + sentence
            else:
                current_chunk = sentence
        else:
            current_chunk += " " + sentence if current_chunk else sentence
    
    # Add the last chunk
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks

def validate_query(query: str) -> Tuple[bool, str]:
    """Validate user query"""
    if not query or not query.strip():
        return False, "Query cannot be empty"
    
    if len(query.strip()) < 3:
        return False, "Query too short (minimum 3 characters)"
    
    if len(query) > 1000:
        return False, "Query too long (maximum 1000 characters)"
    
    # Check for potentially harmful content
    harmful_patterns = [
        r'<script',
        r'javascript:',
        r'eval\(',
        r'exec\(',
    ]
    
    for pattern in harmful_patterns:
        if re.search(pattern, query, re.IGNORECASE):
            return False, "Query contains potentially harmful content"
    
    return True, "Valid query"

def format_response_time(seconds: float) -> str:
    """Format response time for display"""
    ms = seconds * 1000
    if ms < 1:
        return f"{ms:.2f}ms"
    elif ms < 1000:
        return f"{ms:.1f}ms"
    else:
        return f"{seconds:.2f}s"

def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate text to specified length"""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix

class ConfigValidator:
    """Validate configuration settings"""
    
    @staticmethod
    def validate_chunk_size(chunk_size: int) -> bool:
        """Validate chunk size"""
        return 100 <= chunk_size <= 2000
    
    @staticmethod
    def validate_retrieval_k(k: int) -> bool:
        """Validate retrieval count"""
        return 1 <= k <= 50
    
    @staticmethod
    def validate_weights(dense_weight: float, sparse_weight: float) -> bool:
        """Validate scoring weights"""
        return abs((dense_weight + sparse_weight) - 1.0) < 0.01
    
    @staticmethod
    def validate_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Validate entire configuration"""
        errors = []
        
        # Validate chunk size
        if 'chunk_size' in config:
            if not ConfigValidator.validate_chunk_size(config['chunk_size']):
                errors.append("Chunk size must be between 100 and 2000")
        
        # Validate retrieval parameters
        if 'dense_k' in config:
            if not ConfigValidator.validate_retrieval_k(config['dense_k']):
                errors.append("Dense retrieval K must be between 1 and 50")
        
        # Validate weights
        if 'dense_weight' in config and 'sparse_weight' in config:
            if not ConfigValidator.validate_weights(config['dense_weight'], config['sparse_weight']):
                errors.append("Dense and sparse weights must sum to 1.0")
        
        return len(errors) == 0, errors

def setup_logging(log_level: str = "INFO"):
    """Setup logging configuration"""
    numeric_level = getattr(logging, log_level.upper(), None)
    if not isinstance(numeric_level, int):
        raise ValueError(f'Invalid log level: {log_level}')
    
    logging.basicConfig(
        level=numeric_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('rag_system.log')
        ]
    )

def get_system_info() -> Dict[str, Any]:
    """Get system information for debugging"""
    import platform
    import psutil
    
    return {
        'platform': platform.platform(),
        'python_version': platform.python_version(),
        'cpu_count': psutil.cpu_count(),
        'memory_gb': round(psutil.virtual_memory().total / (1024**3), 2),
        'disk_free_gb': round(psutil.disk_usage('/').free / (1024**3), 2)
    }

class DocumentProcessor:
    """Utility class for document processing"""
    
    @staticmethod
    def extract_metadata(file_path: str) -> Dict[str, Any]:
        """Extract metadata from file"""
        import os
        from pathlib import Path
        
        path = Path(file_path)
        stat = path.stat()
        
        return {
            'filename': path.name,
            'extension': path.suffix,
            'size_bytes': stat.st_size,
            'created_time': datetime.fromtimestamp(stat.st_ctime),
            'modified_time': datetime.fromtimestamp(stat.st_mtime)
        }
    
    @staticmethod
    def is_valid_document(file_path: str, max_size_mb: int = 10) -> Tuple[bool, str]:
        """Check if document is valid for processing"""
        try:
            path = Path(file_path)
            
            # Check if file exists
            if not path.exists():
                return False, "File does not exist"
            
            # Check file size
            size_mb = path.stat().st_size / (1024 * 1024)
            if size_mb > max_size_mb:
                return False, f"File too large ({size_mb:.1f}MB > {max_size_mb}MB)"
            
            # Check extension
            valid_extensions = ['.pdf', '.docx', '.txt', '.md']
            if path.suffix.lower() not in valid_extensions:
                return False, f"Unsupported file type: {path.suffix}"
            
            return True, "Valid document"
            
        except Exception as e:
=======
"""
Utility functions for the Advanced RAG System
"""

import time
import hashlib
import json
import logging
import asyncio
from typing import List, Dict, Any, Optional, Tuple
from functools import wraps
import numpy as np
from datetime import datetime, timedelta
import re
import unicodedata

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class PerformanceMonitor:
    """Monitor and track system performance"""
    
    def __init__(self):
        self.metrics = {
            'query_times': [],
            'retrieval_times': [],
            'generation_times': [],
            'accuracy_scores': [],
            'cache_hits': 0,
            'cache_misses': 0
        }
        self.start_time = time.time()
    
    def log_query_time(self, duration: float):
        """Log query processing time"""
        self.metrics['query_times'].append(duration)
    
    def log_retrieval_time(self, duration: float):
        """Log retrieval time"""
        self.metrics['retrieval_times'].append(duration)
    
    def log_generation_time(self, duration: float):
        """Log response generation time"""
        self.metrics['generation_times'].append(duration)
    
    def log_accuracy(self, score: float):
        """Log accuracy score"""
        self.metrics['accuracy_scores'].append(score)
    
    def cache_hit(self):
        """Record cache hit"""
        self.metrics['cache_hits'] += 1
    
    def cache_miss(self):
        """Record cache miss"""
        self.metrics['cache_misses'] += 1
    
    def get_stats(self) -> Dict[str, Any]:
        """Get comprehensive performance statistics"""
        total_queries = len(self.metrics['query_times'])
        
        if total_queries == 0:
            return {'message': 'No queries processed yet'}
        
        cache_total = self.metrics['cache_hits'] + self.metrics['cache_misses']
        cache_hit_rate = self.metrics['cache_hits'] / cache_total if cache_total > 0 else 0
        
        return {
            'total_queries': total_queries,
            'avg_query_time_ms': np.mean(self.metrics['query_times']) * 1000,
            'avg_retrieval_time_ms': np.mean(self.metrics['retrieval_times']) * 1000,
            'avg_generation_time_ms': np.mean(self.metrics['generation_times']) * 1000,
            'avg_accuracy': np.mean(self.metrics['accuracy_scores']) if self.metrics['accuracy_scores'] else 0,
            'cache_hit_rate': cache_hit_rate,
            'uptime_seconds': time.time() - self.start_time,
            'p95_query_time_ms': np.percentile(self.metrics['query_times'], 95) * 1000 if total_queries > 0 else 0,
            'queries_per_second': total_queries / (time.time() - self.start_time)
        }

def timer(func):
    """Decorator to time function execution"""
    @wraps(func)
    def wrapper(*args, **kwargs):
        start = time.time()
        result = func(*args, **kwargs)
        duration = time.time() - start
        logger.debug(f"{func.__name__} took {duration:.4f} seconds")
        return result
    return wrapper

def async_timer(func):
    """Decorator to time async function execution"""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        start = time.time()
        result = await func(*args, **kwargs)
        duration = time.time() - start
        logger.debug(f"{func.__name__} took {duration:.4f} seconds")
        return result
    return wrapper

class LRUCache:
    """Simple LRU Cache implementation"""
    
    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self.cache = {}
        self.access_order = []
    
    def get(self, key: str) -> Optional[Any]:
        """Get item from cache"""
        if key in self.cache:
            # Move to end (most recently used)
            self.access_order.remove(key)
            self.access_order.append(key)
            return self.cache[key]
        return None
    
    def put(self, key: str, value: Any):
        """Put item in cache"""
        if key in self.cache:
            # Update existing
            self.access_order.remove(key)
        elif len(self.cache) >= self.max_size:
            # Remove least recently used
            oldest = self.access_order.pop(0)
            del self.cache[oldest]
        
        self.cache[key] = value
        self.access_order.append(key)
    
    def clear(self):
        """Clear cache"""
        self.cache.clear()
        self.access_order.clear()
    
    def size(self) -> int:
        """Get cache size"""
        return len(self.cache)

def create_hash(text: str) -> str:
    """Create a hash for text"""
    return hashlib.md5(text.encode('utf-8')).hexdigest()

def clean_text(text: str) -> str:
    """Clean and normalize text"""
    # Remove extra whitespace
    text = re.sub(r'\s+', ' ', text.strip())
    
    # Normalize unicode
    text = unicodedata.normalize('NFKC', text)
    
    # Remove control characters
    text = ''.join(char for char in text if unicodedata.category(char)[0] != 'C')
    
    return text

def extract_keywords(text: str, max_keywords: int = 10) -> List[str]:
    """Extract keywords from text using simple heuristics"""
    # Convert to lowercase and split
    words = text.lower().split()
    
    # Remove common stop words
    stop_words = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 
        'of', 'with', 'by', 'is', 'are', 'was', 'were', 'be', 'been', 'have',
        'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could', 'should',
        'this', 'that', 'these', 'those', 'i', 'you', 'he', 'she', 'it', 'we', 'they'
    }
    
    # Filter and count words
    word_freq = {}
    for word in words:
        word = re.sub(r'[^\w]', '', word)  # Remove punctuation
        if len(word) > 2 and word not in stop_words:
            word_freq[word] = word_freq.get(word, 0) + 1
    
    # Sort by frequency and return top keywords
    sorted_words = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)
    return [word for word, freq in sorted_words[:max_keywords]]

def calculate_text_similarity(text1: str, text2: str) -> float:
    """Calculate simple text similarity using word overlap"""
    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())
    
    if not words1 or not words2:
        return 0.0
    
    intersection = words1.intersection(words2)
    union = words1.union(words2)
    
    return len(intersection) / len(union) if union else 0.0

def chunk_text_semantically(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    """Chunk text semantically by preserving sentence boundaries"""
    sentences = re.split(r'[.!?]+', text)
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
            
        # Check if adding this sentence would exceed chunk size
        if len(current_chunk) + len(sentence) > chunk_size and current_chunk:
            chunks.append(current_chunk.strip())
            # Start new chunk with overlap
            if overlap > 0:
                words = current_chunk.split()
                overlap_text = ' '.join(words[-overlap:]) if len(words) > overlap else current_chunk
                current_chunk = overlap_text + " " + sentence
            else:
                current_chunk = sentence
        else:
            current_chunk += " " + sentence if current_chunk else sentence
    
    # Add the last chunk
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks

def validate_query(query: str) -> Tuple[bool, str]:
    """Validate user query"""
    if not query or not query.strip():
        return False, "Query cannot be empty"
    
    if len(query.strip()) < 3:
        return False, "Query too short (minimum 3 characters)"
    
    if len(query) > 1000:
        return False, "Query too long (maximum 1000 characters)"
    
    # Check for potentially harmful content
    harmful_patterns = [
        r'<script',
        r'javascript:',
        r'eval\(',
        r'exec\(',
    ]
    
    for pattern in harmful_patterns:
        if re.search(pattern, query, re.IGNORECASE):
            return False, "Query contains potentially harmful content"
    
    return True, "Valid query"

def format_response_time(seconds: float) -> str:
    """Format response time for display"""
    ms = seconds * 1000
    if ms < 1:
        return f"{ms:.2f}ms"
    elif ms < 1000:
        return f"{ms:.1f}ms"
    else:
        return f"{seconds:.2f}s"

def truncate_text(text: str, max_length: int = 100, suffix: str = "...") -> str:
    """Truncate text to specified length"""
    if len(text) <= max_length:
        return text
    return text[:max_length - len(suffix)] + suffix

class ConfigValidator:
    """Validate configuration settings"""
    
    @staticmethod
    def validate_chunk_size(chunk_size: int) -> bool:
        """Validate chunk size"""
        return 100 <= chunk_size <= 2000
    
    @staticmethod
    def validate_retrieval_k(k: int) -> bool:
        """Validate retrieval count"""
        return 1 <= k <= 50
    
    @staticmethod
    def validate_weights(dense_weight: float, sparse_weight: float) -> bool:
        """Validate scoring weights"""
        return abs((dense_weight + sparse_weight) - 1.0) < 0.01
    
    @staticmethod
    def validate_config(config: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Validate entire configuration"""
        errors = []
        
        # Validate chunk size
        if 'chunk_size' in config:
            if not ConfigValidator.validate_chunk_size(config['chunk_size']):
                errors.append("Chunk size must be between 100 and 2000")
        
        # Validate retrieval parameters
        if 'dense_k' in config:
            if not ConfigValidator.validate_retrieval_k(config['dense_k']):
                errors.append("Dense retrieval K must be between 1 and 50")
        
        # Validate weights
        if 'dense_weight' in config and 'sparse_weight' in config:
            if not ConfigValidator.validate_weights(config['dense_weight'], config['sparse_weight']):
                errors.append("Dense and sparse weights must sum to 1.0")
        
        return len(errors) == 0, errors

def setup_logging(log_level: str = "INFO"):
    """Setup logging configuration"""
    numeric_level = getattr(logging, log_level.upper(), None)
    if not isinstance(numeric_level, int):
        raise ValueError(f'Invalid log level: {log_level}')
    
    logging.basicConfig(
        level=numeric_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler('rag_system.log')
        ]
    )

def get_system_info() -> Dict[str, Any]:
    """Get system information for debugging"""
    import platform
    import psutil
    
    return {
        'platform': platform.platform(),
        'python_version': platform.python_version(),
        'cpu_count': psutil.cpu_count(),
        'memory_gb': round(psutil.virtual_memory().total / (1024**3), 2),
        'disk_free_gb': round(psutil.disk_usage('/').free / (1024**3), 2)
    }

class DocumentProcessor:
    """Utility class for document processing"""
    
    @staticmethod
    def extract_metadata(file_path: str) -> Dict[str, Any]:
        """Extract metadata from file"""
        import os
        from pathlib import Path
        
        path = Path(file_path)
        stat = path.stat()
        
        return {
            'filename': path.name,
            'extension': path.suffix,
            'size_bytes': stat.st_size,
            'created_time': datetime.fromtimestamp(stat.st_ctime),
            'modified_time': datetime.fromtimestamp(stat.st_mtime)
        }
    
    @staticmethod
    def is_valid_document(file_path: str, max_size_mb: int = 10) -> Tuple[bool, str]:
        """Check if document is valid for processing"""
        try:
            path = Path(file_path)
            
            # Check if file exists
            if not path.exists():
                return False, "File does not exist"
            
            # Check file size
            size_mb = path.stat().st_size / (1024 * 1024)
            if size_mb > max_size_mb:
                return False, f"File too large ({size_mb:.1f}MB > {max_size_mb}MB)"
            
            # Check extension
            valid_extensions = ['.pdf', '.docx', '.txt', '.md']
            if path.suffix.lower() not in valid_extensions:
                return False, f"Unsupported file type: {path.suffix}"
            
            return True, "Valid document"
            
        except Exception as e:
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
            return False, f"Error validating document: {str(e)}"