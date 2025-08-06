import os
import subprocess
import sys
import json
from pathlib import Path

def check_requirements():
    """Check if all required packages are installed"""
    required_packages = [
        'streamlit', 'torch', 'transformers', 'sentence_transformers',
        'faiss', 'langchain', 'numpy', 'pandas', 'sklearn'
    ]
    
    missing_packages = []
    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
        except ImportError:
            missing_packages.append(package)
    
    return missing_packages

def install_requirements():
    """Install required packages"""
    print("Installing required packages...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])

def create_config():
    """Create default configuration file"""
    config = {
        "embedding_model": "all-MiniLM-L6-v2",
        "llm_model": "microsoft/DialoGPT-medium",
        "chunk_size": 800,
        "chunk_overlap": 200,
        "retrieval_top_k": 15,
        "rerank_top_k": 8,
        "dense_weight": 0.6,
        "sparse_weight": 0.4,
        "max_response_length": 1024,
        "temperature": 0.3,
        "cache_size": 1000,
        "batch_size": 10,
        "cleanup_frequency": 10
    }
    
    with open("rag_config.json", "w") as f:
        json.dump(config, f, indent=2)
    
    print("Created default configuration file: rag_config.json")

def setup_directories():
    """Create necessary directories"""
    directories = ["data", "cache", "logs"]
    for directory in directories:
        Path(directory).mkdir(exist_ok=True)
    print("Created necessary directories")

def run_streamlit():
    """Run the Streamlit application"""
    print("Starting Enhanced RAG System...")
    subprocess.run([sys.executable, "-m", "streamlit", "run", "main.py"])

def main():
    """Main deployment function"""
    print("Enhanced RAG System Deployment")
    print("=" * 40)
    
    # Check Python version
    if sys.version_info < (3, 8):
        print("Error: Python 3.8 or higher is required")
        sys.exit(1)
    
    # Check requirements
    missing = check_requirements()
    if missing:
        print(f"Missing packages: {missing}")
        response = input("Install missing packages? (y/n): ")
        if response.lower() == 'y':
            install_requirements()
        else:
            print("Please install required packages manually")
            sys.exit(1)
    
    # Setup
    setup_directories()
    
    # Create config if it doesn't exist
    if not os.path.exists("rag_config.json"):
        create_config()
    
    print("\nSetup complete!")
    print("You can now run the application with:")
    print("streamlit run main.py")
    
    # Ask if user wants to run immediately
    response = input("\nRun the application now? (y/n): ")
    if response.lower() == 'y':
        run_streamlit()

if __name__ == "__main__":
    main()
