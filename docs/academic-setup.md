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
