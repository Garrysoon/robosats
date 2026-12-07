@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ======================================================================
echo   RoboSats Coordinator - Установка в 1 клик (Windows)
echo ======================================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python не найден! Установите Python 3.10+ с сайта https://python.org и добавьте его в PATH.
    pause
    exit /b 1
)

echo [*] Проверка и установка зависимостей...
python -m pip install -q -r requirements.txt
if %errorlevel% neq 0 (
    echo [WARNING] Некоторые зависимости не удалось установить автоматически. Продолжаем установку...
)

if "%~1"=="" (
    echo [*] Запуск автоматической быстрой настройки (--quick)...
    echo     Для ручного выбора параметров запустите: install.bat --mode production
    python setup_coordinator.py --quick
    if %errorlevel% equ 0 (
        echo.
        echo [*] Запускаем сервер и открываем панель управления...
        call start_coordinator.bat
    )
) else (
    echo [*] Запуск мастера настройки с параметрами: %*
    python setup_coordinator.py %*
)

echo.
pause
