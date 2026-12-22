@echo off
rem Offline test suite (no Apify / Claude calls). Uses the app venv if present.
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% set PY=..\..\preread-auto\.venv\Scripts\python.exe
if not exist %PY% set PY=python
%PY% -m unittest discover -s tests -t . -v %*
