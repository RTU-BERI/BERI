# BERI API — current public contracts

## Автоматическая обработка в release/defense-minimal

Формат и права API этапа 3 сохраняются. Выдать бронь нельзя с момента истечения её 60 минут. `GET /api/reservations/` может короткое время вернуть `active` до ближайшего фонового прохода, после чего статус меняется на `expired`. При `202` от `POST /api/debts/{id}/settle/` или `pending` в `GET /api/rentals/` клиент перечитывает имеющуюся историю. Сервер завершает существующую попытку по настройкам локального симулятора и возвращает новые состояния платежа и долга через те же GET. В рабочей демонстрации результат меняет фоновый поток `run_local_demo`.

## Этап 3

Актуальный контракт для `release/defense-minimal` от 14.12.2026. [Таблица всех маршрутов, прав и входных данных](DEFENSE_GUIDE.md#карта-http-маршрутов) относится к этой ветке. Сохранены 36 именованных шаблонов и 39 пар метод–маршрут с учётом форматов DRF. Изменения ниже имеют приоритет над описаниями этапов 1–2 и архивной спецификацией авторизации.

- JSON и сессионные cookies. Начните с `GET /api/auth/csrf/`, передайте `X-CSRFToken` с cookie `csrftoken` для POST, после входа прочитайте обновлённый токен. `register/` принимает строки phone, password, password_confirm, создаёт только клиента и возвращает 201 с user. Повтор номера даёт 409, недоступный локальный режим — 503. `login/` принимает телефон и пароль, возвращает authenticated и user либо 401, для неподтверждённого клиента вне демонстрации — 403. `me/` читает сессию. `logout/` возвращает 204. Старые сессии пользовательского backend требуют повторного входа.
- Лимиты одного процесса — 3 регистрации в час с адреса, 10 входов в минуту с адреса и 10 в час для номера. Фиксированное окно, при превышении 429. Ошибки DRF содержат detail либо массивы сообщений по полям. Прежние error.code, error.fields и Retry-After для входа не гарантируются. Неизвестный адрес auth обрабатывает Django. В бронировании сохранены коды open_debt и payment_method_required.
- Владелец и ПВ определяются сессией. Чужой объект отсекается фильтром до операции. Для сотрудника важны expected_assignment_id и права. Проблемный осмотр и решение о замене отправляются вместе. `decline_replacement=true` с completion_reason фиксирует отказ. При отсутствии замены для завершения тоже требуется причина.
- `GET /api/rentals/` и детализация включают payments по времени и debt с последним payment_status. Денежные значения — строки, до возврата final_amount равен null. Интерфейс получает историю и долг одним ответом. Пути отдельного чтения долгов сохранены. Создание и изменение тестового средства принимают пустой объект. Идентификаторы провайдера и ключи в ответах отсутствуют.
- Для `POST /api/debts/{id}/settle/` передавайте только `{"idempotency_key":"debt:уникальный-UUID"}`. Зарезервированный диапазон этапа 2 сохраняется. 200 требует проверки payment.status, 202 — pending, 409 — конфликт. После обрыва перечитайте историю и при необходимости повторите тот же ключ. Отдельный ответ 503 о сетевом таймауте симулятора исключён. Автоматическое завершение описано в разделе выше.
- Сохранены события подтверждения и истечения брони, выдачи, возврата, успеха и отказа оплаты, появления долга. Тексты локализованы. Первое чтение фиксирует read_at. Тексты и структура вспомогательных ошибок могут отличаться от старых примеров.

## Этап 2

Действует в `release/defense-lite` с 14.12.2026. Имена, методы, пути и публичные поля сохранены. Для этой версии учитывайте следующие уточнения к историческим разделам.

- `POST /api/debts/{id}/settle/` принимает `{"idempotency_key":"debt:…"}`. Создайте уникальный ключ для новой попытки, например `debt:` плюс UUID. Если строка одновременно начинается с `rental:` и заканчивается на `:initial`, сервис возвращает 409 для своего долга. Этот диапазон принадлежит автоматической оплате. Регистр значим. Отказ происходит до обращения к адаптеру. Старые записи сохраняются.
- При потере ответа сначала прочитайте свой долг и историю аренды. Для повтора той же операции сохраните ключ. 202 означает pending, 200 требует проверки статуса платежа, 409 означает конфликт, 503 оставляет исход неизвестным. Сумму и средство определяет сервер. Оплаченный долг при новом допустимом ключе возвращает прежний успех.
- Возврат повторно читается через `GET /api/employee/rentals/{id}/`. При отмене брони противоречивое время назначения считается конфликтом. Решения клиента следует связывать со статусом и полями ответа, отдельные тексты ошибок изменены.

## Исторические контракты

Historical S3-P6 snapshot, 2026-12-01 against develop `e4093ed708d0b552ea1add65bb6ccc95821d3372` (merged through PR #26). S3-P6 adds two separately approved customer rental GETs and consumes the existing debt/settlement API. Models, migrations and financial services are unchanged. Earlier contracts and dated results remain below.

Учебная ветка от develop `0b528c9` сохраняет все именованные HTTP-маршруты и публичные
поля. DRF OPTIONS для объединённых viewset может описывать общий обработчик.
Правила владельца, ПВ, CSRF и sandbox сохраняются. Подробности — в [отчёте защиты](DEFENSE_REFACTOR_REPORT.md).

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

A new booking requires an active, confirmed default payment method owned by the
customer and no open debt. A conflict with either requirement returns HTTP 409
with `{"error":{"code":"…","message":"…"}}`. The code is `open_debt` if the
customer has an open debt or `payment_method_required` if the payment method
is missing or ineligible. A matching retry returns the saved booking even if
the customer's eligibility has changed.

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

Other reservation errors use DRF `detail` or field-error JSON. The shared client
supports both response formats. The frontend recognizes two exact messages about
no free items or an item already assigned to another reservation. UUID,
expiry and other conflicts retain their own message. Session 403 requires a
fresh `auth/me` check; it is not automatically logout. Another customer's
reservation is outside the cancel queryset and returns 404.

The client can observe response metadata through optional fourth `api` argument;
existing payload return values stay unchanged. HTTP `Date`, when valid, supplies
an approximate server clock; otherwise the UI explicitly labels device time.
Countdown never writes status and requests server state once on reaching zero.

Remaining acceptance checks: real session/CSRF behavior, concurrent booking,
UUID retries, ownership, server expiry and regular expiry scheduling.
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

## S4 payment methods

База: develop ab4fdff, 14.12.2026. Все маршруты требуют актуального активного customer,
сессионной авторизации и CSRF для POST. Идентификаторы UUID. Чужие средства возвращают
404, неверная роль/деактивированный клиент — отказ. GET показывает только свои записи.

| Метод | Путь | Результат |
|---|---|---|
| GET | `/api/payment-methods/` | Массив своих средств, включая отключённые |
| POST | `/api/payment-methods/` | `{}` → 201, новое active/confirmed средство, is_default=false |
| POST | `/api/payment-methods/{id}/default/` | `{}` → 200, атомарная смена основного |
| POST | `/api/payment-methods/{id}/deactivate/` | `{}` → 200, одностороннее отключение; повтор no-op |

Поля ответа: id, brand, last4, is_default, status, verification_status, created_at.
`external_id`, токены, реквизиты и данные владельца не выдаются. Дополнительные поля
в POST, включая is_default/status/external_id/verification_status/карточные данные,
отклоняются с 400, ничего не сохраняется. DELETE/PATCH/PUT не предоставляются.
Создание подтверждённой фикстуры требует DEBUG + PAYMENT_ADAPTER=test + подтверждённого
локального bind (run_local_demo); иначе 403. История других средств не меняется.
Default допустим только для active+confirmed. При конфликте default/отключения — 409.
Деактивация блокируется при active Rental, open Debt либо положительном завершённом
Rental без succeeded Payment на этом средстве. Исторические FK и платежи сохраняются.

### S4 return billing

Контракт Employee return не меняется. При новом возврате после коммита вызывается
существующий платёжный сервис; используется сохранённый Rental.payment_method и final_amount.
Ключ первоначальной попытки: `rental:<UUID>:initial`, отдельно от пользовательских ключей
погашения. Повтор возврата не планирует оплату заново, конкурентные попытки сериализованы.
Succeeded/failed/pending отображаются через существующий API `/my-rentals` и Debt.
Неизвестный результат оставляет pending, не считается failed и не вызывает retry списания.
Положительный возврат без Payment восстанавливает операторская команда
`process_initial_payments`. Нулевая сумма не создаёт Payment/Debt. Ошибка оплаты не
откатывает возврат; HTTP успех возврата сам по себе не означает успешной оплаты.
