@echo off
cd /d "%~dp0"
start "" http://localhost:8770
".venv\Scripts\python.exe" server.py
