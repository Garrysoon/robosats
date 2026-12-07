# Полное руководство по развертыванию, запуску и эксплуатации Координатора RoboSats

Данный документ представляет собой пошаговую производственную инструкцию для операторов и администраторов координатора P2P-биржи RoboSats с поддержкой автоматического арбитража, верификации банковских чеков (DKIM / PDF), ончейн Taproot эскроу (2-of-3) и протокола наличных сделок F2F.

---

## Содержание
0. [⚡ Экспресс-установка в 1 команду (Quickstart)](#0-экспресс-установка-в-1-команду-quickstart)
1. [Архитектура и системные требования](#1-архитектура-и-системные-требования)
2. [Пошаговое развертывание в Docker](#2-пошаговое-развертывание-в-docker)
3. [Конфигурация переменных окружения (.env)](#3-конфигурация-переменных-окружения-env)
4. [Инициализация LND-кошелька и прав доступа](#4-инициализация-lnd-кошелька-и-прав-доступа)
5. [Настройка почтового ящика для чеков (IMAP + DKIM)](#5-настройка-почтового-ящика-для-чеков-imap--dkim)
6. [Запуск фоновых демонов автоматизации](#6-запуск-фоновых-демонов-автоматизации)
7. [Регламент разрешения споров в Dispute Cockpit](#7-регламент-разрешения-споров-в-dispute-cockpit)
8. [Устранение неполадок (Troubleshooting)](#8-устранение-неполадок-troubleshooting)
9. [Безопасность API, Харденинг Nginx и Nostr-реле (v0.9.20+)](#9-безопасность-api-харденинг-nginx-и-nostr-реле-v0920)

---

## 0. ⚡ Экспресс-установка в 1 команду (Quickstart)

Для максимального ускорения развертывания координатора разработаны автоматические мастера установки:

### Вариант А: Запуск через единый Python-мастер (Кроссплатформенный)
```bash
# Автоматическая интерактивная установка со всеми проверками:
python setup_coordinator.py

# Или быстрый запуск в 1 команду со всеми настройками по умолчанию:
python setup_coordinator.py --quick
```

Мастер самостоятельно:
- Генерирует криптографические ключи `SECRET_KEY` и `FERNET_PREIMAGE_KEY`.
- Создает файл конфигурации `.env`.
- Накатывает миграции базы данных.
- Компилирует каталог русской локализации (`django.mo`).
- Создает суперпользователя `admin` и выводит готовую ссылку в панель.

### Вариант Б: Запуск в 1 клик на Windows
Просто дважды кликните по файлу **`install.bat`** (или запустите `.\install.bat`). Без параметров он **автоматически** установит зависимости, создаст `.env`, накатит миграции, скомпилирует переводы, запустит сервер и откроет браузер с панелью управления (`http://127.0.0.1:8000/coordinator/`).

Для ручной настройки под production (PostgreSQL, Tor, LND):
```cmd
install.bat --mode production
```

### Вариант В: Запуск в 1 команду на Linux / macOS
```bash
chmod +x install.sh
./install.sh
```
Без параметров скрипт сам создаст `venv`, установит зависимости, настроит базу и сразу запустит сервер (`--quick --start`). Для продакшен-настройки передайте флаг: `./install.sh --mode production`.

### Вариант Г: Быстрый запуск в Docker без ручных команд
```bash
docker compose -f docker-compose.quickstart.yml up -d
```
Контейнер самостоятельно выполнит миграции, скомпилирует переводы и создаст суперпользователя. Панель управления сразу доступна по адресу `http://localhost:8000/coordinator/`.

---

## 1. Архитектура и системные требования

### Стек сервисов координатора
- **Backend**: Python 3.12+ / Django 5+ / ASGI Daphne / Channels (WebSockets).
- **База данных**: PostgreSQL 15+ (транзакционный CAS-уровень, защита от race condition).
- **Очереди и кеш**: Redis 7+ (каналы чата, брокер Celery).
- **Сеть Lightning**: LND (v0.18+) или Core Lightning (CLN) с поддержкой Hold Invoices.
- **Приватность**: Tor v3 Onion Service для скрытого взаимодействия пиров.
- **Интерфейс оператора**: Django Unfold Ops Cockpit с русской локализацией и разделением ролей.

### Минимальные требования к серверу
- **ОС**: Ubuntu 22.04 / 24.04 LTS (или Debian 12).
- **CPU**: 4 ядра.
- **RAM**: 8 ГБ (минимум 16 ГБ при запуске полной ноды bitcoind на том же сервере).
- **Диск**: NVMe SSD от 200 ГБ (без учета полного блокчейна Bitcoin).

---

## 2. Пошаговое развертывание в Docker

### Шаг 1: Клонирование репозитория
```bash
git clone https://github.com/Garrysoon/robosats.git /opt/robosats
cd /opt/robosats
```

### Шаг 2: Создание конфигурации окружения
```bash
cp .env-sample .env
# Отредактируйте .env в соответствии с разделом 3
nano .env
```

### Шаг 3: Сборка и первый запуск контейнеров
```bash
docker-compose up -d
```

### Шаг 4: Применение миграций базы данных
```bash
docker exec -it django-dev python3 manage.py migrate
```

### Шаг 5: Компиляция каталога локализации
```bash
docker exec -it django-dev python3 compile_translations.py
```

### Шаг 6: Создание учетной записи главного администратора
```bash
docker exec -it django-dev python3 manage.py createsuperuser
```
> [!IMPORTANT]
> Имя пользователя суперпользователя ОБЯЗАНО совпадать со значением переменной `ESCROW_USERNAME` в файле `.env` (по умолчанию `admin`).

---

## 3. Конфигурация переменных окружения (.env)

Ключевые параметры координатора:

| Переменная | Описание | Рекомендуемое значение |
|---|---|---|
| `COORDINATOR_ALIAS` | Публичный псевдоним ноды | `MySovereignCoordinator` |
| `NETWORK` | Сеть Bitcoin | `mainnet` (или `testnet`) |
| `SECRET_KEY` | Криптографический ключ сессий Django | Случайная строка 64+ символов |
| `ESCROW_USERNAME` | Логин координатора для депонирования | `admin` |
| `LANGUAGE_CODE` | Язык панели по умолчанию | `ru` |
| `LNVENDOR` | Тип Lightning-ноды | `LND` |
| `LND_GRPC_HOST` | Хост gRPC ноды LND | `lnd:10009` |
| `LND_DIR` | Путь к директории LND | `/lnd` |
| `MACAROON_PATH` | Путь к макаруну | `data/chain/bitcoin/mainnet/admin.macaroon` |
| `MIN_TRADE` | Минимальный объем сделки (sats) | `20000` |
| `MAX_TRADE` | Максимальный объем сделки (sats) | `5000000` |
| `FEE` | Комиссия координатора | `0.002` (0.2%) |
| `DEFAULT_BOND_SIZE` | Размер страхового залога (%) | `3.0` |
| `FIAT_EXCHANGE_DURATION` | Окно оплаты покупателем (часы) | `24` |
| `REQUIRE_SIGNED_ACTIONS` | Обязательная PGP-подпись мутирующих запросов | `True` (`False` для Shadow Mode) |
| `MIN_SWAP_POINT` / `MAX_SWAP_POINT` | Пороги расчёта swap-комиссии (onchain_fraction) | `0.8` / `0.2` |
| `STRFRY_HOST` / `STRFRY_PORT` | Хост и порт Nostr-реле (`Strfry`) для NIP-17 | `127.0.0.1` / `7778` |
| `NOSTR_NSEC` | Приватный Nostr-ключ координатора (`nsec1...`) | Сгенерированный `nsec` (для Nostr) |
| `CSRF_TRUSTED_ORIGINS` | Доверенные домены панели | `https://coord.example.com,http://localhost:8000` |

---

## 4. Инициализация LND-кошелька и прав доступа

Координатор RoboSats не требует полного `admin.macaroon`. В целях безопасности рекомендуется создать ограниченный макарун:

```bash
docker exec -it lnd-dev lncli bakemacaroon \
  --save_to=/lnd/robosats.macaroon \
  uri:/verrpc.Versioner/GetVersion \
  uri:/lnrpc.Lightning/DecodePayReq \
  uri:/lnrpc.Lightning/GetInfo \
  uri:/lnrpc.Lightning/EstimateFee \
  uri:/lnrpc.Lightning/WalletBalance \
  uri:/lnrpc.Lightning/ChannelBalance \
  uri:/lnrpc.Lightning/SendCoins \
  uri:/invoicesrpc.Invoices/CancelInvoice \
  uri:/invoicesrpc.Invoices/SettleInvoice \
  uri:/invoicesrpc.Invoices/AddHoldInvoice \
  uri:/invoicesrpc.Invoices/LookupInvoiceV2 \
  uri:/routerrpc.Router/SendPaymentV2 \
  uri:/routerrpc.Router/TrackPaymentV2 \
  uri:/signrpc.Signer/SignMessage
```
Укажите созданный макарун в `.env`:
```env
MACAROON_PATH=robosats.macaroon
```

---

## 5. Настройка почтового ящика для чеков (IMAP + DKIM)

Трейдеры могут отправлять банковские выписки (Т-Банк, Сбербанк, Альфа, Райффайзен) прямо из мобильных приложений на ящик координатора.

### Пошаговая привязка ящика:
1. Зарегистрируйте рабочий почтовый ящик (например, на Яндекс 360: `receipts@mycoord.org`).
2. В настройках безопасности почтового сервиса создайте **Пароль приложения (App Password)** для IMAP.
3. Откройте панель администратора: **`http://localhost:8000/coordinator/`**.
4. Перейдите в **`🏦 БАНКОВСКИЕ ЧЕКИ И ФИНАНСЫ > Почтовые ящики IMAP`** и нажмите **`Добавить`**.
5. Заполните поля:
   - **Хост IMAP**: `imap.yandex.ru`
   - **Порт IMAP**: `993`
   - **Логин / Email**: `receipts@mycoord.org`
   - **Пароль / Токен приложения**: ваш сгенерированный App Password
   - **Использовать SSL/TLS**: `Включено (True)`
   - **Папка ящика**: `INBOX`
   - **Публичный email для чеков**: `receipts@mycoord.org` (отображается трейдерам)
   - **Активен**: `Включено`
6. В списке ящиков выберите созданную запись, в выпадающем списке «Действие» выберите **`🔌 Проверить IMAP-подключение`** и нажмите кнопку **`Выполнить`**.
7. Убедитесь в появлении зеленого сообщения об успешной аутентификации.

> [!NOTE]
> При проверке цифровой подписи библиотека `dkimpy` обращается к DNS за TXT-записью `_domainkey` банка. Сервер координатора должен иметь возможность отправлять стандартные DNS-запросы на порт 53.

---

## 6. Запуск фоновых демонов автоматизации

Для непрерывной автономной работы запустите два процесса:

### А. Демон опроса банковской почты (`watch_receipt_emails`)
Опрашивает почту каждые 60 секунд, извлекает чеки и PDF, валидирует DKIM и привязывает к сделке:
```bash
# Тестовый разовый прогон:
docker exec -it django-dev python3 manage.py watch_receipt_emails --once

# Непрерывный фоновый запуск:
docker exec -d django-dev python3 manage.py watch_receipt_emails --interval 60
```

### Б. Демон авто-разрешения споров (`auto_resolve_disputes`)
Каждые 5 минут проверяет SLA молчания (24 часа) и исполняет авто-резолв после 30 минут вето при валидном DKIM:
```bash
docker exec -d django-dev python3 manage.py auto_resolve_disputes --interval 300 --silence-hours 24 --dkim-veto-minutes 30
```

---

## 7. Регламент разрешения споров в Dispute Cockpit

При возникновении диспута откройте раздел **`🚨 АРБИТРАЖ И СПОРЫ > Споры и сделки`** и кликните на проблемный ордер. Вверху отобразится **Пульт арбитража (Dispute Cockpit)**:

1. **Если статус `✓ БАНКОВСКИЙ ЧЕК ВЕРИФИЦИРОВАН (DKIM PASS)`**:
   - Система подтвердила, что письмо отправлено серверами банка, сумма и код `ROBO-<id>` в точности совпадают.
   - Окно вето составляет 30 минут. Если продавец молчит или не предоставил доказательств отзыва платежа — примените действие в 1 клик: **`⚡ Применить рекомендуемый вердикт арбитража`** (сделка признается успешной, сатоши выплачиваются покупателю).
2. **Если одна из сторон молчит более 24 часов (SLA Silence Timeout)**:
   - ИИ-движок выставляет вердикт `MAKER WINS` или `TAKER WINS` со 100% уверенностью.
   - Нажмите действие в 1 клик для начисления компенсации активной стороне.
3. **Если спор сложный (нет чека, обе стороны спорят)**:
   - Проверьте окна заявлений сторон в пульте арбитража.
   - Запросите у покупателя отправку чека из приложения банка на официальный IMAP-ящик.
   - При взаимном согласии сторон или ошибке платежа выберите **`Разрешить спор: возврат всех залогов`** (`return_everything`).

---

## 8. Устранение неполадок (Troubleshooting)

### Ошибка: `Authentication failed` при проверке IMAP
- Убедитесь, что используется именно **Пароль приложения**, а не основной пароль от учетной записи.
- Для Яндекс Почты включите доступ по протоколу IMAP в настройках почтового клиента.

### Ошибка: `DKIM verification failed: body hash mismatch`
- Банковское письмо было переслано сторонним почтовым клиентом с изменением HTML-разметки или кодировки.
- Попросите покупателя воспользоваться кнопкой «Отправить квитанцию на email» непосредственно внутри приложения банка.

### Как перезапустить локальный веб-сервер и админку
```bash
python manage.py runserver 127.0.0.1:8000 --settings=robosats.settings_dev_lite
```
Вход в панель оператора: [http://127.0.0.1:8000/coordinator/](http://127.0.0.1:8000/coordinator/) (логин `admin`, пароль `admin12345`).

---

## 9. Безопасность API, Харденинг Nginx и Nostr-реле (v0.9.20+)

### А. PGP-подпись действий робота (`REQUIRE_SIGNED_ACTIONS`)
Начиная с `v0.9.20` (фикс `GHSA-22q8-9ghc-jg3h` / PR #2955) внедрена модель Zero-Trust:
- **Bearer-токен** даёт право только на чтение (`GET`).
- Все изменяющие запросы (`make`, `take`, `cancel`, `confirm`, `undo_confirm`, `dispute`, `submit_statement`, `rate_platform`, `pause`, `update_invoice`, `update_address`, `robot`, `stealth`, `review`) **требуют отсоединённой PGP-подписи** приватным ключом робота с привязкой к `short_alias` координатора и таймстампу (окно 300 секунд).
- Если вы обновляете действующий координатор и часть пользователей ещё сидит на устаревших клиентах, временно включите **Shadow Mode** в `.env`:
  ```env
  REQUIRE_SIGNED_ACTIONS=False
  ```
  В этом режиме неподписанные запросы будут пропускаться с предупреждением в логах, пока все клиенты не обновятся.

### Б. Харденинг Nginx и CSP-заголовки
В репозитории подготовлены готовые продакшен-конфиги обратного прокси:
- `deploy/nginx/security-headers.conf` — строгая политика `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`.
- `deploy/nginx/coordinator.conf` — rate-limiting (`/api/` — 30 req/s, `/coordinator/` — 5 req/s), проксирование WebSockets (`/ws/` и `/relay`), скрытие версии сервера (`server_tokens off`).

Подключение на Linux-сервере:
```bash
sudo cp deploy/nginx/security-headers.conf /etc/nginx/security-headers.conf
sudo cp deploy/nginx/coordinator.conf /etc/nginx/sites-available/robosats
sudo ln -sf /etc/nginx/sites-available/robosats /etc/nginx/sites-enabled/robosats
sudo nginx -t && sudo systemctl reload nginx
```

### В. Nostr-реле (`Strfry`) и NIP-17 зеркалирование чатов
Координатор умеет автоматически зеркалировать зашифрованные PGP-сообщения чата сделки в Nostr-реле в формате **NIP-17 Gift Wrap** (для совместимости с клиентами `Robosats-Experimental` и мобильными Nostr-клиентами):
1. Укажите в `.env`:
   ```env
   STRFRY_HOST=127.0.0.1
   STRFRY_PORT=7778
   NOSTR_NSEC=nsec1...
   ```
2. Убедитесь, что в Nginx открыт маршрут `/relay` на порт `7778` (уже настроено в `deploy/nginx/coordinator.conf`).
3. Эндпоинт `/api/info/` автоматически отдаст клиентам поле `nostr_relay`, а Celery-задача `nostr_send_chat_message_task` будет доставлять сообщения получателям с `nostr_pubkey`.
