<<<<<<< HEAD
@echo off
echo Setting up Advanced RAG System...
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    pause
    exit /b 1
)

REM Create virtual environment with a different name to avoid conflicts
echo Creating virtual environment...
python -m venv rag_system_env

REM Activate virtual environment
echo Activating virtual environment...
call rag_system_env\Scripts\activate.bat

REM Upgrade pip
echo Upgrading pip...
python -m pip install --upgrade pip

REM Install required packages
echo Installing required packages...
pip install streamlit
pip install sentence-transformers
pip install faiss-cpu
pip install langchain
pip install langchain-community
pip install langchain-huggingface
pip install rank-bm25
pip install chromadb
pip install transformers
pip install torch
pip install scikit-learn
pip install pandas
pip install numpy
pip install PyPDF2
pip install python-docx
pip install accelerate

echo.
echo ✅ Setup complete!
echo.
echo To run the application:
echo 1. Activate the environment: rag_system_env\Scripts\activate.bat
echo 2. Run the app: streamlit run main.py
echo.
=======
@echo off
echo Setting up Advanced RAG System...
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    pause
    exit /b 1
)

REM Create virtual environment with a different name to avoid conflicts
echo Creating virtual environment...
python -m venv rag_system_env

REM Activate virtual environment
echo Activating virtual environment...
call rag_system_env\Scripts\activate.bat

REM Upgrade pip
echo Upgrading pip...
python -m pip install --upgrade pip

REM Install required packages
echo Installing required packages...
pip install streamlit
pip install sentence-transformers
pip install faiss-cpu
pip install langchain
pip install langchain-community
pip install langchain-huggingface
pip install rank-bm25
pip install chromadb
pip install transformers
pip install torch
pip install scikit-learn
pip install pandas
pip install numpy
pip install PyPDF2
pip install python-docx
pip install accelerate

echo.
echo ✅ Setup complete!
echo.
echo To run the application:
echo 1. Activate the environment: rag_system_env\Scripts\activate.bat
echo 2. Run the app: streamlit run main.py
echo.
>>>>>>> 62ba9190baddca12a53711db550b60667634d455
pause