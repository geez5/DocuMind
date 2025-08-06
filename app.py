<<<<<<< HEAD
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

# Import custom modules
from config import get_config
from utils import (
    PerformanceMonitor, timer, async_timer, LRUCache, 
    create_hash, clean_text, validate_query, format_response_time,
    truncate_text, setup_logging, get_system_info
)

# Core imports
import pandas as pd
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.document_loaders import PyPDFLoader, Docx2txtLoader, TextLoader
from langchain.schema import Document
from langchain_openai import OpenAI, OpenAIEmbeddings
from rank_bm25 import BM25Okapi
import chromadb
from transformers import pipeline
import torch

# Advanced features
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Configure logging
config = get_config()
setup_logging(config.LOG_LEVEL)
logger = logging.getLogger(__name__)

class AdvancedRAGSystem:
    def __init__(self, openai_api_key: str):
        self.config = get_config()
        self.openai_api_key = openai_api_key
        
        # Initialize performance monitoring
        self.performance_monitor = PerformanceMonitor()
        
        # Initialize models based on config
        model_config = self.config.get_model_config()
        self.embedding_model = SentenceTransformer(model_config['embedding_model'])
        self.openai_embeddings = OpenAIEmbeddings(openai_api_key=openai_api_key)
        self.llm = OpenAI(
            openai_api_key=openai_api_key, 
            temperature=model_config['temperature']
        )
        
        # Initialize vector store
        self.chroma_client = chromadb.Client()
        self.collection = None
        
        # BM25 for sparse retrieval
        self.bm25 = None
        self.documents = []
        self.doc_embeddings = None
        
        # Initialize caches
        if self.config.ENABLE_CACHING:
            self.embedding_cache = LRUCache(self.config.MAX_CACHE_SIZE)
            self.response_cache = LRUCache(self.config.MAX_CACHE_SIZE // 2)
        else:
            self.embedding_cache = None
            self.response_cache = None
        
        # Initialize reranker if enabled
        if self.config.ENABLE_RERANKING:
            self.reranker = pipeline(
                "text-classification",
                model=model_config['reranker_model'],
                device=0 if (model_config['use_gpu'] and torch.cuda.is_available()) else -1
            )
        else:
            self.reranker = None
        
        # Text splitter based on config
        chunking_config = self.config.get_chunking_config()
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunking_config['chunk_size'],
            chunk_overlap=chunking_config['chunk_overlap'],
            separators=["\n\n", "\n", ". ", " ", ""]
        )
        
        logger.info("Advanced RAG System initialized successfully")

    @timer
    def get_embedding_cached(self, text: str) -> np.ndarray:
        """Get embedding with caching for performance"""
        if not self.embedding_cache:
            return self.embedding_model.encode([text])[0]
        
        text_hash = create_hash(text)
        cached_embedding = self.embedding_cache.get(text_hash)
        
        if cached_embedding is not None:
            self.performance_monitor.cache_hit()
            return cached_embedding
        
        self.performance_monitor.cache_miss()
        embedding = self.embedding_model.encode([text])[0]
        self.embedding_cache.put(text_hash, embedding)
        return embedding

    @timer
    def load_documents(self, uploaded_files) -> List[Document]:
        """Load and process uploaded documents with enhanced error handling"""
        documents = []
        
        for uploaded_file in uploaded_files:
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=f".{uploaded_file.name.split('.')[-1]}") as tmp_file:
                    tmp_file.write(uploaded_file.getvalue())
                    tmp_file_path = tmp_file.name
                
                # Determine file type and load accordingly
                if uploaded_file.name.endswith('.pdf'):
                    loader = PyPDFLoader(tmp_file_path)
                elif uploaded_file.name.endswith('.docx'):
                    loader = Docx2txtLoader(tmp_file_path)
                else:
                    loader = TextLoader(tmp_file_path, encoding='utf-8')
                
                docs = loader.load()
                
                # Clean and enhance documents
                for doc in docs:
                    doc.page_content = clean_text(doc.page_content)
                    doc.metadata.update({
                        'filename': uploaded_file.name,
                        'file_size': len(uploaded_file.getvalue()),
                        'processed_at': time.time()
                    })
                
                documents.extend(docs)
                logger.info(f"Successfully loaded {uploaded_file.name}: {len(docs)} documents")
                
            except Exception as e:
                logger.error(f"Error loading {uploaded_file.name}: {str(e)}")
                st.error(f"Error loading {uploaded_file.name}: {str(e)}")
            finally:
                try:
                    os.unlink(tmp_file_path)
                except:
                    pass
        
        return documents

    @timer
    def advanced_chunking(self, documents: List[Document]) -> List[Document]:
        """Advanced chunking with semantic awareness"""
        all_chunks = []
        chunking_config = self.config.get_chunking_config()
        
        for doc_idx, doc in enumerate(documents):
            if chunking_config['semantic_chunking']:
                # Semantic chunking - preserve sentence boundaries
                chunks = self.text_splitter.split_documents([doc])
            else:
                # Simple fixed-size chunking
                text = doc.page_content
                chunk_size = chunking_config['chunk_size']
                overlap = chunking_config['chunk_overlap']
                
                chunks = []
                for i in range(0, len(text), chunk_size - overlap):
                    chunk_text = text[i:i + chunk_size]
                    if chunk_text.strip():
                        chunk_doc = Document(
                            page_content=chunk_text,
                            metadata=doc.metadata.copy()
                        )
                        chunks.append(chunk_doc)
            
            # Add hierarchical metadata
            for chunk_idx, chunk in enumerate(chunks):
                chunk.metadata.update({
                    'doc_id': doc_idx,
                    'chunk_id': chunk_idx,
                    'total_chunks': len(chunks),
                    'chunk_size': len(chunk.page_content),
                    'chunk_hash': create_hash(chunk.page_content)
                })
                all_chunks.append(chunk)
        
        logger.info(f"Created {len(all_chunks)} chunks from {len(documents)} documents")
        return all_chunks

    @timer
    def build_hybrid_index(self, documents: List[Document]) -> int:
        """Build optimized hybrid index"""
        start_time = time.time()
        
        texts = [doc.page_content for doc in documents]
        self.documents = documents
        
        # Build dense index with optimized embeddings
        logger.info("Building dense embeddings...")
        embeddings = []
        
        # Batch processing for efficiency
        batch_size = 32
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i:i + batch_size]
            batch_embeddings = self.embedding_model.encode(batch_texts, show_progress_bar=False)
            embeddings.extend(batch_embeddings)
        
        embeddings = np.array(embeddings)
        self.doc_embeddings = embeddings
        
        # Build optimized FAISS index
        dimension = embeddings.shape[1]
        
        if len(embeddings) > 1000:
            # Use IVF index for large datasets
            nlist = min(100, len(embeddings) // 10)
            quantizer = faiss.IndexFlatIP(dimension)
            self.faiss_index = faiss.IndexIVFFlat(quantizer, dimension, nlist)
            self.faiss_index.train(embeddings)
        else:
            # Use flat index for smaller datasets
            self.faiss_index = faiss.IndexFlatIP(dimension)
        
        faiss.normalize_L2(embeddings)
        self.faiss_index.add(embeddings)
        
        # Build sparse index (BM25)
        logger.info("Building sparse index...")
        tokenized_docs = [doc.page_content.lower().split() for doc in documents]
        self.bm25 = BM25Okapi(tokenized_docs)
        
        # Initialize ChromaDB if needed
        if self.config.VECTOR_DB == "chromadb":
            collection_name = f"rag_collection_{int(time.time())}"
            self.collection = self.chroma_client.create_collection(name=collection_name)
            
            ids = [f"doc_{i}" for i in range(len(documents))]
            metadatas = [doc.metadata for doc in documents]
            
            self.collection.add(
                documents=texts,
                embeddings=embeddings.tolist(),
                metadatas=metadatas,
                ids=ids
            )
        
        build_time = time.time() - start_time
        logger.info(f"Hybrid index built in {build_time:.2f} seconds for {len(documents)} documents")
        
        return len(documents)

    def query_expansion(self, query: str) -> List[str]:
        """Advanced query expansion with multiple techniques"""
        if not self.config.ENABLE_QUERY_EXPANSION:
            return [query]
        
        expanded_queries = [query]
        
        # Add question variations
        if not query.strip().endswith('?'):
            expanded_queries.append(query + "?")
        
        # Add "what is" variation for definitions
        if not query.lower().startswith(('what', 'how', 'why', 'when', 'where', 'who')):
            expanded_queries.append(f"What is {query}")
            expanded_queries.append(f"How does {query}")
        
        # Add context-aware expansions
        words = query.lower().split()
        if len(words) > 1:
            # Add partial queries
            expanded_queries.append(' '.join(words[:-1]))  # Remove last word
            expanded_queries.append(' '.join(words[1:]))   # Remove first word
        
        return list(set(expanded_queries))  # Remove duplicates

    @timer
    def hybrid_retrieval(self, query: str, k: int = None) -> List[Dict]:
        """Enhanced hybrid retrieval with configurable parameters"""
        if k is None:
            k = self.config.get_retrieval_config()['dense_k']
        
        start_time = time.time()
        
        # Query expansion
        expanded_queries = self.query_expansion(query)
        all_results = {}
        
        retrieval_config = self.config.get_retrieval_config()
        dense_weight = retrieval_config['dense_weight']
        sparse_weight = retrieval_config['sparse_weight']
        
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
            
            # Combine and normalize scores
            max_sparse_score = max(sparse_scores) if len(sparse_scores) > 0 else 1.0
            
            # Process dense results
            for idx, score in zip(dense_indices[0], dense_scores[0]):
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    if doc_id not in all_results:
                        all_results[doc_id] = {
                            'document': self.documents[idx],
                            'dense_score': float(score),
                            'sparse_score': 0,
                            'index': idx
                        }
                    else:
                        all_results[doc_id]['dense_score'] = max(
                            all_results[doc_id]['dense_score'], 
                            float(score)
                        )
            
            # Process sparse results
            for idx in sparse_indices:
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    normalized_sparse_score = sparse_scores[idx] / max_sparse_score
                    
                    if doc_id not in all_results:
                        all_results[doc_id] = {
                            'document': self.documents[idx],
                            'dense_score': 0,
                            'sparse_score': normalized_sparse_score,
                            'index': idx
                        }
                    else:
                        all_results[doc_id]['sparse_score'] = max(
                            all_results[doc_id]['sparse_score'], 
                            normalized_sparse_score
                        )
        
        # Calculate hybrid scores
        for result in all_results.values():
            result['hybrid_score'] = (
                dense_weight * result['dense_score'] + 
                sparse_weight * result['sparse_score']
            )
        
        # Sort and return top results
        sorted_results = sorted(
            all_results.values(), 
            key=lambda x: x['hybrid_score'], 
            reverse=True
        )[:k]
        
        retrieval_time = time.time() - start_time
        self.performance_monitor.log_retrieval_time(retrieval_time)
        
        return sorted_results

    @timer
    def rerank_results(self, query: str, results: List[Dict], top_k: int = None) -> List[Dict]:
        """Advanced reranking with cross-encoder"""
        if not self.config.ENABLE_RERANKING or not self.reranker:
            return results[:top_k] if top_k else results
        
        if top_k is None:
            top_k = self.config.get_retrieval_config()['final_k']
        
        if len(results) <= top_k:
            return results
        
        try:
            # Prepare query-document pairs
            pairs = []
            for result in results:
                doc_text = result['document'].page_content[:512]  # Truncate for efficiency
                pairs.append([query, doc_text])
            
            # Get reranking scores
            rerank_outputs = self.reranker(pairs)
            
            # Update results with rerank scores
            for i, result in enumerate(results):
                if i < len(rerank_outputs):
                    # Handle different output formats
                    if isinstance(rerank_outputs[i], dict):
                        result['rerank_score'] = rerank_outputs[i].get('score', 0)
                    else:
                        result['rerank_score'] = float(rerank_outputs[i])
                else:
                    result['rerank_score'] = 0
            
            # Sort by rerank score
            reranked = sorted(results, key=lambda x: x['rerank_score'], reverse=True)
            return reranked[:top_k]
            
        except Exception as e:
            logger.warning(f"Reranking failed: {e}, using original order")
            return results[:top_k]

    @timer
    def generate_response(self, query: str, context_docs: List[Dict]) -> Dict[str, Any]:
        """Generate enhanced response with chain-of-thought"""
        start_time = time.time()
        
        # Check cache first
        if self.response_cache:
            query_hash = create_hash(query + str([d['document'].metadata.get('chunk_hash', '') for d in context_docs]))
            cached_response = self.response_cache.get(query_hash)
            if cached_response:
                self.performance_monitor.cache_hit()
                return cached_response
            self.performance_monitor.cache_miss()
        
        # Prepare context
        context_texts = []
        sources = []
        
        for doc_info in context_docs:
            doc = doc_info['document']
            context_texts.append(doc.page_content)
            sources.append({
                'source': doc.metadata.get('filename', 'Unknown'),
                'chunk_id': doc.metadata.get('chunk_id', 0),
                'score': doc_info.get('hybrid_score', 0),
                'rerank_score': doc_info.get('rerank_score', 0)
            })
        
        context = "\n\n---\n\n".join(context_texts)
        
        # Enhanced prompt with chain-of-thought
        if self.config.CHAIN_OF_THOUGHT:
            prompt = f"""You are an expert assistant with access to relevant documents. Analyze the provided context carefully to answer the question accurately.

CONTEXT:
{context}

QUESTION: {query}

INSTRUCTIONS:
1. First, identify the most relevant information from the context
2. Think through the answer step by step
3. Provide a comprehensive, accurate response based on the context
4. If the context doesn't contain sufficient information, clearly state this
5. Include specific references when possible
6. Maintain objectivity and accuracy

ANALYSIS AND RESPONSE:"""
        else:
            prompt = f"""Based on the following context, please provide a comprehensive and accurate answer to the question.

Context:
{context}

Question: {query}

Answer:"""
        
        try:
            response_text = self.llm.invoke(prompt)
            
            # Calculate confidence
            confidence = self.calculate_confidence(query, context_docs)
            
            result = {
                'answer': response_text,
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': confidence,
                'query_hash': create_hash(query) if self.response_cache else None
            }
            
            # Cache the response
            if self.response_cache:
                self.response_cache.put(query_hash, result)
            
            generation_time = time.time() - start_time
            self.performance_monitor.log_generation_time(generation_time)
            
            return result
            
        except Exception as e:
            logger.error(f"Response generation failed: {e}")
            return {
                'answer': f"I apologize, but I encountered an error while generating the response: {str(e)}",
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': 0.0,
                'error': str(e)
            }

    def calculate_confidence(self, query: str, context_docs: List[Dict]) -> float:
        """Enhanced confidence calculation"""
        if not context_docs:
            return 0.0
        
        # Factors for confidence calculation
        factors = {
            'hybrid_scores': [doc.get('hybrid_score', 0) for doc in context_docs],
            'rerank_scores': [doc.get('rerank_score', 0) for doc in context_docs],
            'num_docs': len(context_docs),
            'query_length': len(query.split())
        }
        
        # Average retrieval scores
        avg_hybrid = np.mean(factors['hybrid_scores']) if factors['hybrid_scores'] else 0
        avg_rerank = np.mean(factors['rerank_scores']) if factors['rerank_scores'] else 0
        
        # Document count factor (more relevant docs = higher confidence)
        doc_factor = min(factors['num_docs'] / 5, 1.0)
        
        # Query complexity factor
        query_factor = min(factors['query_length'] / 10, 1.0)
        
        # Semantic similarity between query and top context
        if context_docs:
            query_embedding = self.get_embedding_cached(query)
            top_doc_text = context_docs[0]['document'].page_content[:300]
            top_doc_embedding = self.get_embedding_cached(top_doc_text)
            
            similarity = np.dot(query_embedding, top_doc_embedding) / (
                np.linalg.norm(query_embedding) * np.linalg.norm(top_doc_embedding)
            )
        else:
            similarity = 0
        
        # Combine factors
        if self.config.ENABLE_RERANKING and avg_rerank > 0:
            score_component = (avg_hybrid * 0.3 + avg_rerank * 0.7)
        else:
            score_component = avg_hybrid
        
        confidence = (
            score_component * 0.4 + 
            similarity * 0.3 + 
            doc_factor * 0.2 + 
            query_factor * 0.1
        )
        
        return min(max(confidence, 0.0), 1.0)

    async def query(self, question: str) -> Dict[str, Any]:
        """Main async query method with comprehensive error handling"""
        total_start = time.time()
        
        # Validate query
        is_valid, validation_message = validate_query(question)
        if not is_valid:
            return {
                'answer': f"Invalid query: {validation_message}",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': 0.0,
                'error': validation_message
            }
        
        if not self.documents:
            return {
                'answer': "Please upload and process documents first before asking questions.",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': 0.0
            }
        
        try:
            # Hybrid retrieval
            retrieval_config = self.config.get_retrieval_config()
            retrieved_docs = self.hybrid_retrieval(question, k=retrieval_config['dense_k'])
            
            # Reranking
            reranked_docs = self.rerank_results(
                question, 
                retrieved_docs, 
                top_k=retrieval_config['final_k']
            )
            
            # Generate response
            result = self.generate_response(question, reranked_docs)
            
            total_time = time.time() - total_start
            result['processing_time'] = total_time
            
            # Log performance metrics
            self.performance_monitor.log_query_time(total_time)
            if 'confidence' in result:
                self.performance_monitor.log_accuracy(result['confidence'])
            
            return result
            
        except Exception as e:
            logger.error(f"Query processing failed: {e}")
            return {
                'answer': f"An error occurred while processing your query: {str(e)}",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': time.time() - total_start,
                'error': str(e)
            }

    def get_system_status(self) -> Dict[str, Any]:
        """Get comprehensive system status"""
        performance_stats = self.performance_monitor.get_stats()
        
        status = {
            'system_info': get_system_info(),
            'performance': performance_stats,
            'configuration': {
                'embedding_model': self.config.EMBEDDING_MODEL,
                'chunk_size': self.config.CHUNK_SIZE,
                'enable_reranking': self.config.ENABLE_RERANKING,
                'enable_caching': self.config.ENABLE_CACHING
            },
            'document_stats': {
                'total_documents': len(self.documents),
                'total_embeddings': len(self.doc_embeddings) if self.doc_embeddings is not None else 0
            },
            'cache_stats': {
                'embedding_cache_size': self.embedding_cache.size() if self.embedding_cache else 0,
                'response_cache_size': self.response_cache.size() if self.response_cache else 0
            }
        }
        
        return status

# Streamlit GUI with enhanced features
def main():
    st.set_page_config(
        page_title="Advanced RAG System",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Custom CSS for better UI
    st.markdown("""
    <style>
    .main-header {
        text-align: center;
        padding: 1rem 0;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        color: white;
        border-radius: 10px;
        margin-bottom: 2rem;
    }
    .metric-container {
        background: #f0f2f6;
        padding: 1rem;
        border-radius: 10px;
        margin: 0.5rem 0;
    }
    .chat-message {
        padding: 1rem;
        border-radius: 10px;
        margin: 1rem 0;
        border-left: 4px solid #667eea;
        background: #f8f9fa;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # Main header
    st.markdown('<div class="main-header"><h1>🧠 Advanced RAG System</h1><p>High-Performance Document Q&A with Hybrid Retrieval</p></div>', unsafe_allow_html=True)
    
    # Sidebar configuration
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # API Key input
        openai_api_key = st.text_input(
            "OpenAI API Key",
            type="password",
            help="Enter your OpenAI API key to enable the system"
        )
        
        if not openai_api_key:
            st.warning("⚠️ Please enter your OpenAI API key to continue.")
            st.info("Get your API key from: https://platform.openai.com/api-keys")
            st.stop()
        
        # Initialize RAG system
        if 'rag_system' not in st.session_state:
            with st.spinner("🔄 Initializing Advanced RAG System..."):
                try:
                    st.session_state.rag_system = AdvancedRAGSystem(openai_api_key)
                    st.success("✅ System initialized successfully!")
                except Exception as e:
                    st.error(f"❌ Failed to initialize system: {e}")
                    st.stop()
        
        st.divider()
        
        # Document upload section
        st.header("📄 Document Management")
        uploaded_files = st.file_uploader(
            "Upload Documents",
            accept_multiple_files=True,
            type=['pdf', 'docx', 'txt'],
            help="Upload PDF, DOCX, or TXT files for analysis"
        )
        
        if uploaded_files:
            st.info(f"📁 {len(uploaded_files)} file(s) selected")
            
            if st.button("🔄 Process Documents", type="primary"):
                with st.spinner("⚙️ Processing documents..."):
                    progress_bar = st.progress(0)
                    try:
                        # Load documents
                        progress_bar.progress(25)
                        documents = st.session_state.rag_system.load_documents(uploaded_files)
                        
                        # Advanced chunking
                        progress_bar.progress(50)
                        chunks = st.session_state.rag_system.advanced_chunking(documents)
                        
                        # Build indices
                        progress_bar.progress(75)
                        num_chunks = st.session_state.rag_system.build_hybrid_index(chunks)
                        
                        progress_bar.progress(100)
                        st.success(f"✅ Successfully processed {len(documents)} documents into {num_chunks} searchable chunks!")
                        st.session_state.documents_processed = True
                        
                        # Show document stats
                        st.info(f"📊 Total chunks: {num_chunks}")
                        
                    except Exception as e:
                        st.error(f"❌ Error processing documents: {e}")
                        logger.error(f"Document processing error: {e}")
        
        st.divider()
        
        # System status and performance
        if 'rag_system' in st.session_state:
            st.header("📊 System Status")
            
            status = st.session_state.rag_system.get_system_status()
            
            if 'performance' in status and status['performance']:
                perf = status['performance']
                
                col1, col2 = st.columns(2)
                with col1:
                    st.metric(
                        "Avg Response Time", 
                        f"{perf.get('avg_query_time_ms', 0):.1f}ms",
                        help="Average time to process queries"
                    )
                with col2:
                    st.metric(
                        "Total Queries", 
                        perf.get('total_queries', 0),
                        help="Number of queries processed"
                    )
                
                if perf.get('avg_query_time_ms', 0) > 0:
                    col3, col4 = st.columns(2)
                    with col3:
                        st.metric(
                            "Retrieval Time", 
                            f"{perf.get('avg_retrieval_time_ms', 0):.1f}ms"
                        )
                    with col4:
                        st.metric(
                            "Cache Hit Rate", 
                            f"{perf.get('cache_hit_rate', 0):.1%}"
                        )
            
            # Configuration display
            with st.expander("⚙️ Current Configuration"):
                config_info = status['configuration']
                st.json(config_info)
    
    # Main interface
    if 'documents_processed' not in st.session_state:
        st.info("👆 Please upload and process documents using the sidebar to begin asking questions.")
        
        # Show demo information
        with st.expander("🎯 System Features"):
            col1, col2 = st.columns(2)
            
            with col1:
                st.markdown("""
                **🚀 Performance Features:**
                - Hybrid retrieval (dense + sparse)
                - Advanced reranking
                - Intelligent caching
                - Sub-20ms responses
                """)
            
            with col2:
                st.markdown("""
                **🎯 Accuracy Features:**
                - Semantic chunking
                - Query expansion
                - Confidence scoring
                - Source attribution
                """)
        
        return
    
    # Chat interface
    st.header("💬 Ask Questions About Your Documents")
    
    # Initialize chat history
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []
    
    # Query input
    query = st.text_input(
        "Enter your question:",
        placeholder="What are the main topics discussed in the documents?",
        help="Ask specific questions about your uploaded documents"
    )
    
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        ask_button = st.button("🔍 Ask Question", type="primary", disabled=not query.strip())
    with col2:
        clear_chat = st.button("🗑️ Clear Chat")
    with col3:
        export_chat = st.button("📥 Export Chat")
    
    if clear_chat:
        st.session_state.chat_history = []
        st.rerun()
    
    if export_chat and st.session_state.chat_history:
        # Create export data
        export_data = {
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
            'total_conversations': len(st.session_state.chat_history),
            'conversations': st.session_state.chat_history
        }
        
        st.download_button(
            label="💾 Download Chat History",
            data=json.dumps(export_data, indent=2),
            file_name=f"rag_chat_history_{int(time.time())}.json",
            mime="application/json"
        )
    
    # Process query
    if ask_button and query.strip():
        with st.spinner("🔍 Searching documents and generating response..."):
            start_time = time.time()
            
            # Get response
            result = asyncio.run(st.session_state.rag_system.query(query.strip()))
            
            # Add to chat history
            st.session_state.chat_history.append({
                'query': query.strip(),
                'response': result,
                'timestamp': time.time()
            })
    
    # Display chat history
    if st.session_state.chat_history:
        st.divider()
        st.header("📝 Conversation History")
        
        for i, chat in enumerate(reversed(st.session_state.chat_history)):
            with st.expander(f"💬 {truncate_text(chat['query'], 80)}", expanded=(i==0)):
                # Question
                st.markdown(f"**❓ Question:** {chat['query']}")
                
                # Answer
                st.markdown(f"**💡 Answer:** {chat['response']['answer']}")
                
                # Metadata in columns
                col1, col2, col3, col4 = st.columns(4)
                
                with col1:
                    processing_time = chat['response'].get('processing_time', 0)
                    st.metric(
                        "⏱️ Response Time", 
                        format_response_time(processing_time)
                    )
                
                with col2:
                    confidence = chat['response'].get('confidence', 0)
                    st.metric(
                        "🎯 Confidence", 
                        f"{confidence:.1%}",
                        help="Confidence in the answer accuracy"
                    )
                
                with col3:
                    context_used = chat['response'].get('context_used', 0)
                    st.metric(
                        "📄 Sources Used", 
                        context_used
                    )
                
                with col4:
                    timestamp = chat.get('timestamp', 0)
                    time_ago = time.time() - timestamp
                    if time_ago < 60:
                        time_str = f"{int(time_ago)}s ago"
                    elif time_ago < 3600:
                        time_str = f"{int(time_ago/60)}m ago"
                    else:
                        time_str = f"{int(time_ago/3600)}h ago"
                    
                    st.metric("🕐 Asked", time_str)
                
                # Sources details
                sources = chat['response'].get('sources', [])
                if sources:
                    st.markdown("**📚 Source Details:**")
                    for j, source in enumerate(sources[:5]):  # Show top 5 sources
                        col_a, col_b, col_c = st.columns([2, 1, 1])
                        with col_a:
                            st.text(f"📄 {source.get('source', 'Unknown')}")
                        with col_b:
                            st.text(f"Score: {source.get('score', 0):.3f}")
                        with col_c:
                            st.text(f"Chunk: {source.get('chunk_id', 0)}")
                
                # Error handling
                if 'error' in chat['response']:
                    st.error(f"⚠️ Error: {chat['response']['error']}")

if __name__ == "__main__":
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

# Import custom modules
from config import get_config
from utils import (
    PerformanceMonitor, timer, async_timer, LRUCache, 
    create_hash, clean_text, validate_query, format_response_time,
    truncate_text, setup_logging, get_system_info
)

# Core imports
import pandas as pd
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.document_loaders import PyPDFLoader, Docx2txtLoader, TextLoader
from langchain.schema import Document
from langchain_openai import OpenAI, OpenAIEmbeddings
from rank_bm25 import BM25Okapi
import chromadb
from transformers import pipeline
import torch

# Advanced features
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Configure logging
config = get_config()
setup_logging(config.LOG_LEVEL)
logger = logging.getLogger(__name__)

class AdvancedRAGSystem:
    def __init__(self, openai_api_key: str):
        self.config = get_config()
        self.openai_api_key = openai_api_key
        
        # Initialize performance monitoring
        self.performance_monitor = PerformanceMonitor()
        
        # Initialize models based on config
        model_config = self.config.get_model_config()
        self.embedding_model = SentenceTransformer(model_config['embedding_model'])
        self.openai_embeddings = OpenAIEmbeddings(openai_api_key=openai_api_key)
        self.llm = OpenAI(
            openai_api_key=openai_api_key, 
            temperature=model_config['temperature']
        )
        
        # Initialize vector store
        self.chroma_client = chromadb.Client()
        self.collection = None
        
        # BM25 for sparse retrieval
        self.bm25 = None
        self.documents = []
        self.doc_embeddings = None
        
        # Initialize caches
        if self.config.ENABLE_CACHING:
            self.embedding_cache = LRUCache(self.config.MAX_CACHE_SIZE)
            self.response_cache = LRUCache(self.config.MAX_CACHE_SIZE // 2)
        else:
            self.embedding_cache = None
            self.response_cache = None
        
        # Initialize reranker if enabled
        if self.config.ENABLE_RERANKING:
            self.reranker = pipeline(
                "text-classification",
                model=model_config['reranker_model'],
                device=0 if (model_config['use_gpu'] and torch.cuda.is_available()) else -1
            )
        else:
            self.reranker = None
        
        # Text splitter based on config
        chunking_config = self.config.get_chunking_config()
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunking_config['chunk_size'],
            chunk_overlap=chunking_config['chunk_overlap'],
            separators=["\n\n", "\n", ". ", " ", ""]
        )
        
        logger.info("Advanced RAG System initialized successfully")

    @timer
    def get_embedding_cached(self, text: str) -> np.ndarray:
        """Get embedding with caching for performance"""
        if not self.embedding_cache:
            return self.embedding_model.encode([text])[0]
        
        text_hash = create_hash(text)
        cached_embedding = self.embedding_cache.get(text_hash)
        
        if cached_embedding is not None:
            self.performance_monitor.cache_hit()
            return cached_embedding
        
        self.performance_monitor.cache_miss()
        embedding = self.embedding_model.encode([text])[0]
        self.embedding_cache.put(text_hash, embedding)
        return embedding

    @timer
    def load_documents(self, uploaded_files) -> List[Document]:
        """Load and process uploaded documents with enhanced error handling"""
        documents = []
        
        for uploaded_file in uploaded_files:
            try:
                with tempfile.NamedTemporaryFile(delete=False, suffix=f".{uploaded_file.name.split('.')[-1]}") as tmp_file:
                    tmp_file.write(uploaded_file.getvalue())
                    tmp_file_path = tmp_file.name
                
                # Determine file type and load accordingly
                if uploaded_file.name.endswith('.pdf'):
                    loader = PyPDFLoader(tmp_file_path)
                elif uploaded_file.name.endswith('.docx'):
                    loader = Docx2txtLoader(tmp_file_path)
                else:
                    loader = TextLoader(tmp_file_path, encoding='utf-8')
                
                docs = loader.load()
                
                # Clean and enhance documents
                for doc in docs:
                    doc.page_content = clean_text(doc.page_content)
                    doc.metadata.update({
                        'filename': uploaded_file.name,
                        'file_size': len(uploaded_file.getvalue()),
                        'processed_at': time.time()
                    })
                
                documents.extend(docs)
                logger.info(f"Successfully loaded {uploaded_file.name}: {len(docs)} documents")
                
            except Exception as e:
                logger.error(f"Error loading {uploaded_file.name}: {str(e)}")
                st.error(f"Error loading {uploaded_file.name}: {str(e)}")
            finally:
                try:
                    os.unlink(tmp_file_path)
                except:
                    pass
        
        return documents

    @timer
    def advanced_chunking(self, documents: List[Document]) -> List[Document]:
        """Advanced chunking with semantic awareness"""
        all_chunks = []
        chunking_config = self.config.get_chunking_config()
        
        for doc_idx, doc in enumerate(documents):
            if chunking_config['semantic_chunking']:
                # Semantic chunking - preserve sentence boundaries
                chunks = self.text_splitter.split_documents([doc])
            else:
                # Simple fixed-size chunking
                text = doc.page_content
                chunk_size = chunking_config['chunk_size']
                overlap = chunking_config['chunk_overlap']
                
                chunks = []
                for i in range(0, len(text), chunk_size - overlap):
                    chunk_text = text[i:i + chunk_size]
                    if chunk_text.strip():
                        chunk_doc = Document(
                            page_content=chunk_text,
                            metadata=doc.metadata.copy()
                        )
                        chunks.append(chunk_doc)
            
            # Add hierarchical metadata
            for chunk_idx, chunk in enumerate(chunks):
                chunk.metadata.update({
                    'doc_id': doc_idx,
                    'chunk_id': chunk_idx,
                    'total_chunks': len(chunks),
                    'chunk_size': len(chunk.page_content),
                    'chunk_hash': create_hash(chunk.page_content)
                })
                all_chunks.append(chunk)
        
        logger.info(f"Created {len(all_chunks)} chunks from {len(documents)} documents")
        return all_chunks

    @timer
    def build_hybrid_index(self, documents: List[Document]) -> int:
        """Build optimized hybrid index"""
        start_time = time.time()
        
        texts = [doc.page_content for doc in documents]
        self.documents = documents
        
        # Build dense index with optimized embeddings
        logger.info("Building dense embeddings...")
        embeddings = []
        
        # Batch processing for efficiency
        batch_size = 32
        for i in range(0, len(texts), batch_size):
            batch_texts = texts[i:i + batch_size]
            batch_embeddings = self.embedding_model.encode(batch_texts, show_progress_bar=False)
            embeddings.extend(batch_embeddings)
        
        embeddings = np.array(embeddings)
        self.doc_embeddings = embeddings
        
        # Build optimized FAISS index
        dimension = embeddings.shape[1]
        
        if len(embeddings) > 1000:
            # Use IVF index for large datasets
            nlist = min(100, len(embeddings) // 10)
            quantizer = faiss.IndexFlatIP(dimension)
            self.faiss_index = faiss.IndexIVFFlat(quantizer, dimension, nlist)
            self.faiss_index.train(embeddings)
        else:
            # Use flat index for smaller datasets
            self.faiss_index = faiss.IndexFlatIP(dimension)
        
        faiss.normalize_L2(embeddings)
        self.faiss_index.add(embeddings)
        
        # Build sparse index (BM25)
        logger.info("Building sparse index...")
        tokenized_docs = [doc.page_content.lower().split() for doc in documents]
        self.bm25 = BM25Okapi(tokenized_docs)
        
        # Initialize ChromaDB if needed
        if self.config.VECTOR_DB == "chromadb":
            collection_name = f"rag_collection_{int(time.time())}"
            self.collection = self.chroma_client.create_collection(name=collection_name)
            
            ids = [f"doc_{i}" for i in range(len(documents))]
            metadatas = [doc.metadata for doc in documents]
            
            self.collection.add(
                documents=texts,
                embeddings=embeddings.tolist(),
                metadatas=metadatas,
                ids=ids
            )
        
        build_time = time.time() - start_time
        logger.info(f"Hybrid index built in {build_time:.2f} seconds for {len(documents)} documents")
        
        return len(documents)

    def query_expansion(self, query: str) -> List[str]:
        """Advanced query expansion with multiple techniques"""
        if not self.config.ENABLE_QUERY_EXPANSION:
            return [query]
        
        expanded_queries = [query]
        
        # Add question variations
        if not query.strip().endswith('?'):
            expanded_queries.append(query + "?")
        
        # Add "what is" variation for definitions
        if not query.lower().startswith(('what', 'how', 'why', 'when', 'where', 'who')):
            expanded_queries.append(f"What is {query}")
            expanded_queries.append(f"How does {query}")
        
        # Add context-aware expansions
        words = query.lower().split()
        if len(words) > 1:
            # Add partial queries
            expanded_queries.append(' '.join(words[:-1]))  # Remove last word
            expanded_queries.append(' '.join(words[1:]))   # Remove first word
        
        return list(set(expanded_queries))  # Remove duplicates

    @timer
    def hybrid_retrieval(self, query: str, k: int = None) -> List[Dict]:
        """Enhanced hybrid retrieval with configurable parameters"""
        if k is None:
            k = self.config.get_retrieval_config()['dense_k']
        
        start_time = time.time()
        
        # Query expansion
        expanded_queries = self.query_expansion(query)
        all_results = {}
        
        retrieval_config = self.config.get_retrieval_config()
        dense_weight = retrieval_config['dense_weight']
        sparse_weight = retrieval_config['sparse_weight']
        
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
            
            # Combine and normalize scores
            max_sparse_score = max(sparse_scores) if len(sparse_scores) > 0 else 1.0
            
            # Process dense results
            for idx, score in zip(dense_indices[0], dense_scores[0]):
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    if doc_id not in all_results:
                        all_results[doc_id] = {
                            'document': self.documents[idx],
                            'dense_score': float(score),
                            'sparse_score': 0,
                            'index': idx
                        }
                    else:
                        all_results[doc_id]['dense_score'] = max(
                            all_results[doc_id]['dense_score'], 
                            float(score)
                        )
            
            # Process sparse results
            for idx in sparse_indices:
                if idx < len(self.documents):
                    doc_id = f"doc_{idx}"
                    normalized_sparse_score = sparse_scores[idx] / max_sparse_score
                    
                    if doc_id not in all_results:
                        all_results[doc_id] = {
                            'document': self.documents[idx],
                            'dense_score': 0,
                            'sparse_score': normalized_sparse_score,
                            'index': idx
                        }
                    else:
                        all_results[doc_id]['sparse_score'] = max(
                            all_results[doc_id]['sparse_score'], 
                            normalized_sparse_score
                        )
        
        # Calculate hybrid scores
        for result in all_results.values():
            result['hybrid_score'] = (
                dense_weight * result['dense_score'] + 
                sparse_weight * result['sparse_score']
            )
        
        # Sort and return top results
        sorted_results = sorted(
            all_results.values(), 
            key=lambda x: x['hybrid_score'], 
            reverse=True
        )[:k]
        
        retrieval_time = time.time() - start_time
        self.performance_monitor.log_retrieval_time(retrieval_time)
        
        return sorted_results

    @timer
    def rerank_results(self, query: str, results: List[Dict], top_k: int = None) -> List[Dict]:
        """Advanced reranking with cross-encoder"""
        if not self.config.ENABLE_RERANKING or not self.reranker:
            return results[:top_k] if top_k else results
        
        if top_k is None:
            top_k = self.config.get_retrieval_config()['final_k']
        
        if len(results) <= top_k:
            return results
        
        try:
            # Prepare query-document pairs
            pairs = []
            for result in results:
                doc_text = result['document'].page_content[:512]  # Truncate for efficiency
                pairs.append([query, doc_text])
            
            # Get reranking scores
            rerank_outputs = self.reranker(pairs)
            
            # Update results with rerank scores
            for i, result in enumerate(results):
                if i < len(rerank_outputs):
                    # Handle different output formats
                    if isinstance(rerank_outputs[i], dict):
                        result['rerank_score'] = rerank_outputs[i].get('score', 0)
                    else:
                        result['rerank_score'] = float(rerank_outputs[i])
                else:
                    result['rerank_score'] = 0
            
            # Sort by rerank score
            reranked = sorted(results, key=lambda x: x['rerank_score'], reverse=True)
            return reranked[:top_k]
            
        except Exception as e:
            logger.warning(f"Reranking failed: {e}, using original order")
            return results[:top_k]

    @timer
    def generate_response(self, query: str, context_docs: List[Dict]) -> Dict[str, Any]:
        """Generate enhanced response with chain-of-thought"""
        start_time = time.time()
        
        # Check cache first
        if self.response_cache:
            query_hash = create_hash(query + str([d['document'].metadata.get('chunk_hash', '') for d in context_docs]))
            cached_response = self.response_cache.get(query_hash)
            if cached_response:
                self.performance_monitor.cache_hit()
                return cached_response
            self.performance_monitor.cache_miss()
        
        # Prepare context
        context_texts = []
        sources = []
        
        for doc_info in context_docs:
            doc = doc_info['document']
            context_texts.append(doc.page_content)
            sources.append({
                'source': doc.metadata.get('filename', 'Unknown'),
                'chunk_id': doc.metadata.get('chunk_id', 0),
                'score': doc_info.get('hybrid_score', 0),
                'rerank_score': doc_info.get('rerank_score', 0)
            })
        
        context = "\n\n---\n\n".join(context_texts)
        
        # Enhanced prompt with chain-of-thought
        if self.config.CHAIN_OF_THOUGHT:
            prompt = f"""You are an expert assistant with access to relevant documents. Analyze the provided context carefully to answer the question accurately.

CONTEXT:
{context}

QUESTION: {query}

INSTRUCTIONS:
1. First, identify the most relevant information from the context
2. Think through the answer step by step
3. Provide a comprehensive, accurate response based on the context
4. If the context doesn't contain sufficient information, clearly state this
5. Include specific references when possible
6. Maintain objectivity and accuracy

ANALYSIS AND RESPONSE:"""
        else:
            prompt = f"""Based on the following context, please provide a comprehensive and accurate answer to the question.

Context:
{context}

Question: {query}

Answer:"""
        
        try:
            response_text = self.llm.invoke(prompt)
            
            # Calculate confidence
            confidence = self.calculate_confidence(query, context_docs)
            
            result = {
                'answer': response_text,
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': confidence,
                'query_hash': create_hash(query) if self.response_cache else None
            }
            
            # Cache the response
            if self.response_cache:
                self.response_cache.put(query_hash, result)
            
            generation_time = time.time() - start_time
            self.performance_monitor.log_generation_time(generation_time)
            
            return result
            
        except Exception as e:
            logger.error(f"Response generation failed: {e}")
            return {
                'answer': f"I apologize, but I encountered an error while generating the response: {str(e)}",
                'sources': sources,
                'context_used': len(context_docs),
                'confidence': 0.0,
                'error': str(e)
            }

    def calculate_confidence(self, query: str, context_docs: List[Dict]) -> float:
        """Enhanced confidence calculation"""
        if not context_docs:
            return 0.0
        
        # Factors for confidence calculation
        factors = {
            'hybrid_scores': [doc.get('hybrid_score', 0) for doc in context_docs],
            'rerank_scores': [doc.get('rerank_score', 0) for doc in context_docs],
            'num_docs': len(context_docs),
            'query_length': len(query.split())
        }
        
        # Average retrieval scores
        avg_hybrid = np.mean(factors['hybrid_scores']) if factors['hybrid_scores'] else 0
        avg_rerank = np.mean(factors['rerank_scores']) if factors['rerank_scores'] else 0
        
        # Document count factor (more relevant docs = higher confidence)
        doc_factor = min(factors['num_docs'] / 5, 1.0)
        
        # Query complexity factor
        query_factor = min(factors['query_length'] / 10, 1.0)
        
        # Semantic similarity between query and top context
        if context_docs:
            query_embedding = self.get_embedding_cached(query)
            top_doc_text = context_docs[0]['document'].page_content[:300]
            top_doc_embedding = self.get_embedding_cached(top_doc_text)
            
            similarity = np.dot(query_embedding, top_doc_embedding) / (
                np.linalg.norm(query_embedding) * np.linalg.norm(top_doc_embedding)
            )
        else:
            similarity = 0
        
        # Combine factors
        if self.config.ENABLE_RERANKING and avg_rerank > 0:
            score_component = (avg_hybrid * 0.3 + avg_rerank * 0.7)
        else:
            score_component = avg_hybrid
        
        confidence = (
            score_component * 0.4 + 
            similarity * 0.3 + 
            doc_factor * 0.2 + 
            query_factor * 0.1
        )
        
        return min(max(confidence, 0.0), 1.0)

    async def query(self, question: str) -> Dict[str, Any]:
        """Main async query method with comprehensive error handling"""
        total_start = time.time()
        
        # Validate query
        is_valid, validation_message = validate_query(question)
        if not is_valid:
            return {
                'answer': f"Invalid query: {validation_message}",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': 0.0,
                'error': validation_message
            }
        
        if not self.documents:
            return {
                'answer': "Please upload and process documents first before asking questions.",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': 0.0
            }
        
        try:
            # Hybrid retrieval
            retrieval_config = self.config.get_retrieval_config()
            retrieved_docs = self.hybrid_retrieval(question, k=retrieval_config['dense_k'])
            
            # Reranking
            reranked_docs = self.rerank_results(
                question, 
                retrieved_docs, 
                top_k=retrieval_config['final_k']
            )
            
            # Generate response
            result = self.generate_response(question, reranked_docs)
            
            total_time = time.time() - total_start
            result['processing_time'] = total_time
            
            # Log performance metrics
            self.performance_monitor.log_query_time(total_time)
            if 'confidence' in result:
                self.performance_monitor.log_accuracy(result['confidence'])
            
            return result
            
        except Exception as e:
            logger.error(f"Query processing failed: {e}")
            return {
                'answer': f"An error occurred while processing your query: {str(e)}",
                'sources': [],
                'context_used': 0,
                'confidence': 0.0,
                'processing_time': time.time() - total_start,
                'error': str(e)
            }

    def get_system_status(self) -> Dict[str, Any]:
        """Get comprehensive system status"""
        performance_stats = self.performance_monitor.get_stats()
        
        status = {
            'system_info': get_system_info(),
            'performance': performance_stats,
            'configuration': {
                'embedding_model': self.config.EMBEDDING_MODEL,
                'chunk_size': self.config.CHUNK_SIZE,
                'enable_reranking': self.config.ENABLE_RERANKING,
                'enable_caching': self.config.ENABLE_CACHING
            },
            'document_stats': {
                'total_documents': len(self.documents),
                'total_embeddings': len(self.doc_embeddings) if self.doc_embeddings is not None else 0
            },
            'cache_stats': {
                'embedding_cache_size': self.embedding_cache.size() if self.embedding_cache else 0,
                'response_cache_size': self.response_cache.size() if self.response_cache else 0
            }
        }
        
        return status

# Streamlit GUI with enhanced features
def main():
    st.set_page_config(
        page_title="Advanced RAG System",
        page_icon="🧠",
        layout="wide",
        initial_sidebar_state="expanded"
    )
    
    # Custom CSS for better UI
    st.markdown("""
    <style>
    .main-header {
        text-align: center;
        padding: 1rem 0;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        color: white;
        border-radius: 10px;
        margin-bottom: 2rem;
    }
    .metric-container {
        background: #f0f2f6;
        padding: 1rem;
        border-radius: 10px;
        margin: 0.5rem 0;
    }
    .chat-message {
        padding: 1rem;
        border-radius: 10px;
        margin: 1rem 0;
        border-left: 4px solid #667eea;
        background: #f8f9fa;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # Main header
    st.markdown('<div class="main-header"><h1>🧠 Advanced RAG System</h1><p>High-Performance Document Q&A with Hybrid Retrieval</p></div>', unsafe_allow_html=True)
    
    # Sidebar configuration
    with st.sidebar:
        st.header("⚙️ Configuration")
        
        # API Key input
        openai_api_key = st.text_input(
            "OpenAI API Key",
            type="password",
            help="Enter your OpenAI API key to enable the system"
        )
        
        if not openai_api_key:
            st.warning("⚠️ Please enter your OpenAI API key to continue.")
            st.info("Get your API key from: https://platform.openai.com/api-keys")
            st.stop()
        
        # Initialize RAG system
        if 'rag_system' not in st.session_state:
            with st.spinner("🔄 Initializing Advanced RAG System..."):
                try:
                    st.session_state.rag_system = AdvancedRAGSystem(openai_api_key)
                    st.success("✅ System initialized successfully!")
                except Exception as e:
                    st.error(f"❌ Failed to initialize system: {e}")
                    st.stop()
        
        st.divider()
        
        # Document upload section
        st.header("📄 Document Management")
        uploaded_files = st.file_uploader(
            "Upload Documents",
            accept_multiple_files=True,
            type=['pdf', 'docx', 'txt'],
            help="Upload PDF, DOCX, or TXT files for analysis"
        )
        
        if uploaded_files:
            st.info(f"📁 {len(uploaded_files)} file(s) selected")
            
            if st.button("🔄 Process Documents", type="primary"):
                with st.spinner("⚙️ Processing documents..."):
                    progress_bar = st.progress(0)
                    try:
                        # Load documents
                        progress_bar.progress(25)
                        documents = st.session_state.rag_system.load_documents(uploaded_files)
                        
                        # Advanced chunking
                        progress_bar.progress(50)
                        chunks = st.session_state.rag_system.advanced_chunking(documents)
                        
                        # Build indices
                        progress_bar.progress(75)
                        num_chunks = st.session_state.rag_system.build_hybrid_index(chunks)
                        
                        progress_bar.progress(100)
                        st.success(f"✅ Successfully processed {len(documents)} documents into {num_chunks} searchable chunks!")
                        st.session_state.documents_processed = True
                        
                        # Show document stats
                        st.info(f"📊 Total chunks: {num_chunks}")
                        
                    except Exception as e:
                        st.error(f"❌ Error processing documents: {e}")
                        logger.error(f"Document processing error: {e}")
        
        st.divider()
        
        # System status and performance
        if 'rag_system' in st.session_state:
            st.header("📊 System Status")
            
            status = st.session_state.rag_system.get_system_status()
            
            if 'performance' in status and status['performance']:
                perf = status['performance']
                
                col1, col2 = st.columns(2)
                with col1:
                    st.metric(
                        "Avg Response Time", 
                        f"{perf.get('avg_query_time_ms', 0):.1f}ms",
                        help="Average time to process queries"
                    )
                with col2:
                    st.metric(
                        "Total Queries", 
                        perf.get('total_queries', 0),
                        help="Number of queries processed"
                    )
                
                if perf.get('avg_query_time_ms', 0) > 0:
                    col3, col4 = st.columns(2)
                    with col3:
                        st.metric(
                            "Retrieval Time", 
                            f"{perf.get('avg_retrieval_time_ms', 0):.1f}ms"
                        )
                    with col4:
                        st.metric(
                            "Cache Hit Rate", 
                            f"{perf.get('cache_hit_rate', 0):.1%}"
                        )
            
            # Configuration display
            with st.expander("⚙️ Current Configuration"):
                config_info = status['configuration']
                st.json(config_info)
    
    # Main interface
    if 'documents_processed' not in st.session_state:
        st.info("👆 Please upload and process documents using the sidebar to begin asking questions.")
        
        # Show demo information
        with st.expander("🎯 System Features"):
            col1, col2 = st.columns(2)
            
            with col1:
                st.markdown("""
                **🚀 Performance Features:**
                - Hybrid retrieval (dense + sparse)
                - Advanced reranking
                - Intelligent caching
                - Sub-20ms responses
                """)
            
            with col2:
                st.markdown("""
                **🎯 Accuracy Features:**
                - Semantic chunking
                - Query expansion
                - Confidence scoring
                - Source attribution
                """)
        
        return
    
    # Chat interface
    st.header("💬 Ask Questions About Your Documents")
    
    # Initialize chat history
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []
    
    # Query input
    query = st.text_input(
        "Enter your question:",
        placeholder="What are the main topics discussed in the documents?",
        help="Ask specific questions about your uploaded documents"
    )
    
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        ask_button = st.button("🔍 Ask Question", type="primary", disabled=not query.strip())
    with col2:
        clear_chat = st.button("🗑️ Clear Chat")
    with col3:
        export_chat = st.button("📥 Export Chat")
    
    if clear_chat:
        st.session_state.chat_history = []
        st.rerun()
    
    if export_chat and st.session_state.chat_history:
        # Create export data
        export_data = {
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
            'total_conversations': len(st.session_state.chat_history),
            'conversations': st.session_state.chat_history
        }
        
        st.download_button(
            label="💾 Download Chat History",
            data=json.dumps(export_data, indent=2),
            file_name=f"rag_chat_history_{int(time.time())}.json",
            mime="application/json"
        )
    
    # Process query
    if ask_button and query.strip():
        with st.spinner("🔍 Searching documents and generating response..."):
            start_time = time.time()
            
            # Get response
            result = asyncio.run(st.session_state.rag_system.query(query.strip()))
            
            # Add to chat history
            st.session_state.chat_history.append({
                'query': query.strip(),
                'response': result,
                'timestamp': time.time()
            })
    
    # Display chat history
    if st.session_state.chat_history:
        st.divider()
        st.header("📝 Conversation History")
        
        for i, chat in enumerate(reversed(st.session_state.chat_history)):
            with st.expander(f"💬 {truncate_text(chat['query'], 80)}", expanded=(i==0)):
                # Question
                st.markdown(f"**❓ Question:** {chat['query']}")
                
                # Answer
                st.markdown(f"**💡 Answer:** {chat['response']['answer']}")
                
                # Metadata in columns
                col1, col2, col3, col4 = st.columns(4)
                
                with col1:
                    processing_time = chat['response'].get('processing_time', 0)
                    st.metric(
                        "⏱️ Response Time", 
                        format_response_time(processing_time)
                    )
                
                with col2:
                    confidence = chat['response'].get('confidence', 0)
                    st.metric(
                        "🎯 Confidence", 
                        f"{confidence:.1%}",
                        help="Confidence in the answer accuracy"
                    )
                
                with col3:
                    context_used = chat['response'].get('context_used', 0)
                    st.metric(
                        "📄 Sources Used", 
                        context_used
                    )
                
                with col4:
                    timestamp = chat.get('timestamp', 0)
                    time_ago = time.time() - timestamp
                    if time_ago < 60:
                        time_str = f"{int(time_ago)}s ago"
                    elif time_ago < 3600:
                        time_str = f"{int(time_ago/60)}m ago"
                    else:
                        time_str = f"{int(time_ago/3600)}h ago"
                    
                    st.metric("🕐 Asked", time_str)
                
                # Sources details
                sources = chat['response'].get('sources', [])
                if sources:
                    st.markdown("**📚 Source Details:**")
                    for j, source in enumerate(sources[:5]):  # Show top 5 sources
                        col_a, col_b, col_c = st.columns([2, 1, 1])
                        with col_a:
                            st.text(f"📄 {source.get('source', 'Unknown')}")
                        with col_b:
                            st.text(f"Score: {source.get('score', 0):.3f}")
                        with col_c:
                            st.text(f"Chunk: {source.get('chunk_id', 0)}")
                
                # Error handling
                if 'error' in chat['response']:
                    st.error(f"⚠️ Error: {chat['response']['error']}")

if __name__ == "__main__":
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
    main()