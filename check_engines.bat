@echo off
chcp 65001 >nul
title ScamShield AI - OCR and QR engine check
set "VENV="
if exist "venv\Scripts\activate.bat" set "VENV=venv"
if not defined VENV if exist "..\venv\Scripts\activate.bat" set "VENV=..\venv"
if not defined VENV (echo Please run setup.bat first. & pause & exit /b 1)
call "%VENV%\Scripts\activate.bat"
python check_engines.py
pause
