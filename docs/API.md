<a id="ac-p6-frontend"></a>
# AC-P6 — браузерный потребитель (03.12.2026)

На базе `1a806d5` используются существующие P1–P5 HTTP-контракты ниже;
новых endpoints/полей/Backend writers P6 не добавляет. Маршруты React:
`/products/:id?pickup_point=:number`, `/my-contracts`, `/my-contracts/:uuid`,
`/login` (аккаунт/Telegram), прежние `/my-reservations`, `/my-rentals` и employee routes.
Каталог публичный; quote/create/contracts/integrations/Telegram — customer Session.

Общий клиент сохраняет Session/CSRF и разбирает обе формы ошибок:
`{error:{code,message,fields}}` и `{code,detail}`. Денежные значения остаются
Decimal-строками; браузер не вычисляет стоимость. ID товаров/ПВ/дней — числа,
договоров/платежей/документов/ключей — UUID. UTC отображается в Europe/Moscow.

Создание: quote → DaData selection → подтверждение → POST с creation_key и
expected_initial_amount. Exact payload хранится только в памяти вкладки;
sessionStorage содержит только ключ/состояние. После reload неизвестного создания
сначала GET списка, затем явная ручная сверка, без автоматического нового POST.
Оплата: отдельный UUID без `debt:`, DTO status решает результат даже при HTTP200.
Ключ сохраняется после timeout/reload; известный payment_id сверяется с GET истории,
неизвестный результат проверяется явным replay того же ключа. Новый ключ — только
после terminal failed и свежей допустимости договора. Выход/смена аккаунта очищает
операции и закрывает старые приватные экраны.

PDF скачивается через отдельный same-origin fetch, credentials, no-store,
redirect:error, проверку HTTP/MIME, blob с отзывом object URL и локальным безопасным
именем. Принимается только точный `/api/documents/{DTO.id}/download/`.
pending_types означает подготовку документа, а не неуспех оплаты.
Telegram link допускает только HTTPS t.me, корректный bot path и единственный
opaque start token; токен не сохраняется в durable storage.

Фактические employee поля имеют префикс `contract_`: `contract_id`,
`contract_status`, `contract_current_end_at`, `contract_can_issue`,
`contract_requires_attention`. Связанный договор требует полного корректного DTO;
выдача разрешается только при contract_can_issue=true и прежних проверках.
Все null/отсутствующие additions трактуются как legacy. Возврат сохраняет серверный
409 pending extension и обязательный refresh. Клиентский legacy Rental DTO пока
не содержит связи contract_id; эта зависимость передана в [отчёте](ac-p6-report.md),
предположение по статусу/цене/срокам не используется.

---

<a id="ac-p2-contract-payments"></a>
# AC-P2 — предоплата и продления договоров

03.12.2026, база `dd47ed9`. Все пять операций доступны только активному владельцу-customer,
используют SessionAuthentication и CSRF для POST; ответы `Cache-Control: private, no-store`.
Чужой или отсутствующий UUID договора — 404. Ошибки `{code, detail}` без внутренних исключений.
Неизвестные поля тела, включая цену, новый срок, метод оплаты, пользователя и статус, отклоняются.

| Метод и путь | Вход | Успех |
|---|---|---|
| `POST /api/contracts/{id}/pay/` | `{idempotency_key: UUID}` | Payment DTO, 200 terminal/replay либо 202 pending |
| `GET /api/contracts/{id}/extension-quote/` | — | 200 ExtensionQuote DTO, без создания финансовых записей |
| `POST /api/contracts/{id}/extensions/` | `{idempotency_key: UUID, expected_current_end_at: aware ISO8601}` | Payment DTO с extension, 200 либо 202 |
| `GET /api/contracts/{id}/extensions/` | — | 200 массив Extension DTO, все статусы |
| `GET /api/contracts/{id}/payments/` | — | 200 массив Payment DTO, все назначения/попытки |

История без пагинации, порядок `-created_at,id`. Клиент хранит UUID для принятой операции:
refresh/timeout/callback повторяет тот же ключ. Другой ключ при pending — 409 payment_pending;
смена назначения/договора/исходного срока для использованного ключа — 409 idempotency_conflict.
Новый ключ после failed создаётся при новом явном подтверждении и допустимом состоянии договора.
Устаревший срок нового продления — 409 stale_quote; исторический replay проверяется раньше
текущей допустимости продления. Сумма и даты платежа сохраняются, contract_status/current_end_at
отражают текущий снимок договора. Оплата производится только в RUB.

DTO используют lowercase canonical UUID, Decimal-строки с двумя знаками, UTC ISO8601 с Z,
nullable поля передаются явно. Публичные ответы не содержат idempotency_key,
payment_method_id, external_id, failure_code, failure_message или карточных данных.

```text
ExtensionQuote: contract_id, expected_current_end_at, new_end_at, duration_days, amount, currency
Extension: id, contract_id, old_end_at, new_end_at, duration_days, amount, currency,
           status, created_at, resolved_at, applied_at
Payment: id, contract_id, extension_id, purpose, amount, currency, status, created_at,
         resolved_at, extension, contract_status, current_end_at
```

Для initial `extension_id`/`extension` равны null. Для pending `resolved_at=null`;
для pending/failed продления `applied_at=null`. Failed возвращается 200 с status=failed.
Ошибки: 400 invalid_input; 403 permission_denied (роль/сессия/CSRF); 404 not_found;
409 conflict/stale_quote/payment_pending/invalid_state/idempotency_conflict/no_availability;
503 upstream_unavailable. Неизвестный ответ адаптера остаётся pending/202, повторного charge нет.
Сбой БД при финализации может дать 503: клиент проверяет историю и повторяет прежний ключ.

Для P4 доступны `pay_contract`, `quote_extension`, `extend_contract`, `list_contract_payments`,
`list_contract_extensions` в `apps.contract_payments.services`, без HTTP request.
Идентификаторы — объекты UUID, `expected_current_end_at` — aware datetime;
платежные сервисы возвращают ContractPayment, списки — QuerySet, quote — dict с Decimal/datetime.
Вызов pay/extend внутри outer atomic или при отключённом autocommit запрещён.
`record_contract_payment_result(*, payment_id, result)` — только доверенный серверный сервис,
публичного HTTP endpoint финализации нет. [JSON-примеры и demo-команда](ac-p2.md),
[проверки/готовность к review](ac-p2-report.md).

<a id="ac-p1-contracts"></a>
# AC-P1 — договоры

Клиентские маршруты используют Django session и CSRF. Все ответы имеют `Cache-Control: private, no-store`. Доступ предоставляется активному клиенту, чтение и отмена ограничены его договорами. Суммы в ответах передаются десятичными строками с двумя знаками, даты договоров — ISO 8601 UTC с `Z`.

| Метод и путь | Тело запроса | Успех |
|---|---|---|
| `POST /api/contracts/quote/` | `product_id`, `pickup_point_id`, `duration_days` | `200`, эти же поля плюс `hourly_rate_applied`, `initial_amount`, `currency`, `available_count`. Расчёт без бронирования |
| `POST /api/contracts/` | Поля quote плюс `party_type`, `party_input`, `creation_key`, `expected_initial_amount` | `201` новый Contract DTO, `200` точный повтор |
| `GET /api/contracts/` | — | `200`, массив Contract DTO в порядке `-created_at,id` |
| `GET /api/contracts/{uuid}/` | — | `200`, Contract DTO |
| `POST /api/contracts/{uuid}/cancel/` | `{}` | `200`, отменённый Contract DTO, включая повтор отмены |

`duration_days` — целое число от 1 до 365. Сервер повторяет расчёт при оформлении. Для ФЛ `party_input` содержит `full_name`, `address_token` от P5. Для ЮЛ — `organization_id`, `representative_name`, `confirmed: true`. Телефон берётся из аккаунта. При повторе оформления используйте тот же UUID и те же параметры, включая исходный токен и ожидаемую цену. После успешного оформления точный повтор работает и по истечении срока токена. При смене параметров для того же ключа сервер возвращает `409 idempotency_conflict`. При изменении цены нового запроса — `409 stale_quote`.

Поля Contract DTO и форматы соответствуют [§4.5 учебного контракта](academic-contracts.md#45-http-api-утверждённые-маршруты-и-json). Флаги `can_pay` и `can_cancel` отражают состояние и срок неоплаченной брони. Платёжный метод и долг проверяются при начале оплаты. `can_extend` также учитывает денежный лимит и ожидающий платёж. Ошибки имеют форму `{code, detail}`. `400 invalid_input` для неверных данных, `403 permission_denied` для отсутствия доступа, `404 not_found` для чужого или отсутствующего договора. Конфликты возвращают `409` с кодом `conflict`, `no_availability`, `invalid_state`, `payment_pending`, `stale_quote` или `idempotency_conflict`. При временной недоступности возвращается `503 upstream_unavailable`.

Ответы существующих employee API содержат `contract_id`, `contract_status`, `contract_current_end_at`, `contract_can_issue`, `contract_requires_attention`. Для обычной брони или аренды эти поля равны `null`. `contract_can_issue` отражает состояние предоплаты, действующий срок и отсутствие ручного разбора. Положительный осмотр, актуальность назначения и права сотрудника проверяются при выполнении выдачи. Неисправный экземпляр по оплаченному договору при окончательном отказе от замены остаётся удержанным, а договор получает `requires_attention`.

P2 использует [внутренние команды P1](academic-contracts.md#44-контракт-p1--p2--зависимость-только-p2-от-p1) внутри своей внешней транзакции. При начале и завершении каждого платежа первым действием вызывается `lock_contract_for_payment`. Строки Extension и Payment блокируются после Contract. Подтверждение платежа выполняется через внутренний интерфейс. Отмена и expiry используют ту же политику удержания, что выдача. Возврат при pending-продлении возвращает `409`, а успешный возврат сохраняет оплаченный итог в `Rental.final_amount`.

<a id="ac-p5-integrations"></a>
# AC-P5 — действующие интеграции учебной ветки

02.12.2026, база `5bbd6ed` (merge PR #28). На этапе AC-P5 реализованы три GET ниже. SessionAuthentication,
актуальный is_active=True/account_type=customer; staff/superuser не обходят роль.
Organization — общий cache публичных реквизитов ЮЛ, не персональный объект клиента.
HEAD/OPTIONS поддерживаются; POST/PUT/PATCH/DELETE не предоставляют writers.
Ответы P5 `Cache-Control: private, no-store`; изменения ролей учитываются по БД.

| GET | Query | Ответ |
|---|---|---|
| /api/integrations/organizations/ | inn: ровно10 ASCII-цифр, без checksum-правила;12цифр ИП не поддерживаются | {organizations:[Organization DTO]}, [] при отсутствии |
| /api/integrations/addresses/ | query:3–200символов после trim, без управляющих символов | {suggestions:[{value,fias_id,address_token}]}, максимум10 |
| /api/integrations/exchange-rates/ | amount необязателен | {rates,rate_date,stale,amount_rub,equivalents} |

Дубли query parameter и неизвестные параметры →400; пользовательский URL, роль,
цена как источник платежа, API key и реквизиты записи не принимаются.
amount —1–10 ASCII-цифр, опционально точка и1–2цифры; диапазон0…9999999999.99.
Экспонента, знак, NaN/Infinity, десятичная запятая/лишние знаки отвергаются.
Отсутствующий amount даёт amount_rub=null/equivalents=null, не0.00.

## P6: точные формы

Только синтетический пример организаций:

```json
{"organizations":[{"id":"00000000-0000-4000-8000-000000000006","inn":"0000000000","kpp":"","ogrn":"0000000000000","name":"Синтетическое учебное ЮЛ","legal_address":"Синтетический адрес","fetched_at":"2026-12-02T10:00:00Z","source":"dadata"}]}
```

Несколько филиалов возвращаются все; пользователь явно выбирает UUID.
Пустой/отсутствующий КПП нормализован в'', буквенные позиции не запрещены новым
regex. IP/чужой INN не сохраняются. Невалидные подходящие варианты пропускаются;
если весь matching-ответ испорчен,503, а не вымышленные реквизиты. Противоречивые
дубли одной пары inn/kpp →503. Повтор обновляет тот же UUID, старые snapshots
договоров не пересчитываются. Хранятся только необходимые поля, не rawresponse.

```json
{"suggestions":[{"value":"Синтетический адрес","fias_id":null,"address_token":"<server-signed-opaque-token>"}]}
```

Нет FIAS →null, не фиктивный UUID. Токен содержит подписанный snapshot value/fias_id;
это не шифрование. P6 передаёт address_token в party_input P1, не объявляет
произвольный адрес проверенным. Токен не подтверждает личность/проживание.
Подпись Django signing, salt `beri.academic.address.v1`, max_age900s.
Ограничение token32768символов покрывает JSON-escaped адрес до1000Unicode-символов.
Не хранить/не отправлять адреса и токены в analytics/логи.

Синтетический пример справочного курса (не runtime fallback):

```json
{"rates":[{"currency":"USD","nominal":1,"value_rub":"90.00000000","rate_date":"2026-12-02","fetched_at":"2026-12-02T10:00:00Z","stale":false},{"currency":"EUR","nominal":1,"value_rub":"100.00000000","rate_date":"2026-12-02","fetched_at":"2026-12-02T10:00:00Z","stale":false}],"rate_date":"2026-12-02","stale":false,"amount_rub":"3600.00","equivalents":{"USD":"40.00","EUR":"36.00"}}
```

RUB×nominal/value_rub, Decimal/ROUND_HALF_UP, без float. value_rub имеет8знаков,
денежные строки —2. rate_date берётся из XML. Отображать stale и дату; USD/EUR
только информационные, не сумма списания. Последняя полная пара одной даты читается
одним SQL snapshot; неполные/разнодатные пары не объединяются. Возраст cache
считается по наиболее старому fetched_at пары, более36h →stale.
Холодный/старый cache допускает один bounded refresh; при сбое — старая полная пара,
при её отсутствии503. Редактирование процесса/потоков не создаёт hardcoded rates.

## Ошибки и ограничения запросов

```json
{"code":"upstream_unavailable","detail":"Внешний сервис временно недоступен."}
```

400 invalid_input;403 permission_denied;429 rate_limited;503 upstream_unavailable.
Поле detail безопасное, без внешнего body/key/headers/traceback. Для отсутствующего
ключа/плохого JSON/HTTP401/403/429/5xx/timeout DaData —503, не собственный429.
429 означает только локальный бюджет. GET не требует CSRF; сессия используется
штатная, новые unsafe операции не добавлены.

DaData:30 **реальных попыток** на аккаунт за фиксированную UTC-минуту, общий бюджет
organization/address. Ошибки провайдера тоже считаются; invalid input/нет ключа —нет.
При configured LocMemCache счётчик атомарен внутри процесса; между worker-процессами
не общий, после restart/eviction сбрасывается, на границе минут возможен burst.
Это demo-ограничение, не distributed anti-abuse гарантия. P6 debounce/retry не должен
бесконечно повторять429/503. Никаких автоматических сетевых retry в Backend нет.

ЦБ: один in-flight refresh на учебную PostgreSQL через session advisory lock
(42612026,5), не DB transaction. Авто-refresh дополнительно не чаще1раза/60s на
процесс через cache.add. После успеха свежий cache перечитывается; при параллельном
обновлении можно получить сохранённую stale пару/503, повторить позже. При нескольких
workers неудачные попытки ограничены их локальными cooldown, не глобальным60s budget.
Синхронная management command — явный ручной refresh и не ограничивается auto cooldown.

## P1: внутренние сервисы, без внешнего HTTP

```python
from apps.integrations.services import get_organization_snapshot, verify_address_token
from apps.integrations.errors import IntegrationError

organization = get_organization_snapshot(organization_id)
# JSON-compatible dict:
# organization_id, inn, kpp, ogrn, name, legal_address, fetched_at (UTC ISO string)
# representative_name и phone добавляет P1 из своего проверенного контекста.
address = verify_address_token(token)
# {"value": "...", "fias_id": "<canonical UUID>" or None}
```

Оба доступны внутри транзакции P1: нет HTTP/refresh и создания договора. Organization
читается из сохранённой БД, пользовательские поля не становятся доверенным snapshot.
P1 проверяет своего customer и сохраняет независимый party_snapshot. Ошибки имеют
IntegrationError.code/detail/status: неверный UUID/token/payload/expired →invalid_input400,
отсутствующая Organization →not_found404. Не отдавать произвольные traceback наружу.
P5 не импортирует P1/P2/P3/P4; source='dadata' означает источник реквизитов, не проверку
личности представителя или полномочий подписанта.

## IO и persistence

Фиксированные официальные HTTPS URLs, timeout5s **на socket IO**, тело≤1MiB;
это не обещание жёсткого wall-clock SLA. Redirects запрещены, TLS не отключается.
XML с DTD/entities, дубли/неполная пара, плохие значения →отказ до persistence.
Внешний HTTP запрещён внутри atomic/manual autocommit-off. Organization и Rates
пишутся только узкими частными parameterized ON CONFLICT writers с model validation,
короткими atomic и исходными SQL constraints. Все публичные writers/общие guards
неизменны. Пара валют записывается целиком, история других дат сохраняется.

Локальный SQL-debug не записывает DaData-поля (existing private_queries), _request
помечает sensitive locals для production error reports (не гарантия debug-страниц при DEBUG=True); django.server не пишет query strings P5, включая encoded
prefix. Reverse proxy/инфраструктурные/сторонние логи нужно настроить аналогично;
универсальную production-redaction каркас не обещает.

Настройка/команда — [academic-setup.md](academic-setup.md#ac-p5), результаты —
[ac-p5-report.md](ac-p5-report.md), примеры — [P5 fixtures](../fixtures/academic/p5-README.md).

---

# Учебные API — статус AC-FOUNDATION

02.12.2026: существующие endpoints ниже сохранены. Все новые договорные API
**пока только утверждённые контракты**, а не работающие маршруты. Их методы,
JSON/DTO, авторизация и HTTP errors находятся в [academic-contracts.md](academic-contracts.md).
Пять новых URLconf подключены, но пусты: нет fake success и вызова NotImplementedError
по HTTP. Будущие владельцы: P1 contracts; P2 contract payments/extensions;
P3 documents; P4 Telegram/internal; P5 integrations. Ничего из бизнес-пулов
в каркасе не отмечается DONE. Исторический почасовой API ниже не гарантирует
договорный hold/prepayment; адаптация этих writers относится к P1.

---

# BERI API — current public contracts

Updated 2026-12-01 against develop `e4093ed708d0b552ea1add65bb6ccc95821d3372` (merged through PR #26). S3-P6 adds two separately approved customer rental GETs and consumes the existing debt/settlement API. Models, migrations and financial services are unchanged. Earlier contracts and dated results remain below.

| Method | Path | Current contract |
|---|---|---|
| GET | `/api/categories/`, `/api/categories/{id}/` | Category id/name; details below |
| GET | `/api/products/` | Array; optional search by name (`search`) and category ID (`category`); order name/id |
| GET | `/api/products/{id}/` | Product card, category, attributes, components and current tariff or null |
| GET | `/api/pickup-points/`, `/api/pickup-points/{id}/` | Pickup point address, coordinates and working hours |
| GET | `/api/products/{id}/availability/` | Product ID and pickup points with available_count |
| GET/POST | `/api/auth/*` | Session/CSRF endpoints; exact methods and payloads in [auth.md](auth.md) |

Product list fields: id, name, category (ID), status, image_url, brand, model.
`id` and `category` are JSON numbers (BIGINT IDs), `name` and `status` are
strings; `image_url`, `brand` and `model` are nullable strings (also may be empty).
Both category/product lists are unpaginated arrays, including `[]` for no matches.
Product list is public with authentication disabled and AllowAny, just like categories.
`search` uses trimmed name `icontains`; `category` is a category ID. Together
they narrow the same queryset (AND); results are ordered by name/id.

### Product list category validation (S1 audit correction)

`category` is optional. Omitted or exactly empty (`?category=`) means no category
filter, preserving existing behavior. A supplied nonempty value must contain
**1–19 ASCII digits**, with numeric value **1…9223372036854775807** (PostgreSQL
BIGINT ID range). Leading zeroes are accepted within the 19-character limit.
Whitespace, signs, decimal/exponent notation, Unicode digits, zero, negative
numbers and oversized values return **HTTP 400**. Input is bounded before integer
conversion, including strings longer than Python's integer-conversion limit.

The default JSON response (request `Accept: application/json`) is:

```json
{"category":["Укажите целый ID категории от 1 до 9223372036854775807 (1–19 ASCII-цифр)."]}
```

This is DRF field-error JSON local to product query validation; auth's
`error.code/message/fields` and Django Admin error handling do not change.
A well-formed but nonexistent ID returns **200 []**, not 400/404. Search remains
trimmed case-insensitive name matching; search and category combine with AND.
There is no newly introduced Product.status enum or status filter.

Examples: `/api/products/?category=abc` → 400;
`/api/products/?category=9223372036854775808` → 400;
`/api/products/?category=` → the unfiltered list;
`/api/products/?search=drill&category=1` → the intersection, possibly `[]`.

The Desktop UI `/catalog` uses these endpoints via the existing same-origin
client and URLSearchParams. It maps product.category to category names using
the category list; it ignores stale responses, distinguishes API errors from
empty results, and falls back for missing/broken images. A changed array/field
contract is treated as an error. Contract changes are a BERI-104-A dependency;
do not replace the API with permanent fixtures. Details: [S1-P5 report](s1-p5-report.md).

Detail fields: id, name, description, image_url, brand, model, status, category
(id/name), attributes, components, tariff, created_at, updated_at.
Attributes expose name, unit, value_text, value_number, value_boolean;
components expose name/quantity; tariff exposes hourly_rate/valid_from/valid_to.
The current tariff satisfies `valid_from <= now < valid_to` (or has no end).
No tariff means null, not an invented zero price.

The S1-P6 Desktop UI `/products/:id` reads product detail, pickup points and
availability through the existing same-origin client. Selecting a pickup point
matches `pickup_point_id` locally; it does not add an API filter or request.
Loading, retry, 404, missing tariff/image and unavailable stock have explicit UI
states. A failed availability request is not displayed as zero stock. The UI
uses the label `₽/час`; the current API has no separate currency field.
See [S1-P6 report](s1-p6-report.md) for tests and scope.

Availability currently counts ProductItem rows with status `available` per
pickup point. It does not reserve an item or guarantee later booking; GET does
not update status. Stronger booking/issuance checks belong to S2, not S1-P3.
PickupPoint.status is an opaque string with no agreed active/inactive vocabulary
or filter in these APIs. S1-P6 displays all returned pickup points; changing
that business rule requires a separate decision.

Data entered using the new catalog Admin is read by these existing endpoints.
The Admin requires active staff and model permissions and preserves tariff and
inspection history. See [merged PR #11](https://github.com/RTU-BERI/BERI/pull/11),
[Admin code](../backend/apps/catalog/admin.py) and
[history tests](../backend/apps/catalog/test_admin_history.py). The former local
S1-P3 plan/report are not present in this Git tree; their content is not invented here. No public product,
tariff or component write API is added. Booking creation/expiry and the customer/employee booking APIs are merged in PR #15/#16. PR #19 adds rental issuance. The S3-P1 return contract is documented below.

## Category integration context (PR #6)

This adapts the Backend functionality from PR #1 to `develop` after PR #3.
The canonical models, managers, validators, database constraints, migrations,
settings and existing DB-only tests are unchanged. No new dependency is needed.

## Public read contract

`GET /api/categories/` returns a JSON array containing only `id` and `name`:

```json
[
  {"id": 2, "name": "Бытовая техника"},
  {"id": 1, "name": "Инструменты"}
]
```

An empty dictionary returns `[]`. Results are ordered by `name`, then `id`,
using PostgreSQL's configured collation. There is no pagination in this contract.
Ordering is defined in the API queryset, not in the canonical model's Meta.

`GET /api/categories/{id}/` returns one object with the same two fields.
An absent or invalid identifier returns HTTP 404. The URL names remain
`category-list` and `category-detail`, as in PR #1.

Both endpoints are public. They do not authenticate sessions or credentials,
and do not expose accounts, products, payment data or nested relationships.
Their explicit access policy does not depend on global DRF permission settings.
This endpoint never represents proof of a customer's or employee's identity.

HEAD and OPTIONS are supported. POST, PUT, PATCH and DELETE are unavailable
on the list and detail routes and return HTTP 405 without changing categories.
The serializer exposes read-only fields. No category write API is introduced.

The `/api/` prefix preserves PR #1. A future switch to `/api/v1/` requires a
separate API-contract decision; no second alias is introduced here.

## Django Admin

PR #6 registered only `ProductCategory`. S1-P3 now additionally registers
Product, AttributeDefinition, CategoryAttribute, ProductAttributeValue,
ProductComponent and ProductTariff through merged PR #11. The category list shows ID/name,
supports name search, and orders by name/ID. Historical operational
records outside catalog remain outside these editing screens. Allowed catalog
operations are documented in [merged PR #11](https://github.com/RTU-BERI/BERI/pull/11),
[backend/apps/catalog/admin.py](../backend/apps/catalog/admin.py),
[Admin behavior tests](../backend/apps/catalog/test_product_admin.py) and
[history protection tests](../backend/apps/catalog/test_admin_history.py).
Historical rentals/payments are not registered.

Admin uses Django's existing access rules: an active staff account plus the
relevant `catalog.view_productcategory`, `add_productcategory`,
`change_productcategory` or `delete_productcategory` permission. A view permission
does not grant add/change/delete. An active staff superuser has all permissions.
Merely having `is_staff`, an Employee profile, or a particular `Account.status`
does not grant category CRUD rights. No new status vocabulary or admin account
type is introduced. Sensitive Account/Employee/Group Admin follows the separate
PR #7 policy described in accounts.md.

The standard admin form enforces required names, the 100-character limit and
uniqueness. Existing `PROTECT` relationships prevent deletion of categories used
by Product or CategoryAttribute, including through bulk delete. No forced delete
or alteration of historical records is added.

## Database and migration boundary

ProductCategory remains the canonical BIGINT ID plus unique VARCHAR(100) name.
The 21 domain models and 11 project migration files from PR #3 are retained.
In particular, do not copy PR #1's alternative `catalog.0001_initial`, add its
model Meta options, or replace the canonical catalogue tests with its four tests.
The canonical initial migration also creates AttributeDefinition.

The old PR #2/#4 models were not copied into PR #6. Account access was integrated
separately by PR #7, and product reads by PR #9, using the canonical schema.

## Verification in a disposable PostgreSQL environment

The PR #6 tests are `apps.catalog.test_category_api` and
`apps.catalog.test_category_admin`; the original 449 DB/auth test IDs remain.
Tests cover API responses, rejected mutations, Admin permissions, validation
and protected deletion. Execution results belong to the integration report;
the old four-test result from PR #1 is not a result for this adapted tree.

Use a dedicated PostgreSQL 17 server/database with its own credentials and port.
Set DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT and Django environment variables
for that environment. Do not reuse the main `beri` database, its named volume,
or a populated database from another branch's alternative initial migrations.
The following commands are for that disposable environment only, from `backend`:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py migrate --plan
python manage.py test apps.catalog.test_category_api apps.catalog.test_category_admin --noinput
python manage.py test apps.accounts apps.catalog apps.pickup_points apps.inventory apps.reservations apps.payments apps.rentals --noinput
```

`migrate` writes to the configured disposable database. The test runner creates
and drops a separate `test_<DB_NAME>` database on that dedicated server.
Neither command should target the main server or an existing shared volume.
The current README describes PostgreSQL setup. Do not substitute SQLite for these checks.

## S2 booking context (merged PR #15/#16)

- `POST /api/reservations/`: customer, product_id/pickup_point_id/request_id UUID;
  request UUID is the Reservation PK. Retry reuses the record; TTL60 minutes.
- `GET /api/reservations/`: own bookings; `POST /api/reservations/{uuid}/cancel/`:
  own active unexpired booking. Existing contracts are unchanged.
- `GET /api/employee/reservations/`: actual Employee of the point, active account
  and accounts.view_employee. Existing serializer includes customer phone within
  this authorized scope; new inspection output below does not include it.
- `python manage.py expire_reservations`: synchronous sweep; no scheduler added.

## S2-P4 pre-issue inspections and replacement

These BERI-301-A/B endpoints are merged in PR #17.
Session authentication and CSRF remain enabled. An active Account of employee
type AND an Employee profile in the booking's stored pickup point are required.
Staff/superuser flags never bypass Employee or point checks. API code does not
require is_staff. Permission/profile/point are resolved from fresh database data
and repeated inside the write transaction; client employee/point claims are rejected.

| Method | Path | Django permissions |
|---|---|---|
| GET | `/api/employee/reservations/{uuid}/inspections/` | rentals.view_inspection |
| POST | same inspections URL | rentals.add_inspection |
| POST | `/api/employee/reservations/{uuid}/replace/` | rentals.add_inspection + rentals.add_inspectionproblem + reservations.change_reservation + reservations.add_reservationitemassignment |

GET returns reservation_id/status, initial_product_item_id, assigned_product_item_id,
expires_at, expected_assignment_id (null after closing), and inspections array.
It can read terminal history and performs no lifecycle writes. Its short header
lock prevents an inconsistent assignment/header snapshot; it does not subsequently
lock items. It supplies the expected ID before the first observation for S2-P6.

Healthy inspection POST:

```json
{
  "expected_assignment_id": 17,
  "condition_ok": true,
  "completeness_ok": true,
  "comment": "Проверено сотрудником",
  "problems": []
}
```

Problem inspection with atomic replacement POST:

```json
{
  "expected_assignment_id": 17,
  "condition_ok": false,
  "completeness_ok": true,
  "comment": null,
  "problems": [{"problem_type": "damage", "description": "Трещина корпуса"}],
  "reason": "Повреждение корпуса",
  "replacement_item_id": 42
}
```

replacement_item_id may be omitted/null for automatic lowest-ID eligible stock.
The item must be available, same Product/PV, never previously assigned in this
reservation, without open Assignment or active Rental. Busy/changing stock is409,
not automatic cancellation. No automatic retries or network calls under locks.

If no automatic candidate exists or decline_replacement=true, cancellation in
that same transaction requires explicit nonblank completion_reason<=50. Without
it,400 and complete rollback. An explicitly invalid/unavailable target is409,
even if completion_reason was supplied. decline_replacement and an explicit
replacement ID cannot be combined. No fallback cancels for a temporarily locked item.

reason is required, nonblank<=30, literal free text (no new enum), stored on the
new Assignment and on quarantined item's status_reason. Employee is recorded on
the Inspection/new Assignment. For employee cancellation it remains on Inspection;
the old assignment is closed without rewriting its original author/reason.

Problems: existing choices damage/malfunction/missing_component/other. Nonblank
description is required. missing_component additionally requires product_component_id
and missing_quantity>0; component must belong to this Product and summed quantities
for it in this inspection cannot exceed stored component quantity. Other types
must have both optional fields null/omitted. condition_ok iff no damage/malfunction/other;
completeness_ok iff no missing components. Healthy endpoint accepts no problems.
Unknown/server-controlled fields are400, not silently ignored. Comment is nullable
literal text; no trimming/casefolding defines a retry. Problem rows may repeat
within the approved aggregate bound. No penalty/debt is inferred from a problem.

Successful POST returns200 with inspection (explicit history fields/problems),
reservation_id/status, initial/assigned_product_item_id, assignment_id, sequence_no.
Inspection timestamps/actor/type/parent are server-owned. customer_confirmed_at
remains null. Inspection/replacement does not create Rental; issuance is a separate operation below. The first inspection freezes the
existing product's component set via canonical guards.

One immutable observation per current assignment: same employee and exact same
healthy payload return the stored ID/time without another event; differing data,
an existing observation before attempted replacement, stale assignment or repeated
replacement give409. New assignments may be inspected again after replacement.
All writes require active status AND server T<expires_at after all row locks.
Expiry/terminal state returns409 without writes; no extension or auto-expiry here.

Lock order: Actor Account -> Employee -> Product -> PickupPoint -> Items ordered
by PK -> Reservation -> Assignment -> location histories. Product/point NO KEY
UPDATE pins components/parents, also serializing inspections of the same product
or point (a deliberate conservative throughput limit). Item locks use NOWAIT;
busy item is409. Thus replacement never locks Reservation and then the new item.
Server time is sampled after all waiting row locks. Supported ORM services guard
history; arbitrary raw SQL remains outside these cross-table invariants.

Existing cancel/expire retain their logic: only the final reserved item is freed,
old quarantined items stay unavailable. A close that pre-read an old pointer while
replacement won may refuse with a controlled conflict instead of modifying the
new assignment; refresh/reinvoke the caller or next expiry sweep is needed.

Errors:400 invalid payload/domain data,403 access/CSRF,404 unknown/foreign-PV
booking,409 lifecycle/stale/busy conflicts. Default DRF error shapes are retained;
auth's separate error envelope and global Admin policy are unchanged. API status
uses is_active, not an invented Account.status or Product/PV status vocabulary.

Implementation: [services](../backend/apps/rentals/services.py),
[API](../backend/apps/rentals/views.py), [tests](../backend/apps/rentals/test_pre_issue.py).
Checks, limitations and handoff: [S2-P4 report](s2-p4-report.md).

## S2-P6 employee Desktop consumer (BERI-206-B)

UI routes are `/employee/reservations` and `/employee/reservations/{uuid}`.
The list GET returns an array using the existing ReservationSerializer. The
screen keeps ID, product/PV/item IDs, status and expires_at. Customer phone is
discarded from screen state and is not rendered. History GET supplies the
current expected_assignment_id for every write, including the first inspection.

The healthy inspection uses condition_ok=true, completeness_ok=true and an
empty problems array. The minimal replacement form records one condition
problem (damage, malfunction or other), description and reason up to 30 chars.
Completeness is explicitly checked. Missing-component input, which requires
component IDs and quantities, is outside this minimal form. History can display
all problem descriptions returned by the server.

Replacement omits replacement_item_id for automatic server selection. An
unchecked cancellation consent omits completion_reason. No candidate then
produces the existing 400 rollback. Explicit consent includes the literal
`Нет свободной замены`. No candidate then cancels atomically. A busy/conflicting
item remains a 409 and does not imply cancellation.

The issue request in PR #19 is
`POST /api/employee/reservations/{uuid}/issue/` with only
`{"expected_assignment_id":17}`. First success is 201, exact replay is 200.
The Rental JSON includes id, reservation_id, product_item_id, status, started_at,
started_by_employee_id, tariff_id and hourly_rate_applied. The screen keeps only
id/status/started_at, shows successful handover/start and reloads history. The
list is fetched again when returning from details. Admission, actual timestamps,
financial conditions and all lifecycle writes belong to Django.

Session/CSRF use the existing shared client. A synchronous in-flight guard plus
disabled controls prevents a double click. Failed POST is never automatically
retried. After a conflict or an unknown result, only a GET refresh re-enables
actions. A recorded healthy inspection or fulfilled booking is reconciled from
history rather than replaying the write. HTTP 400, 401/403, 404, 409 and network
failures have explicit Russian messages. No server contract changes are made.

## S2-P5 rental start (BERI-301-C)

`POST /api/employee/reservations/{uuid}/issue/` (`rental-start`). Request:

```json
{"expected_assignment_id": 17}
```

The ID comes from GET inspections. Standard DRF positive BIGINT validation applies.
Unknown/server fields (payment_method_id, employee_id, tariff_id, status, timestamps)
are 400. Retain the original assignment ID for retry after fulfillment.

Requires an active employee Account, Employee profile in the stored PV and all of:
`rentals.add_rental`, `reservations.change_reservation`,
`reservations.change_reservationitemassignment`, `inventory.change_productitem`.
Staff is not required; superuser cannot bypass Employee/PV scope. Existing session
and CSRF behavior is preserved; no new authentication or demo launch mode is added.

Admission: active customer Account of type customer, active unexpired booking after
waiting locks, current open assignment,
reserved item with consistent PV/location/history and no active Rental, one positive
current pre_issue Inspection without problems, no open customer Debt, own default/
active/confirmed PaymentMethod passing existing model validation, and a tariff
covering the final event time. Issuance neither verifies a bank card nor inspects
an ID prefix, DEBUG, client address or database infrastructure.

Atomically: insert Rental(active) with actual item/employee/payment/tariff/rate and
started_at=T; set Reservation fulfilled/completed_at=T; close current Assignment
released_at=T; set Item rented. Earlier history and Inspection are unchanged.
ended_at, ended_by_employee and final_amount remain null.

Response is one Rental object with exactly: id, reservation_id, product_item_id,
status, started_at, started_by_employee_id, tariff_id, hourly_rate_applied.
UUIDs are strings, item/tariff/employee IDs are integers, rate is a Decimal string.
No payment identifier or customer phone is exposed. First success 201; exact replay
by the same employee and assignment 200; incompatible replay 409. Replay still checks
access but does not rerun TTL, current payment/debt/tariff admission or _locked_booking.

Errors: 400 invalid input; 403 access/CSRF; 404 absent/foreign-PV booking; 409 lifecycle,
assignment, inspection, debt, payment, tariff or busy/conflicting operation.
Existing DRF field-error/detail conventions remain; auth's envelope is unchanged.
Failure does not extend/cancel a booking or partially issue an item.

The existing _source Product/PV locks protect the Rental existence precheck.
Replay then locks Reservation and returns without taking Item afterward. New issue
locks Customer before Item, then Reservation/Assignments/location through
_locked_booking, PaymentMethod and Tariff. Time and permissions are rechecked after
all waiting locks. If the selected tariff expired while waiting, 409 allows refresh/
retry. Tariff.save's existing history guard remains intact. Future debt/default
writers must take Customer before financial rows to protect the absence predicate.

Test data only: `python manage.py create_test_payment_method CLIENT_UUID` uses DEBUG
for the command, generates a test identifier and refuses to replace an existing
default (returns its ID without changes). No PAN/CVV, provider verification or
public payment creation endpoint is added. The issue service accepts any otherwise
valid PaymentMethod, including a future provider-created record.

MVP limit: the employee confirms physical handover. Separate customer confirmation
is not implemented; customer_confirmed_at is not populated and NULL does not block
issuance. Return, billing, Payment/Debt writes and Frontend are outside this task.

## S3-P1 employee rental return (BERI-302-A/B)

`POST /api/employee/rentals/{rental_uuid}/return/` confirms the return and submits
the final inspection in one operation. Use the Rental UUID from issuance.
The request uses an active Employee session, a CSRF token, and the permissions
`rentals.add_inspection`, `rentals.change_rental`, and
`inventory.change_productitem`. Requests with problems also require
`rentals.add_inspectionproblem`. The server resolves the employee's pickup point
and the issuance point from stored records.

Send JSON with required boolean fields `condition_ok` and `completeness_ok`.
`comment` is optional text or null. `problems` is an optional list, empty by
default. Each problem has a `problem_type` and nonblank `description`. The
`missing_component` type requires a component ID from the rented product
(`product_component_id`) and a positive `missing_quantity`. The sum for
each component may not exceed its configured quantity. Use `damage`,
`malfunction`, or `other` for condition problems. Both flags must agree
with the list. The server sets the staff identity, time, and amounts.

- **201** returns the completed rental fields `id`, `reservation_id`,
  `product_item_id`, `status`, `started_at`, `ended_at`,
  `ended_by_employee_id`, and `final_amount` (a decimal string), plus the
  saved `inspection` and `item_status` at the time of return.
- **200** returns the original result for the same employee with the same
  inspection payload. The order of problems is preserved and is part of the
  replay check. An omitted comment is equivalent to null, and omitted problems
  are equivalent to an empty list.
- **400** indicates invalid input, **403** an authorization or CSRF failure,
  **404** a missing rental or foreign pickup point, and **409** incompatible
  history, a conflicting replay, or failure to close and price the rental.

The inspection and its problems, `Rental.final_amount` and completion, and
the item's resulting `available` or `unavailable` status commit together.
The same server time is used for the inspection, rental end, and item transition.
The return uses the rate fixed at issuance. Payment processing starts in a separate operation.

## S3-P5 employee rental reads (BERI-304-A)

Added with explicit user approval in `feature/s3-p5-employee-return`, based on
develop `71e5bfe` (merged PR #24). The existing return POST/service is unchanged.

- `GET /api/employee/rentals/`: 200, array of **active** rentals of the employee's
  issuance pickup point. Fields: `id` (UUID), `product_item_id` (integer),
  `product_name` (string), `pickup_point_id` (integer), `status` (`active`),
  `started_at` (ISO timestamp). Ordered by descending start time, then UUID.
- `GET /api/employee/rentals/{uuid}/`: 200, same fields for active/completed,
  plus `ended_at` (ISO/null), `final_amount` (decimal string/null),
  `components: [{id: integer, name: string, quantity: positive integer}]`,
  and `return_result` (null when active; the saved POST result when completed).
  Component IDs belong to the rented product. Completed rows remain readable
  after reload; they disappear from the active list.

Both use session authentication, the current active Employee/profile and an
issuance-point scoped queryset (`reservation.pickup_point_id`). List requires
`rentals.view_rental`, detail also `rentals.view_inspection`. No customer identity
or payment method is included. Anonymous/customer/missing permissions: 403;
foreign/missing UUID: 404. A completed legacy row missing its inspection returns
409 instead of claiming a verified return. Caller query parameters cannot widen scope.
Only GET/HEAD/OPTIONS are allowed; these endpoints do not write history or state.

Detail locks only Rental while reading completion and the immutable saved
inspection. `return_result.item_status` is the historical post-return status,
derived by the existing returned_item_status helper, not the item's later state.
No subsequent Product/Item/Reservation locks are acquired.

After a lost POST response or 409 the UI reads detail before any new manual
attempt. It never automatically retries POST or claims success without a valid
server result. Saved inspections have no update endpoint: edits are possible
only before POST; a changed replay returns 409. Contract, real tests and current
review limitations: [S3-P5 report](s3-p5-report.md).

## Reservations contract consumed by S2-P3 (2026-11-19)

Originally inspected on 2026-11-18 in PR #15/#16. On 2026-11-19 both are merged;
reservation routes, serializers and views were compared with develop `9bf42db47f76b848e883f285ffd0caf67ce0c8b7`
and match the contract below. This is a source comparison, not a live test.
Backend files are inherited unchanged from develop.

| Operation | Success |
|---|---|
| `GET /api/reservations/` | 200, array of the current customer's own reservations |
| `POST /api/reservations/` | 201, reservation, including an idempotent retry |
| `POST /api/reservations/{uuid}/cancel/` | 204, empty body |

Create JSON is exactly `product_id` (positive integer), `pickup_point_id`
(positive integer), `request_id` (UUID string). Backend chooses the physical
item. One operation retains its UUID for network/5xx/invalid-response retries;
only an explicitly new operation gets a new UUID.

Response fields: `id` (UUID), `product_id`, `pickup_point_id`,
`assigned_product_item_id` (integer or null), `status`, `created_at`,
`expires_at`, `cancelled_at`, `completed_at`. The last two timestamps may be
null. The serializer also returns `customer_phone`; S2-P3 deliberately discards
it. There are no embedded product names, photos, PV addresses, tariff or
`server_time`. Catalog/PV requests supply optional display information.

The four statuses are `active`, `cancelled`, `expired`, `fulfilled`. The server
creates a 60-minute hold. Retry returns the original record's current status
and deadline; it may already be completed. GET availability never guarantees
POST success. GET reservations does not run the expiry command.

The merged reservation API uses DRF `detail` or field-error JSON, unlike auth's
`error.code/message/fields`. The shared client supports both without changing
auth's codes. Do not infer a no-stock conflict from HTTP 409 alone. Until stable
codes are agreed, the Frontend recognizes only the two exact checked service
messages about no free items / an item assigned to another reservation; UUID,
expiry and other conflicts retain their own message. Session 403 requires a
fresh `auth/me` check; it is not automatically logout. Another customer's
reservation is outside the cancel queryset and returns 404.

The client can observe response metadata through optional fourth `api` argument;
existing payload return values stay unchanged. HTTP `Date`, when valid, supplies
an approximate server clock; otherwise the UI explicitly labels device time.
Countdown never writes status and requests server state once on reaching zero.

Remaining acceptance checks: real session/CSRF behavior, concurrent booking,
UUID retries, ownership, server expiry and regular expiry scheduling. Stable
error codes remain a contract improvement to agree with the Backend team.
Actual test results and live limitations: [S2-P3 report](s2-p3-report.md).


## S3-P4 debts and full settlement (BERI-303-C)

Merged in PR #26. Customer session authentication and CSRF
are unchanged. Actual active customer and ownership via
Debt.rental.reservation.customer_account are checked; staff/employee/superuser
cannot pay another customer's debt. No new model permissions are required for
an owned debt. Foreign/absent UUID is404; own list never includes others' debts.

| Method | Path | Response |
|---|---|---|
| GET | `/api/debts/` | All own open/paid debts, array ordered by descending created_at then id |
| GET | `/api/debts/{uuid}/` | One owned debt |
| POST | `/api/debts/{uuid}/settle/` | One full settlement attempt through existing S3-P3 service |

Debt fields, exactly: id, rental_id, amount (Decimal string), status (open/paid),
created_at, settled_at (null while open), payment_status (latest attempt status or null).
GET does not create/reconcile debts or send payment requests. Latest status is
computed in the same SQL snapshot; it helps S3-P6 show pending without resending.
No frontend is implemented here.

POST input:

```json
{"idempotency_key": "client-generated-stable-key"}
```

Only this nonblank literal key<=255 is accepted, without trim/casefold.
amount (even the exact full amount), payment_method_id, customer_id, status,
settled_at, result and other unknown/server fields give400. No partial amounts.
The server uses the whole positive Rental.final_amount and the originally saved
Rental.payment_method. That method must still be active/confirmed/owned before a
new attempt. Replacing cards/confirming a new method is outside S3-P4.

Response:200 for a definitive attempt (including failed),202 for pending:

```json
{
  "debt": {
    "id": "debt-uuid",
    "rental_id": "rental-uuid",
    "amount": "12.00",
    "status": "paid",
    "created_at": "2026-12-01T12:00:00Z",
    "settled_at": "2026-12-01T12:05:00Z",
    "payment_status": "succeeded"
  },
  "payment": {
    "id": "payment-uuid",
    "amount": "12.00",
    "status": "succeeded",
    "created_at": "2026-12-01T12:05:00Z",
    "resolved_at": "2026-12-01T12:05:00Z"
  }
}
```

Identifiers above are placeholders. Provider operation IDs, idempotency keys,
failure code/message, payment method token and customer phone are not returned.
The response reloads requested Payment and Debt in one SQL statement, so a retry
finalized concurrently does not report a stale pending object beside paid Debt.
For a historical failed-key replay after later success, the requested Payment
remains failed while the debt remains paid; latest payment_status shows succeeded.

### Creation and payment lifecycle

After a trusted definitive failed result for completed Rental with positive full
amount, persist failed Payment and create one open Debt with that same amount in
one transaction. Debt.rental OneToOne is the existing SQL duplicate protection.
Repeated failed results preserve debt ID/created_at/amount. A late failed replay
never reopens a debt paid by a later successful attempt. First succeeded payment
without Debt does not invent a debt. Zero rental is not payable and has no debt.

A succeeded full payment changes existing open Debt to paid and sets settled_at
atomically with Payment resolution. Replays preserve resolution/settlement dates.
Decline or pending leaves open. Account flags/status are never changed.

The existing start_rental open-debt gate is reused, not duplicated or relaxed.
All debt writers take the same Customer lock, so issuance either sees open debt
or observes committed payment/paid status (NOWAIT issuance may return409 and need
refresh). Existing return/completion continues regardless of debt/payment status.

### Idempotency and pending: approved contract 01.12.2026

- Same key and same rental/method/amount returns stored attempt, **including pending**,
  without factory/charge call. Same global key for another request is409.
- Another key while any pending exists is409, without a second dispatch.
- After definitive failed, a new key may make a new full attempt against same Debt.
- An already-paid debt returns its existing successful payment for a fresh unused
  key, without creating a new attempt or consuming that key. A key already used for
  another rental is still rejected. Same successful key is an exact safe replay.
- If a worker dies after reserving pending or loses the adapter result, the attempt
  remains pending. No timeout-based failed/debt conversion, auto-resend or retry.
- Internal `record_payment_result(payment_id, PaymentResult)` can finalize a pending
  operation later, matching its saved external_id when present. Identical terminal
  results replay unchanged; conflicting terminal/pending/foreign-operation results
  are rejected, never overwrite a terminal status. Only trusted integration code
  supplies this result; **no client HTTP result endpoint exists**. No provider
  authentication/webhook/polling mechanism is simulated by this internal function.

Existing create_payment_attempt(rental_id,idempotency_key) stays the trusted initial
payment entrypoint. New optional owner/debt arguments are used only by settle_debt;
current customer/ownership is checked inside the preparation transaction. Financial
finalization still records a real trusted outcome if the account was deactivated
while the adapter ran; it does not authorize a new client request.

Locks: Customer -> Rental (self only, not select_related parent locks) -> Payment
-> Debt. Adapter charge runs **between** short atomic blocks. Callers must invoke
create_payment_attempt/settle_debt from autocommit, never wrap the adapter in their
own transaction. record_payment_result performs DB work only and can participate
in an existing trusted transaction. Existing tests that use TestCase/explicit test
transactions with mocks do not prove an external call outside caller-owned atomic;
new TransactionTestCase/in-flight adapter tests specifically verify that contract.

### Errors, sandbox and scope

400 invalid/missing key or extra fields;403 auth/CSRF;404 missing/foreign debt;
409 financial mismatch, unavailable method/adapter configuration, pending/key
conflict or invalid result;503 unknown adapter timeout/runtime error. Error responses
are generic and do not echo provider data. After unknown result GET state first;
a pending replay does not initiate another charge.

The original configured adapter is used: disabled by default; test requires DEBUG
and a server-selected succeeded/failed/pending scenario. No real bank, PAN/CVV,
new adapter, model/migration, debt amount override, issuance gate, pricing/return
rewrite, scheduler or frontend is introduced. Arbitrary raw SQL remains outside
service-only history guarantees. Historical failed rows without Debt are not
backfilled by reads; a trusted terminal replay can reconcile them. Bulk historical
backfill was not run against the main database.

Code: [payment/debt services](../backend/apps/payments/services.py),
[client API](../backend/apps/payments/views.py), [new tests](../backend/apps/payments/test_debts.py),
[concurrency tests](../backend/apps/payments/test_debt_concurrency.py).
Actual results and limitations: [S3-P4 report](s3-p4-report.md).

## S3-P6 consumer boundary (2026-12-01)

Frontend `/my-rentals` consumes the existing debt endpoints:

- `GET /api/debts/`: unpaginated own-debt array, SQL order `-created_at,pk`.
- `GET /api/debts/{uuid}/`: refresh one owned debt, no write/reconciliation.
- `POST /api/debts/{uuid}/settle/`: only `{idempotency_key: string}`; validated
  200/202 payload is followed by GET. No user amount or payment method input.

Nullable fields: settled_at while open, payment_status when no attempt is
available. Amount is a positive numeric(12,2) Decimal string, never a JS number.
Read validation rejects duplicate debt/rental IDs, unknown statuses, invalid
dates/amounts and an unexpected pagination envelope. Settlement validates both
public objects, their IDs/amounts and the immutable rental relationship.

The requested attempt's status may differ from latest payment_status after a
historical failed-key replay; the UI presents the latest debt snapshot rather
than reopening paid debt or overwriting latest success with an old failure.
Server text/adapter errors are not displayed. Pending and unknown are distinct;
no background charge, partial payment, client cost calculation, automatic debt
creation or expiry-based failed transition is introduced.

### Approved customer rental reads

The audit found no customer rental/history HTTP API on base develop. The user
then explicitly approved these two GETs and their tests, without changes to
models, migrations, financial services or employee operations:

| Method | Path | Response |
|---|---|---|
| GET | `/api/rentals/` | Own active/completed rentals, unpaginated array ordered `-started_at,pk` |
| GET | `/api/rentals/{uuid}/` | One owned rental; foreign/missing UUID is404 |

Fields: `id,reservation_id,product_id,pickup_point_id,status,started_at,ended_at,
hourly_rate_applied,final_amount,payments,debt`. status is active/completed.
Hourly rate is the immutable issuance snapshot, Decimal string; final_amount
is the stored server result (Decimal string, including `0.00`, or null while
active). Active ended_at is null. UI defensively displays an unavailable
completed final_amount as unknown, never zero; current DB completed rows require
a non-null final amount. No duration-based financial calculation is performed.

payments is an array ordered `created_at,pk` of public fields
`id,amount,status,created_at,resolved_at`; pending resolved_at is null. An empty
array is not a successful payment. debt is the existing public Debt object or
null, including latest payment_status. No provider IDs, tokens, idempotency keys,
raw failure text/codes, customer phone, employee details or card data are exposed.
Product/PV labels and image are optional enrichment from existing public APIs.

Each Rental/Payment/Debt result comes from a single PostgreSQL SELECT snapshot:
correlated JSON subqueries aggregate only public payment/debt fields; Decimal
amounts are cast to strings. No physical/payment write locks, reconciliation or
new payment requests occur on GET. There is no per-row serializer query.
SessionAuthentication is explicit; IsClientOwner and ClientOwnedQuerysetMixin
recheck current active Customer and ownership through reservation.customer_account.
Anonymous/inactive/Employee receive403; staff/superuser do not bypass ownership.
HEAD/OPTIONS supported; POST/PUT/PATCH/DELETE forbidden405 (CSRF remains active).
Caller-supplied owner/role filters never widen the queryset.

UI separates active/history on one page, uses Backend completion and amounts,
renders payment state separately from debt state, and refreshes rental reads
after a verified debt operation. Duration is display-only, from started/ended
timestamps with approximate HTTP Date clock for active rentals; no reserve TTL
or local price arithmetic is involved. Audit/approval boundary:
[S3-P6 contract](s3-p6-backend-contract-request.md).

Fresh mocked/live evidence, commands and remaining acceptance checks:
[S3-P6 report](s3-p6-report.md).


## AC-FINAL — совместимость клиентских историй

`GET /api/reservations/`, `GET /api/rentals/`, `GET /api/rentals/{id}/`
сохраняют прежние session/CSRF/ownership правила и добавляют `contract_id: UUID | null`.
`null` означает прежнюю почасовую запись, UUID — связь с договором. Поле только для чтения;
ни скрытые данные другого владельца, ни изменение договора через этот DTO не разрешены.
Frontend допускает отсутствие поля для обратной совместимости со старым Backend,
но некорректный UUID отклоняет как ошибку ответа.

Договорная строка ведёт в `/my-contracts/{id}`; клиентская история не предлагает для неё
старую отмену, обратный отсчёт 60 минут или postpayment. Обычные исторические записи
сохраняют прежние действия. Сам Backend по-прежнему запрещает legacy charge договорной Rental.

Проблемный предвыдачной осмотр оплаченного договора без замены фиксирует `unavailable`
и `requires_attention`, не отменяя договор и не создавая Rental. `completion_reason`
для такой ручной обработки не требуется; для прежнего сценария отмены по-прежнему обязательна.
Публичные HTTP маршруты P1–P5 не менялись. Перечень фактических проверок —
[ac-final-test-report.md](ac-final-test-report.md).
