@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === R10 Konu UP ===
echo Bagimliliklar kuruluyor...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo pip kurulumu basarisiz. Python PATH'te mi?
    pause
    exit /b 1
)

echo Uygulama baslatiliyor...
python main.py
if errorlevel 1 pause
