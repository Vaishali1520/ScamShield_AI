@echo off
chcp 65001 >nul
title ScamShield AI
set "VENV="
if exist "venv\Scripts\activate.bat" set "VENV=venv"
if not defined VENV if exist "..\venv\Scripts\activate.bat" set "VENV=..\venv"
if not defined VENV (echo Please run setup.bat first. & pause & exit /b 1)
call "%VENV%\Scripts\activate.bat"
echo Starting ScamShield AI at http://127.0.0.1:5000  (press Ctrl+C to stop)
echo The AI models load in the background. The first run downloads them.
echo Screenshots use OCR (Tesseract / EasyOCR) and QR codes are decoded locally.
start "" http://127.0.0.1:5000
python app.py
pause
