# AC-P2 — оплата и продление договоров

03.12.2026. Контракт реализации в `feature/ac-extensions-payments` от
`dd47ed9e02920da68db4f72a782e3a8b7fc1a71a` (учебная ветка после PR #30).
Общий бизнес-контракт сохранён в [academic-contracts.md](academic-contracts.md).
Фактические проверки и готовность к review — в [отчёте P2](ac-p2-report.md).

## Границы ответственности

`apps.contract_payments` хранит финансовые попытки и управляет их обработкой.
Жизненным циклом договора владеет P1. P2 вызывает только публичные сервисы
`apps.contracts.services`, не изменяет поля состояния договора напрямую.
Документы, Telegram, реквизиты организаций и Frontend в P2 не реализуются.
Успешная финансовая операция не зависит от формирования PDF или доставки сообщения.

Для нового договора используются `ContractPayment` и `RentalExtension` из
foundation. Старые `Payment`, `Debt` и их ограничения не меняются. Адаптер оплаты
переиспользован из `apps.payments.adapters`; реального банковского списания нет.

## Срок, стоимость и метод оплаты

Первоначальный срок и сумма берутся из P1. Продление всегда равно исходному
периоду: `original_duration_days` суток по 24 часа и `initial_amount` RUB.
Условия вычисляет `get_extension_terms()`. P2 повторно получает их под блокировкой
при подтверждении. Клиент передаёт только прежний срок, с которым согласился.
Обновление каталога или текущего тарифа не пересчитывает уже сохранённые суммы.

Денежные поля — `Decimal(12,2)`, диапазон `1.00`–`9999999999.99`. P2 не использует
`float` и не округляет введённую клиентом цену: цена приходит из P1. Совокупный
`total_paid_amount` также ограничен максимальной суммой. USD/EUR остаются справочными
эквивалентами P5; финансовые операции выполняются только в RUB.

Для initial выбирается принадлежащий клиенту default/active/confirmed
`PaymentMethod`, проверяемый через существующую модель. Открытый legacy Debt
блокирует начало оплаты. P1 закрепляет выбранный метод за договором. Продления
используют этот закреплённый метод, даже если default клиента изменился.
`payment_method_id` через новые клиентские endpoints не принимается.

## Хранение финансовой истории

| Модель | Сохранённые факты |
|---|---|
| `ContractPayment`, таблица `contract_payment` | UUID, договор, nullable-продление, `purpose=initial/extension`, метод, сумма, RUB, глобальный UUID-ключ, статус, приватный ID адаптера и безопасный код отказа, время создания и результата |
| `RentalExtension`, таблица `rental_extension` | UUID, договор, старый и предлагаемый сроки, исходная длительность и сумма, статус, время создания, результата и применения |

Все исторические FK используют `PROTECT`. Partial UNIQUE допускают один pending
платёж на договор, один pending initial, один успешный initial, один pending и
один успешный платёж на продление. На договор допускается одно pending-продление;
для пары договор/старый срок — одно succeeded-продление. Последующие оплаченные
периоды с другими старыми сроками разрешены. Failed-попытки остаются в истории.

Foundation CHECK сохраняют допустимые status/purpose/currency, положительную сумму,
диапазон длительности и согласованность nullable timestamps. Новая миграция
`contract_payments.0002_exact_extension_duration` добавляет точное равенство
`proposed_end_at - old_end_at = duration_days × 24h`. Initial migration не изменена.
Межтабличные соответствия договора, продления, суммы и метода проверяются сервисом.

Статусы обеих финансовых моделей: `pending`, `succeeded`, `failed`. Для pending
`resolved_at=null`; у pending/failed продления `applied_at=null`. Для succeeded
продления записываются `resolved_at` и `applied_at`. Terminal-платёж не переводится
в другой статус. Точный повтор терминального результата не переписывает факты.

Обычные `save`, `update`, `delete`, bulk и reverse writers закрыты общим
`AcademicRecord`. Поддержанные записи выполняются внутренними сервисами с
валидацией. Прямой SQL и обход через базовые ORM-интерфейсы не являются границей
защиты от администратора БД; их нельзя предоставлять внешнему пользователю.
Публичного финансового CRUD нет.

## Внутренние сервисы

Экспортируются из `apps.contract_payments.services`. Идентификаторы передаются как
объекты `UUID`, суммы возвращаются как `Decimal`, даты — aware `datetime`.
Аргументы keyword-only. HTTP request для вызова не требуется.

```python
pay_contract(*, customer_id, contract_id, idempotency_key)
quote_extension(*, customer_id, contract_id)
extend_contract(*, customer_id, contract_id,
                expected_current_end_at, idempotency_key)
list_contract_payments(*, customer_id, contract_id)
list_contract_extensions(*, customer_id, contract_id)
record_contract_payment_result(*, payment_id, result)
```

Пять owner-scoped функций проверяют текущего активного клиента и принадлежность
договора. Чужой и отсутствующий договор дают `not_found`. `pay_contract` и
`extend_contract` возвращают `ContractPayment`; quote — словарь условий;
истории — QuerySet в порядке `-created_at,id` без пагинации.

`record_contract_payment_result` — доверенный серверный интерфейс, без публичного
HTTP endpoint. Он сам определяет владельца и договор по сохранённому платежу.
Операция может быть завершена после деактивации клиента: это не новая покупка.
Проверяются тип `PaymentResult`, допустимый статус, synthetic ID исходной операции
и код `test_declined` только для failed. Raw `failure_message` не сохраняется.

Сервисы P2 используют `ContractPaymentError(code, message)`; ошибки P1 —
`ContractError(code, message)`. HTTP слой выдаёт безопасный текст по коду,
не передаёт внутренние исключения или данные адаптера.

## Транзакции и восстановление

`pay_contract` и `extend_contract` разрешены только при autocommit и вне внешнего
`atomic()`. Иначе возвращается `invalid_state` до сохранения и вызова адаптера.
Это исключает ситуацию, когда выход из внутреннего savepoint принят за commit.
Настройки проекта не включают `ATOMIC_REQUESTS`. Вызывающий код P4 также не должен
оборачивать финансовую оркестрацию во внешнюю транзакцию.

1. В первой транзакции первым SQL lock берётся общий P1 advisory lock:
   `pg_advisory_xact_lock(42612026, 1)`. `lock_contract_for_payment()` блокирует
   исходные объекты и договор в порядке P1. Затем проверяются replay, состояние,
   метод, сумма и pending. Создаются финансовые строки и резерв через
   `mark_payment_pending()` или `reserve_extension()`. Транзакция фиксируется.
2. Только создатель операции вызывает прежний `adapter.charge()` вне транзакции
   и row locks, с UUID платежа, Decimal-суммой и строкой исходного UUID-ключа.
3. Финализация начинает новую транзакцию, получает тот же advisory lock и P1
   row locks, затем `RentalExtension` и `ContractPayment`. Успех/отказ применяется
   через P1 и сохраняется вместе с terminal-фактами P2 в одном commit.

Общий порядок исходных row locks задан P1: actor/employee, product/point, customer,
item, reservation и история размещения/назначений, payment method, tariff,
contract; затем финансовые строки P2. После финансовых строк P2 не получает
новые исходные row locks в обратном порядке. Внешние HTTP/storage/PDF/Telegram
операции в финансовых транзакциях отсутствуют.

Если адаптер вернул pending, произошёл timeout или ответ некорректен, исходная
операция остаётся pending, резерв сохраняется. Повторный запрос возвращает её без
повторного charge; иной ключ блокируется. Неизвестный результат не считается failed.

Если адаптер ответил succeeded, но финализация откатилась из-за ошибки БД, первая
pending-транзакция остаётся сохранённой. Договор, Extension и Payment не оказываются
частично завершёнными. Восстановление — доверенный результат для исходного UUID,
без нового платежа и без charge. HTTP при ошибке БД может вернуть 503; после него
нужно прочитать историю или повторить запрос с прежним ключом.

Автоматический recovery/polling не заявлен: существующий локальный адаптер не
хранит независимый журнал подтверждённых банковских результатов и не опрашивает
провайдера. Для демонстрации есть ограниченная CLI ниже. Для production потребуется
отдельно согласованный достоверный источник результата; UUID и synthetic ID сами
по себе не доказывают, что внешний провайдер выполнил списание.

## Идемпотентность

Один глобальный UUID-ключ соответствует одному договору и назначению. Для
продления фиксируется также исходный `expected_current_end_at`. Точный replay
обрабатывается до проверки актуальности нового продления: старый succeeded
возвращается после последующих продлений и после возврата товара. Финансовые ID,
суммы и даты остаются историческими. `contract_status` и `current_end_at` в ответе
показывают текущий договор, поэтому весь JSON не обязан быть побайтно одинаковым.

| Повтор | Результат |
|---|---|
| Тот же ключ и параметры, pending/failed/succeeded | Сохранённая операция; charge не вызывается |
| Иной ключ при pending | `409 payment_pending` |
| Тот же ключ с другим договором, purpose или исходным сроком | `409 idempotency_conflict`, без чужих данных |
| Новый ключ после окончательного failed | Новая попытка, если бизнес-условия всё ещё допустимы |
| Новый ключ после initial success | `409 invalid_state` |
| Новый extension со старым quote | `409 stale_quote` |
| Точно совпадающий terminal result | История и переход P1 не переписываются |
| Другой terminal result | `409 conflict`, прежний результат сохраняется |

После timeout, refresh или повтора callback клиент сохраняет прежний ключ.
Новый UUID после failed создаётся при новом явном намерении оплатить. Для
продления нужны свежие условия и явное подтверждение клиента.

## HTTP API

Префикс `/api/`, SessionAuthentication, активный customer, CSRF для POST.
Ответы `Cache-Control: private, no-store`. Неизвестные поля тела отклоняются.
Сумму, владельца, новый срок, метод и статус клиент назначать не может.

| Метод и путь | Тело | Успех |
|---|---|---|
| `POST /api/contracts/{id}/pay/` | `idempotency_key: UUID` | Payment DTO |
| `GET /api/contracts/{id}/extension-quote/` | — | ExtensionQuote DTO |
| `POST /api/contracts/{id}/extensions/` | `idempotency_key: UUID`, `expected_current_end_at: aware ISO 8601` | Payment DTO с Extension DTO |
| `GET /api/contracts/{id}/extensions/` | — | Массив всех Extension DTO, `-created_at,id` |
| `GET /api/contracts/{id}/payments/` | — | Массив всех Payment DTO, `-created_at,id` |

Чтение и terminal/replay завершённой операции — HTTP 200. Pending, включая
неизвестный результат исходной операции, — HTTP 202. Failed — HTTP 200 с
`status=failed`, а не признак успешной оплаты. Запись quote не создаёт резерв.

Ошибка имеет вид:

```json
{"code":"stale_quote","detail":"Срок договора изменился. Получите актуальные условия продления."}
```

| HTTP | Коды и смысл |
|---|---|
| 400 | `invalid_input`: некорректный UUID, отсутствующие поля, неверная дата или лишние поля |
| 403 | `permission_denied`: anonymous, employee, неактивный клиент или CSRF |
| 404 | `not_found`: чужой/отсутствующий договор |
| 409 | `conflict`, `stale_quote`, `payment_pending`, `invalid_state`, `idempotency_conflict`, `no_availability` |
| 503 | `upstream_unavailable`: отключённый адаптер или недоступная БД; проверить исходную историю |

Для нового API даты имеют UTC ISO 8601 с `Z`, UUID — lowercase canonical,
денежные значения — строки с двумя знаками. Nullable поля всегда передаются явно.
UI/Telegram/PDF могут показывать Europe/Moscow с явным обозначением часового пояса.

Запрос первоначальной оплаты:

```json
{"idempotency_key":"11111111-1111-4111-8111-111111111111"}
```

ExtensionQuote DTO:

```json
{
  "contract_id":"22222222-2222-4222-8222-222222222222",
  "expected_current_end_at":"2027-01-01T10:00:00Z",
  "new_end_at":"2027-01-31T10:00:00Z",
  "duration_days":30,
  "amount":"3600.00",
  "currency":"RUB"
}
```

Запрос продления:

```json
{
  "idempotency_key":"33333333-3333-4333-8333-333333333333",
  "expected_current_end_at":"2027-01-01T10:00:00Z"
}
```

Payment DTO с вложенным Extension DTO:

```json
{
  "id":"44444444-4444-4444-8444-444444444444",
  "contract_id":"22222222-2222-4222-8222-222222222222",
  "extension_id":"55555555-5555-4555-8555-555555555555",
  "purpose":"extension",
  "amount":"3600.00",
  "currency":"RUB",
  "status":"succeeded",
  "created_at":"2026-12-22T10:00:00Z",
  "resolved_at":"2026-12-22T10:00:01Z",
  "extension":{
    "id":"55555555-5555-4555-8555-555555555555",
    "contract_id":"22222222-2222-4222-8222-222222222222",
    "old_end_at":"2027-01-01T10:00:00Z",
    "new_end_at":"2027-01-31T10:00:00Z",
    "duration_days":30,
    "amount":"3600.00",
    "currency":"RUB",
    "status":"succeeded",
    "created_at":"2026-12-22T10:00:00Z",
    "resolved_at":"2026-12-22T10:00:01Z",
    "applied_at":"2026-12-22T10:00:01Z"
  },
  "contract_status":"active",
  "current_end_at":"2027-01-31T10:00:00Z"
}
```

Для initial `extension_id=null`, `extension=null`, `purpose=initial`. У pending
`resolved_at=null`; у pending/failed вложенного продления также `applied_at=null`.
DTO не содержит ключ идемпотентности, метод оплаты, `external_id`, `failure_code`,
raw ошибки адаптера или карточные данные.

## Демонстрационное окружение

Используется собственная PostgreSQL 17: база `beri_academic`, тестовая
`test_beri_academic`, localhost-порт 55433. Отдельный Compose project
`beri-academic-p2` создаёт собственный volume. Не используйте основной volume
или другую локальную копию BERI. Зависимости устанавливаются из существующего
`backend/requirements.txt` в `.venv` этого клона.

Локальный `backend/.env` создаётся из учебного примера без публикации секретов:

```dotenv
DB_NAME=beri_academic
DB_HOST=127.0.0.1
DB_PORT=55433
DB_USER=<свой учебный пользователь>
DB_PASSWORD=<свой локальный пароль>
DJANGO_SECRET_KEY=<свой локальный ключ>
DJANGO_DEBUG=True
PAYMENT_ADAPTER=test
PAYMENT_TEST_SCENARIO=succeeded
```

По умолчанию адаптер `disabled`. `test` разрешён только при DEBUG=True.
`PAYMENT_TEST_SCENARIO` задаётся доверенным оператором: `succeeded`, `failed` или
`pending`. Пользователь сайта/бота не выбирает сценарий. Настройки lessor,
локального входа и cookies — по существующему README и документации P1.

Команды из корня клона в PowerShell:

```powershell
docker compose --env-file backend/.env -p beri-academic-p2 -f compose.academic.yaml up -d db
.\.venv\Scripts\python.exe backend/manage.py migrate
.\.venv\Scripts\python.exe backend/manage.py create_test_payment_method CUSTOMER_UUID
```

Последняя команда переиспользуется без изменений: создаёт synthetic default
для существующего активного учебного клиента и не заменяет имеющийся default.
Банковские реквизиты не вводятся. Затем клиент создаёт договор через P1, оплачивает
через POST pay, сотрудник осматривает и выдаёт товар через существующий P1 API.
Для продления получить GET quote и отправить POST extensions с тем же старым
сроком и новым UUID, созданным для этого явного подтверждения.

### Доверенное разрешение pending

Команда только для DEBUG/test, существующей операции и явного административного
подтверждения synthetic-результата. ID сверяется с форматом прежнего адаптера:
`test-` + `uuid5(NAMESPACE_URL, "beri-test-payment:{payment_uuid}:{key}")`.
Получить ожидаемый synthetic ID можно в доверенном Django shell через
`synthetic_external_id(payment)`. Это подтверждает привязку ID, а не факт внешнего
списания. Оператор должен понимать, какой synthetic-сценарий он подтверждает.

```powershell
.\.venv\Scripts\python.exe backend/manage.py resolve_contract_payment --payment-id PAYMENT_UUID --result succeeded --synthetic-evidence test-SYNTHETIC_UUID --confirm-synthetic-result
.\.venv\Scripts\python.exe backend/manage.py resolve_contract_payment --payment-id PAYMENT_UUID --result failed --synthetic-evidence test-SYNTHETIC_UUID --confirm-synthetic-result
```

Команда не вызывает charge и не создаёт записи. Без флага подтверждения, при
чужом evidence, неверном UUID, отсутствии операции или конфликтующем terminal
результате завершится ошибкой. Failed получает безопасный `test_declined`.
Результат и идентификатор сохраняются в имеющихся адаптерных полях; отдельный
неутверждённый журнал доказательств не добавлен.

Это административная аттестация учебного результата, не production webhook и
не криптографическое подтверждение провайдера. Независимого evidence-механизма
в текущем sandbox нет; это ограничение нужно учесть интегратору при приёмке.

## Контракты для соседних пулов

| Пул | Доступный контракт и ответственность |
|---|---|
| P1 | Сохраняет `RentalContract`, `academic_mutation_lock`, `lock_contract_for_payment`, owner-read и terms; transitions `mark_payment_pending`, `confirm_initial_payment`, `reject_initial_payment`, `reserve_extension`, `release_extension`, `apply_extension`. Также guards expiry/issue/return/метода и запрет legacy charge договорной Rental |
| P3 | Читает только сохранённые `ContractPayment.status=succeeded`. Initial: payment UUID, contract, amount, resolved_at; extension: ещё extension UUID, old/proposed end, applied_at. Ключ документа `type:payment_uuid`; генерация повторяема и выполняется отдельно, после финансового commit |
| P4 | Вычисляет customer_id из своей подтверждённой привязки и вызывает пять owner-scoped сервисов. При callback использует прежние payment key и expected date, не оборачивает pay/extend во внешний atomic. Pending восстанавливает по истории; доставка не меняет финансовый результат |
| P6 | Использует пять HTTP операций и DTO выше. 202 показывает ожидание, 200 требует проверки status. После refresh читает историю; timeout не создаёт новый ключ. 409 stale_quote требует нового quote, failed допускает новую явно подтверждённую попытку |

P2 не импортирует P3/P4/P5/Frontend и не генерирует документы или TelegramAction.
Реальная цепочка с P1 проверяется отдельно от mocks. Объединение будущих P3/P4/P6
и проверка в общей учебной ветке остаются интеграционным этапом.

## Проверки

Команды из корня клона, только на отдельной учебной PostgreSQL:

```powershell
.\.venv\Scripts\python.exe backend/manage.py check
.\.venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe backend/manage.py test apps.contract_payments --noinput
.\.venv\Scripts\python.exe backend/manage.py test apps.payments apps.contracts apps.reservations apps.rentals --noinput
.\.venv\Scripts\python.exe backend/manage.py test apps --noinput
```

Параллельные Django test runners не должны использовать одну `test_beri_academic`.
Конкурентные тесты используют отдельные соединения внутри одного runner,
`TransactionTestCase`, barriers/events и настоящий PostgreSQL.
Mocks ограничены тестами ошибок адаптера, счётчика charge и rollback после записи.
Реальные P1 transitions, выдача, возврат, модели и ограничения БД ими не заменяются.
Проверка закрытого публичного writer метода оплаты не является полноценной гонкой
поддержанного сервиса деактивации или Admin writer. Фактические результаты,
проверки чистой/legacy-схемы и оставшиеся ограничения фиксируются в отчёте.
