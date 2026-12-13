# S4-P2 / S4-P3 — автоматическая оплата и способы оплаты

Дата: 14.12.2026. База: develop `ab4fdfff1fa64a07243d72231e1dcd6bf6490445`.
Рабочая ветка: `feature/s4-payments`. Учебные ветки не использованы.
Commit, push, создание PR и merge не выполнялись. Основная БД не использовалась.

## Что изменилось

**S4-P2.** Сотрудник возвращает товар прежним API. `complete_return` по-прежнему
сохраняет осмотр, итог и статус экземпляра атомарно. Единственная интеграция в сервисе —
регистрация `on_commit(partial(initial_payment, rental.pk))` для нового возврата.
Повтор возврата возвращает прежний результат и не регистрирует новую оплату.
После коммита вызывается прежний `create_payment_attempt` с сохранёнными
`Rental.final_amount` и `Rental.payment_method`. Внешний адаптер не вызывается
внутри транзакции возврата. Финансовые блокировки/ограничения, статусы и Debt
обслуживаются прежним сервисом, не второй реализацией.

Стабильный ключ `rental:<UUID>:initial` относится к первоначальной операции;
при конкуренции только создатель pending вызывает адаптер. Failed создаёт open Debt,
pending/исключение не создаёт Debt. Исключения оплаты не откатывают возврат;
лог содержит только UUID аренды и требование проверки, без exception/реквизитов.
Нулевая стоимость не создаёт оплату или задолженность.

`python manage.py process_initial_payments` обрабатывает положительные завершённые
аренды без Payment. Это восстановление окна «возврат committed, callback не запущен».
Если Payment уже есть, в том числе failed/pending/с неизвестным результатом, команда
не отправляет адаптер повторно. Если процесс умер после создания pending, требуется
доверенная сверка той же операции через существующий `record_payment_result`;
автоматически отличить «не отправлено» от «отправлено, ответ потерян» без провайдера нельзя.
Новых очередей/провайдеров/планировщиков нет. Команду запускает оператор.

**S4-P3.** Клиент открывает `/payment-methods`, добавляет тестовое средство и выбирает
основное. Сервис проверяет свежий Account и сериализует записи Account → PaymentMethod.
При смене default старый флаг снимается перед новым внутри одной atomic; прежний SQL
partial UNIQUE сохраняется. Отключение одностороннее, повтор сохраняет первую дату.
Блокируются active Rental, open Debt и положительный completed Rental без succeeded
на этом средстве — в том числе до создания Debt/первоначального Payment.

Ссылки и финансовая история не удаляются. Чужие методы не перечисляются и дают 404
на объектных API; роль, актуальный is_active и CSRF проверяются на сервере.
Тело POST — только `{}`: клиент не передаёт токен/статус/реквизиты. Сервер генерирует
`test-<UUID>`, поля внешнего идентификатора в сериализатор не включены.

Подтверждённая фикстура через API разрешена только при DEBUG + PAYMENT_ADAPTER=test +
BERI_LOCAL_BIND_CONFIRMED, установленном проверенным loopback-bind run_local_demo.
В production/обычном runserver создание запрещено. Учебная операторская команда
сохраняет прежний DEBUG-контракт и переиспользует извлечённую функцию создания.
Новой модели, миграции, зависимости, SQL constraint или обхода публичных guards нет.
Один прежний тест DebtIssuanceConcurrencyTests точечно адаптирован: его подготовительный
возврат подавляет callback тестовой подменой, затем тест по-прежнему явно создаёт failed
для проверки гонки погашения/выдачи. ID и все функциональные утверждения сохранены.
В новом тесте параллельного возврата устранена перекрывающаяся подмена часов: время
фиксируется только при последовательном создании фикстуры, не в рабочих потоках.

## Переиспользование

- `create_payment_attempt`, `record_payment_result`, `_sync_debt`, sandbox-адаптер.
- Account/PaymentMethod/Rental/Payment/Debt и существующие ORM/SQL guards.
- `ClientOwnedQuerysetMixin`, `IsClientOwner`, session auth и проверка CSRF.
- Общий frontend `api`, `ApiError`, `useAuth`, существующие маршруты и стили.
- Тестовые FixtureMixin, ReturnFixtures, RentalStartFixtures, APIClient, Playwright.

## Ручная проверка

В отдельном настроенном локальном окружении develop:

1. Включить DEBUG и PAYMENT_ADAPTER=test; ALLOWED_HOSTS только loopback.
2. Из backend: `python manage.py run_local_demo 127.0.0.1:8000 --noreload`.
3. Из frontend: `npm ci`, `npm run dev`. Открыть `/login`, войти клиентом.
4. Открыть «Способы оплаты», добавить средство и назначить основным.
5. Пройти существующие бронь/осмотр/выдачу/возврат. В «Мои аренды» обновить состояние.
6. Для failed/pending изменить серверный PAYMENT_TEST_SCENARIO перед новой арендой,
   не передавать сценарий из браузера. Не повторять списание pending.
7. Проверить отказ отключения средства при active Rental/open Debt; после успешной
   оплаты и отсутствия других обязательств отключение допустимо.
8. Операторское восстановление отсутствующего Payment: `python manage.py process_initial_payments`.

## Границы проверки

Только отдельный контейнер `beri-s4-payments-test`, PostgreSQL 17, случайный свободный
loopback-порт, база beri_s4 и отдельная test_beri_s4. Старые контейнеры/volumes не менялись.
Миграции применены с нуля в изолированной базе. Backend/.env содержит только новые
тестовые настройки и исключён из Git. Запуск настоящего провайдера не производится.
Браузерные сценарии используют подменённые HTTP-ответы; они не объявляются живым
полным UI→Backend сценарием. Backend API/транзакции проверены на реальной PostgreSQL.
Context7 недоступен из-за квоты; использован установленный код Django и паттерны проекта.
Code/Security Review выполнены последовательно самим исполнителем, не независимыми агентами.

Исходный develop содержит 6 неактуальных структурных тестов, не учитывающих notification
из merge PR #37. Все 6 воспроизведены на чистом экспорте базового commit; тесты не
изменены/не отключены. Их исправление и приёмка всей базы — отдельная работа.

## Git-передача

Предлагаемый commit: `feat(payments): automate return billing and manage test methods`.
Предлагаемый PR: «S4-P2/S4-P3: оплата после возврата и управление тестовыми средствами».
Base develop, head feature/s4-payments. Создавать PR после проверки diff и согласования,
с явно указанными исходными падениями тестов, не объявляя полный suite зелёным.

После отдельного согласования commit пользователь публикует:
`git push -u origin feature/s4-payments`.
Секреты, .env, node_modules, сборка и отчётные логи в commit не включаются.

## Фактически выполненные проверки

| Проверка | Результат |
|---|---|
| Итоговый полный Backend | **943 теста / 937 PASS / 6 FAIL**, 121.664s; все 6 совпадают с чистой базой develop |
| Новые S4 тесты | **28 PASS** в полном прогоне; права, CSRF, production guard, default/deactivation races, booking/issuance |
| Целевые S4 + регрессия конкуренции | **48/48 PASS**, 19.699s |
| Чистый базовый commit, 6 проблемных ID | **6/6 FAIL**; подтверждён исходный notification schema mismatch |
| Frontend E2E | **55/55 PASS**, 31.2s: новые 6 + прежние 49; подменённые HTTP ответы |
| TypeScript + Vite | npm run build PASS, зависимости установлены из существующего lockfile |
| Django system check | 0 issues |
| makemigrations --check --dry-run | No changes detected |
| Чистое migrate на отдельной PostgreSQL | PASS; последующий migrate --plan: No planned migration operations |
| pip check | No broken requirements found |
| git diff --check, проверка секретов | PASS; окружение и сборка игнорируются |

Полный набор не зелёный: эти исходные 6 FAIL нельзя считать PASS или скрывать.
Реализация S4 подготовлена для Code Review с указанной оговоркой; отдельная приёмка
и публикация ещё не выполнены. Тестовый Vite остановлен, удалён только собственный
PostgreSQL-контейнер вместе с его новым анонимным тестовым volume.

### Исходные FAIL

- accounts.tests.AccountPostgreSQLTests.test_migration_graph_and_infrastructure_match_stage_six_domain_models
- accounts.tests.DatabaseLayerCompatibilityTests.test_all_domain_models_and_admin_discovery_import_without_business_modules
- accounts.tests.DatabaseLayerCompatibilityTests.test_historical_migration_state_preserves_models_validators_and_account_manager
- catalog.test_catalog_models.CatalogPhysicalSchemaTests.test_domain_has_exactly_thirteen_tables_without_future_models
- payments.test_financial_models.FinancialSchemaTests.test_only_approved_tables_and_thirty_migrations_exist
- rentals.test_models.RentalSchemaTests.test_exact_scope_is_twenty_one_domain_tables_and_thirty_migrations

## Изменённые файлы

- `README.md`
- `backend/apps/payments/management/commands/create_test_payment_method.py`
- `backend/apps/payments/management/commands/process_initial_payments.py`
- `backend/apps/payments/serializers.py`
- `backend/apps/payments/services.py`
- `backend/apps/payments/test_debt_concurrency.py`
- `backend/apps/payments/test_s4_payments.py`
- `backend/apps/payments/urls.py`
- `backend/apps/payments/views.py`
- `backend/apps/rentals/returns.py`
- `docs/API.md`
- `docs/Specification.md`
- `docs/s4-payments-report.md`
- `frontend/e2e/payment-methods.spec.ts`
- `frontend/src/App.tsx`
- `frontend/src/features/payment-methods/PaymentMethodsPage.tsx`
