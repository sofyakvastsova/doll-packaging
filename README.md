# Doll Packaging

Прототип веб-системы автоматизированного формирования персонализированной кукольной упаковки на основе пользовательских изображений.

## Описание

Это первый рабочий Prototype проекта для автоматического формирования упаковки. В текущем этапе реализованы:

- React frontend;
- базовый FastAPI backend;
- единый экран создания упаковки;
- загрузка изображения;
- выбор типа упаковки;
- выбор внешнего и внутреннего фона;
- ввод имени и описания;
- живой frontend-предпросмотр;
- проверка связи React ↔ FastAPI;
- сохранение гостевых проектов, настроек и metadata файлов в SQLite;
- приватное локальное project file storage;
- устойчивую очередь генерации изображений.

## Технологии

- React 19 + Vite
- FastAPI
- Uvicorn
- CSS Modules / обычный CSS

## Структура проекта

```text
.
├── README.md
├── assets/
├── backend/
│   ├── .venv/
│   ├── app/
│   │   ├── __init__.py
│   │   └── main.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   ├── package.json
│   ├── vite.config.js
│   └── index.html
├── generated/
├── templates/
└── .gitignore
```

## Развёртывание для защиты

Инструкция рассчитана на одну машину с macOS или Linux: backend, worker и браузер работают на одном компьютере. В командах ниже начальный каталог — корень репозитория `doll-packaging`. Держите все три процесса запущенными в отдельных терминалах.

### Требования

- Python 3.12 с поддержкой `venv`, Node.js 20.19.x или Node.js 22.12 и новее, а также npm. Сборка проверена на Node.js 25.
- Интернет для установки зависимостей, обращения к PhotoPanda и первой загрузки модели удаления фона `isnet-general-use` (около 180 МБ).
- Действующий `PHOTOPANDA_API_KEY` и достаточный баланс для генерации. Без ключа доступны интерфейс и остальные операции, но генерация не работает.
- Свободные локальные порты `8000` и `5173`, доступ на запись в `backend/data/` и `backend/storage/`.

### Подготовка

Установите зависимости backend и создайте конфигурацию, если её ещё нет:

```bash
cd backend
python3.12 -m venv .venv-bg
source .venv-bg/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
```

В `backend/.env` укажите `PHOTOPANDA_API_KEY`. Не добавляйте ключ в Git. Пути `DATABASE_PATH` и `FILE_STORAGE_ROOT` из примера задают SQLite и файловое хранилище; API и worker должны использовать один и тот же файл конфигурации и иметь доступ к этим путям. Миграции БД применяются при запуске API или worker.

В другом терминале из корня проекта установите зависимости и соберите интерфейс:

```bash
cd frontend
npm ci
npm run build
```

Для текста Monster High в PDF необходим шрифт Pirata One. Если файла `backend/assets/fonts/PirataOne-Regular.woff` нет в подготовленной копии проекта, после `npm ci` выполните из корня репозитория:

```bash
mkdir -p backend/assets/fonts
test -f backend/assets/fonts/PirataOne-Regular.woff || cp frontend/node_modules/@fontsource/pirata-one/files/pirata-one-latin-400-normal.woff backend/assets/fonts/PirataOne-Regular.woff
```

### Запуск

Запустите backend в первом терминале:

```bash
cd backend
source .venv-bg/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Запустите worker очереди во втором терминале:

```bash
cd backend
source .venv-bg/bin/activate
python -m app.worker
```

Раздайте собранный frontend в третьем терминале:

```bash
cd frontend
python3.12 -m http.server 5173 --bind 127.0.0.1 --directory dist
```

При запуске worker он начнёт обрабатывать ожидающие задачи. Для остановки каждого процесса нажмите `Ctrl+C` в его терминале.

### Проверка

Из ещё одного терминала проверьте ответы API и frontend:

```bash
curl -fsS http://localhost:8000/api/health
curl -fsS -o /dev/null -w 'Frontend HTTP: %{http_code}\n' http://localhost:5173/
```

Ожидаемые результаты: `{"status":"ok"}` и `Frontend HTTP: 200`. Откройте http://localhost:5173/: должен появиться редактор и статус «Сервер: подключён». Для проверки пользовательского сценария выберите стиль, загрузите фото и скачайте PDF; для Monster High перед экспортом удалите фон. При проверке генерации через «Создать по фото» должен отображаться статус очереди, затем результат. Это отправит реальный платный запрос в PhotoPanda.

`/api/health` подтверждает только ответ API, но не проверяет worker, подключение к PhotoPanda или загрузку модели. Если задача не выходит из очереди, проверьте терминал worker и общий путь `DATABASE_PATH`; при ошибке генерации проверьте ключ, баланс, интернет и наличие reference-файлов в `assets/`.

**Ограничения развёртывания:** это конфигурация для демонстрации на локальной машине, не готовая публичная production-среда. Frontend использует `http://localhost:8000`, а CORS разрешает только `localhost:5173` и `127.0.0.1:5173`; на другом устройстве `localhost` укажет на него самого. Перед публикацией в сети необходимо настроить адрес API и CORS, HTTPS, защиту и автоматический запуск процессов. БД, загруженные фото и резервные копии нужно хранить на постоянном защищённом диске.

## Запуск frontend

```bash
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

Frontend будет доступен по адресу:

- http://localhost:5173

## Запуск backend

Для удаления фона нужен Python 3.11–3.13 (проверен Python 3.12). Существующее окружение Python 3.14 можно сохранить отдельно:

```bash
cd backend
python3.12 -m venv .venv-bg
source .venv-bg/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Backend будет доступен по адресу:

- http://localhost:8000

Health endpoint:

- http://localhost:8000/api/health

## Проверка работоспособности

Проверить API можно через браузер или curl:

```bash
curl http://localhost:8000/api/health
```

Результат:

```json
{"status": "ok"}
```

## Проекты и локальное хранилище

SQLite используется через стандартный модуль `sqlite3`, без второго ORM. При старте backend применяет версионируемые SQL migrations и создаёт `backend/data/projects.sqlite3`. Таблицы `projects`, `assets`, `generation_tasks` и `packaging_templates` описаны в [ERD](docs/database/ERD.md). Таблица `users` подготовлена для будущего владельца проектов, но регистрация и авторизация сейчас не реализованы.

Создайте `backend/.env` из `backend/.env.example`. `DATABASE_PATH` задаёт файл базы, `FILE_STORAGE_ROOT` — корень файлового хранилища. Относительные пути задаются относительно `backend/`; абсолютные пути тоже допустимы. По умолчанию файлы размещаются в `backend/storage/projects/<project_uuid>/{originals,generated,processed,logos,previews,exports,intermediate}/`. Имена генерируются случайно, исходное имя не используется как путь. БД и storage исключены из Git.

При запуске frontend создаётся гостевой проект. В `localStorage` браузера сохраняется случайный capability token; в БД находится только его SHA-256 hash. Токен передаётся в `X-Guest-Token`, защищает чтение/изменение проекта и выдачу assets. Утерянный токен восстановить нельзя. Позже проект можно связать с `users.id`, сохранив project UUID и assets.

Пользовательские внешние/внутренние фоны сохраняются отдельными файлами типа `intermediate` с metadata `slot`; в `settings_json` остаётся только ID asset, не изображение и не base64 data URL. Логотип и фото также сохраняются как assets.

Текущие project endpoints:

- `POST /api/projects` — создать проект, вернуть проект и гостевой token (показывается один раз);
- `GET /api/projects/{id}` — получить настройки, assets и задачи по token;
- `PATCH /api/projects/{id}` — сохранить персонализацию;
- `DELETE /api/projects/{id}` — удалить проект и его файлы;
- `POST /api/projects/{id}/assets` — загрузить asset с `asset_type`;
- `GET /api/projects/{id}/assets/{asset_id}/content` — приватно получить файл;
- `DELETE /api/projects/{id}/assets/{asset_id}` — удалить asset;
- `POST /api/projects/{id}/assets/{asset_id}/remove-background` — локально удалить фон у сохранённой генерации, без нового запроса в PhotoPanda;
- `POST /api/images/generate` ставит project generation в очередь и возвращает `202`, `task_id` и позицию. Передаются `project_id`, `guest_token` и `Idempotency-Key`;
- `GET /api/projects/{id}/tasks/{task_id}` возвращает статус, позицию и готовые assets по гостевому token.

Project generation выполняется отдельным worker-процессом; legacy-вызов `/api/images/generate` без `project_id` сохраняет синхронный контракт. Старый совместимый endpoint `/uploads/images` всё ещё обслуживает прежние одиночные upload/generation вызовы; новые project assets не публикуются там.

## Очередь генерации

Очередь использует существующую SQLite `generation_tasks` таблицу и файл, заданный `DATABASE_PATH`; отдельный брокер не нужен. API и worker должны запускаться на одной машине и использовать одинаковые `backend/.env`, `DATABASE_PATH` и `FILE_STORAGE_ROOT`. В двух терминалах из корня проекта запустите:

```bash
cd backend
source .venv-bg/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

```bash
cd backend
source .venv-bg/bin/activate
python -m app.worker
```

Worker обрабатывает задачи по FIFO, по умолчанию одну за раз (`GENERATION_WORKER_CONCURRENCY=1`). При запуске нескольких workers задайте одинаковое значение concurrency всем процессам. Настройки: `GENERATION_MAX_ATTEMPTS=3` ограничивает число запусков, `GENERATION_LEASE_SECONDS=300` задаёт срок lease. Worker продлевает lease heartbeat-ами; после аварийного завершения просроченная задача возвращается в очередь, а после исчерпания попыток получает `failed`. Временные ответы PhotoPanda (429 и 5xx) повторяются с экспоненциальной задержкой. Idempotency key не допускает повторную постановку одного запроса; явный новый запуск использует новый ключ.

Это очередь с at-least-once обработкой, не exactly-once вызовом внешнего провайдера. Если worker завершится после того, как PhotoPanda выполнил платную генерацию, но до сохранения полученного файла, при recovery провайдер может быть вызван повторно. Уже сохранённые generated assets повторно не создаются. SQLite очередь рассчитана на один хост и умеренную нагрузку; при переходе к нескольким хостам потребуется брокер вроде RabbitMQ.

Тесты backend: из папки `backend/` выполните `python -m pytest tests -q` в окружении, установленном из `requirements.txt`.

## Миграции и резервные копии

Миграции хранятся в `backend/app/db/database.py` как последовательные SQL-версии и автоматически применяются при старте backend. Каждая версия и её SQL выполняются в одной явной SQLite-транзакции; применённые номера записаны в `schema_migrations`. Для нового изменения схемы добавляйте новую запись в список `MIGRATIONS`, не редактируйте уже опубликованные migration scripts. Перед обновлением сделайте backup.

Ручные команды из каталога `backend/` (Python 3.12 environment):

```bash
source .venv-bg/bin/activate
python backup.py create
python backup.py verify ~/Library/Application\ Support/DollPackaging/backups/doll-packaging-YYYYMMDDTHHMMSSffffffZ.zip
python retention.py ~/Library/Application\ Support/DollPackaging/backups --keep 7
python retention.py ~/Library/Application\ Support/DollPackaging/backups --keep 7 --apply
```

Retention без `--apply` только показывает план и ничего не удаляет. С `--apply` он сначала создаёт новый ZIP, проверяет SHA-256 каждого файла, SQLite `integrity_check` и `foreign_key_check`, и лишь затем удаляет старые проверенные копии. Повреждённые или неизвестные ZIP он сохраняет. Поддержана GFS политика:

```bash
python retention.py ~/Library/Application\ Support/DollPackaging/backups --keep-daily 7 --keep-weekly 4 --keep-monthly 3 --apply
```

Архив включает согласованный online snapshot SQLite, `backend/storage/projects/` и legacy `backend/uploads/images/`. ZIP публикуется атомарно только после проверки. Для скачивания активных проектов система получает общий lock на время архивации и изменений файлов. По умолчанию локальная команда складывает архивы в игнорируемый `backend/backups/`; перед production настройте `BACKUP_ROOT` на отдельный диск или защищённое удалённое хранилище. Локальный backup на том же диске не защищает от поломки/потери компьютера. В архив входят пользовательские фотографии и PDF, поэтому храните его приватно и зашифруйте внешний диск/удалённую копию.

На macOS установите ежедневное расписание (03:15, 7 дневных + 4 недельных + 3 месячных):

```bash
cd backend
source .venv-bg/bin/activate
python install_backup_schedule.py install
```

LaunchAgent создаёт копии в `~/Library/Application Support/DollPackaging/backups`; вывод и ошибки находятся в подпапке `logs`. Удалить расписание можно командой `python install_backup_schedule.py uninstall`. После установки рекомендуется один раз проверить результат через `python backup.py verify <archive.zip>`.

## AI-модуль PhotoPanda

AI-интеграция изолирована в `backend/app/services/ai/photopanda.py` и `backend/app/services/ai/config.py`. FastAPI route только передаёт сохранённый UUID исходного изображения и выбранный стиль сервису; ключ, prompt и пути reference-файлов frontend не получает. Результат сохраняется через существующий image storage и возвращается с URL для preview.

Текущая конфигурация reference-файлов:

- Bratz: `assets/bratzReference1.png`, `assets/bratzReference2.png`, `assets/bratzReference3.png`.
- Monster High: `assets/monsterhighreference1.png`, `assets/monsterhighReference2.png`, `assets/monsterhighReference3.png`.

Пути задаются в `backend/app/services/ai/config.py`; это локальные ресурсы проекта, не загружаемые пользователем при каждом запросе. Если reference выбранного стиля отсутствует, backend возвращает configuration error и не обращается к PhotoPanda.

Создайте `backend/.env` на основе `backend/.env.example` и добавьте ключ:

```env
PHOTOPANDA_API_KEY=ваш_ключ
PHOTOPANDA_MODEL_ID=gpt-image-2-medium
PHOTOPANDA_RESOLUTION=1K
```

`backend/.env` игнорируется Git. API key остаётся только на backend. Конфигурация по умолчанию: `gpt-image-2-medium`, `1K`; разрешённые варианты модели и разрешения описаны в `config.py`.

PhotoPanda получает `POST https://photopanda.ru/api/v1/v1/photos/process` с `operation=prompt_edit`, одним `file` (исходное фото), полями `reference` (стиль), общим `prompt`, `modelId` и `resolution`. Prompt общий для обоих стилей; различается только reference. При успехе backend скачивает `outputUrl`, проверяет signature/MIME и размер до 25 МБ, затем сохраняет файл в `backend/uploads/images/`. Загрузки и генерации продолжают использовать уже существующую проверку исходного фото JPG/JPEG/PNG до 10 МБ.

Для Bratz и Monster High результат дополнительно обрабатывается локально с помощью `rembg` и модели `isnet-general-use`. Модель загружается автоматически при первом запросе (около 180 МБ, необходим интернет) и затем используется из локального кеша. Перед запросом к PhotoPanda backend проверяет, что модель доступна. Сохраняются исходный результат и PNG с альфа-каналом, обрезанный по границам маски; API возвращает URL PNG и его `width` и `height`. При ошибке обработки исходный результат остаётся в проекте. Сегментация может сохранять остатки фона или обрезать тонкие детали, поэтому результат следует визуально проверять. Для коммерческого использования проверьте лицензию весов модели.

Пользовательские фотографии, результаты генерации и тестовый файл не следует добавлять в Git. Изображения в `backend/uploads/images/` остаются на диске до их ручного удаления.

Установка и запуск:

```bash
cd backend
source .venv-bg/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

В существующем frontend загрузите исходное фото, выберите Bratz или Monster High, перейдите на «Создать по фото» и запустите генерацию. Интерфейс показывает очередь и статус, получает результат polling-ом и восстанавливает активную задачу после обновления страницы. Временные ошибки автоматически повторяются worker-ом; постоянную ошибку можно повторить вручную. Для запуска тестов используйте `python -m pytest backend/tests` из корня репозитория или `pytest -q` из `backend/`; тесты мокируют весь PhotoPanda HTTP-трафик и не расходуют баланс.
