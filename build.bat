@echo off
echo ========================================
echo   Voice Dictation - Сборка .exe
echo ========================================
echo.

REM Проверка Python
python --version >nul 2>&1
if errorlevel 1 (
    echo [ОШИБКА] Python не найден!
    pause
    exit /b 1
)

echo [OK] Python найден

REM Установка зависимостей
echo.
echo Установка зависимостей...
pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить зависимости
    pause
    exit /b 1
)

echo [OK] Зависимости установлены

REM Сборка
echo.
echo Сборка .exe...
pyinstaller VoiceDictation.spec --clean --noconfirm

if errorlevel 1 (
    echo [ОШИБКА] Сборка не удалась
    pause
    exit /b 1
)

echo.
echo ========================================
echo   Сборка завершена!
echo ========================================
echo.
echo Готовый .exe: dist\VoiceDictation.exe
echo.

REM Предложить запустить
set /p run="Запустить приложение? (y/n): "
if /i "%run%"=="y" (
    start dist\VoiceDictation.exe
)

pause
