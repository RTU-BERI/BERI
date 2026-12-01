# BERI API — current public contracts

Updated 2026-11-29 against develop `712be30508773a4da29d9d516aeaab27f640f5c3` (merged PR #8–18). Booking/expiry, customer/employee booking APIs, pre-issue inspection and Desktop customer UI are merged. PR #19 adds BERI-301-C issuance below; both contracts are retained. Historical test results do not constitute a new integration run.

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

