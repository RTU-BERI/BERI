# S3-P6 — Desktop-интерфейс аренд и оплаты клиента

Проверено **01.12.2026** (Europe/Moscow). Ветка `feature/s3-p6-rentals-ui`;
база и HEAD до коммита: `e4093ed708d0b552ea1add65bb6ccc95821d3372`
(`origin/develop`, merge PR #26). Реализованы BERI-304-B и BERI-304-C;
рабочее дерево готово к независимому ревью и пользовательской приёмке.
**Пул не DONE до приёмки и merge обеих задач.** После просмотра результата
пользователь 01.12.2026 разрешил публикацию ветки и создание PR. Merge не
разрешён и не выполнялся. Результаты ниже относятся к проверенному коду до публикации.

## Аудит и согласование

Исходный worktree S2-P3 чистый, ветка `feature/s2-p3-reservations-ui`, HEAD
`0f74bda9c2b58036305591fc7817e56c400fffad`; он не переключался и не менялся.
Проверены status, remote, HEAD, branches и worktree list. Отдельной ветки
S3-P6 локально/на сервере не было; новый worktree создан от свежего develop:
`C:\Users\Victoria\Documents\Codex\2026-12-01\beri-s3-p6\BERI`.
Прежняя незакоммиченная копия S1 также не менялась. Второй frontend-проект
не создавался: расширено приложение этого репозитория.

Прочитаны действующий AGENTS.md источника проекта, README, Specification
1.2.13, API, auth/accounts, отчёты S2-P3/S3-P4/S3-P5, план в Downloads/Telegram
Desktop (§S3, S3-P6, DoD), URL/views/serializers/permissions/services и источники
главной спецификации/Backend-контекста. Источники и приложенный план read-only;
исторические TODO/даты не заменяли проверку GitHub. Отчёты коллег сохранены.

GitHub проверен чтением REST metadata, git fetch/ls-remote и обсуждений
PR #22/#25/#26. Все зависимости уже merged в develop:

| Зависимость | PR | Head | Merge, UTC |
|---|---|---|---|
| S2-P3, бронирования UI | [#18](https://github.com/RTU-BERI/BERI/pull/18) | feature/s2-p3-reservations-ui | 29.11 12:19:16 |
| BERI-301-C, выдача/Rental | [#19](https://github.com/RTU-BERI/BERI/pull/19) | feature/s2-p5-rental-start | 29.11 12:51:42 |
| Employee issue UI | [#20](https://github.com/RTU-BERI/BERI/pull/20) | feature/s2-p6-employee-issue | 29.11 13:09:52 |
| BERI-303-A, sandbox | [#21](https://github.com/RTU-BERI/BERI/pull/21) | feature/303-payment-adapter | 29.11 13:10:33 |
| BERI-303-B, attempts | [#22](https://github.com/RTU-BERI/BERI/pull/22) | feature/303-payment-service | 29.11 13:10:52 |
| BERI-307-A, расчёт | [#23](https://github.com/RTU-BERI/BERI/pull/23) | feature/s3-p2-rental-cost | 29.11 14:57:08 |
| BERI-302-A/B, возврат | [#24](https://github.com/RTU-BERI/BERI/pull/24) | codex/s3-p1-rental-return | 29.11 15:39:52 |
| Employee return UI | [#25](https://github.com/RTU-BERI/BERI/pull/25) | feature/s3-p5-employee-return | 01.12 05:01:25 |
| BERI-303-C, долги | [#26](https://github.com/RTU-BERI/BERI/pull/26) | feature/s3-p4-debt-settlement | 01.12 06:52:50 |

Все closed/merged, не draft; открытых PR при аудите не обнаружено. Для #18–26
REST reviews=[], check-runs=0, commit statuses=0: это отсутствие опубликованных
approvals/checks, **не CI PASS**. Видимые rules develop: deletion и
non_fast_forward; неизвестные частные требования approvals не предполагаются.
Повторные REST-запросы достигли анонимного rate limit; обсуждения дополнительно
прочитаны с публичных страниц. Сертификаты не отключались, токены не использовались.
Последняя сверка remote develop после реализации: тот же `e4093ed`.

На этой базе не было Customer Rental GET и истории Payment: #22 — сервис
попыток, #25 — Employee reads, #26 — Debt API. Клиенту нельзя использовать
Employee API. После проверки проекта и GitHub подготовлен конкретный контракт;
пользователь отдельно разрешил: **«Да, разрешаю эти два защищённых GET и их
тесты»**. Реализованы только эти read endpoints и тесты. Модели, миграции,
финансовые сервисы, выдача/возврат и Employee UI не менялись.
Подробная граница — [согласование и контракт](s3-p6-backend-contract-request.md).

## BERI-304-B — активные аренды и история

- Раздел `/my-rentals` и клиентская ссылка «Мои аренды» в существующей навигации;
  безопасный возврат туда после входа. На одной странице разделены active/history.
- Только собственные Rental: ID, товар со ссылкой, изображение/существующая
  заглушка, ПВ/адрес, статус, начало, окончание, длительность, тариф при выдаче,
  сохранённый сервером итог. Бронирования не дублируются и не становятся арендой.
- Тариф берётся из `hourly_rate_applied`, а не из текущего каталога. Деньги
  форматируются существующим `formatDecimal` без float. `0.00` отображается
  как ноль; null — неизвестный/будущий итог, не «бесплатно».
- Длительность вычисляется только для показа из start/end. Для active используется
  ориентировочное время HTTP Date с monotonic clock; fallback на время устройства
  обозначен. Таймер очищается при уходе. Ни расчёта стоимости, ни TTL брони нет.
- Справочники товара/ПВ загружаются один раз и независимо. При их отказе аренда
  остаётся с ID и заглушкой, без выдуманного названия/адреса.
- Loading/empty/error/retry, anonymous, Employee, истёкшая сессия, 403, частично
  неизвестные сведения и защита от позднего ответа после logout/смены аккаунта.
  При ошибке обновления ранее полученные сведения явно обозначены как старые.

## BERI-304-C — sandbox-оплата и долг

- У завершённой аренды отдельно показаны её статус, последний результат оплаты,
  история всех публичных попыток и Debt open/paid/null. Pending не означает отказ;
  failed не возобновляет аренду и начисление времени. При пустой истории успех
  не предполагается. Подробная причина отказа API не раскрывается: текст безопасный
  и общий, без provider details.
- Свои долги с суммой, датами, последним payment_status, якорем из карточки аренды
  и возможностью полного погашения по существующему API. Нет произвольной суммы,
  частичной оплаты, ввода карт или новой первичной оплаты.
- Отдельное подтверждение показывает серверную сумму, фокус ставится на
  «Не оплачивать». Синхронный guard блокирует двойное подтверждение до render;
  обновление списка долгов недоступно во время операций карточек.
- После POST выполняется GET долга, после проверки обновляются Rental/Payment.
  Ошибка сверки блокирует следующее погашение. Pending позволяет только GET;
  неизвестный ответ не становится failed и не порождает долг на клиенте.
- При неизвестном исходе повтор возможен только явно и с тем же literal
  `idempotency_key`; новый ключ — после окончательного failed. Нет auto-POST.
  Контекст хранится в памяти по account/debt, сохраняется при внутренних переходах,
  очищается при logout/смене аккаунта. Поздний GET не разблокирует отправляемый POST.
- Исторический failed replay после paid не открывает долг и не переписывает latest
  succeeded. Запоздалые приватные ответы не восстанавливают предыдущий аккаунт.

Рублёвая метка переиспользует формат проекта; отдельного currency в API нет.
Ни суммы, ни валюта в Backend не менялись. Рабочий UI получает только HTTP-данные,
демонстрационные ответы/ветки и тестовые сценарии в него не встроены.

## Фактический HTTP-контракт и безопасность

Полный контракт — [API](API.md#approved-customer-rental-reads).

| Метод | Путь | Результат |
|---|---|---|
| GET | `/api/rentals/` | Own array, без пагинации, `-started_at,pk` |
| GET | `/api/rentals/{uuid}/` | Одна своя аренда, чужая/отсутствующая —404 |
| GET | `/api/debts/` | Own array, без пагинации, `-created_at,pk` |
| GET | `/api/debts/{uuid}/` | Один свой долг, без write/reconciliation |
| POST | `/api/debts/{uuid}/settle/` | Только `{idempotency_key}`;200 terminal,202 pending |

Rental: `id,reservation_id,product_id,pickup_point_id,status,started_at,ended_at,
hourly_rate_applied,final_amount,payments,debt`. status active/completed;
active end/итог null. В БД completed требует итог; UI защитно обрабатывает его
отсутствие. Деньги — Decimal strings numeric(12,2), ставка/платёж/долг положительны.
Payment: `id,amount,status,created_at,resolved_at`, сортировка `created_at,pk`.
Debt: `id,rental_id,amount,status,created_at,settled_at,payment_status`.
pending resolved_at null; open settled_at null; debt и payment_status могут
отсутствовать по контракту. UI проверяет runtime структуру/UUID/ID/даты/суммы/
статусы/дубликаты/связь долга с арендой, сохраняет только публичные поля.

Новые GET явно используют SessionAuthentication, существующие IsClientOwner и
ClientOwnedQuerysetMixin, свежий active Customer и ownership через Reservation.
Аноним/неактивный/Employee —403; staff/superuser не обходят ownership. Методы
записи —405 с сохранением CSRF. Поля клиента/работника, payment method, provider
IDs, токены, ключи идемпотентности и raw failure/exception не выдаются.

Rental/Payment/Debt читаются одним PostgreSQL SELECT: коррелированные JSON
subqueries дают один согласованный снимок, включая Decimal как строки.
Нет N+1, финансовых/физических write locks и побочных действий на GET.
Concurrency-тест проверяет чтение во время завершения sandbox-попытки.

Для settle ключ — непустая literal string<=255 без trim/casefold; генерируемый
`debt:<random UUID>` просто допустимая строка, не контракт UUID бронирования.
Backend выбирает полную сумму и сохранённое средство. Same key возвращает ту же
попытку; новый во время pending —409. Ответ содержит Debt и публичный Payment;
requested payment может отличаться от latest payment_status на старом replay.
400 — input,403 — auth/CSRF/роль,404 — чужой/отсутствующий долг,409 — конфликт,
503/сетевая ошибка — исход может быть неизвестен. Сырые ошибки не показываются.

## Свежие проверки 01.12.2026

| Проверка | Результат |
|---|---|
| TypeScript + Vite production build | PASS,66 modules |
| Общий Playwright, один worker, retries0 | **144/144**,318.229с; skipped/unexpected/flaky0 |
| Из них полностью mocked | **134**:99 прежних регрессий +35 новых (22 debts +13 rentals/history) |
| Из них live/mixed | **7 real** (2 auth +2 catalog/product +3 S3-P6), **3 mixed auth** |
| Новые Customer GET Backend tests | **13/13**,4.171с; также включены в полный прогон |
| Полный Backend на собственной тестовой PostgreSQL | **905/905**,349.850с,OK; failures/errors/skips0 |
| Django check | PASS,0 issues |
| Миграции на новой пустой PostgreSQL | PASS,30 существующих migrations |
| makemigrations --check --dry-run | PASS,No changes detected |
| git diff --check; защищённые файлы vs base | PASS |

Финальный браузерный прогон начат 01.12 в16:05:27UTC (19:05:27MSK).
Отдельные ранние прогоны118/22/35/9 и892 не подменяют итоговые144/905.
Проверены каталог, товар, API-клиент, auth, бронирование/история, выдача/возврат
сотрудника и новый раздел. Основные новые cases: active/completed, null/0,
историческая ставка, ошибка/повтор, неизвестные контракты, все финансовые статусы,
double click, lost response/replay, конкурентный stale GET, смена аккаунта/logout,
CSRF, ownership, keyboard focus и неизменность computed styles общей оболочки.

Команды из frontend (штатные эквиваленты):

```powershell
npm run build
npm run test:e2e -- e2e/catalog.spec.ts e2e/product.spec.ts e2e/api-client.spec.ts e2e/reservations-create.spec.ts e2e/reservations-list.spec.ts e2e/employee.spec.ts e2e/employee-return.spec.ts e2e/rentals.spec.ts e2e/rental-history.spec.ts e2e/rentals-live.spec.ts e2e/auth.spec.ts e2e/catalog-live.spec.ts e2e/product-live.spec.ts --max-failures=3
```

Фактически использованы существующий Node24.22.1 и прямые команды
`node node_modules/typescript/bin/tsc --noEmit`,
`node node_modules/vite/bin/vite.js build`,
`node node_modules/@playwright/test/cli.js test ...`; npm отсутствует в PATH.
Существующие node_modules скопированы в новый worktree с тем же package-lock;
npm ci/установка библиотек в этой работе не заявляются. Chromium HeadlessShell,
Desktop1440×1000, `BERI_E2E_BROWSER=''`, PLAYWRIGHT_BROWSERS_PATH на существующий
локальный cache; политики Chrome/Edge не менялись.

Backend — существующий Python3.13.17/Django5.2.18/psycopg3.3.6 и PostgreSQL17.11.
Через внешний `verification/runtime.py` выполнены эквиваленты команд backend:

```powershell
python manage.py check
python manage.py migrate --noinput
python manage.py makemigrations --check --dry-run
python manage.py test apps.rentals.test_customer_reads --noinput --verbosity 1
python manage.py test --noinput --verbosity 1
```

### Настоящие Django/PostgreSQL

Создан собственный cluster `verification/pgdata`, loopback127.0.0.1:55446,
role beri_s3p6, случайные credentials в ignored backend/.env. Первый частичный
прогон использовал `beri_s3p6_20261201`; окончательный прогон — заново созданную
пустую `beri_s3p6_20261201_final` с30 миграциями и новым private manifest.
Test runner использовал отдельную test DB. Чужие/командные базы не подключались,
прошлые данные не сбрасывались. Seed отказывается от непустой/нелокальной БД.

Три S3-P6 live-теста не содержат page.route/HTTP подмен:

1. Вход через UI, свои долги, pending без повторной оплаты, подтверждение и
   двойной клик → один POST, настоящий succeeded/paid, GET/reload.
2. Отдельные customer/foreign/employee/anonymous contexts:403/404, CSRF,
   запрет суммы клиента400, same-key pending202, новый ключ409, два конкурентных
   POST и replay с одним Payment UUID, приватность публичного ответа.
3. Своя active Rental → настоящий возврат в существующем Employee UI →201,
   completed и серверная стоимость → первичный sandbox failed → open Debt →
   полное клиентское погашение → succeeded/paid и обновлённая история Rental.
   Ставка125.50 и final_amount сверены с настоящим detail GET; итог после оплаты
   не изменился. Чужая Rental —404, Employee Customer GET —403.

Важно для интерпретации третьего теста: существующий возврат не вызывает
первичный платёж автоматически, и initial-payment HTTP endpoint отсутствует.
После настоящего браузерного возврата тест вызывает существующий trusted
`create_payment_attempt` через guarded synthetic setup `rentals_live_decline.py`
с серверным sandbox failed. Это реальный сервис/БД, без подмены ответа Django,
**но не автоматическая интеграция первичной оплаты с возвратом**. Её изменение
не входит в два разрешённых GET. Начальные синтетические данные также создаются
штатными services бронь→осмотр→выдача→возврат/расчёт→sandbox, не raw финансовыми
записями. Реальных карт и банка нет.

### Визуальная проверка и клавиатура

Просмотрены PNG нового списка с active/history и раскрытой историей (mocked),
live completed/pending/paid, подтверждения погашения и существующего каталога.
Использованы прежние фон, палитра, шрифты, кнопки, заглушки, скругления и отступы.
Горизонтального overflow при1440 нет. Проверены Tab/Shift+Tab, навигация,
раскрытие истории с клавиатуры, начальный фокус «Не оплачивать» и возврат после
отмены. Computed styles header/footer/brand совпали до/после перехода.
Это browser-проверка и просмотр PNG, не независимый a11y audit.

Глобальные `style.css` и `catalog.css` идентичны базе; SHA-256:

```text
style.css   5B596A0D9BE85355202EE385AFA5ABECA2DBA8FBD2A0C53694EB998DF322C89D
catalog.css 159B9FF70CB3E55AC95A1A22A1DA0C59F9B82A840B29003D11EFABDA6D625E4E
```

Все новые CSS-селекторы ограничены rentals-page. Сохранены скриншоты в
`frontend/test-results/` и внешнем `../outputs/`: `rental-history-desktop.png`,
`rental-history-live-desktop.png`, `rentals-live-confirm.png`,
`rentals-live-desktop.png`, `catalog-live-desktop.png`. Они не входят в Git diff.

## Файлы и diff

Созданы19 файлов:

```text
backend/apps/rentals/customer_reads.py
backend/apps/rentals/test_customer_reads.py
frontend/src/features/rentals/types.ts
frontend/src/features/rentals/api.ts
frontend/src/features/rentals/operations.ts
frontend/src/features/rentals/PaymentState.tsx
frontend/src/features/rentals/DebtCard.tsx
frontend/src/features/rentals/MyRentalsPage.tsx
frontend/src/features/rentals/RentalCard.tsx
frontend/src/features/rentals/RentalsList.tsx
frontend/src/features/rentals/rentals.css
frontend/e2e/rentals-fixtures.ts
frontend/e2e/rentals.spec.ts
frontend/e2e/rental-history.spec.ts
frontend/e2e/rentals-live.spec.ts
frontend/e2e/rentals_live_fixture.py
frontend/e2e/rentals_live_decline.py
docs/s3-p6-backend-contract-request.md
docs/s3-p6-report.md
```

Изменены7 существующих файлов:

```text
backend/apps/rentals/urls.py
frontend/src/App.tsx
frontend/src/features/auth/LoginPage.tsx
README.md
docs/API.md
docs/auth.md
docs/Specification.md
```

urls — только2 GET; App — маршрут/ссылка и очистка context; Login — только
дополнительный безопасный returnTo. Документация — фактический контракт/статус,
PATCH1.2.13→1.2.14. AuthProvider/shared API, финансовые сервисы, модели/миграции,
Employee/reservations/product/catalog, global CSS, package/lockfile не менялись.

Внешний `../outputs/BERI-S3-P6.patch` включает tracked diff и все новые файлы;
проверен `git apply --reverse --check`, без применения/индексации.
`BERI-S3-P6-files.zip` содержит только26 изменённых/новых файлов.
Env, credentials, private manifest, DB, runtime, node_modules/build/test-results
не включены. Внешние verification JSON/logs сохраняют доказательства прогонов.

## Запуск и проверка Викой

Открыть новый worktree, не старую S2/S1-копию. На этой машине окружение уже
подготовлено; private manifest лежит вне Git и содержит учебные credentials:
`C:\Users\Victoria\Documents\Codex\2026-12-01\beri-s3-p6\verification\live-fixture-final.json`.
Входить ролью customer; employee нужен для существующего экрана возврата.
Новые данные создавать для обычного просмотра не требуется. После live-прогона
долги в основном paid, один pending; все собственные аренды уже completed.
Скриншот active/history и mocked-тесты сохраняют проверку активного состояния.

Для запуска подготовленного local окружения в разных терминалах PowerShell:

```powershell
$taskRoot = 'C:\Users\Victoria\Documents\Codex\2026-12-01\beri-s3-p6'
$taskPython = 'C:\Users\Victoria\Documents\Codex\2026-11-03\beri-108-b-feature-s1-p6\work\BERI\.local-s1-p6\venv\Scripts\python.exe'
# Только если собственный PostgreSQL ещё не запущен:
& $taskPython "$taskRoot\verification\runtime.py" start
# Терминал 1, Django:
& $taskPython "$taskRoot\verification\runtime.py" server
```

```powershell
cd C:\Users\Victoria\Documents\Codex\2026-12-01\beri-s3-p6\BERI\frontend
# При Node в PATH и уже имеющихся зависимостях:
node node_modules/vite/bin/vite.js --host localhost
```

На машине Node расположен в
`C:\Users\Victoria\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe`.
На другом компьютере — штатные `npm ci`, `npm run dev`, своя PostgreSQL/env и
`python manage.py run_local_demo 127.0.0.1:8000 --noreload` по auth.md.
Открыть `http://localhost:5173/my-rentals`, войти Customer из private manifest,
сверить историю/суммы/долги, раскрыть попытки и пройти кнопки Tab. Аноним видит
переход ко входу; Employee не получает клиентские чтения. При уже работающих
localhost5173/8000 не запускать второй экземпляр сервера.

Для нового полного live-прогона нужна новая собственная пустая PostgreSQL
`beri_s3p6_*`,30 текущих миграций, DEBUG=True и только loopback hosts,
PAYMENT_ADAPTER=test/PAYMENT_TEST_SCENARIO=succeeded. Разрешить штатную локальную
demo-регистрацию по auth.md, без отключения session/CSRF. Задать новый абсолютный
BERI_RENTALS_LIVE_FIXTURE вне repo и BERI_LIVE_ISOLATED=1, из backend:

```powershell
python manage.py shell -c "exec(open('../frontend/e2e/rentals_live_fixture.py', encoding='utf-8').read())"
python manage.py run_local_demo 127.0.0.1:8000 --noreload
```

В терминале frontend с теми же переменными дополнительно задать
BERI_LIVE_PYTHON (абсолютный Python с Django/psycopg) для trusted setup третьего
теста и запустить `rentals-live.spec.ts`. Для auth.spec.ts нужен новый
BERI_E2E_PHONE. Seed отказывается от непустой/нелокальной БД и существующего
manifest, записи не удаляет. Live-тесты изменяют свои учебные долги/аренду;
повтор полного live требует новой пустой БД, не reset существующих данных.
Private пароль не входит в исходники/отчёт/консоль/экспорт.

## Ограничения, готовность к PR и следующие действия

Реализация обеих задач и доступная live-интеграция проверены; **готово к PR-ревью**,
публикация PR разрешена пользователем, DONE не выставлен. Отдельный Customer read контракт больше не
блокирует S3-P6. Остаются приёмка и независимые проверки, не новые реализации
соседних пулов:

1. Code Review: read SQL/whitelist, UI races, unknown/pending/replay и обновление
   history после Debt. Security Review: fresh ownership/roles, CSRF, приватность,
   safe errors, конкурентные повторы. Self-review/локальные тесты не независимый approval.
2. Вика принимает внешний вид и сценарии по этому отчёту/скриншотам, проверяет
   финальный diff26 файлов. Documentation Gate: контракт/версия1.2.14/исторические
   записи; перед публикацией повторно сверить develop и уникальность PATCH.
3. По прямому запросу пользователя — commit/push и PR с head
   `feature/s3-p6-rentals-ui`, base develop. Заголовок:
   `feat: add customer rental history and sandbox debt settlement`.
   После требуемых GitHub checks/approvals и merge обеих задач — обновить статус.

Материальные пределы проверки:

- Автоматическая первичная оплата после возврата отсутствует в текущем Backend;
  tested trusted setup не объявляется готовой HTTP-оркестрацией этого процесса.
- Pending не переводится клиентом по таймауту в failed; его завершает существующий
  server reconciliation. UI проверяет GET по действию, без новой background job.
- Ключ неизвестной операции хранится в памяти вкладки; полный reload его теряет.
  После reload первым идёт GET; глобальные pending/paid ограничения и идемпотентность
  Backend проверены, долговременное восстановление ключа не добавлено.
- GET-массивы и история попыток без пагинации — согласованный MVP-контракт;
  нагрузка/очень большие истории не тестировались. Длительность active приблизительна.
- Firefox/WebKit/mobile/screen reader, production acquiring и независимый pentest
  не запускались. Карты/PAN/CVV/реальные списания не используются.

## Простыми словами для защиты

«Клиент видит свои активные и завершённые аренды, товар и пункт выдачи.
Тариф зафиксирован при выдаче, итог рассчитывает сервер. Завершение аренды,
результат тестовой оплаты и долг показаны отдельно: отказ не запускает аренду
заново. Погашение требует подтверждения и защищено от повторного клика.
Если ответ потерялся, страница сверяется с сервером и не выдумывает результат.
Для чтения собственных аренд с отдельного разрешения добавлены два защищённых
GET, без изменения финансового расчёта и базы. Проверены настоящий Django,
PostgreSQL и sandbox; финальное закрытие задач — после ревью, приёмки и merge».
