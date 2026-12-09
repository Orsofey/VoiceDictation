@echo off
chcp 65001 >nul
echo ==========================================
echo    Voice Dictation - Сборка
echo ==========================================
echo.

:: Активация окружения
call .venv\Scripts\activate

:: Установка PyInstaller
echo [1/3] Установка PyInstaller...
pip install pyinstaller

:: Сборка
echo [2/3] Сборка EXE...
pyinstaller build.spec --clean

if errorlevel 1 (
    echo ❌ Ошибка сборки
    echo.
    echo Попробуйте ручную сборку:
    echo pyinstaller --onefile --windowed --name VoiceDictation main.py
    pause
    exit /b 1
)

echo [3/3] Копирование файлов...
if not exist dist\VoiceDictation mkdir dist\VoiceDictation
xcopy /E /I /Y dist\VoiceDictation.exe dist\VoiceDictation\ 2>nul

:: Копирование README
copy README.md dist\VoiceDictation\ 2>nul
copy LICENSE dist\VoiceDictation\ 2>nul

echo.
echo ==========================================
echo    ✅ Сборка завершена!
echo ==========================================
echo.
echo Файл: dist\VoiceDictation.exe
echo.
pause
