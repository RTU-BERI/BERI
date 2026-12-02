# AC-P5 — интеграции учебной ветки

02.12.2026, feature/ac-integrations от5bbd6ed (AC-FOUNDATION merged PR28).
Реализованы три защищённых Session GET для DaData/ЦБ, локальная подпись адресов,
сервисы snapshot/token для P1, Decimal-пересчёт/cache/fallback и команда
`python manage.py refresh_exchange_rates`. Модели/миграции/публичные ORM guards,
Frontend и бизнес-логика P1–P4 не менялись.

[API и P1/P6 контракты](docs/API.md#ac-p5-integrations) ·
[настройка ключа/запуск](docs/academic-setup.md#ac-p5) ·
[фактические проверки и оговорки](docs/ac-p5-report.md).
DaData без локального API key даёт безопасную503, остальная система запускается.
Live ЦБ проверен; live DaData не заявляется без ключа. Учебная БД только
beri_academic, отдельный project/volume/порт55433. Не использовать основной compose.
Исторические документы/результаты ниже сохранены, не подменяют текущий отчёт.
Commit только после согласования, push/PR/merge самостоятельно не выполняются;
PR только в academic/rental-contracts, не main/develop.

---

# БЕРИ — учебная адаптация AC-FOUNDATION

02.12.2026. Отдельная ветка feature/ac-foundation от35be058 (merge PR27).
Основной develop/main не меняется. Общая учебная ветка — academic/rental-contracts.
Каркас добавляет пять приложений/десять моделей/шесть миграций; бизнес-пулы ещё
не реализованы. Ни договора, ни платежные, документные, Telegram/DaData API не
выдаются как готовые. Существующий Backend/Frontend переиспользуется.

**Для этой ветки использовать только [учебную инструкцию](docs/academic-setup.md)**:
compose.academic.yaml, project beri-academic, DB beri_academic, порт55433,
отдельный backend/.env и private storage. Старые команды compose/DB ниже являются
исторической инструкцией основного проекта и к учебной среде не применяются.
[Общий контракт](docs/academic-contracts.md) · [Отчёт](docs/ac-foundation-report.md).
Coordinator AC-FOUNDATION — P5. Commit только по согласию, push/PR/merge вручную.

---

## Историческая документация основного проекта (сохранена)

# БЕРИ (BERI)

**БЕРИ** — веб-сервис краткосрочной аренды товаров через пункты выдачи. Пользователь ищет товар, резервирует конкретный экземпляр, получает его у сотрудника и возвращает в ПВ. Оплата предполагает интеграцию с внешним провайдером. **Не все бизнес-сценарии уже реализованы.**

> Актуализировано **01.12.2026**. Проверенный `origin/develop` — `e4093ed708d0b552ea1add65bb6ccc95821d3372`, merged PR #18–26. Ветка `feature/s3-p6-rentals-ui` добавляет `/my-rentals`: свои активные/завершённые аренды, историческую ставку, итог сервера, историю тестовой оплаты и полное погашение долга. По отдельному разрешению добавлены только два защищённых клиентских GET аренд. [Отчёт и проверки S3-P6](docs/s3-p6-report.md), [согласованный контракт](docs/s3-p6-backend-contract-request.md). Пул не DONE до приёмки и merge; исторические отчёты коллег сохранены.

## Что уже реализовано

| Область | Состояние |
|---|---|
| БД | **Готово в коде:** PostgreSQL 17, Django ORM, 21 предметная таблица, 12 проектных миграций и ограничения целостности (PR [#3](https://github.com/RTU-BERI/BERI/pull/3)) |
| Категории товаров | **Готово:** публичные `GET /api/categories/` и `GET /api/categories/{id}/`, Django Admin категорий (PR [#6](https://github.com/RTU-BERI/BERI/pull/6)) |
| Пользователи | **Готово на уровне Backend:** Account, Employee, аутентификация по телефону/паролю, permission helpers, разграничение Client/Employee/ПВ, защищённые Account/Employee/Group Admin (PR [#7](https://github.com/RTU-BERI/BERI/pull/7)) |
| Товары, ПВ и наличие | **API в develop:** список/поиск/категория товаров, карточка/характеристики/комплектация/текущий тариф (PR #9); ПВ/расписание и наличие (PR #10) |
| Управление каталогом S1-P3 | **В develop, PR #11:** Django Admin товаров, определений/назначений/значений характеристик, комплектации и тарифов; права, валидация и защита истории; BERI-107-A/B |
| Desktop-каталог S1-P5 | **В develop, PR #12:** публичный `/catalog`, карточки, API-поиск и категории, сброс, загрузка/пустой результат/ошибка/повтор; BERI-108-A |
| Страница товара S1-P6 | **В develop, merged PR #13:** публичный `/products/:id`, описание, характеристики, комплектация, текущий тариф, ПВ и наличие, ошибки/повтор/404; BERI-108-B |
| Бронирование | В develop: создание на 60 минут, повторы по UUID, истечение и команда (PR #15); клиентское/Employee API и отмена (PR #16) |
| Предвыдачной осмотр и замены | В develop, merged PR #17, S2-P4: Employee API, проблемы, атомарная замена/явная отмена и история; без выдачи/Rental/Frontend |
| Desktop UI бронирований S2-P3 | В develop, merged PR #18: подтверждение на странице товара, `/my-reservations`, статусы, срок и отмена; финальная приёмка объединённого кода не подтверждена |
| Выдача и начало Rental | В develop, merged PR #19, S2-P5: Employee issue API, атомарная Rental и точные повторы; без банковской интеграции |
| Расчёт стоимости S3-P2 | В `develop`, PR #23. Сервис возврата вызывает BERI-307-A с тарифом выдачи |
| Возврат S3-P1 | В develop, merged PR #24. Защищённый API сохраняет осмотр, проблемы, итоговую сумму и статус экземпляра в одной транзакции. [Контракт](docs/API.md#s3-p1-employee-rental-return-beri-302-ab) |
| Экран возврата S3-P5 | В develop, merged PR #25: экран и два защищённых GET. Исторические проверки и ограничения — [отчёт](docs/s3-p5-report.md) |
| Тестовая оплата | Адаптер (#21) и сервис попытки (#22) в develop. В S3-P4 узко усилены pending/replay и атомарная фиксация результата с Debt; банк не подключается |
| Задолженность S3-P4 | В develop, merged PR #26: окончательный failed создаёт один open Debt; владелец погашает полную сумму через тот же sandbox. pending не считается отказом |
| Клиентские аренды/оплата S3-P6 | В этой ветке: `/my-rentals`, active/completed, исторический тариф/итог, история pending/failed/succeeded, open/paid долги и полное погашение. Два отдельно согласованных Customer GET. Приёмка/review/merge ожидаются |
| Сессионная авторизация и frontend | **Локальная демонстрация:** React/TypeScript/Vite, вход, регистрация, выход, восстановление сессии; `/api/auth/*` (PR [#8](https://github.com/RTU-BERI/BERI/pull/8)) |
| JWT / SMS / промышленная регистрация | **Не реализованы**; регистрация ограничена локальным demo, подробности в [docs/auth.md](docs/auth.md) |
| Экран сотрудника S2-P6 | В develop, merged PR #20: осмотр, замена и подтверждение выдачи через `/employee/reservations` |

Публичное API категорий — это **входящие** запросы от веб-интерфейса БЕРИ к нашему Django Backend, который читает нашу PostgreSQL. Они **не** обращаются к внешним серверам. Запросы к внешнему платёжному провайдеру — отдельная будущая интеграция.

## Стек и структура

- Python **3.13**, Django **5.2.18**, Django REST Framework **3.18.3**, `django-environ`, `psycopg` 3; точные зависимости — `backend/requirements.txt`.
- База данных — **PostgreSQL**, не SQLite. Локальный сервис — `postgres:17` через Docker Compose.
- `backend/config/settings.py` — параметры Django и подключения; `backend/config/urls.py` — глобальные URL.
- `backend/apps/` — семь модулей: `accounts`, `catalog`, `pickup_points`, `inventory`, `reservations`, `rentals`, `payments`.
- В 21 предметную таблицу входят также `reservation_item_assignment`, `product_item_location_history`, `product_tariff` и др.; служебные таблицы Django отдельно.
- `docs/API.md` — обзор действующего API и контракт категорий; `docs/accounts.md` — Backend-аутентификация и политика доступа.
- `frontend/` — React 19 + TypeScript + Vite; Node >=22.12.0, установка через `npm ci`, проверка через `npm run build`.
- `docs/auth.md` — сессионное HTTP API и запуск локального demo; `docs/s1-p5-report.md` — каталог, объяснение кода, актуальные проверки и передача PR.
- `docs/s1-p6-report.md` — страница товара, результаты UI/live-проверок и ограничения S1-P6.

## Локальный запуск на чистом окружении

Новый экран возврата: `http://localhost:5173/employee/rentals`. Нужен сотрудник
своего ПВ с `rentals.view_rental`, `rentals.view_inspection` и правами возврата S3-P1.
Два защищённых GET и действующий POST проверены вместе в браузере на учебной БД.
[Контракт, проверки, известный сбой теста каталога и показ](docs/s3-p5-report.md).
Поля осмотра можно исправлять до подтверждения. Сохранённый осмотр текущий API
не редактирует. Действующий экран выдачи остаётся по прежнему адресу ниже.

Для экрана сотрудника откройте `http://localhost:5173/employee/reservations`
после запуска Django и Vite по инструкции ниже. Нужна учётная запись Employee
с профилем своего ПВ и серверными правами чтения, осмотра, замены и выдачи.
Полный список прав, порядок показа и команды проверок — [S2-P6](docs/s2-p6-report.md).
API выдачи из PR #19 уже в develop. Историческая live-проверка экрана
не заменяет нового прогона на итоговой базе.

Требуются **Python 3.13**, Docker Engine/Desktop с Compose v2 и Git. Ниже команды из корня клона `BERI`.

### 1. Клонирование и окружение

```bash
git clone https://github.com/RTU-BERI/BERI.git
cd BERI
git switch develop
python3.13 -m venv venv
source venv/bin/activate          # macOS / Linux
python -m pip install -r backend/requirements.txt
```

Windows PowerShell (альтернативная активация):

```powershell
py -3.13 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
```

### 2. Настройка секретов

Скопируйте **только шаблон** и заполните личные значения:

```bash
cp backend/.env.example backend/.env     # macOS / Linux
```

```powershell
Copy-Item backend\.env.example backend\.env  # PowerShell
```

В `backend/.env` обязательно задайте `DJANGO_SECRET_KEY` и собственный `DB_PASSWORD`. Шаблон задаёт `DB_NAME=beri`, `DB_USER=beri_local`, `DB_HOST=127.0.0.1`, `DB_PORT=55432`; порт можно поменять, если занят. **Никогда не коммитьте `.env`.**

Локальный ключ Django можно сгенерировать так (после установки зависимостей):

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 3. Запуск PostgreSQL

Из **корня** проекта:

```bash
docker compose --env-file backend/.env -f compose.yaml up -d db
docker compose --env-file backend/.env -f compose.yaml ps
```

Контейнер и volume — **не таблицы**: таблицы создаёт следующая команда Django `migrate`. Если в Docker уже есть БД с иными initial migrations, **не переиспользуйте её без согласованного плана миграции данных**, не запускайте `down -v` и не удаляйте чужие volumes.

### 4. Django и миграции

На **новой собственной локальной БД**:

```bash
cd backend
python manage.py check
python manage.py migrate --plan
python manage.py migrate
python manage.py showmigrations
python manage.py runserver
```

После запуска доступен Django Admin на `http://127.0.0.1:8000/admin/`. Для входа в Admin нужен правильно созданный пользователь с необходимыми флагами и разрешениями; API категорий не требует входа.

Проверка API (на собственных тестовых данных):

```bash
curl http://127.0.0.1:8000/api/categories/
```

Если категорий ещё нет, ожидается `[]`. Django не обслуживает главную страницу frontend. Запустите Vite из `frontend/` через `npm ci` и `npm run dev`, затем откройте `http://localhost:5173/catalog`. Каталог публичный; `/login` и `/register` сохранены. Для регистрации дополнительно нужен `run_local_demo` и настройки из [docs/auth.md](docs/auth.md); обычный `runserver` регистрацию не включает. Для показа непустого каталога создайте учебные категории и товары через Django Admin своей локальной БД; фото необязательно. После merged PR #13 название товара ведёт на `/products/{id}` с тарифом, ПВ и наличием из существующих API. API бронирований уже в develop; UI S2-P3 объединён в PR #18. Историческая проверка страницы — [S1-P6](docs/s1-p6-report.md), актуальная проверка UI и ограничения — [S2-P3](docs/s2-p3-report.md).

## API и разграничение доступа

**Действующие публичные маршруты:**

- `GET /api/categories/` — список категорий (`id`, `name`), без пагинации.
- `GET /api/categories/{id}/` — одна категория или 404.
- `HEAD`, `OPTIONS` поддерживаются; `POST`, `PUT`, `PATCH`, `DELETE` по этим адресам запрещены (405).

Запись категорий возможна через Django Admin при наличии действительных модельных разрешений и staff-статуса.

После интеграций #9/#10 также доступны `GET /api/products/?search=...&category=...`, `GET /api/products/{id}/`, `GET /api/pickup-points/`, `GET /api/pickup-points/{id}/` и `GET /api/products/{id}/availability/`. Текущий тариф берётся из ProductTariff, а при его отсутствии возвращается null.

После PR #11 каталог заполняется через `/admin/`: нужны active staff и соответствующие права `catalog.view_*`, `add_*`, `change_*`, а для разрешённых удалений — `delete_*`. Привязка Employee сама по себе не даёт административных прав. Фото необязательно. Используемые определения/назначения характеристик доступны только для чтения; комплектация замораживается после первого осмотра. Ставка и начало сохранённого тарифа неизменны: закройте открытый период и создайте следующую версию. Массовые действия новых разделов отключены.

Дополнительно доступны `GET /api/auth/csrf/`, `GET /api/auth/me/`, `POST /api/auth/login/`, `POST /api/auth/logout/` и ограниченный локальным demo `POST /api/auth/register/`. POST требует CSRF; используются cookie-сессии. Регистрация не выполняет автоматический вход. Полный контракт и ограничения — [docs/auth.md](docs/auth.md).

`Account` — кастомная модель с UUID и телефоном как идентификатором. Аутентификация паролем реализована как Backend и сессионное HTTP API; JWT и SMS-сервиса нет. Вне demo HTTP-вход клиента требует подтверждённого телефона. Администратор — это права Django (`is_superuser`, `is_staff`, Groups/Permissions), а не третье значение `account_type`.

**Важно:** `Account.status` — отдельная непустая строка, не установленный enum `active/blocked`. Управление фактическим доступом идёт через актуальное `is_active`. `status="blocked"` сам по себе вход не запрещает. Работа с физическими операциями требует действительного `Employee`, соответствующего пункта выдачи и разрешений даже для superuser. Администрирование Account/Employee/Groups ограничено активным `is_staff` + `is_superuser`.

## Проверки и совместимость миграций

Для своей **изолированной тестовой PostgreSQL** (штатный Django Test Runner может создавать и удалять тестовую БД, поэтому не использовать общую/продуктивную среду):

```bash
cd backend
python manage.py makemigrations --check --dry-run
python manage.py test apps.accounts apps.catalog apps.pickup_points apps.inventory apps.reservations apps.payments apps.rentals --verbosity 2
```

Исторически получены следующие результаты в отдельных проверках Codex: **449/449** (DB-only), **483/483** (после интеграции категорий), **594/594** (после адаптации авторизации до слияния PR #7). Это **не** подтверждение повторного прохождения всей тестовой батареи на текущем HEAD `develop`.

В рабочей ветке S1-P3 от base `5e2a39a` 31.10.2026 прошли **663/663 backend-теста** на собственной PostgreSQL 17, включая 30 новых тестов Admin. Свежие миграции применены, check и отсутствие расхождений моделей/миграций проверены. Это исторический результат той рабочей ветки; сам S1-P3 уже объединён в PR #11. Браузерные E2E в этой работе не запускались.

Миграции `accounts/catalog/pickup_points` из старых несогласованных PR несовместимы с каноническими initial migrations и **не должны заменять** принятые миграции из PR #3. Миграция считается применённой по `(app, name)`, а не по содержимому.

## Git и документация

- `main` — стабильная ветка; `develop` — актуальная интеграционная ветка; задачи вести в `feature/*` с PR в `develop`.
- Нужны Code Review и проверки согласно действующим правилам защиты ветки. Не выполнять force push и не обходить правила без отдельного решения команды.
- Коммиты/PR должны перечислять изменённые файлы, технический и бизнес-эффект, тесты и ограничения.
- **Не публиковать:** `.env`, пароли, локальные базы/volumes, `venv`, дампы, отчёты с секретами.
- Проектная главная спецификация и согласованные бизнес-требования хранятся в источниках проекта; этот README описывает фактический код и запуск.

Исторические проверки S1-P5 **02.11.2026** на base `9bcc95b`: `npm ci`, production build, Django check/no migration drift/replay и **663/663 backend-теста** на собственной PostgreSQL 17. Итог браузерных сценариев и границы подменённых/реальных ответов — [в отчёте](docs/s1-p5-report.md).

Исторические проверки автора S1-P6 **03.11.2026** на base `d277aa2`: production build, **30/30 UI-сценариев с подменой API**, **1/1 штатный live-тест + 4/4 дополнительные локальные live-проверки** с настоящими Django/PostgreSQL без перехвата API. На отдельной БД применены 29 существующих миграций (11 проектных); полный backend suite в S1-P6 не запускался. Подробности — [отчёт S1-P6](docs/s1-p6-report.md). Эта историческая запись не является новым независимым review; свежие результаты и границы review приведены в отчёте закрытия аудита.

Историческая локальная сверка S1: **2026-11-03**, `develop` `c018bb4a3371f3cc14bf7d8ae6524a6da3343f9b` + исправления `fix/s1-audit-closure`. Новые результаты — [отчёт закрытия аудита](docs/s1-audit-closure-report.md); прежние результаты выше не считаются новым прогоном. [Код ветки develop](https://github.com/RTU-BERI/BERI/tree/develop).

### Исправления финального аудита S1

В рабочей исправляющей ветке неверный `category` возвращает HTTP 400 вместо 500. Допустимы 1–19 ASCII-цифр со значением 1…9223372036854775807; ведущие нули допустимы в пределах длины. Отсутствующий/пустой параметр не фильтрует список, неизвестный допустимый ID даёт `[]`. Точный JSON и примеры — [API](docs/API.md). Канонические модели и миграции, права и session/CSRF не менялись. Открытые решения Product.status/PickupPoint.status/валюта не утверждаются этими исправлениями.

Свежие проверки исправляющей ветки 03.11.2026: Backend **697/697** (663 прежних + 34 новых), product HTTP **34/34** отдельно, build **PASS**, E2E **37/37**, повтор keyboard/CSS **10/10** и реальная S1-демонстрация **PASS**. 37 E2E разделяются на 4 real API, 30 mocked UI и 3 смешанных auth UI. Ручной keyboard/screen-reader и независимое внешнее approval не заявлены. Это локальный результат, не merge исправлений и не безусловное принятие S1.

## S2-P4 — предвыдачной осмотр и замены (merged PR #17)

Сотрудник своего ПВ с правами получает текущее назначение через
`GET /api/employee/reservations/{uuid}/inspections/`. Исправный осмотр сохраняется
POST на тот же URL. Проблемный осмотр отправляется сразу с решением на
`POST /api/employee/reservations/{uuid}/replace/`: старый экземпляр становится
unavailable, новый — reserved, журнал продолжается без изменения initial и срока.
При отсутствии замены/отказе клиента отмена требует явной причины; иначе полный
отказ без записи. Все изменения одной транзакцией. Повтор осмотра с теми же
данными/сотрудником безопасен; устаревшее назначение/повтор замены —409.

Права, JSON и проверка — [API](docs/API.md#s2-p4-pre-issue-inspections-and-replacement).
Модели и миграции не меняются. Сервер выдачи, Rental, подтверждение клиента,
Frontend и фоновый scheduler этим пулом не добавляются. Новая runtime-конфигурация
не нужна; тесты запускать только на отдельной PostgreSQL17, не на основной beri.


## S2-P5 — подтверждение выдачи

Сотрудник своего ПВ отправляет POST `/api/employee/reservations/{uuid}/issue/`
с `expected_assignment_id` из осмотра. Backend проверяет срок, права, назначение,
осмотр, долг, средство и тариф, затем атомарно начинает Rental. Первый успех 201,
точный повтор 200; договорённый контракт — [API](docs/API.md#s2-p5-rental-start-beri-301-c).

Выдача работает в обычном Backend с корректной PaymentMethod клиента:
default/active/confirmed и существующие ограничения модели. Она не создаёт средства,
не проверяет их префиксы и не подтверждает карту у банка. Для подготовки учебных
данных в своей локальной БД, из backend с активным virtualenv:

```powershell
python manage.py create_test_payment_method CLIENT_UUID
python manage.py runserver
```

CLIENT_UUID — существующий активный тестовый клиент. Команда доступна при DEBUG=True,
генерирует ID без реквизитов и оставляет существующий default без изменений.
API выдачи не зависит от DEBUG и не требует специального запуска; session/CSRF и локальные cookies настраиваются по [auth](docs/auth.md). Не меняйте .env
или данные другого разработчика; используйте собственные DB_* и секреты.

Существующие auth-ограничения сохранены: непроверенный клиент не входит через обычный
Backend вне прежнего auth demo. Для ручной проверки выдачи бронь учебного клиента
можно подготовить существующим сервисом, а осмотр/выдачу выполнить через настоящий
вход Employee и CSRF. Не устанавливайте phone_verified_at реальным телефонам ради
проверки. Отдельного подтверждения клиента нет: customer_confirmed_at остаётся NULL.
Возврат, расчёт, реальные платежи и Frontend этой задачей не добавляются.

## S3-P2 — расчёт стоимости (BERI-307-A)

`calculate_rental_cost(started_at, ended_at, hourly_rate) -> Decimal` рассчитывает
стоимость без Django, БД и обращения к текущему тарифу. Передавайте только
`Rental.hourly_rate_applied`, зафиксированную при выдаче, и timezone-aware даты.
Длительность учитывается до микросекунды и не округляется; минимум — `1.00` ₽,
включая нулевую длительность. Итог округляется до копеек через `ROUND_HALF_UP`.
Лимит `9999999999.99` ₽ проверяется после округления. Неверные даты, ставка
или превышение итогового лимита приводят к `ValueError`.

Сервис возврата BERI-302-B фиксирует одно `ended_at` и вызывает:

```python
from apps.rentals.pricing import calculate_rental_cost

amount = calculate_rental_cost(
    rental.started_at, ended_at, rental.hourly_rate_applied
)
```

Сервис сохраняет `amount` в `Rental.final_amount` в транзакции закрытия аренды.
При ошибке расчёта аренда остаётся активной, осмотр и проблемы не сохраняются.
Полный контракт, допустимая ставка и порядок интеграции —
[Specification §6.5](docs/Specification.md#65-s3-p2--расчёт-стоимости-beri-307-a).

Проверка из `backend` с активным Python-окружением, без `.env`, Django settings и БД:

```powershell
python -B -m unittest apps.rentals.test_pricing -v
```

В S3-P2 прошли **10 из 10** тестов чистой функции. Сценарии S3-P1 с PostgreSQL
собраны в `apps.rentals.test_return`.

## S3-P4 — задолженность и полное погашение

Только владелец-клиент читает `GET /api/debts/` и `/api/debts/{uuid}/`.
`POST /api/debts/{uuid}/settle/` принимает только `idempotency_key`; сумму определяет
сервер по неизменной Rental.final_amount. Частичный платёж/подмена статуса или
средства отклоняются. Sandbox использует прежнюю PaymentMethod, сохранённую в Rental.
Её active/confirmed/ownership проверяются перед новым списанием; новые карты не добавлены.

Окончательный failed completed Rental создаёт open Debt ровно один раз; успешная
полная оплата атомарно переводит существующий долг в paid/settled_at. pending и
неизвестный результат оставляют долг открытым; первый pending без Debt не создаёт долг.
Повтор сохранённого pending не вызывает адаптер, иной ключ при pending отклоняется.
Для позднего результата есть только доверенный внутренний record_payment_result,
без публичного callback, polling, scheduler или автоматического повторного списания.

Адаптер прежний: по умолчанию PAYMENT_ADAPTER=disabled; synthetic test допустим
только при DEBUG=True, сценарий задаётся серверным PAYMENT_TEST_SCENARIO. Клиент
не передаёт succeeded/failed. Настройки/реквизиты/основная БД не менялись.
Открытый долг блокирует только новую выдачу существующей проверкой, а не возврат
или аккаунт. Код выдачи/возврата/расчёта и Frontend в этом пуле не изменяются.

Полный JSON, повторы и ошибки — [API](docs/API.md#s3-p4-debts-and-full-settlement-beri-303-c).
Тесты выполнять на собственной PostgreSQL17; результаты и ограничения —
[отчёт S3-P4](docs/s3-p4-report.md). Это локальная feature-ветка, не production payment.
