@echo off
chcp 65001 >nul
echo ==========================================
echo    Voice Dictation - Установка
echo ==========================================
echo.

:: Проверка Python
echo [1/4] Проверка Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python не найден. Установите Python 3.9+ с python.org
    pause
    exit /b 1
)
echo ✅ Python найден

:: Создание виртуального окружения
echo [2/4] Создание виртуального окружения...
if not exist .venv (
    python -m venv .venv
    echo ✅ Виртуальное окружение создано
) else (
    echo ℹ️ Виртуальное окружение уже существует
)

:: Активация и установка зависимостей
echo [3/4] Установка зависимостей...
call .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
    echo ❌ Ошибка установки зависимостей
    pause
    exit /b 1
)
echo ✅ Зависимости установлены

:: Установка PyAudio (особая для Windows)
echo [4/4] Проверка PyAudio...
python -c "import pyaudio" >nul 2>&1
if errorlevel 1 (
    echo ⚠️ PyAudio не установлен. Установка...
    pip install pipwin
    pipwin install pyaudio
)
echo ✅ PyAudio готов

echo.
echo ==========================================
echo    ✅ Установка завершена!
echo ==========================================
echo.
echo Запуск приложения...
echo.
python main.py
pause
