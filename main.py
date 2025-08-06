<<<<<<< HEAD
import streamlit as st
import asyncio
import time
import os
import tempfile
import logging
import gc
import hashlib
import json
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from collections import OrderedDict
import warnings

# Core imports
import pandas as pd
import numpy as np
import torch
from sentence_transformers import SentenceTransformer
import faiss
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.schema import Document
from transformers import pipeline, AutoTokenizer, AutoModelForCausalLM
from rank_bm25 import BM25Okapi

# Document loaders with fallbacks
try:
    from langchain_community.document_loaders import PyPDFLoader
    PDF_AVAILABLE = True
except ImportError:
    try:
        import PyPDF2
        PDF_AVAILABLE = True
    except ImportError:
        PDF_AVAILABLE = False

try:
    from langchain_community.document_loaders import Docx2txtLoader
    DOCX_AVAILABLE = True
except ImportError:
    try:
        import docx2txt
        DOCX_AVAILABLE = True
    except ImportError:
        DOCX_AVAILABLE = False

try:
    from langchain_community.document_loaders import TextLoader
    TEXT_AVAILABLE = True
except ImportError:
    TEXT_AVAILABLE = False

warnings.filterwarnings("ignore")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@dataclass
class RAGConfig:
    """Configuration class for RAG system"""
    # Model settings
    embedding_model: str = 'all-MiniLM-L6-v2'
    llm_model: str = 'microsoft/DialoGPT-medium'
    
    # Chunking settings
    chunk_size: int = 800
    chunk_overlap: int = 200
    
    # Retrieval settings
    retrieval_top_k: int = 20  # Increased from 15
    rerank_top_k: int = 12     # Increased from 8
    dense_weight: float = 0.6
    sparse_weight: float = 0.4
    
    # Generation settings - ENHANCED FOR LONGER RESPONSES
    max_response_length: int = 2048  # Increased from 1024
    max_new_tokens: int = 512        # Increased from 200
    temperature: float = 0.2         # Reduced for more precision
    context_length: int = 4000       # Increased context length
    
    # Performance settings
    cache_size: int = 1000
    batch_size: int = 10
    cleanup_frequency: int = 10

class IntelligentCache:
    """Advanced caching with TTL and size limits"""
    
    def __init__(self, max_size: int = 1000, ttl: int = 3600):
        self.cache = OrderedDict()
        self.timestamps = {}
        self.max_size = max_size
        self.ttl = ttl
    
    def get(self, key: str):
        if key in self.cache:
            # Check if expired
            if time.time() - self.timestamps[key] > self.ttl:
                del self.cache[key]
                del self.timestamps[key]
                return None
            
            # Move to end (recently used)
            self.cache.move_to_end(key)
            return self.cache[key]
        return None
    
    def set(self, key: str, value):
        # Remove oldest items if at capacity
        while len(self.cache) >= self.max_size:
            oldest_key = next(iter(self.cache))
            del self.cache[oldest_key]
            del self.timestamps[oldest_key]
        
        self.cache[key] = value
        self.timestamps[key] = time.time()
    
    def clear_expired(self):
        """Clear expired entries"""
        current_time = time.time()
        expired_keys = [
            key for key, timestamp in self.timestamps.items()
            if current_time - timestamp > self.ttl
        ]
        for key in expired_keys:
            del self.cache[key]
            del self.timestamps[key]

class PerformanceMonitor:
    """Real-time performance monitoring"""
    
    def __init__(self):
        self.metrics_history = []
        self.alert_thresholds = {
            'response_time': 5.0,  # seconds
            'memory_usage': 1000,  # MB
            'error_rate': 0.1      # 10%
        }
    
    def log_request(self, query_time: float, success: bool):
        """Log performance metrics for each request"""
        self.metrics_history.append({
            'timestamp': time.time(),
            'query_time': query_time,
            'success': success
        })
        
        # Keep only last 100 requests
        if len(self.metrics_history) > 100:
            self.metrics_history = self.metrics_history[-100:]
    
    def get_alerts(self) -> List[str]:
        """Check for performance alerts"""
        if not self.metrics_history:
            return []
        
        alerts = []
        recent_metrics = self.metrics_history[-10:]  # Last 10 requests
        
        # Response time alert
        avg_time = np.mean([m['query_time'] for m in recent_metrics])
        if avg_time > self.alert_thresholds['response_time']:
            alerts.append(f"High response time: {avg_time:.1f}s")
        
        # Error rate alert
        error_rate = 1 - np.mean([m['success'] for m in recent_metrics])
        if error_rate > self.alert_thresholds['error_rate']:
            alerts.append(f"High error rate: {error_rate:.1%}")
        
        return alerts

class EnhancedRAGSystem:
    """Enhanced RAG system with document processing and Q&A capabilities"""
    
    def __init__(self, config: RAGConfig = None):
        self.config = config or RAGConfig()
        
        # Initialize components
        self.embedding_model = None
        self.tokenizer = None
        self.model = None
        self.llm_pipeline = None
        self.faiss_index = None
        self.bm25 = None
        self.documents = []
        self.chunks = []
        self.chunk_embeddings = None
        
        # Enhanced features
        self.embedding_cache = IntelligentCache(max_size=self.config.cache_size)
        self.response_cache = IntelligentCache(max_size=self.config.cache_size)
        self.performance_monitor = PerformanceMonitor()
        
        # Request counter
        self.request_count = 0
        
        # Initialize models
        self._initialize_models()
    
    def _initialize_models(self):
        """Initialize embedding and language models with error handling"""
        try:
            # Initialize embedding model
            logger.info("Loading embedding model...")
            self.embedding_model = SentenceTransformer(self.config.embedding_model)
            logger.info(f"✅ Embedding model loaded: {self.config.embedding_model}")
            
            # Initialize LLM with fallback strategies
            self._initialize_llm()
            
        except Exception as e:
            logger.error(f"Model initialization failed: {e}")
            raise
    
    def _initialize_llm(self):
        """Initialize LLM with multiple fallback strategies"""
        model_fallbacks = [
            self.config.llm_model,
            "microsoft/DialoGPT-medium",
            "distilgpt2",
            "gpt2"
        ]
        
        for model_name in model_fallbacks:
            try:
                logger.info(f"Attempting to load: {model_name}")
                
                # Load tokenizer
                self.tokenizer = AutoTokenizer.from_pretrained(
                    model_name,
                    trust_remote_code=True,
                    padding_side='left'
                )
                
                if self.tokenizer.pad_token is None:
                    self.tokenizer.pad_token = self.tokenizer.eos_token
                
                # Load model
                self.model = AutoModelForCausalLM.from_pretrained(
                    model_name,
                    trust_remote_code=True,
                    torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                    device_map="auto" if torch.cuda.is_available() else None,
                    low_cpu_mem_usage=True
                )
                
                # Create pipeline with enhanced settings
                self.llm_pipeline = pipeline(
                    "text-generation",
                    model=self.model,
                    tokenizer=self.tokenizer,
                    max_length=self.config.max_response_length,
                    temperature=self.config.temperature,
                    do_sample=True,
                    pad_token_id=self.tokenizer.eos_token_id,
                    repetition_penalty=1.1,  # Prevent repetition
                    length_penalty=1.0,      # Encourage longer outputs
                    num_beams=2             # Beam search for better quality
                )
                
                logger.info(f"✅ LLM loaded successfully: {model_name}")
                return
                
            except Exception as e:
                logger.warning(f"Failed to load {model_name}: {e}")
                continue
        
        # Fallback: Create a simple response generator
        logger.warning("⚠️ All LLM loading failed, using fallback generator")
        self._create_fallback_llm()
    
    def _create_fallback_llm(self):
        """Create a fallback response generator"""
        class FallbackLLM:
            def __call__(self, prompt, **kwargs):
                return [{
                    'generated_text': prompt + " I can help you find information from your documents, but detailed text generation is currently limited due to model loading issues."
                }]
        
        self.llm_pipeline = FallbackLLM()
    
    def cleanup_memory(self):
        """Clean up memory after operations"""
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    
    def get_embedding_cached(self, text: str) -> np.ndarray:
        """Get embeddings with caching"""
        if not text or not text.strip():
            return np.zeros(384)  # Default embedding size
        
        cache_key = hashlib.md5(text.encode()).hexdigest()
        cached = self.embedding_cache.get(cache_key)
        
        if cached is not None:
            return cached
        
        try:
            embedding = self.embedding_model.encode([text])[0]
            self.embedding_cache.set(cache_key, embedding)
            return embedding
        except Exception as e:
            logger.warning(f"Embedding failed: {e}")
            return np.zeros(384)
    
    def _load_pdf_fallback(self, file_path: str) -> List[Document]:
        """Fallback PDF loader using PyPDF2"""
        try:
            import PyPDF2
            documents = []
            with open(file_path, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                text = ""
                for page in pdf_reader.pages:
                    text += page.extract_text() + "\n"
                
                if text.strip():
                    doc = Document(
                        page_content=text,
                        metadata={"source": os.path.basename(file_path)}
                    )
                    documents.append(doc)
            return documents
        except Exception as e:
            logger.error(f"PDF fallback loading failed: {e}")
            return []
    
    def _load_docx_fallback(self, file_path: str) -> List[Document]:
        """Fallback DOCX loader using docx2txt"""
        try:
            import docx2txt
            text = docx2txt.process(file_path)
            if text and text.strip():
                doc = Document(
                    page_content=text,
                    metadata={"source": os.path.basename(file_path)}
                )
                return [doc]
            return []
        except Exception as e:
            logger.error(f"DOCX fallback loading failed: {e}")
            return []
    
    def load_documents(self, uploaded_files) -> List[Document]:
        """Load documents from uploaded files with comprehensive error handling"""
        documents = []
        
        for uploaded_file in uploaded_files:
            if uploaded_file is None:
                continue
            
            try:
                # Create temporary file
                with tempfile.NamedTemporaryFile(delete=False, suffix=f".{uploaded_file.name.split('.')[-1]}") as tmp_file:
                    tmp_file.write(uploaded_file.getvalue())
                    tmp_file_path = tmp_file.name
                
                file_extension = uploaded_file.name.lower().split('.')[-1]
                
                # Load based on file type
                if file_extension == 'pdf':
                    if PDF_AVAILABLE:
                        try:
                            loader = PyPDFLoader(tmp_file_path)
                            docs = loader.load()
                        except Exception as e:
                            logger.warning(f"PyPDFLoader failed: {e}, trying fallback")
                            docs = self._load_pdf_fallback(tmp_file_path)
                    else:
                        docs = self._load_pdf_fallback(tmp_file_path)
                
                elif file_extension == 'docx':
                    if DOCX_AVAILABLE:
                        try:
                            loader = Docx2txtLoader(tmp_file_path)
                            docs = loader.load()
                        except Exception as e:
                            logger.warning(f"Docx2txtLoader failed: {e}, trying fallback")
                            docs = self._load_docx_fallback(tmp_file_path)
                    else:
                        docs = self._load_docx_fallback(tmp_file_path)
                
                else:  # txt and other text files
                    try:
                        if TEXT_AVAILABLE:
                            loader = TextLoader(tmp_file_path, encoding='utf-8')
                            docs = loader.load()
                        else:
                            # Manual text loading
                            with open(tmp_file_path, 'r', encoding='utf-8') as f:
                                text = f.read()
                                docs = [Document(
                                    page_content=text,
                                    metadata={"source": uploaded_file.name}
                                )]
                    except UnicodeDecodeError:
                        # Try different encodings
                        for encoding in ['latin-1', 'cp1252', 'iso-8859-1']:
                            try:
                                with open(tmp_file_path, 'r', encoding=encoding) as f:
                                    text = f.read()
                                    docs = [Document(
                                        page_content=text,
                                        metadata={"source": uploaded_file.name}
                                    )]
                                break
                            except UnicodeDecodeError:
                                continue
                        else:
                            docs = []
                
                # Filter valid documents
                valid_docs = [doc for doc in docs if doc.page_content and doc.page_content.strip()]
                documents.extend(valid_docs)
                
                if valid_docs:
                    logger.info(f"Loaded {len(valid_docs)} documents from {uploaded_file.name}")
                
            except Exception as e:
                logger.error(f"Error loading {uploaded_file.name}: {e}")
                st.error(f"Error loading {uploaded_file.name}: {str(e)}")
            
            finally:
                # Clean up temporary file
                try:
                    if 'tmp_file_path' in locals():
                        os.unlink(tmp_file_path)
                except Exception:
                    pass
        
        return documents
    
    def advanced_chunking(self, documents: List[Document]) -> List[Document]:
        """Advanced semantic chunking"""
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.config.chunk_size,
            chunk_overlap=self.config.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", ".", "!", "?", ";", ":", " ", ""]
        )
        
        all_chunks = []
        for doc in documents:
            try:
                if doc.page_content and doc.page_content.strip():
                    chunks = splitter.split_documents([doc])
                    for i, chunk in enumerate(chunks):
                        chunk.metadata.update({
                            'chunk_id': i,
                            'total_chunks': len(chunks),
                            'source': doc.metadata.get('source', 'unknown'),
                            'chunk_size': len(chunk.page_content)
                        })
                        all_chunks.append(chunk)
            except Exception as e:
                logger.warning(f"Chunking failed for document: {e}")
        
        return all_chunks
    
    def build_hybrid_index(self, chunks: List[Document]) -> int:
        """Build hybrid FAISS + BM25 index"""
        if not chunks:
            return 0
        
        try:
            self.chunks = chunks
            texts = [chunk.page_content for chunk in chunks]
            
            # Build dense embeddings
            logger.info("Building dense embeddings...")
            embeddings = []
            batch_size = 32
            
            for i in range(0, len(texts), batch_size):
                batch_texts = texts[i:i + batch_size]
                try:
                    batch_embeddings = self.embedding_model.encode(batch_texts, convert_to_numpy=True)
                    embeddings.extend(batch_embeddings)
                except Exception as e:
                    logger.warning(f"Embedding batch {i} failed: {e}")
                    # Add zero embeddings for failed batch
                    embeddings.extend([np.zeros(384) for _ in batch_texts])
            
            if not embeddings:
                logger.error("No embeddings generated")
                return 0
            
            self.chunk_embeddings = np.array(embeddings)
            
            # Build FAISS index
            logger.info("Building FAISS index...")
            dimension = self.chunk_embeddings.shape[1]
            self.faiss_index = faiss.IndexFlatIP(dimension)
            
            # Normalize for cosine similarity
            faiss.normalize_L2(self.chunk_embeddings)
            self.faiss_index.add(self.chunk_embeddings)
            
            # Build BM25 index
            logger.info("Building BM25 index...")
            tokenized_texts = [text.lower().split() for text in texts]
            tokenized_texts = [tokens for tokens in tokenized_texts if tokens]
            
            if tokenized_texts:
                self.bm25 = BM25Okapi(tokenized_texts)
            else:
                self.bm25 = None
                logger.warning("No valid tokenized texts for BM25")
            
            logger.info(f"Successfully indexed {len(chunks)} chunks")
            return len(chunks)
        
        except Exception as e:
            logger.error(f"Index building failed: {e}")
            return 0
    
    def hybrid_search(self, query: str, top_k: int = None) -> List[Dict]:
        """Perform hybrid search combining dense and sparse retrieval"""
        if top_k is None:
            top_k = self.config.retrieval_top_k
        
        if not self.chunks:
            return []
        
        try:
            # Dense retrieval
            query_embedding = self.get_embedding_cached(query)
            query_embedding = query_embedding.reshape(1, -1)
            faiss.normalize_L2(query_embedding)
            
            dense_scores, dense_indices = self.faiss_index.search(query_embedding, min(top_k, len(self.chunks)))
            dense_scores = dense_scores[0]
            dense_indices = dense_indices[0]
            
            # Sparse retrieval
            sparse_scores = []
            sparse_indices = []
            if self.bm25:
                query_tokens = query.lower().split()
                if query_tokens:
                    sparse_scores = self.bm25.get_scores(query_tokens)
                    sparse_indices = np.argsort(sparse_scores)[::-1][:top_k]
                    sparse_scores = sparse_scores[sparse_indices]
            
            # Combine results
            combined_results = {}
            
            # Add dense results
            for idx, score in zip(dense_indices, dense_scores):
                if 0 <= idx < len(self.chunks):
                    combined_results[idx] = {
                        'document': self.chunks[idx],
                        'dense_score': float(score),
                        'sparse_score': 0.0,
                        'index': idx
                    }
            
            # Add sparse results
            if sparse_indices is not None and len(sparse_indices) > 0:
                for idx, score in zip(sparse_indices, sparse_scores):
                    if 0 <= idx < len(self.chunks):
                        if idx in combined_results:
                            combined_results[idx]['sparse_score'] = float(score)
                        else:
                            combined_results[idx] = {
                                'document': self.chunks[idx],
                                'dense_score': 0.0,
                                'sparse_score': float(score),
                                'index': idx
                            }
            
            # Calculate hybrid scores
            max_dense = max([r['dense_score'] for r in combined_results.values()]) or 1.0
            max_sparse = max([r['sparse_score'] for r in combined_results.values()]) or 1.0
            
            for result in combined_results.values():
                normalized_dense = result['dense_score'] / max_dense
                normalized_sparse = result['sparse_score'] / max_sparse
                result['hybrid_score'] = (
                    self.config.dense_weight * normalized_dense +
                    self.config.sparse_weight * normalized_sparse
                )
            
            # Sort by hybrid score
            sorted_results = sorted(
                combined_results.values(),
                key=lambda x: x['hybrid_score'],
                reverse=True
            )
            
            return sorted_results[:self.config.rerank_top_k]
        
        except Exception as e:
            logger.error(f"Hybrid search failed: {e}")
            return []
    
    def query_classification(self, query: str) -> str:
        """Classify query type for better processing"""
        query_lower = query.lower()
        
        if any(word in query_lower for word in ['what', 'define', 'definition', 'meaning']):
            return 'definition'
        elif any(word in query_lower for word in ['how', 'process', 'steps', 'procedure']):
            return 'process'
        elif any(word in query_lower for word in ['why', 'reason', 'cause', 'because']):
            return 'explanation'
        elif any(word in query_lower for word in ['summarize', 'summary', 'overview', 'brief']):
            return 'summary'
        elif any(word in query_lower for word in ['list', 'enumerate', 'bullet', 'items']):
            return 'list'
        elif any(word in query_lower for word in ['compare', 'difference', 'versus', 'vs']):
            return 'comparison'
        else:
            return 'general'
    
    def create_adaptive_prompt(self, query: str, query_type: str, context: str) -> str:
        """Create enhanced prompts adapted to query type for longer, more precise responses"""
        
        # Enhanced base instruction for longer responses
        base_instruction = f"""You are a highly knowledgeable expert assistant specialized in analyzing documents and providing comprehensive, detailed answers. Your task is to provide thorough, precise, and well-structured responses based on the provided context.

CONTEXT INFORMATION:
{context}

USER QUESTION: {query}

"""
        
        if query_type == 'summary':
            instruction = """TASK: Provide a comprehensive and detailed summary covering all main points from the context.

REQUIREMENTS:
- Create a thorough summary with at least 3-4 paragraphs
- Include all key findings, conclusions, and important details
- Organize information logically with clear structure
- Use specific examples and data from the context
- Explain the significance and implications of the main points
- Connect different concepts and show relationships between ideas
- Provide context for technical terms or complex concepts"""

        elif query_type == 'definition':
            instruction = """TASK: Provide a comprehensive, precise definition with detailed explanation.

REQUIREMENTS:
- Start with a clear, concise definition
- Expand with detailed explanation (2-3 paragraphs minimum)
- Include relevant examples and applications from the context
- Explain any technical terms or related concepts
- Discuss the significance and importance of the concept
- Provide contextual background information
- Address any nuances or variations in meaning"""

        elif query_type == 'process':
            instruction = """TASK: Explain the process comprehensively with detailed steps and context.

REQUIREMENTS:
- Present information in logical, sequential order (3-4 paragraphs minimum)
- Provide detailed explanation for each major step
- Include important details, prerequisites, and considerations
- Explain the reasoning behind each step
- Discuss potential challenges or variations
- Connect steps to show the overall flow and purpose
- Include specific examples or applications from the context"""

        elif query_type == 'explanation':
            instruction = """TASK: Provide a thorough explanation with detailed reasoning and analysis.

REQUIREMENTS:
- Give a comprehensive explanation with multiple perspectives (3-4 paragraphs)
- Analyze causes, effects, and underlying mechanisms
- Support explanations with specific evidence from the context
- Address different aspects of the question
- Connect to broader concepts and implications
- Use examples and analogies to clarify complex points
- Discuss any relevant background context"""

        elif query_type == 'comparison':
            instruction = """TASK: Provide a detailed comparison with comprehensive analysis.

REQUIREMENTS:
- Structure comparison clearly with multiple aspects (3-4 paragraphs)
- Analyze similarities and differences in depth
- Use specific examples and evidence from the context
- Discuss implications of the differences
- Provide contextual background for better understanding
- Address multiple dimensions of comparison
- Draw meaningful conclusions from the analysis"""

        else:  # general
            instruction = """TASK: Answer the question comprehensively with detailed analysis and explanation.

REQUIREMENTS:
- Provide a thorough, multi-faceted response (3-4 paragraphs minimum)
- Address all aspects of the question
- Support your answer with specific information and examples from the context
- Provide background context and explain significance
- Connect different pieces of information to form coherent insights
- Include relevant details that enhance understanding
- If the context is insufficient, clearly explain what additional information would be helpful"""
        
        enhanced_instruction = f"""{instruction}

RESPONSE GUIDELINES:
- Write in clear, professional language with proper paragraph structure
- Ensure each paragraph focuses on a distinct aspect or point
- Use transitional phrases to connect ideas smoothly
- Provide specific details, examples, and evidence from the context
- Aim for comprehensive coverage rather than brief responses
- Maintain accuracy while being thorough and informative

ANSWER (Please provide a detailed, comprehensive response):"""
        
        return f"{base_instruction}\n{enhanced_instruction}"
    
    def generate_response(self, query: str, context_docs: List[Dict]) -> Dict[str, Any]:
        """Generate enhanced response using the LLM with settings for longer outputs"""
        start_time = time.time()
        
        # Check cache
        cache_key = hashlib.md5(f"{query}_{str([d['document'].page_content[:100] for d in context_docs])}".encode()).hexdigest()
        cached = self.response_cache.get(cache_key)
        
        if cached:
            return cached
        
        try:
            # Classify query and prepare enhanced context
            query_type = self.query_classification(query)
            
            # Use more context documents for richer responses
            context_text = "\n\n".join([
                f"Source {i+1} ({doc['document'].metadata.get('source', 'Unknown')}):\n{doc['document'].page_content}"
                for i, doc in enumerate(context_docs[:8])  # Increased from 5
            ])
            
            # Create enhanced prompt with more context
            prompt = self.create_adaptive_prompt(query, query_type, context_text[:self.config.context_length])
            
            # Generate response with enhanced parameters
            if self.llm_pipeline:
                generated = self.llm_pipeline(
                    prompt,
                    max_new_tokens=self.config.max_new_tokens,  # Increased token limit
                    num_return_sequences=1,
                    pad_token_id=self.tokenizer.eos_token_id if self.tokenizer else None,
                    truncation=True,
                    do_sample=True,
                    temperature=self.config.temperature,
                    top_p=0.9,                    # Add nucleus sampling
                    repetition_penalty=1.1,      # Prevent repetition
                    length_penalty=1.2,          # Encourage longer responses
                    early_stopping=False         # Don't stop early
                )
                
                if generated and len(generated) > 0:
                    full_response = generated[0]['generated_text']
                    # Extract only the generated part
                    answer = full_response[len(prompt):].strip()
                else:
                    answer = self._generate_enhanced_contextual_fallback(query, query_type, [doc['document'].page_content for doc in context_docs])
            else:
                answer = self._generate_enhanced_contextual_fallback(query, query_type, [doc['document'].page_content for doc in context_docs])
            
            # Enhanced fallback for short responses
            if len(answer.strip()) < 100:  # Increased threshold from 20
                answer = self._generate_enhanced_contextual_fallback(query, query_type, [doc['document'].page_content for doc in context_docs])
            
            # Calculate confidence
            confidence = self._calculate_confidence(query, context_docs)
            
            result = {
                'answer': answer,
                'sources': [
                    {
                        'content': doc['document'].page_content[:300] + "..." if len(doc['document'].page_content) > 300 else doc['document'].page_content,
                        'source': doc['document'].metadata.get('source', 'Unknown'),
                        'score': doc.get('hybrid_score', 0)
                    } for doc in context_docs
                ],
                'query_type': query_type,
                'confidence': confidence,
                'processing_time': time.time() - start_time,
                'context_used': len(context_docs)
            }
    
    def _generate_enhanced_contextual_fallback(self, query: str, query_type: str, context_texts: List[str]) -> str:
        """Generate enhanced fallback response using context when LLM fails"""
        if not context_texts:
            return "I couldn't find relevant information in the uploaded documents to answer your question."
        
        # Enhanced keyword matching and context extraction
        query_words = set(query.lower().split())
        best_contexts = []
        
        # Find multiple relevant contexts
        for context in context_texts[:5]:  # Use more contexts
            context_words = set(context.lower().split())
            matches = len(query_words.intersection(context_words))
            if matches > 0:
                best_contexts.append((matches, context))
        
        # Sort by relevance
        best_contexts.sort(key=lambda x: x[0], reverse=True)
        
        if best_contexts:
            # Create comprehensive fallback response based on query type
            if query_type == 'summary':
                response = "Based on the documents, here is a comprehensive summary:\n\n"
                for i, (_, context) in enumerate(best_contexts[:3]):
                    sentences = [s.strip() for s in context.split('.') if s.strip()]
                    key_sentences = sentences[:4]  # More sentences
                    response += f"Key Point {i+1}: {'. '.join(key_sentences)}.\n\n"
                response += "These points represent the main themes and findings from the analyzed documents."
                
            elif query_type == 'definition':
                context = best_contexts[0][1]
                sentences = [s.strip() for s in context.split('.') if s.strip()]
                response = f"Based on the documents, here is a detailed definition:\n\n"
                response += f"{'. '.join(sentences[:3])}.\n\n"
                response += f"Additional context: {'. '.join(sentences[3:6])}."
                
            elif query_type == 'process':
                response = "The documents describe the following process:\n\n"
                context = best_contexts[0][1]
                sentences = [s.strip() for s in context.split('.') if s.strip()]
                for i, sentence in enumerate(sentences[:5]):
                    response += f"Step {i+1}: {sentence}.\n\n"
                response += "This process is outlined based on the information provided in the documents."
                
            else:
                response = "Based on my analysis of the documents, here is a comprehensive answer:\n\n"
                for i, (_, context) in enumerate(best_contexts[:2]):
                    sentences = [s.strip() for s in context.split('.') if s.strip()]
                    relevant_part = '. '.join(sentences[:4])
                    response += f"From Source {i+1}: {relevant_part}.\n\n"
                response += "This information directly addresses your question based on the available document content."
            
            return response
        else:
            return f"The documents contain information related to your query: {context_texts[0][:400]}... Please refer to the source documents for more detailed information."
    
    def _calculate_confidence(self, query: str, context_docs: List[Dict]) -> float:
        """Calculate confidence score"""
        if not context_docs:
            return 0.0
        
        try:
            # Average hybrid score
            avg_score = np.mean([doc.get('hybrid_score', 0) for doc in context_docs])
            
            # Number of documents factor
            doc_factor = min(len(context_docs) / 5, 1.0)
            
            # Query-context similarity
            query_embedding = self.get_embedding_cached(query)
            context_similarities = []
            
            for doc_info in context_docs[:3]:  # Check top 3 documents
                doc_embedding = self.get_embedding_cached(doc_info['document'].page_content[:300])
                similarity = np.dot(query_embedding, doc_embedding) / (
                    np.linalg.norm(query_embedding) * np.linalg.norm(doc_embedding) + 1e-8
                )
                context_similarities.append(similarity)
            
            avg_similarity = np.mean(context_similarities) if context_similarities else 0.0
            
            # Combine factors
            confidence = (avg_score * 0.4 + doc_factor * 0.3 + avg_similarity * 0.3)
            return min(max(confidence, 0.0), 1.0)
        
        except Exception as e:
            logger.warning(f"Confidence calculation failed: {e}")
            return 0.5
    
    def query(self, query: str) -> Dict[str, Any]:
        """Main query method"""
        self.request_count += 1
        start_time = time.time()
        success = False
        
        # Periodic cleanup
        if self.request_count % self.config.cleanup_frequency == 0:
            self.cleanup_memory()
            self.embedding_cache.clear_expired()
            self.response_cache.clear_expired()
        
        try:
            if not self.faiss_index or not self.chunks:
                return {
                    'answer': "Please upload and process documents first.",
                    'sources': [],
                    'query_type': 'general',
                    'confidence': 0.0,
                    'processing_time': 0.0,
                    'context_used': 0
                }
            
            # Retrieve relevant documents
            context_docs = self.hybrid_search(query)
            
            if not context_docs:
                return {
                    'answer': "I couldn't find relevant information to answer your question in the uploaded documents.",
                    'sources': [],
                    'query_type': 'general',
                    'confidence': 0.0,
                    'processing_time': time.time() - start_time,
                    'context_used': 0
                }
            
            # Generate response
            result = self.generate_response(query, context_docs)
            success = True
            
            # Log performance
            self.performance_monitor.log_request(time.time() - start_time, success)
            
            return result
        
        except Exception as e:
            logger.error(f"Query processing failed: {e}")
            self.performance_monitor.log_request(time.time() - start_time, False)
            
            return {
                'answer': f"An error occurred while processing your query: {str(e)}",
                'sources': [],
                'query_type': 'general',
                'confidence': 0.0,
                'processing_time': time.time() - start_time,
                'context_used': 0
            }

def load_config(config_path: str = "rag_config.json") -> RAGConfig:
    """Load configuration from file or use defaults"""
    try:
        if os.path.exists(config_path):
            with open(config_path, 'r') as f:
                config_dict = json.load(f)
            logger.info(f"Loaded configuration from {config_path}")
            return RAGConfig(**config_dict)
    except Exception as e:
        logger.warning(f"Could not load config: {e}, using defaults")
    
    return RAGConfig()

def initialize_rag_system_safely(config=None):
    """Safe initialization with comprehensive error handling"""
    
    # Set environment variables for stability
    os.environ['TOKENIZERS_PARALLELISM'] = 'false'
    torch.set_num_threads(1)
    
    try:
        return EnhancedRAGSystem(config)
    except Exception as e:
        st.error(f"Failed to initialize RAG system: {e}")
        logger.error(f"RAG system initialization failed: {e}")
        return None

def main():
    """Main Streamlit application"""
    
    # Page configuration
    st.set_page_config(
        page_title="Enhanced RAG System",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Load configuration
    config = load_config()
    
    # Title and description
    st.title("🧠 Enhanced RAG System")
    st.markdown("**Advanced Document Q&A with Hybrid Retrieval & Detailed Responses**")
    
    # Initialize session state
    if 'rag_system' not in st.session_state:
        with st.spinner("Initializing RAG system..."):
            rag_system = initialize_rag_system_safely(config)
            if rag_system is not None:
                st.session_state.rag_system = rag_system
                st.session_state.documents_processed = False
                st.session_state.chat_history = []
            else:
                st.error("❌ Failed to initialize system. Please refresh the page.")
                return
    
    rag_system = st.session_state.rag_system
    
    # Sidebar for document processing and configuration
    with st.sidebar:
        st.header("📄 Document Processing")
        
        # File upload
        uploaded_files = st.file_uploader(
            "Upload Documents",
            accept_multiple_files=True,
            type=['pdf', 'docx', 'txt'],
            help="Supported formats: PDF, DOCX, TXT"
        )
        
        # Process documents button
        if uploaded_files and st.button("🔄 Process Documents", type="primary"):
            with st.spinner("Processing documents..."):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                try:
                    # Load documents
                    status_text.text("Loading documents...")
                    progress_bar.progress(20)
                    documents = rag_system.load_documents(uploaded_files)
                    
                    if not documents:
                        st.error("❌ No valid documents could be loaded.")
                        return
                    
                    # Chunk documents
                    status_text.text("Chunking documents...")
                    progress_bar.progress(50)
                    chunks = rag_system.advanced_chunking(documents)
                    
                    if not chunks:
                        st.error("❌ No valid chunks could be created.")
                        return
                    
                    # Build index
                    status_text.text("Building search index...")
                    progress_bar.progress(80)
                    num_indexed = rag_system.build_hybrid_index(chunks)
                    
                    progress_bar.progress(100)
                    status_text.text("✅ Processing complete!")
                    
                    if num_indexed > 0:
                        st.success(f"✅ Successfully processed {len(documents)} documents into {num_indexed} searchable chunks")
                        st.session_state.documents_processed = True
                        
                        # Display statistics
                        st.info(f"""
                        **Processing Summary:**
                        - Documents: {len(documents)}
                        - Chunks: {num_indexed}
                        - Avg chunk size: {np.mean([len(chunk.page_content) for chunk in chunks]):.0f} characters
                        """)
                    else:
                        st.error("❌ Failed to build search index.")
                
                except Exception as e:
                    st.error(f"❌ Error processing documents: {e}")
                    logger.error(f"Document processing error: {e}")
        
        # Enhanced system configuration
        st.header("⚙️ Enhanced Configuration")
        
        with st.expander("Retrieval Settings"):
            config.retrieval_top_k = st.slider("Retrieval Top-K", 10, 30, config.retrieval_top_k, help="More sources for richer context")
            config.rerank_top_k = st.slider("Rerank Top-K", 5, 20, config.rerank_top_k, help="Final sources used for generation")
            config.dense_weight = st.slider("Dense Weight", 0.0, 1.0, config.dense_weight, 0.1)
            config.sparse_weight = 1.0 - config.dense_weight
            st.write(f"Sparse Weight: {config.sparse_weight:.1f}")
        
        with st.expander("Generation Settings"):
            config.temperature = st.slider("Temperature", 0.1, 0.5, config.temperature, 0.1, help="Lower = more precise")
            config.max_new_tokens = st.slider("Max New Tokens", 256, 1024, config.max_new_tokens, help="Longer responses")
            config.context_length = st.slider("Context Length", 2000, 6000, config.context_length, help="More context for generation")
            config.chunk_size = st.slider("Chunk Size", 400, 1200, config.chunk_size)
        
        # System status
        st.header("📊 System Status")
        
        if hasattr(rag_system, 'performance_monitor'):
            alerts = rag_system.performance_monitor.get_alerts()
            if alerts:
                for alert in alerts:
                    st.warning(f"⚠️ {alert}")
            else:
                st.success("✅ System running normally")
        
        # Cache statistics
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Embedding Cache", len(rag_system.embedding_cache.cache))
        with col2:
            st.metric("Response Cache", len(rag_system.response_cache.cache))
        
        # Cleanup button
        if st.button("🧹 Clear Cache"):
            rag_system.embedding_cache.cache.clear()
            rag_system.response_cache.cache.clear()
            rag_system.cleanup_memory()
            st.success("Cache cleared!")
    
    # Main content area
    if not st.session_state.documents_processed:
        st.info("👆 Please upload and process documents using the sidebar to begin asking questions.")
        
        # Enhanced example questions
        st.header("💡 Example Questions for Detailed Responses")
        st.markdown("""
        Once you upload documents, you can ask comprehensive questions like:
        
        **For Summaries:**
        - "Provide a comprehensive summary of this document"
        - "What are all the main topics covered in detail?"
        
        **For Definitions:**
        - "Define [specific term] and explain its significance"
        - "What does [concept] mean and how is it applied?"
        
        **For Processes:**
        - "Explain the complete process of [topic] step by step"
        - "How does [system/method] work in detail?"
        
        **For Analysis:**
        - "Analyze the key findings and their implications"
        - "What are the causes and effects of [topic]?"
        
        **For Comparisons:**
        - "Compare and contrast [topic A] and [topic B]"
        - "What are the differences between [concept 1] and [concept 2]?"
        """)
    else:
        # Enhanced query interface
        st.header("💬 Ask Detailed Questions About Your Documents")
        
        # Query input with enhanced placeholder
        query = st.text_area(
            "Enter your question for a comprehensive response:",
            placeholder="Ask detailed questions like: 'Provide a comprehensive analysis of the main findings and explain their significance in detail'",
            height=120
        )
        
        col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
        with col1:
            ask_button = st.button("🔍 Generate Detailed Answer", type="primary")
        with col2:
            show_sources = st.checkbox("Show Sources", value=True)
        with col3:
            show_metrics = st.checkbox("Show Metrics", value=True)
        with col4:
            clear_history = st.button("🗑️ Clear History")
        
        if clear_history:
            st.session_state.chat_history = []
            st.rerun()
        
        # Process query
        if ask_button and query and query.strip():
            with st.spinner("🔍 Analyzing documents and generating comprehensive response..."):
                try:
                    result = rag_system.query(query.strip())
                    
                    # Add to chat history
                    st.session_state.chat_history.append({
                        'query': query.strip(),
                        'result': result,
                        'timestamp': time.time()
                    })
                    
                    st.rerun()
                
                except Exception as e:
                    st.error(f"❌ Error processing query: {e}")
        
        # Display enhanced chat history
        if st.session_state.chat_history:
            st.header("📝 Detailed Conversation History")
            
            for i, chat in enumerate(reversed(st.session_state.chat_history)):
                with st.container():
                    st.markdown(f"### ❓ Question {len(st.session_state.chat_history) - i}")
                    st.markdown(f"**Query:** {chat['query']}")
                    
                    # Enhanced answer display
                    st.markdown("### 💡 Detailed Answer")
                    # Display answer in a nice format
                    answer_text = chat['result']['answer']
                    st.markdown(f"<div style='background-color: #f8f9fa; padding: 20px; border-radius: 10px; border-left: 4px solid #0066cc;'>{answer_text}</div>", unsafe_allow_html=True)
                    
                    # Enhanced metrics display
                    if show_metrics:
                        col1, col2, col3, col4, col5 = st.columns(5)
                        with col1:
                            st.metric("⏱️ Processing Time", f"{chat['result']['processing_time']:.2f}s")
                        with col2:
                            st.metric("🎯 Confidence", f"{chat['result']['confidence']:.1%}")
                        with col3:
                            st.metric("📚 Sources Used", chat['result']['context_used'])
                        with col4:
                            st.metric("🔍 Query Type", chat['result']['query_type'].title())
                        with col5:
                            response_length = len(chat['result']['answer'].split())
                            st.metric("📝 Response Length", f"{response_length} words")
                    
                    # Enhanced sources display
                    if show_sources and chat['result']['sources']:
                        with st.expander(f"📖 Source Documents ({len(chat['result']['sources'])})"):
                            for j, source in enumerate(chat['result']['sources']):
                                st.markdown(f"**📄 Source {j+1}: {source['source']}**")
                                st.markdown(f"*Relevance Score: {source['score']:.3f}*")
                                st.markdown(f"```\n{source['content']}\n```")
                                if j < len(chat['result']['sources']) - 1:
                                    st.markdown("---")
                    
                    # Timestamp
                    import datetime
                    timestamp = datetime.datetime.fromtimestamp(chat['timestamp'])
                    st.caption(f"Generated at: {timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
                    
                    st.markdown("---")
        
        # Enhanced performance metrics
        if hasattr(rag_system, 'performance_monitor') and rag_system.performance_monitor.metrics_history:
            with st.expander("📊 Detailed Performance Metrics"):
                metrics = rag_system.performance_monitor.metrics_history[-20:]  # Last 20 requests
                
                if metrics:
                    avg_time = np.mean([m['query_time'] for m in metrics])
                    success_rate = np.mean([m['success'] for m in metrics]) * 100
                    
                    col1, col2, col3, col4 = st.columns(4)
                    with col1:
                        st.metric("Avg Response Time", f"{avg_time:.2f}s")
                    with col2:
                        st.metric("Success Rate", f"{success_rate:.1f}%")
                    with col3:
                        st.metric("Total Queries", rag_system.request_count)
                    with col4:
                        cache_hit_rate = (len(rag_system.response_cache.cache) / max(rag_system.request_count, 1)) * 100
                        st.metric("Cache Efficiency", f"{cache_hit_rate:.1f}%")
    
    # Enhanced footer
    st.markdown("---")
    st.markdown("""
    **🚀 Enhanced RAG System Features:** 
    - **Longer Responses**: Increased token limits and enhanced prompting for comprehensive answers
    - **Improved Precision**: Lower temperature and better context utilization
    - **Smart Query Classification**: Adaptive prompts based on question type
    - **Enhanced Retrieval**: More sources and better context selection
    - **Advanced Fallbacks**: Detailed responses even when LLM fails
    """)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        st.error(f"Application error: {e}")
        logger.error(f"Application error: {e}")
        st.info("Please refresh the page and try again.")
            
            # Cache result
            self.response_cache.set(cache_key, result)
            
            return result
        
        except Exception as e:
            logger.error(f"Response generation failed: {e}")
            return {
                'answer': self._generate_enhanced_contextual_fallback(query, 'general', [doc['document'].page_content for doc in context_docs]),
                'sources': [],
                'query_type': 'general',
                'confidence': 0.5,
                'processing_time': time.time() - start_time,
                'context_used': len(context_docs)
            }
=======
import streamlit as st
import asyncio
import time
import os
import tempfile
from typing import List, Dict, Any, Optional
import logging
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

# Core imports
import pandas as pd
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.document_loaders import PyPDFLoader, Docx2txtLoader, TextLoader
from langchain.schema import Document
from langchain_huggingface import HuggingFacePipeline
from rank_bm25 import BM25Okapi
import chromadb
from transformers import pipeline, AutoTokenizer, AutoModelForCausalLM
import torch

# Advanced features
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class AdvancedRAGSystem:
    def __init__(self, hf_model_name: str = "microsoft/DialoGPT-medium"):
        self.hf_model_name = hf_model_name
        
        # Initialize embedding model
        self.embedding_model = SentenceTransformer('all-MiniLM-L6-v2')
        
        # Initialize Hugging Face LLM pipeline
        try:
            # Load tokenizer and model
            self.tokenizer = AutoTokenizer.from_pretrained(hf_model_name)
            self.model = AutoModelForCausalLM.from_pretrained(
                hf_model_name,
                torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                device_map="auto" if torch.cuda.is_available() else None
            )
            
            # Create text generation pipeline
            self.llm_pipeline = pipeline(
                "text-generation",
                model=self.model,
                tokenizer=self.tokenizer,
                max_length=512,
                temperature=0.1,
                do_sample=True,
                pad_token_id=self.tokenizer.eos_token_id
            )
            
            # Wrap with LangChain
            self.llm = HuggingFacePipeline(pipeline=self.llm_pipeline)
            
        except Exception as e:
            logger.warning(f"Failed to load {hf_model_name}, falling back to simpler model: {e}")
            # Fallback to a simpler text generation pipeline
            self.llm_pipeline = pipeline(
                "text-generation",
                model="distilgpt2",
                max_length=256,
                temperature=0.1,
                do_sample=True
            )
            self.llm = HuggingFacePipeline(pipeline=self.llm_pipeline)
        
        # Initialize vector store
        self.chroma_client = chromadb.Client()
        self.collection = None
        
        # BM25 for sparse retrieval
        self.bm25 = None
        self.documents = []
        self.doc_embeddings = None
        
        # Cache for embeddings and responses
        self.embedding_cache = {}
        self.response_cache = {}
        
        # Reranker
        try:
            self.reranker = pipeline(
                "text-classification",
                model="cross-encoder/ms-marco-MiniLM-L-12-v2",
                device=0 if torch.cuda.is_available() else -1
            )
        except Exception as e:
            logger.warning(f"Failed to load reranker, using fallback: {e}")
            self.reranker = None
        
        # Text splitters
        self.semantic_splitter = RecursiveCharacterTextSplitter(
            chunk_size=512,
            chunk_overlap=100,
            separators=["\n\n", "\n", ". ", " ", ""]
        )
        
        # Performance metrics
        self.metrics = {
            "retrieval_time": [],
            "generation_time": [],
            "total_time": []
        }

    def get_embedding_cached(self, text: str) -> np.ndarray:
        """Get embedding with caching for performance"""
        text_hash = hashlib.md5(text.encode()).hexdigest()
        if text_hash not in self.embedding_cache:
            self.embedding_cache[text_hash] = self.embedding_model.encode([text])[0]
        return self.embedding_cache[text_hash]

    def load_documents(self, uploaded_files) -> List[Document]:
        """Load and process uploaded documents"""
        documents = []
        
        for uploaded_file in uploaded_files:
            with tempfile.NamedTemporaryFile(delete=False, suffix=f".{uploaded_file.name.split('.')[-1]}") as tmp_file:
                tmp_file.write(uploaded_file.getvalue())
                tmp_file_path = tmp_file.name
            
            try:
                # Determine file type and load accordingly
                if uploaded_file.name.endswith('.pdf'):
                    loader = PyPDFLoader(tmp_file_path)
                elif uploaded_file.name.endswith('.docx'):
                    loader = Docx2txtLoader(tmp_file_path)
                else:
                    loader = TextLoader(tmp_file_path)
                
                docs = loader.load()
                documents.extend(docs)
                
            except Exception as e:
                st.error(f"Error loading {uploaded_file.name}: {str(e)}")
            finally:
                os.unlink(tmp_file_path)
        
        return documents

    def advanced_chunking(self, documents: List[Document]) -> List[Document]:
        """Advanced semantic chunking with hierarchical structure"""
        all_chunks = []
        
        for doc in documents:
            # First pass: semantic chunking
            semantic_chunks = self.semantic_splitter.split_documents([doc])
            
            # Add metadata for hierarchical context
            for i, chunk in enumerate(semantic_chunks):
                chunk.metadata.update({
                    'chunk_id': i,
                    'total_chunks': len(semantic_chunks),
                    'source': doc.metadata.get('source', 'unknown'),
                    'chunk_size': len(chunk.page_content)
                })
                all_chunks.append(chunk)
        
        return all_chunks

    def build_hybrid_index(self, documents: List[Document]):
        """Build both dense and sparse indices"""
        start_time = time.time()
        
        # Process documents
        texts = [doc.page_content for doc in documents]
        self.documents = documents
        
        # Build dense index (FAISS)
        embeddings = []
        for text in texts:
            embedding = self.get_embedding_cached(text)
            embeddings.append(embedding)
        
        embeddings = np.array(embeddings)
        self.doc_embeddings = embeddings
        
        # Build FAISS index
        dimension = embeddings.shape[1]
        self.faiss_index = faiss.IndexFlatIP(dimension)  # Inner product for cosine similarity
        faiss.normalize_L2(embeddings)  # Normalize for cosine similarity
        self.faiss_index.add(embeddings)
        
        # Build sparse index (BM25)
        tokenized_docs = [doc.page_content.lower().split() for doc in documents]
        self.bm25 = BM25Okapi(tokenized_docs)
        
        # Initialize ChromaDB collection
        collection_name = f"rag_collection_{int(time.time())}"
        self.collection = self.chroma_client.create_collection(name=collection_name)
        
        # Add documents to ChromaDB
        ids = [f"doc_{i}" for i in range(len(documents))]
        metadatas = [doc.metadata for doc in documents]
        
        self.collection.add(
            documents=texts,
            embeddings=embeddings.tolist(),
            metadatas=metadatas,
            ids=ids
        )
        
        build_time = time.time() - start_time
        logger.info(f"Index built in {build_time:.2f} seconds")
        
        return len(documents)

    def query_expansion(self, query: str) -> List[str]:
        """Expand query using multiple techniques"""
        expanded_queries = [query]
        
        # Add synonyms and related terms (simplified)
        words = query.lower().split()
        
        # Add question variations
        if not query.endswith('?'):
            expanded_queries.append(query + "?")
        
        # Add "what is" variation
        if not query.lower().startswith(('what', 'how', 'why', 'when', 'where')):
            expanded_queries.append(f"What is {query}")
        
        return expanded_queries

    def hybrid_retrieval(self, query: str, k: int = 10) -> List[Dict]:
        """Perform hybrid retrieval combining dense and sparse methods"""
        start_time = time.time()
        
        # Query expansion
        expanded_queries = self.query_expansion(query)
        all_results = []
        
        for expanded_query in expanded_queries:
            # Dense retrieval using FAISS
            query_embedding = self.get_embedding_cached(expanded_query)
            query_embedding = np.array([query_embedding])
            faiss.normalize_L2(query_embedding)
            
            dense_scores, dense_indices = self.faiss_index.search(query_embedding, k)
            
            # Sparse retrieval using BM25
            tokenized_query = expanded_query.lower().split()
            sparse_scores = self.bm25.get_scores(tokenized_query)
            sparse_indices = np.argsort(sparse_scores)[::-1][:k]
            
            # Combine results
            combined_results = {}
            
            # Add dense results
            for idx, score in zip(dense_indices[0], dense_scores[0]):
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    combined_results[doc_id] = {
                        'document': self.documents[idx],
                        'dense_score': float(score),
                        'sparse_score': sparse_scores[idx] if idx < len(sparse_scores) else 0,
                        'index': idx
                    }
            
            # Add sparse results
            for idx in sparse_indices:
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    if doc_id not in combined_results:
                        combined_results[doc_id] = {
                            'document': self.documents[idx],
                            'dense_score': 0,
                            'sparse_score': sparse_scores[idx],
                            'index': idx
                        }
                    else:
                        combined_results[doc_id]['sparse_score'] = sparse_scores[idx]
            
            all_results.extend(combined_results.values())
        
        # Remove duplicates and combine scores
        unique_results = {}
        for result in all_results:
            doc_id = f"doc_{result['index']}"
            if doc_id not in unique_results:
                unique_results[doc_id] = result
            else:
                # Combine scores
                unique_results[doc_id]['dense_score'] = max(
                    unique_results[doc_id]['dense_score'], 
                    result['dense_score']
                )
                unique_results[doc_id]['sparse_score'] = max(
                    unique_results[doc_id]['sparse_score'], 
                    result['sparse_score']
                )
        
        # Calculate hybrid score
        max_sparse = max([r['sparse_score'] for r in unique_results.values()]) if unique_results else 1
        for result in unique_results.values():
            result['hybrid_score'] = (
                0.7 * result['dense_score'] + 
                0.3 * (result['sparse_score'] / max_sparse if max_sparse > 0 else 0)
            )
        
        # Sort by hybrid score
        sorted_results = sorted(
            unique_results.values(), 
            key=lambda x: x['hybrid_score'], 
            reverse=True
        )[:k]
        
        retrieval_time = time.time() - start_time
        self.metrics["retrieval_time"].append(retrieval_time)
        
        return sorted_results

    def rerank_results(self, query: str, results: List[Dict], top_k: int = 5) -> List[Dict]:
        """Rerank results using cross-encoder"""
        if len(results) <= top_k or self.reranker is None:
            return results[:top_k]
        
        # Prepare pairs for reranking
        pairs = []
        for result in results:
            pairs.append([query, result['document'].page_content[:512]])  # Truncate for efficiency
        
        try:
            # Get reranking scores
            rerank_scores = self.reranker(pairs)
            
            # Update results with rerank scores
            for i, result in enumerate(results):
                if i < len(rerank_scores):
                    score = rerank_scores[i]
                    # Handle different output formats
                    if isinstance(score, dict):
                        result['rerank_score'] = score.get('score', 0)
                    else:
                        result['rerank_score'] = float(score)
                else:
                    result['rerank_score'] = 0
            
            # Sort by rerank score
            reranked = sorted(results, key=lambda x: x['rerank_score'], reverse=True)
            return reranked[:top_k]
            
        except Exception as e:
            logger.warning(f"Reranking failed: {e}, using original order")
            return results[:top_k]

    def generate_response(self, query: str, context_docs: List[Dict]) -> Dict[str, Any]:
        """Generate response with chain-of-thought reasoning using Hugging Face model"""
        start_time = time.time()
        
        # Check cache first
        query_hash = hashlib.md5(query.encode()).hexdigest()
        if query_hash in self.response_cache:
            return self.response_cache[query_hash]
        
        # Prepare context
        context_texts = []
        sources = []
        
        for doc_info in context_docs:
            doc = doc_info['document']
            context_texts.append(doc.page_content)
            sources.append({
                'source': doc.metadata.get('source', 'Unknown'),
                'chunk_id': doc.metadata.get('chunk_id', 0),
                'score': doc_info.get('hybrid_score', 0)
            })
        
        context = "\n\n".join(context_texts)
        
        # Enhanced prompt for Hugging Face models
        prompt = f"""Context: {context[:1500]}

Question: {query}

Based on the context above, provide a clear and accurate answer to the question. If the context doesn't contain enough information, state this clearly.

Answer:"""
        
        try:
            # Generate response using Hugging Face pipeline
            if hasattr(self.llm, 'invoke'):
                # If using LangChain wrapper
                response = self.llm.invoke(prompt)
            else:
                # Direct pipeline usage
                generated = self.llm_pipeline(
                    prompt, 
                    max_length=len(prompt.split()) + 150,
                    num_return_sequences=1,
                    pad_token_id=self.llm_pipeline.tokenizer.eos_token_id
                )
                
                # Extract the generated text after the prompt
                full_response = generated[0]['generated_text']
                response = full_response[len(prompt):].strip()
            
            # Clean up the response
            if isinstance(response, str):
                answer = response
            else:
                answer = str(response)
            
            # Remove any residual prompt text and clean up
            answer = answer.replace(prompt, "").strip()
            if answer.startswith("Answer:"):
                answer = answer[7:].strip()
            
            result = {
                'answer': answer if answer else "I couldn't generate a proper response based on the given context.",
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': self.calculate_confidence(query, context_docs)
            }
            
            # Cache the response
            self.response_cache[query_hash] = result
            
            generation_time = time.time() - start_time
            self.metrics["generation_time"].append(generation_time)
            
            return result
            
        except Exception as e:
            logger.error(f"Generation failed: {e}")
            return {
                'answer': f"I'm sorry, I encountered an error while generating the response: {e}",
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': 0.0
            }

    def calculate_confidence(self, query: str, context_docs: List[Dict]) -> float:
        """Calculate confidence score for the response"""
        if not context_docs:
            return 0.0
        
        # Average of hybrid scores
        avg_score = np.mean([doc.get('hybrid_score', 0) for doc in context_docs])
        
        # Number of relevant documents factor
        doc_factor = min(len(context_docs) / 3, 1.0)
        
        # Query-context similarity
        query_embedding = self.get_embedding_cached(query)
        context_embeddings = []
        
        for doc_info in context_docs[:3]:  # Top 3 for efficiency
            doc_embedding = self.get_embedding_cached(doc_info['document'].page_content[:200])
            context_embeddings.append(doc_embedding)
        
        if context_embeddings:
            similarities = [
                np.dot(query_embedding, ctx_emb) / (np.linalg.norm(query_embedding) * np.linalg.norm(ctx_emb))
                for ctx_emb in context_embeddings
            ]
            similarity_score = np.mean(similarities)
        else:
            similarity_score = 0.0
        
        # Combine factors
        confidence = (avg_score * 0.4 + doc_factor * 0.3 + similarity_score * 0.3)
        return min(max(confidence, 0.0), 1.0)

    async def query(self, question: str) -> Dict[str, Any]:
        """Main query method with async support"""
        total_start = time.time()
        
        if not self.documents:
            return {
                'answer': "Please upload documents first.",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': 0.0
            }
        
        # Hybrid retrieval
        retrieved_docs = self.hybrid_retrieval(question, k=15)
        
        # Reranking
        reranked_docs = self.rerank_results(question, retrieved_docs, top_k=5)
        
        # Generate response
        result = self.generate_response(question, reranked_docs)
        
        total_time = time.time() - total_start
        result['processing_time'] = total_time
        self.metrics["total_time"].append(total_time)
        
        return result

    def get_performance_metrics(self) -> Dict[str, float]:
        """Get performance statistics"""
        if not self.metrics["total_time"]:
            return {}
        
        return {
            'avg_total_time': np.mean(self.metrics["total_time"]) * 1000,  # ms
            'avg_retrieval_time': np.mean(self.metrics["retrieval_time"]) * 1000,  # ms
            'avg_generation_time': np.mean(self.metrics["generation_time"]) * 1000,  # ms
            'total_queries': len(self.metrics["total_time"])
        }

# Streamlit GUI
def main():
    st.set_page_config(
        page_title="Advanced RAG System",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    st.title("🧠 Advanced RAG System")
    st.markdown("**High-Performance Document Q&A with Hybrid Retrieval (Hugging Face Models)**")
    
    # Sidebar configuration
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # Model selection
        model_options = [
            "microsoft/DialoGPT-medium",
            "distilgpt2",
            "gpt2",
            "microsoft/DialoGPT-small",
            "facebook/blenderbot-400M-distill"
        ]
        
        selected_model = st.selectbox(
            "Select Hugging Face Model",
            model_options,
            help="Choose the Hugging Face model for text generation"
        )
        
        # Initialize RAG system
        if 'rag_system' not in st.session_state or st.session_state.get('current_model') != selected_model:
            with st.spinner("Initializing RAG system..."):
                st.session_state.rag_system = AdvancedRAGSystem(selected_model)
                st.session_state.current_model = selected_model
        
        st.header("📄 Document Upload")
        uploaded_files = st.file_uploader(
            "Upload Documents",
            accept_multiple_files=True,
            type=['pdf', 'docx', 'txt']
        )
        
        if uploaded_files and st.button("Process Documents"):
            with st.spinner("Processing documents..."):
                try:
                    # Load documents
                    documents = st.session_state.rag_system.load_documents(uploaded_files)
                    
                    # Advanced chunking
                    chunks = st.session_state.rag_system.advanced_chunking(documents)
                    
                    # Build indices
                    num_chunks = st.session_state.rag_system.build_hybrid_index(chunks)
                    
                    st.success(f"✅ Processed {len(documents)} documents into {num_chunks} chunks")
                    st.session_state.documents_processed = True
                    
                except Exception as e:
                    st.error(f"Error processing documents: {e}")
        
        # Performance metrics
        if 'rag_system' in st.session_state:
            metrics = st.session_state.rag_system.get_performance_metrics()
            if metrics:
                st.header("📊 Performance")
                st.metric("Avg Response Time", f"{metrics['avg_total_time']:.1f}ms")
                st.metric("Avg Retrieval Time", f"{metrics['avg_retrieval_time']:.1f}ms")
                st.metric("Total Queries", metrics['total_queries'])
    
    # Main interface
    if 'documents_processed' not in st.session_state:
        st.info("👆 Please upload and process documents using the sidebar to begin.")
        return
    
    # Chat interface
    st.header("💬 Ask Questions")
    
    # Initialize chat history
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []
    
    # Query input
    query = st.text_input(
        "Ask a question about your documents:",
        placeholder="What is the main topic discussed in the document?"
    )
    
    col1, col2 = st.columns([1, 4])
    with col1:
        ask_button = st.button("Ask", type="primary")
    with col2:
        clear_chat = st.button("Clear Chat")
    
    if clear_chat:
        st.session_state.chat_history = []
        st.experimental_rerun()
    
    if ask_button and query:
        with st.spinner("Searching and generating response..."):
            start_time = time.time()
            
            # Get response
            result = asyncio.run(st.session_state.rag_system.query(query))
            
            # Add to chat history
            st.session_state.chat_history.append({
                'query': query,
                'response': result,
                'timestamp': time.time()
            })
    
    # Display chat history
    if st.session_state.chat_history:
        st.header("📝 Conversation History")
        
        for i, chat in enumerate(reversed(st.session_state.chat_history)):
            with st.expander(f"Q: {chat['query'][:100]}...", expanded=(i==0)):
                # Question
                st.markdown(f"**Question:** {chat['query']}")
                
                # Answer
                st.markdown(f"**Answer:** {chat['response']['answer']}")
                
                # Metadata
                col1, col2, col3 = st.columns(3)
                with col1:
                    st.metric("Processing Time", f"{chat['response']['processing_time']*1000:.1f}ms")
                with col2:
                    st.metric("Confidence", f"{chat['response']['confidence']:.2%}")
                with col3:
                    st.metric("Sources Used", chat['response']['context_used'])
                
                # Sources
                if chat['response']['sources']:
                    st.markdown("**Sources:**")
                    for j, source in enumerate(chat['response']['sources'][:3]):
                        st.markdown(f"- Source {j+1}: {source['source']} (Score: {source['score']:.3f})")

if __name__ == "__main__":
    main()
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
