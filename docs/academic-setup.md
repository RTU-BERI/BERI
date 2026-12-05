# Запуск и передача AC-FOUNDATION

## Единый запуск AC-DEMO-READINESS (05.12.2026)

После первой настройки используйте `./start_demo.sh` и `./stop_demo.sh` из своей
учебной копии. `--seed` разрешает наполнение после проверки среды, а `--status`
показывает компоненты. Runtime-файлы игнорируются Git. Установку зависимостей
выполняют отдельно; обычный start не скачивает пакеты.

Локальная `.env.demo` (пример без секретов):

```dotenv
DEMO_PYTHON=/absolute/existing/venv/bin/python
DEMO_COMPOSE_PROJECT=beri-ac-final
DEMO_POSTGRES_VOLUME=beri-ac-final_academic_postgres_data
DEMO_RUNTIME_DIR=/absolute/private/demo-runtime
```

Подставляйте собственные существующие project/volume/venv. Несовпадение с Compose,
портом, образом PG17, фактической БД или пользователем вызывает безопасный отказ.
Не копируйте пример поверх уже существующего `.env`; локальный пароль БД сохраняется.
Для наполнения добавить только `BERI_DEMO_DATA_ENABLED=True` в backend/.env.
Внимание: `DB_NAME=beri_academic`, loopback host и отдельный порт (на проверенном Mac55434),
не основной beri/5432/55432. Полный порядок — [ac-demo-guide.md](ac-demo-guide.md).

Telegram отсутствует — Web запускается, но bot/scheduler явно not-configured/not-started.
DaData отсутствует — Web доступен, соответствующий API возвращает штатную ошибку.
Сбой ЦБ использует существующий cache/fallback, вымышленный курс не подставляется.


## Итоговый статус AC-FINAL — 04.12.2026

PR [28](https://github.com/RTU-BERI/BERI/pull/28)–[34](https://github.com/RTU-BERI/BERI/pull/34)
объединены в `academic/rental-contracts`. Проверенная база итоговой интеграции:
`db352183e654a8428b7c8ef30c5e9f3ca4048696`; исправления — `feature/ac-final-integration`.
Исторические утверждения ниже о подготовке/отсутствии merge описывают время соответствующего пула,
а не текущее состояние. Основные `main`/`develop` не изменялись.

Актуальные доказательства и ограничения: [аудит](ac-final-audit.md),
[проверки](ac-final-test-report.md), [единый запуск и демонстрация](ac-demo-guide.md).
Новый live Telegram по решению владельца не выполнялся: исторический live P4 не заменяет
проверку текущей объединённой системы. Полная итоговая приёмка пока не заявлена.

Для объединённой версии используйте [единый запуск](ac-demo-guide.md).
Команды создания venv и копирования .env ниже — только для **первой** настройки.
При уже готовом окружении переиспользуйте его; не перезаписывайте `.env`.
Каждый локальный запуск должен иметь собственные Compose project/порт/volume;
не используйте основной `beri` и не выполняйте `down -v`.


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

## Frontend и процессы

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
На базе P6 существующий UI содержит договорные страницы и историю; прежние
бронирования/аренды доступны отдельно. Основной сценарий описан в ac-p6-guide.md.
`npm run test:e2e` требует запущенного сайта; live тестам нужны отдельные
синтетические manifests/env по их файлам. Не считать skipped live тесты пройденными.

ReportLab — существующая зависимость P3. `generate_contract_documents` создаёт
PDF после успешной оплаты; Windows использует доступный системный Arial.
Bot — отдельный Python3.13 virtualenv и requirements
из [bot/README.md](../bot/README.md). TELEGRAM_BOT_TOKEN только в bot/.env;
Backend имеет отдельный AC_BOT_SERVICE_TOKEN. В базе P6 уже объединены P3/P4:
команды `refresh_exchange_rates`, `generate_contract_documents`, `python -m bot`
и `python -m bot --scheduler` существуют. Запуск и ключи — bot/README.md;
наличие кода не означает настроенный live внешний сервис.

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


<a id="ac-p5"></a>
## AC-P5: DaData, ЦБ и передача P1/P6

AC-FOUNDATION уже merged PR28. Реализованные три GET и helper signatures:
[API](API.md#ac-p5-integrations); [результаты](ac-p5-report.md).
Остальные будущие команды/бот/PDF из исходной инструкции по-прежнему не реализованы.

### DaData без передачи секрета в чат

1. Войти/создать свой аккаунт DaData и получить API-ключ в личном кабинете.
2. Добавить `DADATA_API_KEY=...` в **существующий локальный** backend/.env учебной
   копии. Это Token API key, не ключ в Frontend; не править .env.example и не
   публиковать секрет/скриншот ключа. Проверить Git ignore и права0600.
3. Перезапустить Django, чтобы settings прочитал значение. Не менять БД/прочие
   секреты и не копировать основной .env. На этом Mac P5 backend/.env — ссылка на
   прежний backend/.env AC-FOUNDATION; редактируется один существующий локальный файл.
4. Авторизоваться активным customer через существующий session auth. Проверить
   публичное ЮЛ и адресную подсказку без персональных квартир/ФИО. Например из
   same-origin консоли уже открытого локального сайта:

```javascript
await (await fetch('/api/integrations/organizations/?inn=7707083893')).json();
await (await fetch('/api/integrations/addresses/?query=' + encodeURIComponent('Москва'))).json();
```

Не выполнять это в произвольном стороннем сайте и не копировать cookie/token в чат.
Та же адресная операция в пошаговой форме:

```javascript
const response = await fetch('/api/integrations/addresses/?query=' + encodeURIComponent('Москва'));
const data = await response.json();
```

При отсутствии ключа/недоступности —503, не фальшивые реквизиты. Public test INN
проверяется только по10цифрам;12цифр ИП не поддерживаются. Доступность и тарифные
ограничения аккаунта DaData проверить владельцу перед demo. Пока ключ не настроен,
тесты пользуются только синтетическими mocked HTTP, live DaData остаётся непроверенной.

### ЦБ без ключа

В том же изолированном учебном окружении:

```bash
cd backend
python manage.py shell -c 'from django.db import connection; c=connection.cursor(); c.execute("SELECT current_database(),current_user"); print(c.fetchone())'
# Убедиться: beri_academic и учебный пользователь.
python manage.py refresh_exchange_rates
```

Команда не удаляет историю; ошибки завершаются ненулевым статусом. Запускать перед
демонстрацией и ежедневно из своей обычной cron/планировщика ОС с корректным cwd,
virtualenv и учебным .env. Пример cron для локального checkout (пути подставить):

```cron
0 9 * * * cd /absolute/academic-checkout/backend && /absolute/venv/bin/python manage.py refresh_exchange_rates
```

Cron сам здесь не устанавливался, фоновые задания/Celery/Redis не добавлялись.
GET читает БД и ограниченно обновляет только холодный/старый cache; stale явно
виден P6. RUB остаётся валютой оплаты, USD/EUR справочные. Курс не hardcoded.

### Проверки P5

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.integrations --verbosity 2
```

Полный suite включает все12приложений — команда выше в этой инструкции сохранена.
Django runner создаёт/удаляет test_beri_academic только в учебной PostgreSQL.
Mocked provider tests и PostgreSQL races не доказывают live DaData; live ЦБ
проверяется отдельно management command. Новых миграций в P5 нет.

<a id="ac-p6-windows"></a>
## AC-P6: подготовленная Windows-среда (03.12.2026)

Открыть в VS Code отдельную папку:
`C:\Users\Victoria\Documents\Codex\2026-11-03\beri-108-b-feature-s1-p6\work\BERI-ac-p6`.
В ней feature/ac-frontend, база1a806d5. Прежняя work/BERI — другая задача;
её ветку, окружение и БД не переключать. Системная установка не требуется.

В терминалах PowerShell использовать именно корень новой копии:

```powershell
$repo = 'C:\Users\Victoria\Documents\Codex\2026-11-03\beri-108-b-feature-s1-p6\work\BERI-ac-p6'
Set-Location -LiteralPath $repo
git status --short --branch
git branch --show-current
```

PostgreSQL уже подготовлен: база beri_academic, порт55433, собственный кластер
`.local-ac-p6\pgdata-academic`, отдельный .env. Если остановлен, запустить только его:

```powershell
$pg = 'C:\Users\Victoria\Documents\Codex\2026-11-03\beri-108-b-feature-s1-p6\work\BERI\.local-s1-p6\postgres-runtime\pgsql\bin\pg_ctl.exe'
& $pg -D "$repo\.local-ac-p6\pgdata-academic" status
# Только если этот кластер не запущен:
& $pg -D "$repo\.local-ac-p6\pgdata-academic" -l "$repo\.local-ac-p6\postgres.log" -o '-h 127.0.0.1 -p 55433' start
```

Первый терминал — Backend. Прямой вызов Python не требует Activate.ps1 или изменения
ExecutionPolicy. Миграции уже применены; удалять БД или повторять seed не нужно.

```powershell
& .\.local-ac-p6\venv\Scripts\python.exe .\backend\manage.py check
& .\.local-ac-p6\venv\Scripts\python.exe .\backend\manage.py showmigrations
& .\.local-ac-p6\venv\Scripts\python.exe .\backend\manage.py run_local_demo 127.0.0.1:8000 --noreload
```

`run_local_demo` — существующий runserver с loopback-проверкой для тестов регистрации.
Для обычного просмотра подготовленных аккаунтов подходит `runserver 127.0.0.1:8000`.
Если порт занят чужим процессом, не останавливать его; сначала выяснить принадлежность.

Второй терминал — Frontend. На этом компьютере node доступен, npm CLI расположен
в уже установленном пользовательском tooling; новых версий пакетов не устанавливать:

```powershell
Set-Location -LiteralPath "$repo\frontend"
$npm = 'C:\Users\Victoria\Documents\Codex\2026-11-03\unexpected-status-403-forbidden-html-head\work\tooling\node_modules\.pnpm\npm@11.8.0\node_modules\npm\bin\npm-cli.js'
node $npm run build
node $npm run dev -- --host 127.0.0.1
```

Если обычный npm уже настроен в пользовательском PATH, эквивалентны npm run build
и npm run dev. node_modules установлены npm ci по неизменённому lockfile.
Открыть `http://localhost:5173/catalog` (именно localhost для cookies тестов).
Учебные учётные данные лежат только локально в `.local-ac-p6\live-private.json`;
смотреть файл в редакторе, не пересылать его, не добавлять в Git и не публиковать
пароль. customer_phone — клиент, other_phone — другой владелец, employee_phone —
сотрудник. Все данные вымышлены. Реальные договоры/PDF уже сохранены в БД.

Третий терминал — проверка. Закрыть другие запуски Playwright, чтобы они не
пересекались по артефактам; настройки проекта не переписывать:

```powershell
Set-Location -LiteralPath $repo
node .\frontend\node_modules\@playwright\test\cli.js test -c .\.local-ac-p6\playwright.config.ts
```

Локальный config использует существующий portable Chromium headless shell.
Стандартный npm run test:e2e использует Chrome из общего config и требует его
доступности. Полный suite содержит настоящий auth demo и регистрацию; каждый
повтор требует нового BERI_E2E_PHONE. Существующий лимит регистрации3/час учитывает
ошибки; для чистого теста можно перезапустить только свой run_local_demo (LocMemCache),
не изменяя Backend/лимиты и не удаляя БД. Skipped opt-in live tests не считать PASS.

Повтор отдельной интеграции создаёт новый учебный договор и реальные PDF в этой БД:

```powershell
& .\.local-ac-p6\venv\Scripts\python.exe .\.local-ac-p6\run_live.py
```

Он обновляет синтетический подписанный адрес в памяти и передаёт credentials
дочернему процессу без вывода секретов. Это настоящие HTTP и test adapter, но
не live DaData/Telegram. Не запускать одновременно с общим browser suite.
Полный Backend suite использует отдельную test_beri_academic:

```powershell
& .\.local-ac-p6\venv\Scripts\python.exe .\backend\manage.py test apps.accounts apps.catalog apps.pickup_points apps.inventory apps.reservations apps.rentals apps.payments apps.integrations apps.contracts apps.contract_payments apps.documents apps.telegram_integration --noinput
```

Для настоящих адресов/ЮЛ нужен собственный DADATA_API_KEY в локальном backend/.env,
для Telegram — настройки из bot/README.md. В Frontend/VITE_* секреты не помещать.
Для валют выполнить refresh_exchange_rates;503 без сети/полного cache допустим и
не заменяется константой. generate_contract_documents запускается после оплаты;
для demo можно вручную, для непрерывного показа — существующим worker порядком P3.

Остановка: Ctrl+C только в своих Backend/Frontend терминалах, затем при необходимости
`& $pg -D "$repo\.local-ac-p6\pgdata-academic" stop -m fast`.
Не удалять кластер, .env, PDF и другие тестовые среды. Рабочие данные и артефакты
не входят в предлагаемый commit.
