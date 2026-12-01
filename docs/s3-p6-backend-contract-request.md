# S3-P6: аудит и согласование клиентского read API

Дата:01.12.2026. База develop:
`e4093ed708d0b552ea1add65bb6ccc95821d3372`.
Документ сохраняет результат аудита и **уже полученное разрешение**;
ожидание согласования больше не является блокером.

## Что было проверено

В исходном develop rentals/urls.py были только Employee reads и операции
выдачи/возврата/осмотра/замены. Payments предоставлял debts GET/detail/settle.
Модели и сервисы выдачи, расчёта, возврата, попыток оплаты и Debt уже merged,
но Customer Rental/history HTTP API не было. Это подтверждено кодом,
API/auth/Specification, источниками проекта и GitHub: #22 описывает сервис
попытки, #25 — Employee GET, #26 — Debt API. Все PR #18–26 merged в develop;
открытых PR при аудите не обнаружено. Чужие feature-ветки не переносились.

После предложения двух защищённых GET пользователь ответил:
**«Да, разрешаю эти два защищённых GET и их тесты»**.
Это разрешение использовано узко: только маршруты/публичное чтение/тесты.
Модели, миграции, финансовые сервисы, Employee UI и write endpoints не менялись.
Источники проекта и приложенный план остаются без изменений.

## Реализованный контракт

- `GET /api/rentals/`: только собственные active/completed Rental Customer;
  массив без пагинации, порядок `-started_at,pk`.
- `GET /api/rentals/{uuid}/`: одна своя аренда; чужая/отсутствующая —404.
  HEAD/OPTIONS поддержаны; write методы —405 с сохранением CSRF.
- Явная SessionAuthentication, существующие IsClientOwner и
  ClientOwnedQuerysetMixin, актуальные active/роль из БД и ownership через
  Reservation.customer_account. Аноним/неактивный/Employee —403;
  staff/superuser не обходят ownership. Query parameters не расширяют queryset.

Публичные поля:

```text
id, reservation_id, product_id, pickup_point_id,
status (active/completed), started_at, ended_at (null для active),
hourly_rate_applied (Decimal string), final_amount (Decimal string|null),
payments [{id, amount, status, created_at, resolved_at}], debt (Debt object|null).
```

Payment упорядочены `created_at,pk`; pending resolved_at null.
Debt: `id,rental_id,amount,status,created_at,settled_at,payment_status`;
payment_status — latest `-created_at,-pk`, может быть null; open settled_at null.
Тариф — сохранённая ставка при выдаче, итог — только Backend. Ноль `0.00`
допустим и отличается от null. DB требует итог для completed; UI защитно
обрабатывает отсутствующее значение как неизвестное. Никакого расчёта/округления
стоимости в браузере нет. Товар/фото/адрес — независимые публичные справочники;
при их недоступности карточка сохраняется с ID/заглушкой.

GET читает Rental/Payment/Debt одним PostgreSQL SELECT snapshot через
коррелированные JSON subqueries, без per-row queries, write locks и
автореконсиляции. Денежные JSON-поля cast в строки. Нет customer phone,
employee details, payment_method, provider IDs, tokens, idempotency keys,
exception/failure_message. Отказ показан общим безопасным сообщением;
причина провайдера не раскрывается без отдельного whitelist-контракта.

Реализация: [customer_reads.py](../backend/apps/rentals/customer_reads.py),
[urls.py](../backend/apps/rentals/urls.py),
[13 тестов](../backend/apps/rentals/test_customer_reads.py).
Проверены anonymous/Employee/неактивный/чужой Customer, собственные active/completed,
staff ownership, историческая ставка после смены каталога, null/zero,
все платежи/долг, приватность, no-write и согласованный снимок при конкурентной
финализации sandbox. Полный Backend905/905, браузер144/144;
классификация mock/live, команды и ограничения — [отчёт](s3-p6-report.md).

## Что разрешение не включает

Клиентского initial-payment endpoint в исходном Backend нет; возврат сам
не вызывает create_payment_attempt. UI показывает существующие результаты,
самостоятельно новую первичную оплату не инициирует. Live lifecycle проверяет
настоящий браузерный возврат и последующее погашение, а первичный failed создаёт
существующим trusted sandbox service в guarded synthetic setup. Это не подмена
HTTP и не автоматическая оркестрация возврата/оплаты.

Пагинация, новая оплата, изменение финансовых правил/БД/моделей, raw причины
провайдера и расширение write API не добавлялись. Независимые Code/Security
Review и пользовательская приёмка остаются до merge. Публикация ветки и создание
PR отдельно разрешены пользователем 01.12.2026; merge не выполнялся.
