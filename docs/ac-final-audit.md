# AC-FINAL — независимый итоговый аудит

> **Продолжение 05.12.2026:** AC-DEMO-READINESS основан на объединённом PR №35.
> Ниже сохранён исторический аудит 04.12.2026. Новые проверки и итог live Telegram
> приведены в [отчёте готовности](ac-demo-readiness-report.md) и [матрице demo](ac-demo-coverage.md).
> Исторические24PASS/6PARTIAL и14PASS/2PARTIAL не заменяются обещанием нового результата.


Дата: **04.12.2026**. База: `db352183e654a8428b7c8ef30c5e9f3ca4048696` (PR №34),
`academic/rental-contracts`; исправления только в `feature/ac-final-integration`.

## Вывод

**Полная приёмка не заявляется.** Подтверждённые дефекты исправлены и проходят независимое
повторное Code/Security Review. Основное обязательное ограничение: владелец выбрал завершить
этот аудит без нового live Telegram. Автотесты HTTP/бота не доказывают реальное уведомление,
подтверждение продления и доставку PDF в Telegram на текущей объединённой версии.

Фактические результаты отдельных запусков, включая неудачные попытки настройки окружения,
приведены в [отчёте проверок](ac-final-test-report.md). Действия для защиты —
[ac-demo-guide.md](ac-demo-guide.md). Исторические результаты не суммировались.

Итог матрицы: **24 PASS /6 PARTIAL**; решения: **14 PASS /2 PARTIAL**.

## Матрица 30 задач

Backend-пути в матрице указаны относительно `backend/apps/`, E2E — относительно `frontend/`;
бот — относительно корня. PASS означает код + фактически пройденную автоматику этого аудита; внешние live-доказательства
отмечены отдельно. PARTIAL означает реализовано и протестировано локально, но обязательный
реальный внешний сценарий текущей интеграции не проверен. Строки с Telegram не получают PASS.

| ID / требование | Реализация, API и модели | Фактические доказательства / расхождения | Статус |
|---|---|---|---|
| **AC-101** — Модель RentalContract, FK/снимки/статусы, миграции, ограничения и история переходов. Проверить каркас общей основы, не дублировать | `contracts/models.py; migrations/0002_p1_contract_history.py`; RentalContract/Transition; contracts API | `contracts/tests.py; contracts/test_lifecycle.py`; Проверены FK, snapshots, guards, журнал, SQL; clean и upgrade. | PASS |
| **AC-102** — Фиксированный исходный срок, плановые даты, снимок тарифа и расчёт первоначальной суммы; `get_extension_terms()` по единой формуле | `contracts/creation.py; services.py::get_extension_terms`; quote; RentalContract | `contracts/test_lifecycle.py; contract_payments/test_services.py`; 1–365, 24 часа, Decimal, ставка/срок из snapshot. | PASS |
| **AC-103** — Создание договора ФЛ/ЮЛ, проверка клиента, товара/ПВ и атомарное назначение экземпляра; реквизиты через P5, сохранение snapshot. Состояния awaiting_payment/payment_pending/paid/active/completed/cancelled — утверждены в §4.2; requires_attention для оплаченных исключений | `contracts/creation.py::create_contract`; POST contracts; Reservation/Organization | `contracts/test_lifecycle.py`; Атомарное назначение, ФЛ/ЮЛ, повторы и ownership. | PASS |
| **AC-104** — Адаптировать expiry/отмену/выдачу/возврат и защиту назначения. Не выдавать неоплаченный/чужой договор, не освобождать pending/paid ошибочно. При выдаче создаётся существующая Rental, при возврате не инициируется повторная оплата договорного периода | `rentals/services.py; issuance.py; returns.py; contracts/domain.py`; Inspection/Rental/Assignment | `contracts/test_lifecycle.py; contracts/test_final_integration.py`; Paid/pending hold, issue/return, quarantine; подтверждённый дефект исправлен. | PASS |
| **AC-105** — Customer API quote/create/list/detail; trusted сервисы оплаты и продления из §4.4, конкурентная защита и тесты; обновление docs | `contracts/views.py; serializers.py; urls.py`; quote/create/list/detail | `contracts/test_lifecycle.py`; Owner/CSRF/strict input; отсутствует P1→P2 import. | PASS |
| **AC-201** — RentalExtension, ContractPayment, связь с договором и опциональным продлением, ограничения per obligation, уникальность ключа, история всех попыток | `contract_payments/models.py; migrations/0002_exact_extension_duration.py`; ContractPayment/RentalExtension | `contract_payments/test_models.py`; UNIQUE, exact duration, immutable outcomes. | PASS |
| **AC-202** — Первоначальная оплата через sandbox, проверка владельца/суммы/метода, P1 pending/confirm/reject transitions | `contract_payments/services.py::pay_contract`; POST contracts/{id}/pay/ | `contract_payments/test_services.py; contract_payments/test_concurrency.py`; Durable pending; charge после commit, атомарная финализация. | PASS |
| **AC-203** — Операция продления на original_duration_days; серверный quote по данным P1, снимок старого и предлагаемого срока, контроль устаревшего quote | `contract_payments/services.py::quote_extension/extend_contract`; extensions quote/POST | `contract_payments/test_services.py; contract_payments/test_api.py`; Исходная длительность/ставка; expected_current_end_at. | PASS |
| **AC-204** — Идемпотентность, succeeded/failed/pending, доверенное позднее завершение, атомарное изменение срока через P1, конфликтные операции и повторы | `contract_payments/services.py`; Payment/Extension/Contract | `contract_payments/test_concurrency.py; contracts/test_lifecycle.py`; Replay/unknown/late success/return exclusion. | PASS |
| **AC-205** — API pay/quote/extend/history, корректные ошибки, безопасные DTO, тесты и документация | `contract_payments/views.py; serializers.py`; pay/extensions/history | `contract_payments/test_api.py`; HTTP200/202/409, только свой активный customer. | PASS |
| **AC-301** — RentalDocument, связь с договором/платежом/продлением, уникальный ключ события, безопасная нумерация, приватное хранилище | `documents/models.py; generation.py; storage.py`; RentalDocument | `documents/tests.py; documents/test_documents.py`; Event key, private UUID path, SHA256, recovery. | PASS |
| **AC-302** — PDF договора с неизменяемыми реквизитами, товаром, ПВ, сроком и суммой | `documents/pdf.py::render_pdf`; contract PDF | `documents/test_documents.py::DocumentContentTests`; Кириллица, snapshots, исходные сроки/цена. | PASS |
| **AC-303** — PDF дополнительного соглашения: номер договора/продления, прежний и новый сроки, сумма продления | `documents/pdf.py::render_pdf`; extension_agreement PDF | `documents/test_documents.py`; Старый/новый сроки, связанное продление; исходный PDF неизменен. | PASS |
| **AC-304** — Демонстрационный документ об успешной initial и каждой extension оплате; сумма, дата, идентификатор операции; не фискальный чек | `documents/events.py; pdf.py`; initial/extension payment PDF | `documents/test_documents.py`; Только успешная оплата; документ учебный, не чек. | PASS |
| **AC-305** — API списка и скачивания, авторизация, идемпотентная генерация и восстановление после ошибки; тесты | `documents/services.py; views.py; generation.py`; documents list/download | `documents/test_documents.py; telegram_integration/test_integration.py`; Ownership/CSRF/session, no-store/nosniff, idempotency/recovery. | PASS |
| **AC-401** — Каркас aiogram, long polling для demo, Backend HTTP client, env, timeout, безопасные ошибки и команды запуска | `bot/__main__.py; config.py; backend.py; privacy.py`; Scoped internal HTTP | `bot/test_bot.py; telegram_integration/test_integration.py`; Автоматика пройдена; настоящий polling/Telegram не проверен. | PARTIAL |
| **AC-402** — Привязка Telegram↔Account: авторизованный браузер выдаёт краткоживущий одноразовый токен, `/start` consume, проверка уникальности/владения, статус и отвязка | `telegram_integration/domain.py; authentication.py`; link-token/binding/unlink/consume | `telegram_integration/test_services.py::LinkTests`; Hash-only TTL/single consume/UNIQUE; настоящая привязка не проверена. | PARTIAL |
| **AC-403** — Уведомление за 10 дней по текущему сроку, повторяемая команда/планировщик, хранение истории и защита от дублей | `telegram_integration/notifications.py; bot/scheduler.py`; notification claims/results | `telegram_integration/test_services.py::NotificationTests; bot/test_bot.py`; Окно/дедуп/unknown без retry; настоящая доставка не проверена. | PARTIAL |
| **AC-404** — Inline-кнопки выбора договора/продления, серверный quote и явное подтверждение, вызов P2, отображение succeeded/failed/pending и нового срока | `telegram_integration/services.py; bot/ui.py`; quote/confirm extension | `telegram_integration/test_services.py::ActionTests; telegram_integration/test_integration.py`; Явное confirm, стабильный ключ, P2; настоящий callback не проверен. | PARTIAL |
| **AC-405** — Отправка защищённых PDF владельцу через Telegram sendDocument, доступ к списку документов, обработка «документ готовится» и повторное получение | `bot/ui.py; documents/services.py`; sendDocument/private PDF bridge | `telegram_integration/test_integration.py; bot/test_bot.py`; Реальные HTTP/PDF в автоматике; получение в Telegram не проверено. | PARTIAL |
| **AC-501** — Клиент DaData, `DADATA_API_KEY`, timeout, безопасная конфигурация и обработка внешних ошибок | `integrations/clients.py; services.py; errors.py`; DaData API | `integrations/test_integrations.py`; TLS/timeout/fixed URL/bounded read; новые live-запросы прошли. | PASS |
| **AC-502** — Поиск ЮЛ по ИНН, получение наименования/ИНН/КПП/ОГРН/юридического адреса, сохранение проверенных полученных сведений и ID | `integrations/services.py::search_organizations; persistence.py`; organizations; Organization | `integrations/test_integrations.py; integrations/test_concurrency.py`; 10-digit INN, branches, ИНН+КПП; live ЮЛ. | PASS |
| **AC-503** — Подсказки адресов для договорных реквизитов; валидация длины/частоты запросов, отсутствие доставки | `integrations/services.py::suggest_addresses/verify_address_token`; addresses | `integrations/test_integrations.py; contracts/test_lifecycle.py`; TTL15m, подпись, лимиты, без доставки; live адрес. | PASS |
| **AC-504** — API ЦБ РФ: USD/EUR, парсинг даты/номинала/курса, валидация и сохранение последней успешной пары курсов | `integrations/clients.py; services.py; refresh_exchange_rates`; ExchangeRate | `integrations/test_integrations.py`; USD/EUR/дата/номинал/finite; ЦБ live04.12.2026. | PASS |
| **AC-505** — Защищённые/согласованные API получения реквизитов и курсов, пересчёт RUB в USD/EUR, fallback при недоступности ЦБ, tests/docs | `integrations/views.py; services.py`; exchange-rates/addresses/organizations | `integrations/test_integrations.py; integrations/test_concurrency.py`; HALF_UP, stale cache, unavailable empty cache, ownership. | PASS |
| **AC-601** — Адаптация карточки товара/существующего каталога: выбор срока и ПВ, серверная цена в RUB, справочные USD/EUR, дата курса и stale | `frontend/src/features/contracts/ContractCheckout.tsx; product/ProductPage.tsx`; quote/FX/availability | `e2e/contracts.spec.ts; e2e/product-live.spec.ts`; Целые дни, ПВ, RUB/USD/EUR/stale, server price. | PASS |
| **AC-602** — Форма оформления договора ФЛ/ЮЛ, DaData по ИНН, подсказки адреса для реквизитов, проверки полей и состояния внешнего API | `frontend/src/features/contracts/PartyForm.tsx; operations.ts`; create/DaData | `e2e/contracts.spec.ts; e2e/final-integration.spec.ts; live DaData browser`; ФЛ/ЮЛ, explicit selection/consent, TTL/replay; live отдельно. | PASS |
| **AC-603** — Первоначальная оплата договора через P2, pending/failed/succeeded, защита от двойного клика и корректный replay/refresh | `frontend/src/features/contracts/ContractsPage.tsx; operations.ts`; pay/history | `e2e/contracts.spec.ts; e2e/contracts-live.spec.ts`; Pending/failed/succeeded и сохранение ключа; исправлено ожидание known-ID теста. | PASS |
| **AC-604** — «Мои договоры»: список/детали, срок, статус, история продлений/платежей и скачивание PDF. Переиспользовать существующие my-rentals/reservations где уместно, не показывать устаревшую оплату как обязательную для договорной аренды | `frontend/src/features/contracts/ContractsPage.tsx; rentals/; reservations/`; my-contracts/documents/legacy DTO | `e2e/final-integration.spec.ts; e2e/contracts-live.spec.ts`; История/сроки/защищённые PDF; contract_id исправлен. | PASS |
| **AC-605** — Привязка Telegram из личного кабинета, статус/отвязка; адаптация рабочего места сотрудника к выдаче оплаченного договора и возврату. Существующие осмотры, замены и права сохранять | `frontend/src/features/telegram/; employee/ReservationIssue.tsx`; binding/issue/return | `e2e/contracts-employee.spec.ts; e2e/contracts.spec.ts;17 live tests`; Выдача/возврат и правила ПВ; новый live Telegram не проверен. | PARTIAL |

## Матрица AC-DEC-01–16

| Решение | Проверенная реализация и граница | Статус |
|---|---|---|
| AC-DEC-01 — Legacy и договоры разделены; `contract_id`, запрет старой оплаты | rental/customer DTO, legacy payment guard, final-integration | PASS |
| AC-DEC-02 — Фиксированный договорный период; серверный старт, без переноса при поздней выдаче | contracts/creation.py, lifecycle tests | PASS |
| AC-DEC-03 — 24 часа × исходные дни × ставка; Decimal HALF_UP, цена не менее1 | creation._price; минимально допустимая граница, не автоматическое max(1,price) | PASS |
| AC-DEC-04 — Фиксированный active confirmed default payment method; физическая выдача | contract_payments/services.py; issuance.py; payment/issue tests | PASS |
| AC-DEC-05 — Pending/paid удерживают stock после TTL брони | contracts/domain.py и legacy reservation guards; lifecycle tests | PASS |
| AC-DEC-06 — Оплаченный проблемный товар unavailable/attention; без fake cancel/refund | rentals/services.py + два новых regression tests | PASS |
| AC-DEC-07 — Paid→active только выдача; active→completed только физический возврат | issuance.py/returns.py, permissions и history tests | PASS |
| AC-DEC-08 — Продление active до срока, по исходным условиям; late accepted success ровно раз | P2 tests/concurrency, expected end | PASS |
| AC-DEC-09 — Pending extension блокирует возврат; final_amount=total_paid; без legacy charge | returns.py; payments guard; lifecycle tests | PASS |
| AC-DEC-10 — Отдельная ContractPayment, charge вне atomic, unknown не повторять | P2 reserve/charge/finalize, replay/concurrency/recovery tests | PASS |
| AC-DEC-11 — ФЛ/ЮЛ и арендодатель snapshots; DaData не удостоверяет личность | creation.py, live DaData, synthetic local lessor/customer | PASS |
| AC-DEC-12 — Четыре PDF; private storage, snapshots, учебная маркировка | documents/{events,generation,storage,pdf,services}.py; content/recovery tests | PASS |
| AC-DEC-13 — Aiogram private chats, одноразовая привязка и отдельный Bearer | domain/authentication/bot tests; новый live Telegram NOT VERIFIED | PARTIAL |
| AC-DEC-14 — Окно10d, sent/unknown ledger, повтор не дублирует отправку | Notification/Scheduler/HTTP tests; настоящая доставка NOT VERIFIED | PARTIAL |
| AC-DEC-15 — DaData10-digit ЮЛ/филиал/адрес; ЦБ номинал/дата/fallback, платёж только RUB | integrations clients/services/persistence/tests + новый live | PASS |
| AC-DEC-16 — Только Desktop существующего React; без SMS/реального банка/доставки/Celery | существующие frontend/auth/employee, requirements/settings/code review | PASS |

## Архитектура и БД

Существующий Django/DRF + PostgreSQL17; React Desktop SPA с same-origin Vite proxy,
Django sessions и CSRF. P1 владеет договором/переходами; P2 — финансовыми фактами и
вызывает P1; обратная зависимость P1→P2 отсутствует. P3 строит приватные PDF по
неизменяемым фактам. P4 — отдельный aiogram/httpx процесс, без доступа к БД;
только scoped HTTP Backend. P5 — DaData и ЦБ, без обращения к ним из финансовой транзакции.

Фактически **32 предметные модели, 20 проектных файлов миграций, 38 применяемых миграций
вместе с Django, 41 физическая таблица**. Исходные21 модели/12 миграций БЕРИ сохранены.
Дополнительная `contracts.0002_p1_contract_history` добавляет fingerprint и журнал переходов;
`contract_payments.0002_exact_extension_duration` защищает точную длительность продления.
Это ранее объединённые additive migrations, не переписывание initial.

В AC-FINAL модели, менеджеры, валидаторы и все миграции побайтно не изменены.
Clean38 и upgrade30→38 выполнены на собственном PostgreSQL17.11: контрольная запись,
старые колонки, ограничения и индексы сохранены. Общий academic advisory lock и
последовательные row locks сохраняют атомарность; внешние платежи выполняются после
резервирования pending и выхода из atomic. Только создатель попытки вызывает adapter.
Неразрешённый pending сохраняется, повтор не вызывает новый charge.

## Дефекты и исправления

| ID | Приоритет | Воспроизведение и причина | Исправление / доказательство |
|---|---|---|---|
| F1 | MAJOR | Создать/оплатить договор → `/my-reservations`: без contract_id карточка показывает TTL и старую отмену | Nullable read-only contract_id, select_related; скрыты legacy действия только для linked строк; новые Backend/E2E |
| F2 | MAJOR | Выдать договор → `/my-rentals`: карточка предлагает прежнюю постоплату/неизвестный итог | Nullable contract_id + переход в договор, без legacy payment блока; история обычных аренд сохранена |
| F3 | MAJOR | Оплаченный договор, повреждение, замены нет, completion_reason не передана → ошибочный отказ до записи осмотра | Paid hold определён до validation; unavailable + attention без фиктивной отмены; два regression tests |
| F4 | MAJOR / dependency High | npm audit исходных react-router/dom7.18.4: GHSA-2rq8-3rm6-2w8f и GHSA-qhgm-jj2j-75wj | Минимальный patch7.18.7, audit0. SPA использует BrowserRouter, SSR не реализован; эксплуатация в приложении не доказана |
| F5 | MINOR | Просмотр дат брони/сотрудника на устройстве с другой TZ | Явный Europe/Moscow, новые E2E; серверные UTC timestamps не менялись |
| F6 | MINOR | Получить подсказки адреса, подождать15m, выбрать старую: UI давал новый локальный TTL | Дедлайн от начала запроса списка, очистка/запрет выбора expired; серверный signed TTL сохранён |
| F7 | MINOR / test | Тест known pending reload мог сработать до получения/сохранения paymentId, хотя кнопка уже видна | Ожидание сохранённого ID перед reload, все assertions и posts==1 сохранены |

Финансовый контракт, enum статусов, формулы и initial migrations не менялись.
Изменение whitelist старого CustomerRental теста ограничено новым `contract_id`.

F1–F7 **закрыты**. Подтверждённых незакрытых дефектов BLOCKER/MAJOR после исправлений
не обнаружено; обязательный live Telegram остаётся пробелом проверки, а не доказанным дефектом.

## Code Review и Security Review

Три независимых read-only reviewers проверили P1/P2/БД, P3/P4/security и P6/API;
после исправлений выполнили повторный просмотр. Они не меняли Git/код/БД и не выдавали
свои статические выводы за запуск тестов. Повторное ревью runtime-исправлений не нашло
новых actionable дефектов. F7 дополнительно проверяется фактическим Playwright запуском.

Проверены fresh active customer/employee, Django permissions, own ПВ и owner querysets;
superuser не обходит физическую принадлежность Employee/ПВ. Проверены session/CSRF,
IDOR договоров/PDF, строгие DTO и запрет подмены суммы/срока. Публичный API не принимает
произвольный account_id для bot-действий. Bearer независим от Telegram token;
link-token хранится как SHA256, TTL10m, single consume с locks/UNIQUE.

PDF: UUID filenames без пользовательских путей; O_NOFOLLOW, проверка owner/hash/того же
FD; закрытое хранилище вне checkout, atomic publish и восстановление orphan; наружу
не выдаются file_path и токены. DaData/ЦБ используют фиксированные HTTPS endpoints,
ограничения чтения/timeout, проверку данных/XML и безопасные ошибки. Query/PII и ключи
не форматируются в собственные логи; гарантия не распространяется на произвольный
внешний reverse-proxy/SQL logging вне проекта.

LocMem rate limit действует на процесс; production multiworker/central rate limiting,
резервирование/backup приватных файлов, TLS deployment, реальные SMS, ЭП/ЭДО и
банковские списания не входят в учебный MVP. Synthetic fixtures не подтверждают
идентичность клиента, права представителя или настоящую банковскую карту.

## Открытые вопросы и ограничения

- **Новый live Telegram не выполнен по решению владельца.** Привязка, уведомление,
  явное подтверждение/повтор и получение PDF должны быть показаны в настоящем Telegram
  перед полной приёмкой. Прямой extension API этого не заменяет.
- Product.status/PickupPoint.status остаются непрозрачными строками: новые словари
  не придумывались. Денежный договор оплачивается только RUB; USD/EUR справочные.
- Минимальная цена1 RUB — существующая граница допустимого quote, а не округление
  любой малой цены до1; изменение потребует нового бизнес-решения.
- Существующий employee UI предлагает простой damage сценарий; расширенный
  missing_component доступен Backend API, отдельный новый редактор не добавлялся.
- Реальные ключи, `.env`, private fixtures, документы и screenshots не предназначены для Git.
- Фикстуры/команды из этого аудита привязаны только к собственной PostgreSQL на55434;
  основная `beri`, её volumes и рабочие ветки коллег не менялись.

## Передача

Изменённые файлы и SHA патча перечислены в отчёте проверок/внешнем manifest.
Предлагаемый commit: `fix(academic): close final integration audit findings`.
Предлагаемый PR: **AC-FINAL: итоговая интеграция и проверка учебной аренды**,
base `academic/rental-contracts`, compare `feature/ac-final-integration`.
Описание: исправлены F1–F7, сохранена каноническая БД, приведены новые тесты и live
DaData/ЦБ/браузер/PDF; новый live Telegram не заявлен. Commit/push/PR/merge не выполнялись.
