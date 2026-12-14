# БЕРИ — итог упрощения для защиты

14.12.2026. База **origin/develop** на коммите **0b528c95d64e55e3760cafff911c63e0364b1a15**, merge PR №39. Ветка **release/defense-lite**, рабочая папка /Users/timur/Projects/BERI. Исходники academic не использовались. Полная разработка доступна в develop и в Git-истории.

Минимальный набор критических проверок проходит. Функции S1–S4 и уведомления сохранены в пределах исходной реализации. Проверен реальный HTTP-цикл от регистрации до тестовой оплаты и проверена работа браузера с Django и PostgreSQL. Сокращение тестов достигло цели. Сокращение прикладного кода ниже ориентира задания: оставлены сложные участки, где дальнейшее переписывание увеличило бы риск изменений бизнес-логики. Эта работа завершает проведённый рефакторинг, но не доказывает достижение максимального возможного сокращения.

## Метрики

| Метрика | До | После | Сокращение |
|---|---:|---:|---:|
| Строки Backend (прикладной Python) | 6723 | 6388 | 5.0% |
| Строки Frontend (TS/TSX) | 2508 | 2148 | 14.4% |
| Строки Backend-тестов | 15690 | 806 | 94.9% |
| Строки Frontend-тестов | 2915 | 271 | 90.7% |
| Строки CSS | 230 | 230 | 0.0% |
| Строки конфигураций | 428 | 367 | 14.3% |
| Backend-файлы без тестов/миграций | 97 | 88 | 9.3% |
| Frontend-файлы без тестов | 54 | 51 | 5.6% |
| Тестовые файлы с фикстурами | 82 | 13 | 84.1% |
| Классы (прибл.) | 207 | 202 | 2.4% |
| Функции и методы (прибл.) | 491 | 451 | 8.1% |
| Именованные API-маршруты | 36 | 36 | 0.0% |
| Backend-тесты | 943 | 40 | 95.8% |
| Браузерные тесты | 165 | 5 | 97.0% |
| Прямые записи зависимостей | 17 | 17 | 0.0% |
| Все строки прикладного кода | 9461 | 8766 | 7.3% |
| Все строки тестового кода | 18605 | 1077 | 94.2% |
| Строки собственного кода и конфигураций | 28494 | 10210 | 64.2% |
| Строки миграций | 709 | 709 | 0.0% |
| Строки Markdown-документации | 4314 | 4671 | -8.3% |

Объединено 9 исходных файлов: 3 серверных модуля, 3 компонента и 3 браузерные фикстуры. Удалено зависимостей: 0.
Прикладные строки: −695. Тестовые строки: −17528.

Подсчитаны физические строки отслеживаемых исходников, включая комментарии и пустые строки, по одному правилу для базы и результата. Backend — Python в backend/apps без миграций и тестовых файлов, Frontend — TS/TSX в frontend/src без CSS. Тестовые строки включают фикстуры. Конфигурации — Django config/manage, env.example, манифесты и конфиги сборки/тестов, Compose и .gitignore. Зависимости — явные записи requirements.txt плюс dependencies/devDependencies package.json. Число классов и функций — Python AST, на frontend добавлены именованные объявления классов/функций и стрелочные функции в переменных по шаблону, поэтому общий показатель ориентировочный. API — обнаруженные именованные URL Django, включая суффиксы DRF и API root, без автоматических HEAD/OPTIONS. Endpoint count: 36 URL, 39 пар метод–шаблон. Тесты — фактическое обнаружение Django и Playwright. Документация, lockfile, сборка, виртуальные окружения и миграции исключены из общего объёма собственного кода. Миграции и документы показаны отдельно.

## Какие решения приняты

| Существенность | Было → стало | Причина, последствия и проверка |
|---|---|---|
| MAJOR | 943 Backend и 165 браузерных тестов → 40 и 5. Фикстуры консолидированы по предметным областям. | Цель — короткий проверяемый набор. Сохранены реальные SQL-ограничения, роли, CSRF, реальный HTTP-цикл, гонки брони, возврата, погашения и default, ошибки и повторные списания. Отдельные комбинации значений, детали интерфейса, старые специальные live-fixtures и глубокие тесты каждого guard теперь не гоняются регулярно. Старый набор экспортирован и запущен как контроль совместимости. Для восстановления используйте тестовые файлы базового коммита в отдельном worktree. Данные и продуктовые контракты не меняются от сокращения тестов. |
| MAJOR | Раздельные ветки отмены/истечения → общий путь закрытия Reservation. | Правила повтора, истечения и отмены различаются на входе. Блокировки Item → Reservation → Assignment, состояние экземпляра и события сохранены. Проверены повторы, гонки, истечение/отмена и состояние истории. Для возврата прежней структуры см. историю reservations/services.py на базе. |
| MAJOR | Служебное чтение аренды в employee_reads.py → views.py и serializers.py. Клиентские чтения, бронирования и уведомления переиспользуют DRF viewset. | Меньше переходов по файлам и повторов авторизации/загрузки. Публичные пути, HTTP-методы и DTO сохранены. OPTIONS может описывать общий обработчик. После создания брони нет второго чтения для ответа. Проверены владелец, ПВ и полный API-цикл. Восстановление — базовые view/serializer/urls единым набором. |
| MAJOR | Раздельные admin_support.py и admin_forms.py → единый catalog/admin.py. Отдельные одинаковые помощники моделей каталога и склада → apps/model_writes.py. | Форма и protected write видны рядом, выбор соединения и проверка сохранённой строки имеют одну реализацию. Физическая схема, транзакции, блокировки, история, правила удаления сохранены. Проверены чистые миграции, SQL-инварианты, старые каталог/склад/аккаунты. Восстановление — исходные модули и импорты из базы. |
| MAJOR | Дублирующие read-парсеры и небольшие компоненты → типизированные DTO одного API, валидация критических write-ответов сохранена. Сборка карточки и истории локализована. | Связь страницы с API проще. Невалидный неожиданный JSON чтения теперь не всегда получает прежнюю специализированную ошибку. Загрузка каталога и остатков показывает единый retry. При недостаче компонента итог проверяет сервер, обязательные поля проверяет браузер. Проверены build, 5 браузерных сценариев и реальный Chrome. Восстановление — соответствующие frontend/src файлы из базы. |
| MINOR | Декоративная панель входа, повторы загрузки и некоторые обновления по фокусу → простая форма и явное обновление где уместно. | Сценарии входа, осмотра, отмены, погашения и загрузки остатков сохранены. Срок брони по-прежнему серверный, неизвестный исход возврата проверяется чтением, ключ погашения и UUID брони сохраняются для безопасного повтора. Проверено Playwright. |
| MINOR | Предварительный запрос телефона при регистрации → штатное ограничение account_phone_key уже в транзакции. | Убирает лишний запрос и один из двух путей дубля. Повтор возвращает прежний 409, гонка остаётся защищённой PostgreSQL. Номер не считается подтверждённым. Проверены HTTP, разрешения и исходный набор. |
| MINOR | Короткие платёжные обёртки → прямое чтение/запись в прежнем private_queries. Одна общая запись результата уведомления. | Сохраняются Account → Rental → Payment → Debt, привязка платежа к сохранённому средству, защита токена, pending, сверка и история. Проверены состояния и гонки. Восстановление — payments/services.py из базы. |
| MINOR | Удалены пустые admin-заготовки и неиспользуемый accounts/views.py. Настройки компактнее, запуск описан на отдельном Compose-проекте. | Регистрируемые Admin, middleware, cookie-политика, валидация паролей, безопасный test-адаптер и pin-версии сохранены. Все 17 явных записей зависимостей нужны напрямую либо фиксируют воспроизводимое дерево, поэтому удалённых зависимостей — 0. |

CRITICAL-изменений схемы и финансовых гарантий нет. Повторный проход выявил и убрал пустые модули Admin и дублирующие вспомогательные функции записи двух моделей. Оставлены guard-менеджеры, переиспользуемые форматы, раздельные доменные модули, а также сложные ограничения аренды, инвентаря и тарифов. CSS остался преимущественно прежним, чтобы сохранить узнаваемость. Не менялись CI (отдельного CI в базе нет), фоновые процессы (разовые команды остаются), провайдер и схема.

Учебный UI сохранён в прежнем объёме, в том числе отображение активной длительности и исторической ставки. Отдельного числового расчёта текущей цены до возврата в базовом интерфейсе не найдено, новый расчёт не добавлен. Уведомления показываются клиенту, помечаются прочитанными и меняют счётчик. SMS и банковской интеграции в исходной реализации нет. Учебные договоры, PDF и Telegram из academic не входят в эту ветку.

## Схема и оставшаяся сложность

Сравнены 22 предметные модели, типы столбцов, nullable, связи, уникальность и имена ограничений. Все миграции побайтно совпадают с базой. PK/FK и SQL CHECK/UNIQUE/EXCLUDE в PostgreSQL сохранены. Миграции применены на новом контейнере PostgreSQL 17. Проверка дрейфа прошла. Существующие контейнеры и volumes не использовались.

| Файл и точка входа | Почему осталась сложность |
|---|---|
| accounts/admin_access.py, trusted_admin_transaction | Администратор и цель записи могут меняться конкурентно. Важны повторная проверка прав и блокировки строк. Объясните разницу между UI read-only и защитой POST. |
| catalog/models.py, ProductTariff и ProductComponent | Старые тарифы и состав оборудования относятся к истории. Объясните полуоткрытый период, запрет пересечений и защиту комплектации после осмотра. |
| inventory/models.py, _location_state, и inventory/services.py, set_location | Открытый период и текущий ПВ согласованы. Объясните, почему нельзя заменить историю простым update. |
| reservations/services.py, create_reservation и общий путь закрытия | Блокируются актуальные записи. Одновременно проверяются роль, деньги, склад, срок и точный повтор. Объясните порядок блокировок. |
| rentals/services.py, replace_after_inspection, и issuance.py, start_rental | Осмотр привязан к конкретному назначению. При замене надо сохранить первоначальный экземпляр и историю, при выдаче — ставку и время. |
| rentals/customer_reads.py, customer_rentals | Один SQL-снимок согласует Payment и Debt. Несколько независимых чтений могут показать несовместимые состояния при параллельном погашении. |
| payments/services.py, create_payment_attempt и record_payment_result | Подготовка, отправка и финализация проходят раздельно. Клиентские повторы не списывают повторно, история failed и debt согласованы. |
| frontend/features/employee/RentalReturnPage.tsx и rentals/operations.ts | Обновление после потерянного ответа, проверка фактического статуса и безопасный повтор платежа важнее сокращения нескольких веток состояния. |

## Проверки и ограничения

- Установка чистого Python-окружения по requirements.txt, pip check, npm ci и npm run build, включая TypeScript. Успешно.
- PostgreSQL 17 в отдельном контейнере, Django check, migrate с нуля, makemigrations --check --dry-run, migrate --plan без операций. Успешно. Модели и маршруты сверены с базой через Django.
- Исходная версия: manage.py test --noinput обнаружил 943 теста. **937 PASS, 6 FAIL**. Все шесть проверяют старый состав схемы и не учитывают notification. Тот же исходный набор с упрощённым runtime первого и второго проходов дал те же 937 PASS и 6 FAIL. После выноса общих helpers повторён старый набор catalog/inventory/accounts: 438 PASS, 4 ожидаемых schema FAIL.
- Итоговый manage.py test --noinput: **40/40 PASS**. PostgreSQL проверяет конкуренцию и ограничения. Над общим test_support после прогона исправлен только дополнительный пустой перевод строки в конце.
- Playwright Chrome: **5/5 PASS** на подменённых ответах. Исходный полный браузерный набор не прогонялся, его 165 сценариев измерены через --list. Отдельная проверка Chrome с настоящим Django подтвердила каталог, карточку, тариф, остаток, вход, историю оплаченной аренды, отключённое средство и уведомления.
- Реальный HTTP через loopback на отдельной PostgreSQL: анонимный POST без CSRF получает 403, регистрация 201, дубль 409, сессия и logout работают. Каталог, выбор ПВ, создание default, бронь, повтор, осмотр, выдача, возврат и автоматическая succeeded-оплата прошли. Другой ПВ не может выполнить осмотр или возврат, отключение средства заблокировано до расчёта. Django Admin показывает товар. Сценарии отказа, pending, замены, погашения и гонок подтверждены Backend-тестами, а не отдельной полной браузерной записью.
- Code/Security Review выполнен чтением итогового diff и отдельной проверкой Backend-агентом. Модели, функции блокировки, внешние ключи, дедупликация и ограничения доступа сохранены. При потере результата pending сверяется доверенным внутренним путём. Прикладная приватность SQL-debug остаётся локальной и не обещает фильтрацию сторонних инструментов или серверных логов.

Режим только локальный, setup за пределами указанного окружения заново не проверялся. Бизнес-приёмка всеми шестью участниками ещё впереди. Целевые проценты сокращения прикладного Backend и Frontend не достигнуты. Патч готов для локальной защиты и чтения с указанными ограничениями.

## Карта задач спринтов

Идентификаторы S1–S3 сверены с «Задачи на спринты». Статус «в упрощённом виде» относится к форме кода, интерфейсу или глубине проверки. Для функций, чьи runtime-инварианты оставлены без изменений, используется статус «полностью».

| Задача и исходный результат | Реализация в учебной ветке | Проверка | Сохранена |
|---|---|---|---|
| BERI-104-A — API списка товаров, поиск по названию, фильтр по категории | catalog/views.py ProductListAPIView | catalog/tests.py, live HTTP | полностью |
| BERI-104-B — API карточки товара, характеристик, комплектации и действующего тарифа | catalog/views.py ProductDetailAPIView | catalog/tests.py, live HTTP | полностью |
| BERI-105-A — API пунктов выдачи и часов работы | pickup_points/views.py PickupPointViewSet | catalog/tests.py, live HTTP | полностью |
| BERI-105-B — API наличия товара по ПВ | inventory/views.py ProductAvailabilityView | catalog/tests.py, live HTTP/Chrome | полностью |
| BERI-107-A — Django Admin карточек товаров | catalog/admin.py ProductAdmin, CatalogAdmin | catalog/tests.py, вход Admin через HTTP | в упрощённом виде |
| BERI-107-B — Django Admin характеристик, комплектации и тарифов | catalog/admin.py AttributeDefinitionAdmin, ProductComponentAdmin, ProductTariffAdmin | SQL-ограничения и исходные тесты каталога | в упрощённом виде |
| BERI-106-A — HTTP API регистрации, входа и выхода | accounts/auth_api.py RegisterView, LoginView, LogoutView | accounts/tests.py, live HTTP | в упрощённом виде |
| BERI-106-B — Desktop-формы регистрации, входа и выхода | frontend/src/features/auth LoginPage, RegisterPage, AuthProvider | live Chrome вход, Backend регистрация/выход | в упрощённом виде |
| BERI-108-A — Desktop-страница каталога | frontend/src/features/catalog/CatalogPage.tsx CatalogPage | Playwright, live Chrome | в упрощённом виде |
| BERI-108-B — Desktop-страница товара, цены и наличия в ПВ | frontend/src/features/product/ProductPage.tsx ProductPage | Playwright, live Chrome | в упрощённом виде |
| BERI-202-A — Сервис создания бронирования с атомарным закреплением экземпляра | reservations/services.py create_reservation | reservations/tests.py, гонка, API-цикл | полностью |
| BERI-202-B — HTTP API бронирований: создать, свои брони, отменить | reservations/views.py ReservationViewSet | reservations/tests.py, live HTTP | в упрощённом виде |
| BERI-203-A — Истечение брони через 60 минут и освобождение экземпляра | reservations/services.py expire_reservation и команда expire_reservations | reservations/tests.py, запрет истёкшей выдачи | в упрощённом виде |
| BERI-204-A — Desktop-форма создания бронирования | frontend/src/features/reservations/CreateReservation.tsx CreateReservation | Playwright с проверкой CSRF и UUID | в упрощённом виде |
| BERI-204-B — Desktop-раздел «Мои бронирования» и отмена | frontend/src/features/reservations/MyReservationsPage.tsx MyReservationsPage | Backend cancel/expiry и проверка UI-потока создания | в упрощённом виде |
| BERI-206-A — API сотрудника: бронирования своего ПВ | reservations/views.py EmployeeReservationListAPIView | reservations/tests.py, чужой ПВ | полностью |
| BERI-301-A — Backend предвыдачного осмотра | rentals/services.py record_pre_issue | rentals/tests.py, live HTTP | полностью |
| BERI-301-B — Замена экземпляра до выдачи | rentals/services.py replace_after_inspection | rentals/tests.py замены/отказ, Playwright | полностью |
| BERI-301-C — Подтверждение выдачи и начало Rental | rentals/issuance.py start_rental | rentals/tests.py, live HTTP issue/replay | полностью |
| BERI-206-B — Desktop-экран сотрудника: осмотр, замена, выдача | frontend/src/features/employee/ReservationIssue.tsx ReservationIssue | Playwright замена, повторный осмотр, выдача | в упрощённом виде |
| BERI-302-A — Backend возвратного осмотра и проблем | rentals/returns.py complete_return, Inspection/InspectionProblem | rentals/tests.py, чужой ПВ через HTTP | полностью |
| BERI-302-B — Завершение Rental и изменение доступности экземпляра | rentals/returns.py complete_return, returned_item_status | rentals/tests.py, live HTTP return/replay | полностью |
| BERI-307-A — Расчёт стоимости по фактическому времени | rentals/pricing.py calculate_rental_cost | rentals/tests.py Decimal/доли часа/ставка | полностью |
| BERI-303-A — Изолированный тестовый платёжный адаптер | payments/adapters.py TestPaymentAdapter | payments/tests.py, live succeeded | полностью |
| BERI-303-B — Сервис попыток оплаты и обработки состояний | payments/services.py create_payment_attempt, record_payment_result | payments/tests.py pending/отказ/гонка/повтор | в упрощённом виде |
| BERI-303-C — Задолженность и полное погашение | payments/services.py settle_debt, _sync_debt | payments/tests.py долг, полное погашение и снятие блокировки | полностью |
| BERI-304-A — Desktop-экран сотрудника: возврат и осмотр | frontend/src/features/employee/RentalReturnPage.tsx RentalReturnPage, ReturnInspectionForm | Playwright lost reply, Backend возврат и проблемы | в упрощённом виде |
| BERI-304-B — Desktop-экран клиента: активная аренда и история | frontend/src/features/rentals/MyRentalsPage.tsx MyRentalsPage, RentalCard | live Chrome paid history, ИД/право владельца в Backend | в упрощённом виде |
| BERI-304-C — Desktop-экран клиента: исход тестовой оплаты и долг | frontend/src/features/rentals/DebtCard.tsx DebtCard | Playwright повтор с прежним ключом, Backend погашение | в упрощённом виде |
| S4-P2 — автоматическая оплата после возврата | rentals/returns.py complete_return, payments/services.py initial_payment, process_initial_payments | live HTTP, payments/tests.py восстановление/неизвестный исход | полностью |
| S4-P3 — собственные тестовые средства | payments/services.py manage_payment_method и Frontend PaymentMethodsPage | PostgreSQL и Playwright, live добавление/отключение через HTTP | в упрощённом виде |
| PR №37 — уведомления | notifications/services.py create_notification, NotificationViewSet, NotificationsPage | notifications/tests.py, Playwright, live Chrome | в упрощённом виде |
| PR №38 — допуск к бронированию | reservations/services.py _check_booking_eligibility, payments/services.py lock_default_payment_method | тесты основного средства/долга, live HTTP до/после настройки | полностью |

## Git

Код и тесты записаны в коммит **d84774efff09bfdb8ee1a7ae7ccbb035ce648ca5** (refactor(defense)). Текущий документ входит в отдельный docs(defense) коммит. Отчёт с точным итоговым SHA сохраняется отдельной копией после коммита: Git включает содержимое документа в его же хеш. Публикация пользователем из /Users/timur/Projects/BERI:

```bash
git push -u origin release/defense-lite
```

Сводка Git diff относительно базы — 145 файлов, +2251 / −20178 строк.

Ниже состав относительно базы. Удалённые модули и тесты доступны в исходном коммите и develop.

### Добавлены (6)

- backend/apps/model_writes.py
- backend/apps/test_support.py
- docs/DEFENSE_GUIDE.md
- docs/DEFENSE_REFACTOR_REPORT.md
- frontend/e2e/customer-fixture.ts
- frontend/src/features/auth/CustomerAccess.tsx

### Изменены (54)

- README.md
- backend/apps/accounts/auth_api.py
- backend/apps/accounts/tests.py
- backend/apps/catalog/admin.py
- backend/apps/catalog/models.py
- backend/apps/catalog/tests.py
- backend/apps/inventory/models.py
- backend/apps/notifications/services.py
- backend/apps/notifications/tests.py
- backend/apps/notifications/urls.py
- backend/apps/notifications/views.py
- backend/apps/payments/services.py
- backend/apps/payments/tests.py
- backend/apps/rentals/customer_reads.py
- backend/apps/rentals/serializers.py
- backend/apps/rentals/tests.py
- backend/apps/rentals/urls.py
- backend/apps/rentals/views.py
- backend/apps/reservations/services.py
- backend/apps/reservations/tests.py
- backend/apps/reservations/urls.py
- backend/apps/reservations/views.py
- backend/config/settings.py
- backend/config/urls.py
- docs/API.md
- docs/Specification.md
- frontend/e2e/employee-return.spec.ts
- frontend/e2e/employee.spec.ts
- frontend/e2e/payment-methods.spec.ts
- frontend/e2e/rentals.spec.ts
- frontend/e2e/reservations-create.spec.ts
- frontend/src/App.tsx
- frontend/src/features/auth/LoginPage.tsx
- frontend/src/features/catalog/CatalogPage.tsx
- frontend/src/features/catalog/api.ts
- frontend/src/features/employee/RentalReturnPage.tsx
- frontend/src/features/employee/ReservationIssue.tsx
- frontend/src/features/employee/ReturnInspectionForm.tsx
- frontend/src/features/employee/api.ts
- frontend/src/features/employee/returnApi.ts
- frontend/src/features/notifications/NotificationsPage.tsx
- frontend/src/features/notifications/api.ts
- frontend/src/features/payment-methods/PaymentMethodsPage.tsx
- frontend/src/features/product/PickupAvailability.tsx
- frontend/src/features/product/ProductPage.tsx
- frontend/src/features/product/api.ts
- frontend/src/features/rentals/DebtCard.tsx
- frontend/src/features/rentals/MyRentalsPage.tsx
- frontend/src/features/rentals/api.ts
- frontend/src/features/reservations/CreateReservation.tsx
- frontend/src/features/reservations/MyReservationsPage.tsx
- frontend/src/features/reservations/ReservationCard.tsx
- frontend/src/features/reservations/api.ts
- frontend/src/style.css

### Удалены (85)

- backend/apps/accounts/test_access_permissions.py
- backend/apps/accounts/test_account_admin.py
- backend/apps/accounts/test_admin_security.py
- backend/apps/accounts/test_auth_http.py
- backend/apps/accounts/test_backend_auth.py
- backend/apps/accounts/test_employee.py
- backend/apps/accounts/test_employee_admin.py
- backend/apps/accounts/views.py
- backend/apps/catalog/admin_forms.py
- backend/apps/catalog/admin_support.py
- backend/apps/catalog/test_admin_concurrency.py
- backend/apps/catalog/test_admin_history.py
- backend/apps/catalog/test_catalog_models.py
- backend/apps/catalog/test_category_admin.py
- backend/apps/catalog/test_category_api.py
- backend/apps/catalog/test_product_admin.py
- backend/apps/catalog/test_product_api.py
- backend/apps/catalog/test_tariffs.py
- backend/apps/inventory/admin.py
- backend/apps/inventory/test_availability_api.py
- backend/apps/inventory/test_locations.py
- backend/apps/inventory/test_models.py
- backend/apps/inventory/tests.py
- backend/apps/notifications/admin.py
- backend/apps/payments/admin.py
- backend/apps/payments/financial_test_support.py
- backend/apps/payments/test_adapters.py
- backend/apps/payments/test_commands.py
- backend/apps/payments/test_concurrency.py
- backend/apps/payments/test_debt_concurrency.py
- backend/apps/payments/test_debts.py
- backend/apps/payments/test_financial_concurrency.py
- backend/apps/payments/test_financial_models.py
- backend/apps/payments/test_financial_security.py
- backend/apps/payments/test_models.py
- backend/apps/payments/test_s4_payments.py
- backend/apps/payments/test_security.py
- backend/apps/payments/test_service_concurrency.py
- backend/apps/payments/test_services.py
- backend/apps/payments/test_support.py
- backend/apps/pickup_points/admin.py
- backend/apps/pickup_points/test_api.py
- backend/apps/pickup_points/tests.py
- backend/apps/rentals/admin.py
- backend/apps/rentals/employee_reads.py
- backend/apps/rentals/test_concurrency.py
- backend/apps/rentals/test_customer_reads.py
- backend/apps/rentals/test_employee_reads.py
- backend/apps/rentals/test_integrations.py
- backend/apps/rentals/test_models.py
- backend/apps/rentals/test_pre_issue.py
- backend/apps/rentals/test_pricing.py
- backend/apps/rentals/test_rental_start.py
- backend/apps/rentals/test_return.py
- backend/apps/rentals/test_support.py
- backend/apps/reservations/admin.py
- backend/apps/reservations/test_api.py
- backend/apps/reservations/test_concurrency.py
- backend/apps/reservations/test_inventory.py
- backend/apps/reservations/test_models.py
- backend/apps/reservations/test_services.py
- backend/apps/reservations/test_support.py
- frontend/e2e/api-client.spec.ts
- frontend/e2e/auth.spec.ts
- frontend/e2e/catalog-live.spec.ts
- frontend/e2e/catalog.spec.ts
- frontend/e2e/employee-live.spec.ts
- frontend/e2e/employee-return-live.spec.ts
- frontend/e2e/employee_live_fixture.py
- frontend/e2e/employee_return_live_fixture.py
- frontend/e2e/product-fixtures.ts
- frontend/e2e/product-live.spec.ts
- frontend/e2e/product.spec.ts
- frontend/e2e/rental-history.spec.ts
- frontend/e2e/rentals-fixtures.ts
- frontend/e2e/rentals-live.spec.ts
- frontend/e2e/rentals_live_decline.py
- frontend/e2e/rentals_live_fixture.py
- frontend/e2e/reservations-fixtures.ts
- frontend/e2e/reservations-list.spec.ts
- frontend/e2e/reservations-live.spec.ts
- frontend/src/features/product/ProductAttributes.tsx
- frontend/src/features/product/ProductComponents.tsx
- frontend/src/features/rentals/RentalsList.tsx
- frontend/src/features/reservations/ReservationAccess.tsx
