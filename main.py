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