# Фактическое развёртывание прототипа

## Границы конфигурации

Текущая конфигурация предназначена для показа на **одной локальной машине** с macOS или Linux. Это не production-развёртывание в интернете. Все три процесса — статический frontend, FastAPI и worker — должны работать на одном компьютере и использовать одну папку backend и одну конфигурацию `backend/.env`.

Публичного адреса, Docker/Compose, Nginx/reverse proxy, HTTPS, серверной аутентификации пользователей и внешнего управляемого хранилища в проекте нет. Не запускайте эту конфигурацию с доступом из публичной сети.

## Топология

```mermaid
flowchart LR
    Browser[Браузер пользователя]
    Web[Статическая сборка React<br/>127.0.0.1:5173]
    API[FastAPI + Uvicorn<br/>127.0.0.1:8000]
    Worker[Отдельный asyncio worker]
    DB[(SQLite<br/>backend/data/projects.sqlite3)]
    Files[(Файлы проектов<br/>backend/storage/projects/)]
    Panda[PhotoPanda API<br/>HTTPS]

    Browser -->|Открывает страницу| Web
    Browser -->|HTTP/JSON, multipart, PDF| API
    API -->|SQL| DB
    API -->|Чтение/запись assets| Files
    Worker -->|Атомарный claim, статус, lease| DB
    Worker -->|Фото и результаты| Files
    Worker -->|HTTPS multipart, генерация| Panda
```

Frontend обращается к API по адресу `http://localhost:8000`, заданному в `frontend/src/services/api.js`. FastAPI принимает браузерные запросы с `localhost:5173` и `127.0.0.1:5173` согласно CORS в `backend/app/main.py`. API и worker — отдельные процессы Python; worker не запускается автоматически вместе с API.

## Данные и конфигурация

- SQLite создаётся автоматически при старте API или worker. По умолчанию это `backend/data/projects.sqlite3`; значение `DATABASE_PATH` задаётся в `backend/.env`.
- Файлы проектов сохраняются отдельно от БД: по умолчанию в `backend/storage/projects/<project_id>/...`. Корневой путь задаёт `FILE_STORAGE_ROOT`. SQLite и файлы должны находиться на постоянном диске и быть доступны для записи обоим процессам.
- Секрет `PHOTOPANDA_API_KEY` читается backend из `backend/.env` и не передаётся браузеру. Там же задаются `PHOTOPANDA_MODEL_ID` и `PHOTOPANDA_RESOLUTION`.
- Worker использует те же `DATABASE_PATH` и `FILE_STORAGE_ROOT`, что API. Параметры очереди: `GENERATION_WORKER_CONCURRENCY` (по умолчанию 1), `GENERATION_MAX_ATTEMPTS` (3), `GENERATION_LEASE_SECONDS` (300).
- Модель rembg загружается локально при первом использовании и требует интернет-доступа. PhotoPanda — внешний платный сервис; без доступного API key и баланса генерация невозможна.

Образец переменных: [`backend/.env.example`](../../../backend/.env.example). Перед запуском создайте `backend/.env` и укажите секреты локально; не добавляйте `.env` в Git. БД, storage и резервные копии также не предназначены для коммита.

## Подготовка и запуск

Требования: Python 3.12, Node.js 20.19.x или 22.12+ и npm. Команды ниже выполняются из корня репозитория в трёх отдельных терминалах. Сначала подготовьте окружения:

```bash
cd backend
python3.12 -m venv .venv-bg
source .venv-bg/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
```

Задайте `PHOTOPANDA_API_KEY` в `backend/.env`. Затем во втором терминале соберите frontend:

```bash
cd frontend
npm ci
npm run build
```

Запустите backend:

```bash
cd backend
source .venv-bg/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

В отдельном терминале запустите worker:

```bash
cd backend
source .venv-bg/bin/activate
python -m app.worker
```

В третьем терминале раздайте готовую сборку:

```bash
cd frontend
python3.12 -m http.server 5173 --bind 127.0.0.1 --directory dist
```

Откройте http://localhost:5173. Для разработки вместо статической сборки можно запустить `npm run dev -- --host 127.0.0.1` в каталоге `frontend`; API CORS разрешает dev-origin `http://127.0.0.1:5173` и `http://localhost:5173`.

## Проверка

Проверьте доступность API и frontend:

```bash
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS -o /dev/null -w 'Frontend HTTP: %{http_code}\n' http://127.0.0.1:5173/
```

Ожидается ответ API `{"status":"ok"}` и `Frontend HTTP: 200`. В браузере должен открыться редактор со статусом «Сервер: подключён».

`/api/health` проверяет только HTTP-ответ FastAPI. Он не подтверждает, что worker запущен, PhotoPanda доступен или модель rembg скачана. Работа worker проверяется отдельным демонстрационным запросом генерации: API возвращает задачу со статусом очереди, worker обрабатывает её, а интерфейс показывает итог. Такой прогон обращается к реальному PhotoPanda и может списать средства. Если задача остаётся в очереди, проверьте терминал worker; если генерация завершилась ошибкой — ключ, баланс, сеть и файлы `assets/`.

Для остановки каждого сервиса нажмите `Ctrl+C` в соответствующем терминале. БД и файлы проектов остаются на диске.

## Ограничения

- Привязка API во frontend зафиксирована на `localhost:8000`; origin CORS ограничен двумя локальными адресами. При открытии с другого устройства `localhost` будет указывать на само устройство, а CORS запрос отклонит.
- Один worker по умолчанию обрабатывает одну генерацию за раз. Очередь использует SQLite и локальные файлы на одном хосте; несколько серверов с локальными БД/storage не образуют общую систему.
- Доставка задач имеет семантику at-least-once. После сбоя в промежутке между ответом PhotoPanda и сохранением результата внешний платный запрос может повториться.
- Для публичного production-развёртывания понадобятся отдельные настройки URL/CORS, HTTPS и защита доступа, менеджер процессов, мониторинг и резервное копирование; этот документ такие компоненты не предполагает.

Полные команды подготовки и демонстрации также приведены в [корневом README](../../../README.md#развёртывание-для-защиты), детали очереди — в разделе [«Очередь генерации»](../../../README.md#очередь-генерации). Связи контейнеров описаны в [`workspace.dsl`](workspace.dsl).

## Схема Structurizr

В [`workspace.dsl`](workspace.dsl) добавлено представление `3-deployment` для окружения `Local`. Откройте DSL в [Structurizr Playground](https://playground.structurizr.com/), загрузите файл и выберите **Deployment — локальный стенд защиты**. Там показаны отдельные frontend, API и worker, общий локальный узел данных и внешний PhotoPanda.