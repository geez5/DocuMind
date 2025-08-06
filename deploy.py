<<<<<<< HEAD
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
=======
#!/usr/bin/env python3
"""
Deployment script for Advanced RAG System
Handles environment setup, dependency installation, and system configuration
"""

import os
import sys
import subprocess
import platform
import shutil
from pathlib import Path
import argparse
import json

class RAGDeployer:
    def __init__(self):
        self.system = platform.system().lower()
        self.python_version = sys.version_info
        self.project_dir = Path(__file__).parent
        
    def check_python_version(self):
        """Check if Python version is compatible"""
        if self.python_version < (3, 8):
            print("❌ Python 3.8 or higher is required")
            print(f"   Current version: {sys.version}")
            return False
        print(f"✅ Python version: {sys.version}")
        return True
    
    def check_system_requirements(self):
        """Check system requirements"""
        print("\n🔍 Checking system requirements...")
        
        # Check Python version
        if not self.check_python_version():
            return False
        
        # Check available memory
        try:
            import psutil
            memory_gb = psutil.virtual_memory().total / (1024**3)
            if memory_gb < 4:
                print(f"⚠️  Warning: Low memory ({memory_gb:.1f}GB). Recommend 4GB+ for optimal performance")
            else:
                print(f"✅ Available memory: {memory_gb:.1f}GB")
        except ImportError:
            print("⚠️  Could not check memory requirements")
        
        # Check disk space
        try:
            disk_free = shutil.disk_usage(self.project_dir).free / (1024**3)
            if disk_free < 2:
                print(f"❌ Insufficient disk space ({disk_free:.1f}GB). Need at least 2GB")
                return False
            print(f"✅ Available disk space: {disk_free:.1f}GB")
        except:
            print("⚠️  Could not check disk space")
        
        return True
    
    def create_virtual_environment(self, env_name="rag_env"):
        """Create virtual environment"""
        print(f"\n🔧 Creating virtual environment: {env_name}")
        
        env_path = self.project_dir / env_name
        
        if env_path.exists():
            print(f"⚠️  Virtual environment {env_name} already exists")
            overwrite = input("Do you want to recreate it? (y/n): ").lower().strip()
            if overwrite == 'y':
                shutil.rmtree(env_path)
            else:
                print("✅ Using existing virtual environment")
                return str(env_path)
        
        try:
            subprocess.run([sys.executable, "-m", "venv", str(env_path)], check=True)
            print(f"✅ Virtual environment created: {env_path}")
            return str(env_path)
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to create virtual environment: {e}")
            return None
    
    def get_activation_command(self, env_path):
        """Get the command to activate virtual environment"""
        if self.system == "windows":
            return f"{env_path}\\Scripts\\activate.bat"
        else:
            return f"source {env_path}/bin/activate"
    
    def install_dependencies(self, env_path):
        """Install required dependencies"""
        print("\n📦 Installing dependencies...")
        
        # Get pip path
        if self.system == "windows":
            pip_path = Path(env_path) / "Scripts" / "pip.exe"
        else:
            pip_path = Path(env_path) / "bin" / "pip"
        
        requirements_file = self.project_dir / "requirements.txt"
        
        if not requirements_file.exists():
            print("❌ requirements.txt not found")
            return False
        
        try:
            # Upgrade pip first
            subprocess.run([str(pip_path), "install", "--upgrade", "pip"], check=True)
            
            # Install requirements
            subprocess.run([str(pip_path), "install", "-r", str(requirements_file)], check=True)
            print("✅ Dependencies installed successfully")
            return True
        except subprocess.CalledProcessError as e:
            print(f"❌ Failed to install dependencies: {e}")
            return False
    
    def setup_environment_variables(self):
        """Setup environment variables"""
        print("\n🔧 Setting up environment configuration...")
        
        env_file = self.project_dir / ".env"
        
        if not env_file.exists():
            print("Creating .env file for configuration...")
            
            # Get OpenAI API key
            api_key = input("Enter your OpenAI API key (optional, can be entered in app): ").strip()
            
            # Get environment preference
            print("\nChoose performance profile:")
            print("1. Development (balanced)")
            print("2. Production (optimized)")
            print("3. Speed (fastest response)")
            print("4. Accuracy (highest quality)")
            
            choice = input("Enter choice (1-4) [1]: ").strip() or "1"
            
            env_map = {
                "1": "development",
                "2": "production", 
                "3": "speed",
                "4": "accuracy"
            }
            
            env_type = env_map.get(choice, "development")
            
            # Write .env file
            with open(env_file, 'w') as f:
                if api_key:
                    f.write(f"OPENAI_API_KEY={api_key}\n")
                f.write(f"RAG_ENV={env_type}\n")
                f.write("LOG_LEVEL=INFO\n")
            
            print(f"✅ Environment configured for: {env_type}")
        else:
            print("✅ .env file already exists")
        
        return True
    
    def verify_installation(self, env_path):
        """Verify the installation"""
        print("\n🔍 Verifying installation...")
        
        # Get python path
        if self.system == "windows":
            python_path = Path(env_path) / "Scripts" / "python.exe"
        else:
            python_path = Path(env_path) / "bin" / "python"
        
        # Test imports
        test_script = """
import sys
try:
    import streamlit
    import langchain
    import sentence_transformers
    import faiss
    import chromadb
    print("✅ All core dependencies imported successfully")
    sys.exit(0)
except ImportError as e:
    print(f"❌ Import error: {e}")
    sys.exit(1)
"""
        
        try:
            result = subprocess.run(
                [str(python_path), "-c", test_script], 
                capture_output=True, 
                text=True,
                check=True
            )
            print(result.stdout)
            return True
        except subprocess.CalledProcessError as e:
            print(f"❌ Installation verification failed: {e.stderr}")
            return False
    
    def create_run_script(self, env_path):
        """Create convenience run script"""
        print("\n⚡ Creating run script...")
        
        if self.system == "windows":
            script_name = "run_rag.bat"
            python_path = f"{env_path}\\Scripts\\python.exe"
            script_content = f"""@echo off
echo Starting Advanced RAG System...
{python_path} -m streamlit run app.py --server.port 8501 --server.address localhost
pause
"""
        else:
            script_name = "run_rag.sh"
            python_path = f"{env_path}/bin/python"
            script_content = f"""#!/bin/bash
echo "Starting Advanced RAG System..."
{python_path} -m streamlit run app.py --server.port 8501 --server.address localhost
"""
        
        script_path = self.project_dir / script_name
        
        with open(script_path, 'w') as f:
            f.write(script_content)
        
        # Make executable on Unix systems
        if self.system != "windows":
            os.chmod(script_path, 0o755)
        
        print(f"✅ Run script created: {script_name}")
        return script_path
    
    def print_success_message(self, env_path, script_path):
        """Print success message with instructions"""
        activation_cmd = self.get_activation_command(env_path)
        
        print(f"\n🎉 Advanced RAG System deployed successfully!")
        print(f"{'='*60}")
        print(f"\n📂 Project directory: {self.project_dir}")
        print(f"🐍 Virtual environment: {env_path}")
        print(f"\n🚀 To start the system:")
        print(f"\nOption 1 - Use the run script:")
        if self.system == "windows":
            print(f"   double-click: {script_path.name}")
            print(f"   or run: {script_path.name}")
        else:
            print(f"   ./{script_path.name}")
        
        print(f"\nOption 2 - Manual activation:")
        print(f"   1. Activate environment: {activation_cmd}")
        print(f"   2. Run: streamlit run app.py")
        
        print(f"\n🌐 The application will open at: http://localhost:8501")
        
        print(f"\n📋 Next steps:")
        print(f"   1. Get your OpenAI API key from: https://platform.openai.com/api-keys")
        print(f"   2. Enter the API key in the application sidebar")
        print(f"   3. Upload documents and start asking questions!")
        
        print(f"\n💡 Tips:")
        print(f"   - Use PDF, DOCX, or TXT files for best results")
        print(f"   - Ask specific questions about your documents")
        print(f"   - Check the performance metrics in the sidebar")
        
        print(f"\n🔧 Configuration:")
        env_file = self.project_dir / ".env"
        if env_file.exists():
            print(f"   Edit {env_file} to change settings")
        
        print(f"\n{'='*60}")
    
    def deploy(self, env_name="rag_env"):
        """Main deployment function"""
        print("🚀 Advanced RAG System Deployment")
        print("=" * 50)
        
        # Check system requirements
        if not self.check_system_requirements():
            return False
        
        # Create virtual environment
        env_path = self.create_virtual_environment(env_name)
        if not env_path:
            return False
        
        # Install dependencies
        if not self.install_dependencies(env_path):
            return False
        
        # Setup environment
        if not self.setup_environment_variables():
            return False
        
        # Verify installation
        if not self.verify_installation(env_path):
            return False
        
        # Create run script
        script_path = self.create_run_script(env_path)
        
        # Print success message
        self.print_success_message(env_path, script_path)
        
        return True

def main():
    parser = argparse.ArgumentParser(description="Deploy Advanced RAG System")
    parser.add_argument(
        "--env-name", 
        default="rag_env",
        help="Name of virtual environment (default: rag_env)"
    )
    parser.add_argument(
        "--skip-checks",
        action="store_true",
        help="Skip system requirement checks"
    )
    
    args = parser.parse_args()
    
    deployer = RAGDeployer()
    
    try:
        success = deployer.deploy(args.env_name)
        if success:
            print("\n✅ Deployment completed successfully!")
            sys.exit(0)
        else:
            print("\n❌ Deployment failed!")
            sys.exit(1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Deployment interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error during deployment: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
