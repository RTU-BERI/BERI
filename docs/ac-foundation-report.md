# AC-FOUNDATION — результат подготовки общей учебной основы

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

Дата: **02.12.2026**, Europe/Moscow. Статус: **реализация каркаса подготовлена
к Code Review с оговорками**, не завершённый учебный продукт и не DONE до merge.
Новых commit/push/PR/merge не было; staging пуст.

## 1. Основание и Git

Изучены задание AC-FOUNDATION и утверждённый BERI_Academic_6_Pools_v1.1_Approved.md.
Последнее задание передаёт каркас/координацию P5, заменяя организационную запись
про P1 в исходном плане. Утверждённые бизнес-решения AC-DEC-01…16 не изменялись.
Все шесть бизнес-пулов этим заданием не реализуются; AC-P5 пока не начат.

Репозиторий RTU-BERI/BERI, origin https://github.com/RTU-BERI/BERI.git.
`git fetch origin` подтвердил точный origin/develop:
`35be058f6991b7d850876e9226eecc531a4ce14e` (merge PR27).
Commit существует и является предком origin/develop (в данном случае равен ему).
Ни локальной, ни remote учебной ветки до работы не было.
Созданы локальные academic/rental-contracts и feature/ac-foundation от этого SHA.
**Фактический HEAD обеих веток пока тот же SHA**, изменения не закоммичены.

Отдельный worktree на этом Mac:
`/Users/timur/Documents/Codex/2026-10-19/codex-backend-backend-django-docker-https/work/beri-ac-foundation`.
Главная локальная копия `/Users/timur/Projects/BERI` осталась на
feature/db-only-foundation, HEAD0de266b; её рабочее дерево не менялось.
Исходный develop/main и ветки остальных участников не переключались/не изменялись.
Целевой PR только feature/ac-foundation → academic/rental-contracts.

## 2. Исходная архитектура и переиспользование

В базе семь приложений,21 предметная модель, **12 проектных/30 общих миграций**.
Не восстанавливались исторические11: payments.0003 уже входит в базу.
Актуальные leaves: accounts.0002_employee, catalog.0003_protect_component_history,
payments.0003_payment_idempotency_key, inventory/pickup_points/reservations/rentals.0001_initial.

| Подсистема | Фактическая основа | Будущая адаптация владельца |
|---|---|---|
| Account/Employee | phone normalization, is_active, session/CSRF, Groups/Permissions, привязка ПВ | Переиспользовать без нового auth; status непрозрачный |
| Product/Tariff/ПВ | каталог, версии тарифов, наличие и Admin | P1 snapshot тарифа/товара/ПВ, P6 текущий UI |
| Reservation/Assignment | бронь60мин, актуальное назначение и история, cancel/expire | P1 договорный hold при pending/paid, coordinated expiry/cancel |
| ProductItem/осмотры | размещение, статусы, история Inspection/Problem, атомарная замена | P1 осмотр/замены оплаченного договора и attention без потери истории |
| Rental/issuance | фактическая выдача, default confirmed метод, действующий тариф | P1 paid→active, сохранённый договорный метод/тариф, прежние права ПВ |
| Rental/returns | фактический возврат, old hourly pricing | P1 active→completed, total_paid_amount, запрет pending extension |
| Payment/Debt | completed Rental, один pending/succeeded, owner-only погашение | P1 исключает договорную Rental из legacy charge; P2 отдельные таблицы |
| PaymentMethod | public writers закрыты; есть create_test_payment_method | P1 guard всех доступных writers; удалённые register/deactivate не восстанавливать |
| Sandbox | apps.payments.adapters, charge(operation_id, amount, idempotency_key) | P2 переиспользует вне DB atomic; адаптер не менялся |
| Frontend | существующий React/TypeScript/Vite, session API, employee/customer pages | P6 адаптирует договорные страницы позже |

Текущий lock order различается по legacy paths: booking Customer→Item;
inspection Actor/Employee→Product→ПВ→Item→Reservation/Assignments/location;
issue добавляет Customer до Item и PaymentMethod→Tariff после назначения;
return Actor/Employee→Product→Item→Rental; legacy payment Customer→Rental→Payment→Debt.
P1 должен взять общий advisory lock раньше любых исходных row locks на каждом
затронутом договорном пути. Один helper каркаса ещё не подключает legacy writers.
До этой интеграции рабочее создание договоров остаётся недоступным.

## 3. Созданные приложения и модели

| Приложение/владелец | Модели/таблицы |
|---|---|
| integrations / P5 | Organization/organization, ExchangeRate/exchange_rate |
| contracts / P1 | RentalContract/rental_contract |
| contract_payments / P2 | RentalExtension/rental_extension, ContractPayment/contract_payment |
| documents / P3 | RentalDocument/rental_document |
| telegram_integration / P4 | TelegramBinding/telegram_binding, TelegramLinkToken/telegram_link_token, RentalNotification/rental_notification, TelegramAction/telegram_action |

Каждое приложение имеет AppConfig, models, migrations, services, urls, tests,
Python packages и пустой Admin. Все зарегистрированы, но новые URLconf пусты:
не добавлены публичные заглушки, произвольная оплата, выдача PDF или bot routes.
`bot/` — структура/requirements/env-инструкция без запускаемых handlers.

Все десять сущностей имеют UUID PK; исторические FK/OneToOne используют PROTECT.
Статусы соответствуют контракту; деньги Decimal(12,2), курсы Decimal(20,8).
Положительные/конечные суммы, состояния/nullable dates, RUB, диапазон дней1..365,
уникальности создания/номеров/ключей и partial UNIQUE обеспечены SQL.
SQL CHAR(10/64) реализован через узкий FixedCharField, не подменён VARCHAR.
Telegram хранит hash, не сырой link-token, проверяет положительные равные личные ID.
Реализованы partial UNIQUE активных связей по обеим сторонам и дедупликация уведомлений.

Все новые public instance/queryset/bulk/reverse writers закрыты общим guarded
base manager. Это не обещание защиты от raw SQL/private ORM. Пулы должны добавить
узкие доверенные writers, validation и блокировки; глобально снимать guard нельзя.
JSON snapshots пока защищены от записи через публичный ORM; их структуру и
соответствие бизнес-фактам должны проверять будущие сервисы.

## 4. Миграции и граф

Добавлено **пять initial migrations и одна корректирующая**, всего18 проектных/
36 общих миграций.31 предметная модель;40 физических таблиц вместе с9 infrastructure.

- integrations.0001_initial: Organization/ExchangeRate.
- contracts.0001_initial: RentalContract; зависит от integrations.0001 и исходных моделей.
- contract_payments.0001_initial: Extension/Payment; зависит от contracts/payments.
- documents.0001_initial: Contract + ContractPayment/Extension.
- telegram_integration.0001_initial: Contract + Account.
- integrations.0002_remove_organization_ac_org_kpp_valid: снимает введённый на
  первом локальном проходе лишний digits-only CHECK КПП. Утверждённый контракт
  задаёт VARCHAR(9), default'', UNIQUE(inn,kpp), но не этот regex. Локальная initial
  уже применялась при первой проверке, поэтому оставлена без переписывания;
  исправление оформлено новой миграцией без изменения данных.

Ни одна исходная применённая миграция или каноническая модель не изменена.
Граф проверен Django, циклов нет. RentalContract не содержит FK на P2/P3/P4;
contracts runtime не импортирует эти приложения. Общие тестовые factories
находятся вне P1 в apps/academic_test_support.py.

## 5. Сервисные и HTTP-контракты

[academic-contracts.md](academic-contracts.md) содержит полный утверждённый §4:
AC-DEC, поля, состояния, snapshots, граф, P1↔P2, все HTTP маршруты/JSON/DTO/errors,
Telegram routes/auth/rate limits, external IO и env. Это будущие контракты,
не отчёт о готовых бизнес-операциях.

В apps.contracts.services объявлены ContractError и12 обязательных P1 функций
с точными keyword-only аргументами. Они выбрасывают NotImplementedError.
Также объявлены будущие операции P2/P3 и локальные P5 snapshot/token functions.
Единственная рабочая новая операция — academic_mutation_lock(): проверяет default
PostgreSQL/atomic, выполняет SELECT pg_advisory_xact_lock(42612026,1), удерживает
lock до outer commit/rollback. Никаких HTTP/charge/storage под ним каркас не делает.

Синтетические JSON DTO в fixtures/academic предназначены P4/P6, не production
ответы и не доказательство оплаты/DaData. Telegram-пример исключает party/lessor
snapshots. Общие test factories переиспользуют прежние LegacyFixtures, создают
Account/Employee/ПВ/Product/Item/Tariff/PaymentMethod и все новые предметные факты
только в disposable PostgreSQL test_*; runtime/dev-endpoint не добавлен.

## 6. Изолированное окружение и зависимости

Compose file compose.academic.yaml, project **beri-academic**, container
beri-academic-db-1, volume **beri-academic_academic_postgres_data**, loopback55433.
DB **beri_academic**, пользователь beri_academic, PostgreSQL **17.11**.
Основной beri-local-db-1/volume beri-local_postgres_data не запускались и не менялись.
Основной контейнер остался exited, ID990862f2d3ae740c766074330bf031fb368c1eecb6330b5b80a536db9cadecf5.

Локальный backend/.env создан только в новом worktree, mode0600, с отдельно
сгенерированными секретами. Их значения не включены в отчёт/Git/архив.
Private document root на этом Mac:
`/Users/timur/Documents/Codex/2026-10-19/codex-backend-backend-django-docker-https/work/ac-foundation/private-documents`
(mode0700, вне checkout). Новых PDF нет.

config.settings отказывает при DB_NAME!=beri_academic, основном порте55432,
либо private-root внутри checkout. Test DB фиксирована test_beri_academic.
Перед migrate выполнен SELECT current_database/current_user/version на учебном
соединении. Для clean/upgrade созданы только собственные дополнительные БД
beri_academic_clean и beri_academic_upgrade_final в этом же изолированном PostgreSQL.
Первая промежуточная проверка также оставила beri_academic_upgrade; ничего из
пользовательских БД/volumes не удалялось. Django test DB штатно удаляется runner.
В учебной runtime DB оставлены только синтетические legacy данные smoke/E2E.

Python **3.13.16**, Django5.2.18, DRF3.18.3, psycopg3.3.6, django-environ0.14.0.
Отдельные ignored .venv и bot/.venv; системное окружение/прежний venv не изменялись.
Пакетные версии проверены установкой/импортом: **ReportLab5.1.3**, **aiogram3.34.0**,
**httpx0.29.0**. Оба pip check PASS; ReportLab прошёл in-memory PDF dependency smoke
(это не реализация PDF P3). Старые pins сохранены. Backend внешнего HTTP клиента
не добавляет — P5 использует stdlib. Бот/интеграции не запускались, ключи не требовались.
TELEGRAM_BOT_TOKEN есть только в bot/.env.example, Django его не читает.

## 7. Фактически выполненные проверки

| Проверка | Результат текущей реализации |
|---|---|
| Django system check | PASS,0 issues |
| makemigrations --check --dry-run | PASS,No changes detected |
| showmigrations | PASS,все36 applied на beri_academic |
| migrate --plan | PASS,No planned migration operations |
| Clean PostgreSQL17 | PASS,36 migrations/40 tables |
| Upgrade30→36 на отдельной копии схемы | PASS,старые columns/constraints/indexes идентичны, sentinel сохранён |
| Полный Backend | **954/954 PASS**,114.190s,905 прежних+49 новых, без skipped |
| Новые приложения отдельно | **49/49 PASS**,6.864s |
| PostgreSQL concurrency | PASS: advisory serialization/rollback; реальные гонки pending Payment, Extension, TelegramBinding |
| pip check Backend/bot | PASS/PASS |
| npm ci | PASS,предупреждение audit ниже |
| Frontend production build | PASS,исходники/lockfile не менялись |
| Полный штатный Playwright | **140 passed,1 failed,16 skipped**,не GREEN |
| Повтор упавшего UI теста5 раз | **3 passed,2 failed**,воспроизводимая нестабильность |
| git diff --check | PASS |
| Исходная модель/миграции/сервисы | SHA256 byte-preservation PASS |
| Секреты | pattern/manual-diff scan: секретов в потенциально публикуемых файлах не найдено; это не абсолютная гарантия |

Playwright:157 найденных тестов, retries0, существующий Chrome. Из140 успешных:
**4 real HTTP/UI** (каталог, карточка/наличие, регистрация/login/session/logout и
неверный телефон), **133 mocked UI/API**, **3 mixed auth UI** (реальный me/CSRF с
подменой отдельных ответов). Это не договорный end-to-end, которого в каркасе нет.

**Неразрешённый дефект исходного UI/test:** frontend/e2e/reservations-create.spec.ts:157,
`mocked: keyboard confirmation and existing button/select styles`. После клавиатурного
выбора ПВ Tab ожидает focused у «Забронировать», но кнопка ещё disabled при асинхронном
получении availability. Полный прогон1failure, повтор3/5pass2/5fail. Backend API
в этом тесте подменён; Frontend и E2E byte-identical базе. Передать P6, не исправлять
здесь тест или бизнескод для искусственного GREEN.

16 skipped: employee-live5, employee-return-live7, rentals-live3, reservations-live1.
Нужны их отдельные приватные manifests/env и специализированные синтетические
исходные состояния. Эти запуски не выдаются за пройденные; старые fixtures имеют
собственные префиксы DB и нельзя обходить их guard либо направлять на основную beri.
Сохранённые905 Backend-тестов покрывают соответствующие сервисы, но не заменяют эти live UI.

Первые незавершённые прогоны не скрыты: начальная ошибка max_length reminder_10d
исправлена до генерации миграций; в первом target run были7 ошибок новых factories/
ожидания SQL NaN, исправлены без ослабления ограничений. Промежуточный full953/953
до удаления лишнего CHECK не является финальным результатом; финальный —954/954 выше.

## 8. Code Review, Security Review и сохранность

Два отдельных read-only агента фактически прочитали diff: архитектурный Code Reviewer
и Security Reviewer. Они не меняли файлы/Git/БД, не запускали собственные тесты/сеть.
Их review — независимое статическое чтение, не внешнее human approval.
Финальная повторная сверка закрыла все четыре замечания Code Review; новых
actionable замечаний каркаса нет. Проверены98 локальных Markdown-ссылок: missing0
(это проверка файлов, не внешних URL и не всех anchor-целей).

Устранены замечания Code Review:
1. active/completed Contract и Rental фабрики используют один confirmed synthetic метод.
2. Убран неутверждённый digits-only CHECK КПП новой migrations.0002.
3. Добавлена запись1.2.14→1.3.0 в Change Log и актуальная учебная база; прежние метаданные
   явно обозначены историческими.
4. Cross-pool factories перемещены в нейтральный academic_test_support.

Security Review в границах каркаса не нашёл actionable дефектов; подтверждены
закрытые новые routes/Admin/writers, SQL guards, hash-only Telegram и изоляция.
Это не проверка отсутствующих бизнес-сервисов P1–P6 и не банковский аудит.

**Отдельное предупреждение существующего стека:** npm audit возвращает2 high entries
react-router и react-router-dom7.18.4 (одна цепочка зависимостей). Advisory:
[SSR DoS](https://github.com/advisories/GHSA-2rq8-3rm6-2w8f) и
[turbo-stream deserializer](https://github.com/advisories/GHSA-qhgm-jj2j-75wj).
Registry audit предлагает react-router-dom7.18.7. Автоматическое обновление/force fix
не выполнялось. Проект использует browser SPA; эксплуатация указанными путями
этой проверкой не доказана. До развёртывания отдельно оценить применимость и
согласовать узкий patch P6. Не объявлять весь стек security-clean.

269 исходных tracked файлов сверены SHA256 с35be058: **258 побайтно неизменны**,
изменены ровно11 предусмотренных исходных файлов;43 защищённых model/migration/
manager/validator/service/adapter/issuance/return/pricing файлов идентичны базе.
В55 старых test-файлах сохранены все test method IDs. Четыре старых файла изменены
только в структурных assertions (31model/36migrations/10newtables); проверки старых
полей/ограничений/авторизации не удалялись. Frontend полностью byte-identical.
.env,venv,node_modules,dist,test-results игнорируются, staging пуст.

## 9. Передача пулов и ограничения готовности

P5 owns общий каркас/интеграцию, затем отдельный AC-P5. P1 owns lifecycle/legacy guards,
P2 финансовые операции после P1, P3 PDF из сохранённых фактов, P4 бот/уведомления,
P6 страницы и live-интеграция. P1 не зависит от P2. Не создавать повторные модели
и initial migrations после merge. Любые изменения общих контрактов через координатора.

Открытых новых бизнес-решений каркас не вводит. До рабочей demo остаются:
- P1: полная проверка snapshots/ownership, формулы/refs, все hold/expiry/cancel/issue/
  return/attention/PaymentMethod/legacy payment writers под общим lock.
- P2: idempotency, charge вне atomic, trusted resolution pending, atomic finalize.
- P3: приватный PDF, подтверждённые события, кириллица/лицензия шрифта/IO recovery.
- P4: service auth, TTL/token consume, private chat, throttles, sending/unknown и scheduler.
- P5: настоящие DaData/ЦБ clients, bounded IO/fallback, keys/live smoke.
- P6: договорные страницы, mock+live после интеграции; существующий keyboard race,
  применимость зависимостных advisory и отсутствующие16live запуска.

Не объявлять основной учебный поток готовым. Все контракты утверждены, но сервисы
и новые HTTP endpoints пока намеренно не работают. Прочие найденные особенности
основного БЕРИ не рефакторились. Нет commit/push/PR/merge. Готовность каркаса —
**для review с явно указанными тестовыми/зависимостными оговорками**.

## 10. Запуск и Git-передача

Точная настройка — [academic-setup.md](academic-setup.md). На этом Mac:

```bash
cd /Users/timur/Documents/Codex/2026-10-19/codex-backend-backend-django-docker-https/work/beri-ac-foundation
source .venv/bin/activate
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-academic up -d --wait
cd backend
python manage.py check
python manage.py migrate --plan
```

Перед началом будущих миграций повторить SELECT current_database/current_user.
Основной compose.yaml не запускать для учебной ветки. Серверы тестового UI остановлены;
учебный PostgreSQL после проверки остановлен с сохранением отдельного volume/данных.

Предлагаемое сообщение commit (выполнить только после согласования):
`feat(academic): prepare shared foundation for rental contracts`.
После согласованного commit пользователь вручную публикует:

```bash
git push -u origin academic/rental-contracts
git push -u origin feature/ac-foundation
```

PR base academic/rental-contracts, compare feature/ac-foundation; не develop/main.
Заголовок: `feat(academic): prepare shared foundation for rental contracts`.
Описание: пять приложений,10 моделей,5initial+1corrective, изоляция, contracts/fixtures,
954Backend/49target/build; Playwright140pass1fail16skip и2npmhigh явно указать;
нет бизнес-пулов/внешних интеграций, канонические21model/12migrations сохранены.
После проверенного merge участники создают свои feature от origin/academic/rental-contracts.

## 11. Точный список файлов для review/staging

Ни одна команда git add не выполнялась. Список включает только исходные изменения
и новые файлы каркаса, без локальных секретов/зависимостей/артефактов:

```text
README.md
backend/.env.example
backend/apps/academic_support.py
backend/apps/academic_test_support.py
backend/apps/accounts/tests.py
backend/apps/catalog/test_catalog_models.py
backend/apps/contract_payments/__init__.py
backend/apps/contract_payments/admin.py
backend/apps/contract_payments/apps.py
backend/apps/contract_payments/migrations/0001_initial.py
backend/apps/contract_payments/migrations/__init__.py
backend/apps/contract_payments/models.py
backend/apps/contract_payments/services.py
backend/apps/contract_payments/tests.py
backend/apps/contract_payments/urls.py
backend/apps/contracts/__init__.py
backend/apps/contracts/admin.py
backend/apps/contracts/apps.py
backend/apps/contracts/migrations/0001_initial.py
backend/apps/contracts/migrations/__init__.py
backend/apps/contracts/models.py
backend/apps/contracts/services.py
backend/apps/contracts/tests.py
backend/apps/contracts/urls.py
backend/apps/documents/__init__.py
backend/apps/documents/admin.py
backend/apps/documents/apps.py
backend/apps/documents/migrations/0001_initial.py
backend/apps/documents/migrations/__init__.py
backend/apps/documents/models.py
backend/apps/documents/services.py
backend/apps/documents/tests.py
backend/apps/documents/urls.py
backend/apps/integrations/__init__.py
backend/apps/integrations/admin.py
backend/apps/integrations/apps.py
backend/apps/integrations/migrations/0001_initial.py
backend/apps/integrations/migrations/0002_remove_organization_ac_org_kpp_valid.py
backend/apps/integrations/migrations/__init__.py
backend/apps/integrations/models.py
backend/apps/integrations/services.py
backend/apps/integrations/tests.py
backend/apps/integrations/urls.py
backend/apps/payments/test_financial_models.py
backend/apps/rentals/test_models.py
backend/apps/telegram_integration/__init__.py
backend/apps/telegram_integration/admin.py
backend/apps/telegram_integration/apps.py
backend/apps/telegram_integration/migrations/0001_initial.py
backend/apps/telegram_integration/migrations/__init__.py
backend/apps/telegram_integration/models.py
backend/apps/telegram_integration/services.py
backend/apps/telegram_integration/tests.py
backend/apps/telegram_integration/urls.py
backend/config/settings.py
backend/config/urls.py
backend/requirements.txt
bot/.env.example
bot/README.md
bot/__init__.py
bot/requirements.txt
compose.academic.yaml
docs/API.md
docs/Specification.md
docs/ac-foundation-report.md
docs/academic-contracts.md
docs/academic-setup.md
fixtures/academic/README.md
fixtures/academic/contract-paid.json
fixtures/academic/documents-pending.json
fixtures/academic/extension-quote.json
fixtures/academic/extension-succeeded.json
fixtures/academic/organization.json
fixtures/academic/payment-extension-succeeded.json
fixtures/academic/payment-initial-succeeded.json
fixtures/academic/telegram-contracts.json
fixtures/academic/telegram-extension-quote.json
fixtures/academic/telegram-notifications-claim.json
fixtures/academic/telegram-unlinked.json
```

Всего: 79 файлов; из них 11 изменённых tracked и 68 новых untracked.
