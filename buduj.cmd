@echo off
rem Build .exe z obsluga karty NVIDIA (venv_gpu). Uzycie: buduj.cmd folder_wyjsciowy folder_roboczy
if "%~2"=="" (echo Uzycie: buduj.cmd folder_wyjsciowy folder_roboczy & exit /b 2)
cd /d "%~dp0"
set "BEZ_DOM=1"
set "CU=%~dp0porownanie\venv_gpu\Lib\site-packages\nvidia\cu13\bin\x86_64"
call porownanie\uruchom_gpu.cmd -m PyInstaller --noconfirm --clean --onedir --windowed --log-level WARN ^
 --name Anonimizator --distpath "%~1" --workpath "%~2\praca" --specpath "%~2" --paths "%~dp0." ^
 --collect-submodules anonimizator --hidden-import docx --hidden-import lxml.etree ^
 --collect-all pl_core_news_lg --collect-all spacy --collect-all spacy_legacy --collect-all spacy_loggers ^
 --collect-all thinc --collect-all srsly --collect-all polanon ^
 --collect-all pypdfium2 --collect-all pypdfium2_raw ^
 --add-data "%~dp0anonimizator\odczyt_skanow\surya\silnik_ocr.py;anonimizator\odczyt_skanow\surya" ^
 --add-data "%~dp0anonimizator\odczyt_skanow\windows\ocr.ps1;anonimizator\odczyt_skanow\windows" ^
 --copy-metadata pl_core_news_lg --hidden-import onnxruntime --hidden-import tokenizers ^
 --exclude-module torch --exclude-module transformers --exclude-module onnx --exclude-module openpyxl ^
 --exclude-module sympy --exclude-module networkx --exclude-module huggingface_hub ^
 --add-data "%~dp0modele\fastpdn_int8;modele\fastpdn_int8" ^
 --add-data "%~dp0modele\fastpdn_fp16;modele\fastpdn_fp16" ^
 --add-binary "%CU%\cudart64_13.dll;nvidia\cu13\bin\x86_64" ^
 --add-binary "%CU%\cublas64_13.dll;nvidia\cu13\bin\x86_64" ^
 --add-binary "%CU%\cublasLt64_13.dll;nvidia\cu13\bin\x86_64" ^
 --add-data "%CU%\..\..\..\..\nvidia_cublas-13.11.0.59.dist-info\licenses\LICENSE;nvidia" start.pyw
