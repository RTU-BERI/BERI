# Запуск и передача AC-FOUNDATION

## Изоляция и Git

Основной проект, develop/main, его `.env` и volume не менять. База учебной ветки:
`35be058f6991b7d850876e9226eecc531a4ce14e`. AC-FOUNDATION реализуется только
в `feature/ac-foundation`, PR base — `academic/rental-contracts`.
Координатор — P5; остальные участники не создают повторные модели/initial migrations.

После проверенного merge каркаса, при чистом рабочем дереве:

```bash
git status --short --branch
git fetch origin
git switch -c feature/ac-contracts origin/academic/rental-contracts
```

Каждый подставляет свою ветку: ac-contracts, ac-extensions-payments,
ac-documents, ac-telegram, ac-integrations, ac-frontend. Если ветка уже есть,
сначала проверить её историю; не перезаписывать и не делать reset/rebase автоматически.
PR только в academic/rental-contracts. Commit после согласования, push/PR/merge вручную.

## Python и PostgreSQL

Из корня собственной учебной копии/worktree:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
cp backend/.env.example backend/.env
chmod 600 backend/.env
```

До следующей команды заполнить локальный DJANGO_SECRET_KEY и DB_PASSWORD
случайными значениями, например через `python -c 'import secrets; print(secrets.token_urlsafe(48))'`.
Не передавать их в чат/Git. DB_NAME=beri_academic, DB_HOST=127.0.0.1,
DB_USER=beri_academic, DB_PORT=55433 (проверить свободный порт), отдельный пароль.
Не копировать основной .env. Установить AC_PRIVATE_DOCUMENT_ROOT абсолютным
путём вне checkout и public MEDIA; создать приватный каталог с правами700.
Отсутствующие DaData/Telegram/lessor параметры не препятствуют запуску каркаса.
Без настоящих проверенных ключей соответствующие функции будущих пулов недоступны.

```bash
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-academic up -d --wait
cd backend
python manage.py shell -c 'from django.db import connection; c=connection.cursor(); c.execute("SELECT current_database(), current_user"); print(c.fetchone())'
# Продолжать только при beri_academic и ожидаемом учебном пользователе.
python manage.py check
python manage.py migrate --plan
python manage.py migrate
python manage.py showmigrations
python manage.py makemigrations --check --dry-run
python manage.py runserver 127.0.0.1:8000
```

`config.settings` этой ветки отказывает, если DB_NAME!=beri_academic или порт55432.
Это дополнительный guard; всё равно проверять фактическое подключение и Compose.
Django tests создают/удаляют только `test_beri_academic` в **учебном** PostgreSQL.

```bash
python manage.py test apps.accounts apps.catalog apps.pickup_points apps.inventory apps.reservations apps.payments apps.rentals apps.integrations apps.contracts apps.contract_payments apps.documents apps.telegram_integration --verbosity 2
```

Старые 905 тестов сохранены; структурные ожидания таблиц/миграций расширены
для учебной схемы, функциональные проверки исходной БД не удалены.
Синтетические фабрики предназначены только для test DB; runtime/dev-seed не добавлен.

## Frontend и будущие процессы

Переиспользуется существующий React-проект:

```bash
cd frontend
npm ci
npm run build
npm run dev -- --host 127.0.0.1
```

Открыть `http://localhost:5173/catalog`; Vite проксирует API к127.0.0.1:8000.
Для прежнего локального auth demo — [auth.md](auth.md), только в изолированной
учебной среде. Каркас не добавляет регистрацию в production и не включает demo сам.
Существующий UI пока остаётся почасовым: договорные страницы — P6 после P1–P5.
`npm run test:e2e` требует запущенного сайта; live тестам нужны отдельные
синтетические manifests/env по их файлам. Не считать skipped live тесты пройденными.

ReportLab — зависимость P3, PDF сейчас не генерируются. Кириллический лицензированный
шрифт выбирает/документирует P3. Bot — отдельный Python3.13 virtualenv и requirements
из [bot/README.md](../bot/README.md). TELEGRAM_BOT_TOKEN только в bot/.env;
Backend имеет отдельный AC_BOT_SERVICE_TOKEN. Пока нет запускаемых handlers,
refresh_exchange_rates/generate_contract_documents/Telegram scheduler: их добавляют
P5/P3/P4 соответственно. Не запускать несуществующие команды и не обещать live сервисы.

## Остановка без удаления данных

Остановить runserver/Vite через Ctrl+C. Из корня:

```bash
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-academic stop
```

Не выполнять down -v, очистку volumes или команды основного beri-local.

## Очерёдность и общие файлы

P5→P1, P1→P2, P1/P2→P3, P1/P2/P3→P4, все→P6.
Самостоятельные тесты по контракту можно писать параллельно. P1 не импортирует P2.
Общие settings/urls/env/requirements/README/Specification/API меняются согласованно
через координатора P5. Каждый пул сохраняет историю документа, повышает версию от
фактического base и честно разделяет mocks/live и реализованные/будущие endpoints.
