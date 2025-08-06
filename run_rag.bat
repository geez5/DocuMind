@echo off
title Advanced RAG System
echo ============================================
echo    Advanced RAG System Starting...
echo ============================================
echo.
echo Opening browser at: http://localhost:8501
echo Press Ctrl+C to stop the server
echo.
cd /d "C:\Users\SHARM\bajajRAG"
"C:\Users\SHARM\bajajRAG\rag_env\Scripts\python.exe" -m streamlit run app.py --server.port 8501 --server.address localhost --server.headless false
echo.
echo Server stopped.
pause
