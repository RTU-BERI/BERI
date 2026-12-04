# AC-P6 — Frontend договорной аренды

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

03.12.2026. Подготовлено локально в `feature/ac-frontend`. Цель PR —
`academic/rental-contracts`, не develop/main. Staging, commit, push, PR и merge
не выполнялись. До независимых Code/Security Review и общей приёмки не DONE.

## База и изоляция

Отдельный полноценный клон `work/BERI-ac-p6`, без переключения прежней рабочей копии.
База/HEAD/origin academic после повторного fetch:
`1a806d562eec6f73edddebb6e7a5e38c376aa0a9`, PR #33. Предки включают PR #28–32:
foundation, P5 integrations, P1 contracts, P2 payments/extensions и P3 documents;
HEAD объединяет P4 Telegram. Существование кода проверялось по serializers/views/
services, не только по историческим отчётам. Удалённая feature/ac-frontend при
создании отсутствовала. Новых Git-коммитов нет.

Исходная `work/BERI`, её feature/s1-p6-product, `.env`, БД и пользовательские
незакоммиченные README/Specification/s1-p6-report/s1-p6-live-check не изменялись.
Оттуда только читаются ранее подготовленные portable Python/PostgreSQL/browser
executables. Новые node_modules, venv и кластер находятся в новой копии.

Изучены приложенное задание AC-P6 и утверждённые решения плана1.1, действующие
Specification§4/§7/§8, README/API/academic-contracts/setup, отчёты foundation/P1–P5,
руководство ac-p2 и границы S3-P6. Текст внешних документов не копировался в Git.
План называл координатором P1; последующее решение в учебной базе назначает P5.
Общие документы подготовлены для согласования с действующим координатором P5;
получение его approval не заявляется. История основного БЕРИ сохранена.

## Результат по задачам

| ID | Реализованный функционал | Файлы | Тесты | Результат | Ограничения |
|---|---|---|---|---|---|
| AC-601 | Существующий товар/ПВ, duration1..365, серверный quote, RUB/FX/stale/503, поздние ответы | ProductPage, ContractCheckout, integrations/api | contracts.spec, product/catalog regressions, live Django quote и два ПВ | PASS в проверенном объёме | Курсы в live недоступны; нет выдуманного fallback |
| AC-602 | ФЛ/адрес/token TTL, ЮЛ/ИНН10/филиал/представитель, условия, exact UUID retry и reload reconciliation | PartyForm, ContractCheckout, operations | Форма/TTL/edit/429/503/ветви/409/unknown/double click; реальный create/replay | UI и HTTP PASS | Полный ввод через live DaData без ключа не выполнен |
| AC-603 | Test pay, pending/failed/succeeded, UUID без debt:, GET и сохранение ключа после reload | ContractsPage, contracts/api, operations | 200 failed/202, unknown/same-key/new-key, known payment reconciliation; live test adapter | PASS | Никаких банковских списаний или UI sandbox переключателя |
| AC-604 | Договоры/list/detail/отмена/МСК/история/четыре PDF | ContractsPage, documents, ContractAccess | Flags, cancel, HTTP ошибки, PDF MIME/URL/owner/immutable bytes; реальная история | PASS; legacy DTO dependency открыта | WEB продление не добавлено; для демонстрации истории вызван существующий API |
| AC-605 | Аккаунт Telegram, TTL/refresh/focus/unlink, employee contract flags | TelegramBinding, LoginPage, ContractNotice, employee adapters | Mock link safety/TTL/unlink/errors; unpaid/paid/null legacy/409 return; live issue/return | UI и issue/return PASS | Live привязка/бот/напоминание требуют отдельных ключей |

## Архитектура и файлы

`features/contracts/api.ts` описывает числовые каталожные ID и UUID договоров,
runtime-проверки DTO и безопасные сообщения. Деньги хранятся строками; финансовые
формулы выполняет Django. `ContractCheckout` соединяет выбранный URL ПВ, quote,
`PartyForm` и POST создания; `features/integrations/api.ts` получает серверные
подсказки/реквизиты/валютные эквиваленты. Debounce350ms, query3..200, явный выбор,
сброс адреса при редактировании, TTL15мин. ЮЛ требует выбор даже единственного
результата и подтверждение представителя; DaData не удостоверяет полномочия.

`ContractAccess` использует существующий AuthProvider. Новые private pages имеют
ключ аккаунт+UUID; cleanup/generation/operation epoch отсекают поздние ответы.
App добавляет customer navigation/routes и очистку операций только после известного
состояния сессии, сохраняя recovery на первом authenticated reload.
Login allowlist принимает только известные локальные маршруты.

`operations.ts`: в памяти — точный снимок payload оформления с PII; в
sessionStorage — только account scope, UUID ключа, outcome, timestamp и известный
payment UUID. Не более100 записей; при невозможности сохранить новый ключ POST
не отправляется. Неразрешённые ключи не истекают автоматически. Повтор unknown
не меняет параметры/ключ и не выполняется автоматически. После reload нет анкеты:
сначала GET списка, затем пользователь вручную подтверждает отсутствие договора.
Список API не раскрывает creation_key, поэтому автоматическая точная корреляция
после reload невозможна. Приложение не обещает восстановление PII из storage.

`ContractsPage`: независимые документы не скрывают успешную оплату. GET договора,
платежей и продлений обязателен перед действием; известный pending payment UUID
можно сопоставить истории без POST, неизвестный проверяется прежним ключом.
200 не равен успеху: нужен DTO.status. После failed следующий явный платёж допускается
только при свежем can_pay. can_cancel/can_extend/pending_kind берутся с сервера.
Нажатие «Обновить данные» обновляет связанные чтения, не списывает деньги.

`documents.ts` отдельно читает бинарный PDF, проверяет same-origin точный DTO route,
HTTP/MIME, запрещает redirects и отзывает blob URL. Имя строится из типа и UUID,
не из storage_path/Content-Disposition. React экранирует пользовательский текст.
`TelegramBinding` хранит одноразовую ссылку только в памяти, проверяет HTTPS t.me,
bot path и единственный43-символьный start token; TTL10мин, повторная выдача,
refresh/focus, подтверждённый unlink. Bot/internal endpoints браузер не вызывает.

Employee changes ограничены полями `contract_*` и нейтральной подсказкой:
linked договор без валидного can_issue не допускает выдачу; null/отсутствие всех
additions сохраняет legacy. Прежние осмотр, expected_assignment_id, замена,
подтверждение фактической передачи и возврат не переписаны. 409 при pending
extension блокирует повтор до GET. Customer contract detail сотруднику не запрашивается.

Новый CSS только `contracts.css` с локальными selectors. Палитра/поля/кнопки
используют существующий дизайн. style.css/catalog.css, Backend, модели, миграции,
package.json и lockfile не менялись. CreateReservation остаётся в проекте, но
больше не является входом нового обычного бронирования на учебной странице товара.

Использованы существующие React19.3.1, TypeScript7.0.2, Vite8.3.5,
React Router7.18.4 и Playwright1.64.1, Session/CSRF и Vite proxy. Новые маршруты:
`/my-contracts`, `/my-contracts/:uuid`; оформление встроено в прежний
`/products/:id?pickup_point=:number`, Telegram — в `/login` после входа.
Employee routes остались прежними. Полная карта добавленных/изменённых файлов
и их назначения приводится в локальном `outputs/ac-p6/changed-files.md`;
основные компоненты объяснены в [руководстве](ac-p6-guide.md).

## Окружение и миграции

Windows, отдельный venv Python3.13.17; исходные requirements без изменения версий.
Для полного suite установлены также уже существующие documents/requirements-test.txt
и bot/requirements.txt (pypdf/httpx нужны импортам существующих тестов).
PostgreSQL17.11 portable, пользовательский процесс, loopback55433, новая
`beri_academic`, отдельный каталог `.local-ac-p6/pgdata-academic` и собственные
случайные credentials. Никаких администраторских/системных установок, Docker,
чужих контейнеров/томов/БД. Sandbox запуск pg_ctl потребовал разрешённого выхода
из ограничения Windows restricted token; права администратора не использовались.

Новый локальный backend/.env игнорируется Git. Private PDF root — соседний
`work/ac-p6-private-documents`, вне checkout/media. Локальная .git/info/exclude
исключает runtime и диагностические артефакты. Среда сохранена.

Применены38 существующих миграций: contenttypes0001–0002, auth0001–0012,
accounts0001–0002, admin0001–0003, catalog0001–0003, pickup_points0001,
inventory0001, reservations0001, rentals0001, payments0001–0003,
integrations0001–0002, contracts0001–0002, contract_payments0001–0002,
documents0001, telegram_integration0001, sessions0001. Новых миграций нет.
`check` и `makemigrations --check --dry-run` — успешно.

Учебные данные: категория, три товара (включая без тарифа и без изображения),
описания, характеристика750Вт, комплектация, тариф12.50RUB/час, два ПВ и18
физических экземпляров. В первом ПВ есть available, во втором unavailable.
Два клиента, один сотрудник своего ПВ с существующими required permissions,
два учебных способа оплаты созданы штатной `create_test_payment_method`.
Никакие настоящие платёжные данные не вводились. Первые диагностические прогоны
оставили оплаченные учебные договоры; они сохранены, не скрыты очисткой БД.

## Фактические проверки

- TypeScript noEmit и Vite production build — PASS.
- Полный Backend: **1158 tests / OK**, PostgreSQL,288.819s. Первый прогон обнаружил
  только отсутствующие test dependencies pypdf/httpx; после установки исходных
  requirements полный прогон повторён. Backend исправления не потребовались.
- Полный доступный браузерный suite: **202 PASS / 17 opt-in SKIP**,3.7мин.
  Пропущенные чужие/дополнительные live сценарии не считаются успешными.
  После добавления кадров подсказок/поиска/оплаты и замены mock-реквизитов ЮЛ
  на заведомо синтетические — ещё **5 PASS**,9.5s, по затронутым сценариям.
  Первый общий запуск упёрся в накопленный demo registration rate limit;
  повтор выполнен с новым учебным телефоном и свежим собственным процессом
  LocMemCache. Правила/Backend/данные других сред не изменялись.
- Отдельный `contracts-live.spec.ts`: **1 PASS**,26.0s; настоящий Django
  `127.0.0.1:8000`, Frontend localhost5173 и собственная PostgreSQL, без route/intercept.
- Legacy тесты обычного входа адаптированы к договорному checkout. Сохранены
  прямые проверки legacy create/statuses/CSRF/UUID replay/errors/deduplication,
  прежние list/cancel/countdown/rentals/debts/employee проверки не отключены.
  Старый live reservation spec проверяет legacy POST напрямую и прежний history UI.

Live подтверждает public products/detail/pickups/availability, POST quote/create201,
same-key create200 с тем же UUID, GET contracts/detail, pay200/succeeded, payments,
extensions и documents. Ставка12.50×24×1 дала300.00 на Backend. После реальной
выдачи выполнено API-продление ещё300.00; новый срок +1день, total600.00.
Команда P3 выпустила четыре PDF. Header/MIME проверены, SHA256 первого PDF после
продления сохранился. Фактический возврат UI завершил договор и Rental с
final_amount600.00, без legacy Payment. Чужому клиенту detail/PDF404, POST без
CSRF403. GET Telegram binding и unlink работают; link-token503 без настройки.
Несуществующий товар показал404 и ссылку в каталог.

DaData ключ отсутствует: live поиск/подписанный ответ внешнего провайдера не
проверен. Для HTTP create использован существующий Django signer с явно
синтетическим адресом как подготовка учебных данных; это не подтверждение
DaData и не подмена API в браузере. UI форм отдельно проверен mocks.
Попытка `refresh_exchange_rates` закончилась штатным «CBR refresh unavailable»;
пары cache нет, live FX503. UI показывает недоступность без фиктивного курса.
Telegram ключи/бот не запускались: настоящий Start/привязка/напоминание в P6 не
проверены; прошлые результаты P4 не объявляются новым live тестом P6.

Скриншоты настоящего рендера отдельно помечены mock/live и перечислены в локальном
outputs/ac-p6/screenshots-index.md. Build и тесты приложены исходными текстовыми
логами/JSON и снимками этих логов в браузере; это не изображение терминала.
Проверен Chromium Desktop
1440×1000, native keyboard pickup→days, базовые styles и отсутствие overflow.
Mobile, screen reader, Firefox/WebKit и банковская оплата не заявляются.

## Review и открытые вопросы

Роли архитектора/Frontend/DB-проверки/Code/Security/Documentation выполнены одним
исполнителем последовательно. Это self-review, не независимое approval.
Перед PR нужны отдельные Code Review и Security Review по Specification§2/§8,
review общих документов координатором P5, пользовательская/командная приёмка.
Проверки GitHub branch-protection/числа approvals не обходились и не выдумывались.

1. **API dependency, P1/владелец customer reads.** Legacy `/api/rentals/` и
   `/api/reservations/` не содержат contract_id/contract_status. Нельзя достоверно
   пометить договорную строку в старой истории и заменить её legacy payment/cancel
   affordance по одному статусу/сумме. Новая история договоров корректна; Backend
   отклоняет несовместимые legacy write операции. Предложение: согласованно добавить
   nullable связь/флаги в customer DTO и затем точечно связать старые карточки.
   Backend в P6 самостоятельно не исправлялся; эта часть интеграционной приёмки открыта.
2. **Зависимости.** npm audit сообщает high для react-router/react-router-dom7.18.4:
   GHSA-2rq8-3rm6-2w8f и GHSA-qhgm-jj2j-75wj, рекомендует обновление. Это исходные
   версии, lockfile не изменён. Текущий код использует BrowserRouter, без SSR/RSC;
   это ограничивает заявленный surface, но не заменяет Security Review. Обновление
   отдельно согласовать с координатором; audit fix/force не запускался.
3. **Внешняя приёмка.** Нужны DaData/ЦБ/Telegram с разрешёнными локальными ключами
   и действующим демо-ботом. Не копировать credentials других участников.
4. **Неизвестное создание после reload.** Нет серверного lookup по creation_key;
   точный повтор без PII не восстанавливается. Есть GET+явная ручная сверка;
   автоматическое повторное создание исключено. Улучшение lookup требует P1 API решения.

Изменения готовы к предметному review. Обещать полностью закрытый интеграционный
DoD/production или DONE нельзя до решения зависимостей/приёмки и merge.

## Документация и публикация

Specification1.3.3→1.3.4 PATCH, новый статус AC-P6 и Change Log; README/API/auth/setup
актуализированы точечно. Главная внешняя бизнес-спецификация и чужие отчёты не правились.
Полный список локальных файлов/хэшей и предлагаемые Git-команды находятся в
outputs/ac-p6. Нельзя использовать `git add .` или включать .env/runtime/БД/PDF/logs.
Предложенный commit: `feat(frontend): implement academic rental contract workflows`.
PR: `AC-P6: адаптация Frontend для договорной аренды`;
base academic/rental-contracts, head feature/ac-frontend. Перед публикацией ещё раз
fetch/status/diff и сверить версию документа с текущей учебной базой.

## Полный состав diff

35 файлов:17 изменённых и18 новых. Index пуст; это предлагаемый состав, не staging.

| Статус | Файл | Назначение |
|---|---|---|
| M | `README.md` | Вход в AC-P6, ссылки на отчёт/руководство/Windows, границы готовности. |
| M | `docs/API.md` | Существующие HTTP-контракты глазами Frontend, ошибки/ключи/PDF/employee fields. |
| M | `docs/Specification.md` | PATCH 1.3.4, AC-601–605, база и Change Log без удаления истории. |
| A (ещё untracked) | `docs/ac-p6-guide.md` | Объяснение архитектуры/показ преподавателю/30 подробных ответов. |
| A (ещё untracked) | `docs/ac-p6-report.md` | Реализация, фактические проверки, среда, состав diff и открытые зависимости. |
| M | `docs/academic-setup.md` | Актуальные существующие команды P3/P4 и отдельная Windows-инструкция P6. |
| M | `docs/auth.md` | Существующие Session/CSRF, returnTo allowlist и очистка по аккаунту. |
| M | `frontend/e2e/api-client.spec.ts` | Регрессия нового формата ошибок без отключения старого. |
| A (ещё untracked) | `frontend/e2e/contracts-documents-telegram.spec.ts` | Четыре PDF/ошибки/приватность и Telegram TTL/link safety/unlink. |
| A (ещё untracked) | `frontend/e2e/contracts-employee.spec.ts` | Unpaid/paid/null legacy/malformed flags/return409 без оплаты. |
| A (ещё untracked) | `frontend/e2e/contracts-fixtures.ts` | Явно синтетические mock DTO и снимки реального браузерного рендера. |
| A (ещё untracked) | `frontend/e2e/contracts-live.spec.ts` | Отдельный opt-in настоящий HTTP/PostgreSQL lifecycle и четыре PDF. |
| A (ещё untracked) | `frontend/e2e/contracts.spec.ts` | AC-601–604 формы/ошибки/UUID/поздние ответы/storage/account/keyboard. |
| M | `frontend/e2e/reservations-create.spec.ts` | Новый вход checkout и сохранённые прямые legacy API/operation проверки. |
| M | `frontend/e2e/reservations-live.spec.ts` | Legacy POST напрямую плюс прежняя история после удаления старого UI входа. |
| M | `frontend/src/App.tsx` | Маршруты и навигация договоров, cleanup только после известного аккаунта. |
| M | `frontend/src/features/auth/LoginPage.tsx` | Локальные contract returnTo и Telegram customer account. |
| A (ещё untracked) | `frontend/src/features/contracts/ContractAccess.tsx` | Использование прежнего AuthProvider и customer gate. |
| A (ещё untracked) | `frontend/src/features/contracts/ContractCheckout.tsx` | Срок/quote/FX/форма/согласие/create/retry/reload reconciliation. |
| A (ещё untracked) | `frontend/src/features/contracts/ContractsPage.tsx` | Список/деталь/оплата/отмена/история/PDF и серверные flags. |
| A (ещё untracked) | `frontend/src/features/contracts/PartyForm.tsx` | ФЛ/подсказки/TTL/ЮЛ/явный филиал/представитель. |
| A (ещё untracked) | `frontend/src/features/contracts/api.ts` | DTO validation, серверные маршруты, Decimal display, даты МСК. |
| A (ещё untracked) | `frontend/src/features/contracts/contracts.css` | Локальные selectors в существующей палитре; global CSS не тронут. |
| A (ещё untracked) | `frontend/src/features/contracts/documents.ts` | Owner PDF: точный same-origin route, MIME, безопасное имя/blob cleanup. |
| A (ещё untracked) | `frontend/src/features/contracts/operations.ts` | UUID/outcome в sessionStorage, PII-снимок в памяти, account epoch. |
| A (ещё untracked) | `frontend/src/features/employee/ContractNotice.tsx` | Узкая проверка contract_* и нейтральное пояснение сотруднику. |
| M | `frontend/src/features/employee/EmployeePage.tsx` | Договорный статус/окончание/attention в прежнем списке. |
| M | `frontend/src/features/employee/RentalReturnPage.tsx` | Связь/подсказка возврата без повторного списания. |
| M | `frontend/src/features/employee/ReservationIssue.tsx` | Договорный can_issue поверх прежних осмотров и handover. |
| M | `frontend/src/features/employee/api.ts` | Парсинг существующих employee contract_* additions. |
| M | `frontend/src/features/employee/returnApi.ts` | Парсинг тех же additions для возврата, legacy null сохранён. |
| A (ещё untracked) | `frontend/src/features/integrations/api.ts` | Проверка DTO адресов, организаций и справочных FX. |
| M | `frontend/src/features/product/ProductPage.tsx` | Вместо входа обычной брони — договорное оформление; товар/ПВ сохранены. |
| A (ещё untracked) | `frontend/src/features/telegram/TelegramBinding.tsx` | Привязка/TTL/обновление/focus/unlink и безопасная t.me ссылка. |
| M | `frontend/src/shared/api/client.ts` | Top-level academic code/detail вместе с прежними nested errors. |
