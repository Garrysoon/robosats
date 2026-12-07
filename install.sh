#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "======================================================================"
echo "  RoboSats Coordinator - Установка в 1 команду (Linux / macOS)"
echo "======================================================================"
echo ""

# Check python3
if ! command -v python3 &> /dev/null; then
    echo "[ERROR] python3 не найден! Установите Python 3.10+ (sudo apt install python3 python3-pip python3-venv)."
    exit 1
fi

# Check virtual environment or install dependencies
if [ ! -d "venv" ]; then
    echo "[*] Создание изолированного виртуального окружения (venv)..."
    python3 -m venv venv || true
fi

if [ -f "venv/bin/activate" ]; then
    source venv/bin/activate
fi

echo "[*] Проверка и установка зависимостей из requirements.txt..."
python3 -m pip install -q -r requirements.txt || echo "[WARNING] Пропуск pip install, продолжаем..."

if [ "$#" -eq 0 ]; then
    echo "[*] Запуск автоматической быстрой настройки и старт сервера (--quick --start)..."
    echo "    Для интерактивного режима запустите: ./install.sh --mode production"
    python3 setup_coordinator.py --quick --start
else
    echo "[*] Запуск мастера настройки с параметрами: $*"
    python3 setup_coordinator.py "$@"
fi
