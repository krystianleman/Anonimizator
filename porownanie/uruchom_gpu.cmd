@echo off
rem Jak uruchom.cmd, ale venv_gpu (onnxruntime-gpu + CUDA; reszta pakietow z venv przez baza.pth)
rem build (buduj.cmd) zostawia prawdziwy profil: PyInstaller szuka w nim Pythona ze Sklepu
if not defined BEZ_DOM set "USERPROFILE=%~dp0dom"
set "HF_HOME=%~dp0hf"
set "PIP_CACHE_DIR=%~dp0pip_cache"
set "TEMP=%~dp0tmp"
set "TMP=%~dp0tmp"
set HF_HUB_OFFLINE=1
set TRANSFORMERS_OFFLINE=1
set PYTHONUTF8=1
set PYTHONDONTWRITEBYTECODE=1
if not exist "%~dp0tmp" mkdir "%~dp0tmp"
"%~dp0venv_gpu\Scripts\python.exe" %*
