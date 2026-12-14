@echo off
chcp 65001 >nul
echo ==========================================
echo    Voice Dictation - Установка
echo ==========================================
echo.

setlocal enabledelayedexpansion

:: Проверка Python
echo [1/6] Проверка Python...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python не найден. Установите Python 3.10 или новее.
    echo    Скачать: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo ✓ Python установлен

:: Проверка .NET Framework (для pythonnet)
echo [2/6] Проверка .NET Framework...
if exist "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\clr.dll" (
    echo ✓ .NET Framework 4.x найден
) else (
    echo ⚠ Внимание: .NET Framework может отсутствовать
    echo   Для работы приложения требуется .NET Framework 4.6.1 или новее
    echo   Скачать: https://dotnet.microsoft.com/download/dotnet-framework
)

:: Проверка Microsoft Edge WebView2
echo [3/6] Проверка Microsoft Edge WebView2...
set WEBVIEW2_FOUND=0
if exist "C:\Program Files (x86)\Microsoft\EdgeCore\*\EBWebView\x64\EmbeddedBrowserWebView.dll" set WEBVIEW2_FOUND=1
if exist "C:\Program Files\Microsoft\Edge\Application\*\EBWebView\x64\EmbeddedBrowserWebView.dll" set WEBVIEW2_FOUND=1
if exist "C:\Program Files (x86)\Microsoft\EdgeWebView\Application\*\EBWebView\x64\EmbeddedBrowserWebView.dll" set WEBVIEW2_FOUND=1

if !WEBVIEW2_FOUND!==1 (
    echo ✓ Edge WebView2 Runtime найден
) else (
    echo ⚠ Edge WebView2 Runtime может отсутствовать
    echo   Скачать: https://developer.microsoft.com/en-us/microsoft-edge/webview2/
    echo   Приложение может работать без WebView2 в ограниченном режиме
)

:: Создание виртуального окружения
echo [4/6] Создание виртуального окружения...
if not exist .venv (
    python -m venv .venv
    if errorlevel 1 (
        echo ❌ Не удалось создать виртуальное окружение
        pause
        exit /b 1
    )
    echo ✓ Виртуальное окружение создано
) else (
    echo ✓ Виртуальное окружение уже существует
)

:: Активация и установка зависимостей
echo [5/6] Установка зависимостей...
call .venv\Scripts\activate
if errorlevel 1 (
    echo ❌ Не удалось активировать виртуальное окружение
    pause
    exit /b 1
)

:: Обновление pip
python -m pip install --upgrade pip

:: Установка зависимостей
pip install -r requirements.txt
if errorlevel 1 (
    echo ❌ Ошибка установки зависимостей
    pause
    exit /b 1
)
echo ✓ Зависимости установлены

:: Проверка установленных пакетов
echo [6/6] Проверка установленных пакетов...
python -c "import webview; print('✓ webview установлен')" 2>nul || echo ⚠ webview не найден
python -c "import pynput; print('✓ pynput установлен')" 2>nul || echo ⚠ pynput не найден
python -c "import pyaudio; print('✓ pyaudio установлен')" 2>nul || echo ⚠ pyaudio не найден
python -c "import faster_whisper; print('✓ faster_whisper установлен')" 2>nul || echo ⚠ faster_whisper не найден
python -c "import pystray; print('✓ pystray установлен')" 2>nul || echo ⚠ pystray не найден

echo.
echo ==========================================
echo    ✅ Установка завершена!
echo ==========================================
echo.
echo Дальнейшие шаги:
echo 1. Запустите build.bat для сборки приложения
echo 2. Используйте VoiceDictation.exe для запуска
echo.
echo Важно: При первом запуске приложение скачает
echo модель Whisper (около 74 МБ для base).
echo.
pause
