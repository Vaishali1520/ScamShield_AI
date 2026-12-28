@echo off
title ScamShield AI - Setup
echo Creating virtual environment...
py -3.11 -m venv venv 2>nul || python -m venv venv
if errorlevel 1 (echo Could not create venv. Is Python installed? & pause & exit /b 1)
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
echo Installing packages. PyTorch and EasyOCR are large (several hundred MB), so this can take several minutes...
pip install -r requirements.txt
if errorlevel 1 (echo Install failed. Check your internet connection. & pause & exit /b 1)
python init_db.py
echo.
echo Setup complete.
echo Next steps:
echo   1. Install Tesseract OCR for Windows with English + Hindi language data (see docs\TESSERACT_SETUP.md).
echo   2. Double-click check_models.bat  (downloads the two AI models once and tests them).
echo   3. Double-click check_engines.bat (tests Tesseract / EasyOCR / OpenCV / pyzbar on sample images).
echo   4. Double-click run.bat and open http://127.0.0.1:5000
pause
