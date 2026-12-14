# БЕРИ · Как защитить локальную версию release/defense-minimal

БЕРИ выдаёт товары напрокат через пункты выдачи. Клиент выбирает товар и ПВ, бронирует экземпляр и приходит за ним. Сотрудник своего ПВ осматривает, выдаёт и принимает экземпляр. Администратор ведёт каталог в Django Admin. После возврата система рассчитывает стоимость и запускает учебную оплату. Если она отклонена, клиент может погасить долг целиком.

Каждый из шести участников проходит проект целиком. Начните с [дерева и маршрута изучения](#маршрут-изучения-этапа-3), держите открытыми [описание 22 таблиц](#база-данных) и [карту API](#карта-http-маршрутов). В конце воспроизведите обе развилки оплаты и ответьте на вопросы. Сторонние библиотеки читать не требуется.

**Граница применения.** Один локальный процесс Django, отдельная PostgreSQL, тестовые данные и один доверенный суперпользователь. Роли, состав, ПВ и тарифы готовятся до операций. Для изменения настроек остановите работу клиентов. Прямой ORM доверен разработчику. Создавайте и меняйте операционные записи только предусмотренными сервисами. Для разных ролей используйте отдельные профили браузера.

## Технологии и путь запроса

| Технология | Где она нужна |
|---|---|
| Python и Django | Модели, аутентификация, сервер и Django Admin. manage.py запускает команды, config/settings.py задаёт настройки. |
| DRF | urls.py выбирает view, serializer проверяет поля запроса и формирует ответ. Для HTTP-записи из сессии используется CSRF. |
| ORM и PostgreSQL | QuerySet превращается в SQL. PostgreSQL хранит данные, проверяет ограничения и блокирует строки при конкуренции. |
| HTTP, API и JSON | URL и метод определяют операцию. GET читает, POST меняет состояние. JSON передаёт поля и результат. Коды 400, 403, 404 и 409 различают ошибки ввода, доступа, отсутствия и конфликта. |
| React, TypeScript и Vite | React строит страницы из компонентов и состояния. TypeScript проверяет формы объектов при сборке. Vite обслуживает frontend и проксирует API на Django. |
| Docker и Compose | compose.yaml запускает PostgreSQL 17 на локальном порту. Отдельное имя проекта определяет отдельный volume. |

Кнопка бронирования вызывает общий клиент в frontend/src/shared/api/client.ts. Он посылает JSON и CSRF на /api/reservations/. Django маршрутизирует запрос в backend/apps/reservations/views.py. View проверяет доступ и поля. create_reservation берёт блокировки и сохраняет бронь, назначение и статус экземпляра. Serializer возвращает данные, React обновляет состояние окна.

## Запуск

Выполните команды из [README](../README.md#запуск-на-отдельной-локальной-бд). Venv изолирует Python-зависимости, npm ci устанавливает версии из lockfile, migrate применяет версионированные изменения к PostgreSQL. run_local_demo подтверждает локальный bind и разрешает учебную регистрацию. Vite запускается во втором терминале. Для тестов используйте отдельную PostgreSQL без пользовательских данных.

### Подготовка данных

1. В Django Admin создайте категорию, товар «Учебная дрель» и ProductComponent «Аккумулятор» с количеством 1. Комплект настраивается до первого экземпляра. При необходимости добавьте AttributeDefinition, CategoryAttribute той же категории и ProductAttributeValue с одним заполненным полем. Создайте ProductTariff со ставкой 125,50, началом в прошлом и пустым концом.
2. В разделе **Pickup points → Pickup points** добавьте ПВ с названием, адресом, координатами и статусом `demo`. В той же форме добавьте расписание, например Monday, 09:00–21:00. Сохраните.
3. В **Inventory → Product items** создайте два экземпляра. Выберите товар и ПВ. Укажите разные коды, например `DEMO-01` и `DEMO-02`. Admin присваивает статус `available` и записывает первоначальное размещение. После создания экземпляр доступен для просмотра.
4. В **Accounts → Accounts** создайте активную служебную запись с паролем, типом `employee` и статусом `demo`. Добавьте профиль в **Accounts → Employees**, выбрав этот аккаунт и ПВ. В **Authentication and Authorization → Groups** создайте группу и выберите перечисленные разрешения. Добавьте сотрудника в эту группу на странице его Account.

| Приложение | Разрешения в форме группы | Коды |
|---|---|---|
| Accounts | Can view employee | `view_employee` |
| Inventory | Can change product item | `change_productitem` |
| Reservations | Can change reservation, Can add reservation item assignment, Can change reservation item assignment | `change_reservation`, `add_reservationitemassignment`, `change_reservationitemassignment` |
| Rentals | Can add inspection, Can view inspection, Can add inspection problem, Can add rental, Can change rental, Can view rental | `add_inspection`, `view_inspection`, `add_inspectionproblem`, `add_rental`, `change_rental`, `view_rental` |

Откройте отдельные браузерные профили для клиента и сотрудника. Клиент регистрируется, добавляет учебное средство и назначает его основным. Для показа повторной замены добавьте больше экземпляров с уникальными кодами.

В приложении models.py задаёт поля и ограничения. migrations/ хранит их историю, urls.py содержит маршруты, serializers.py описывает HTTP-поля, tests.py проверяет сценарии. `__init__.py` обозначает Python-пакет. Восемь приложений зарегистрированы по путям в INSTALLED_APPS, Django использует стандартный AppConfig. package-lock.json фиксирует дерево npm, requirements.txt фиксирует Python-пакеты, tsconfig.json задаёт проверку типов, vite.config.ts задаёт dev-сервер и proxy, playwright.config.ts задаёт браузерный прогон. .gitignore исключает секреты, окружения и сборку.

## База данных

BIGINT используется для каталога и экземпляров, UUID — для аккаунтов, брони, аренды и финансов. PK идентифицирует строку, FK связывает её с другой таблицей, UNIQUE запрещает повтор, CHECK задаёт допустимое состояние, NOT NULL требует значение. NUMERIC хранит деньги точно. Django работает с ними через Decimal. Миграция воспроизводимо применяет схему. atomic() связывает записи одной операции. select_for_update() блокирует строку при конкурентных изменениях.

Ниже физические столбцы и типы PostgreSQL. Знак ? означает nullable, остальные столбцы обязательны. Стрелка показывает связанную таблицу и политику удаления.

### account

Учётная запись, телефон, хеш пароля, роль и флаги. Модель Account в apps/accounts/models.py.

password varchar(128), last_login timestamp with time zone ?, is_superuser boolean, id uuid PK, phone varchar(20) UNIQUE, account_type varchar(20), status varchar(20), is_active boolean, is_staff boolean, phone_verified_at timestamp with time zone ?, created_at timestamp with time zone, updated_at timestamp with time zone.

Именованные ограничения — account_type_valid, account_phone_canonical.

### employee

Связь сотрудника с ПВ. Модель Employee в apps/accounts/models.py.

id bigint PK, account_id uuid UNIQUE → account (PROTECT), pickup_point_id bigint → pickup_point (PROTECT).

### product_category

Категория каталога. Модель ProductCategory в apps/catalog/models.py.

id bigint PK, name varchar(100) UNIQUE.

### attribute_definition

Определение характеристики. Модель AttributeDefinition в apps/catalog/models.py.

id bigint PK, code varchar(100) UNIQUE, name varchar(150), data_type varchar(20).

### product

Карточка товара, общая для экземпляров. Модель Product в apps/catalog/models.py.

id bigint PK, category_id bigint → product_category (PROTECT), name varchar(200), description text, image_url text ?, brand varchar(100) ?, model varchar(100) ?, status varchar(20), created_at timestamp with time zone, updated_at timestamp with time zone.

### category_attribute

Привязка характеристики к категории. Модель CategoryAttribute в apps/catalog/models.py.

id bigint PK, category_id bigint → product_category (PROTECT), attribute_definition_id bigint → attribute_definition (PROTECT), unit varchar(50) ?, is_filterable boolean.

Именованные ограничения — category_attribute_pair_unique.

### product_attribute_value

Значение характеристики товара. Модель ProductAttributeValue в apps/catalog/models.py.

id bigint PK, product_id bigint → product (PROTECT), category_attribute_id bigint → category_attribute (PROTECT), value_text text ?, value_number numeric(20, 6) ?, value_boolean boolean ?.

Именованные ограничения — product_attribute_value_pair_unique, product_attribute_value_one_value.

### product_component

Элемент комплектации и количество. Модель ProductComponent в apps/catalog/models.py.

id bigint PK, product_id bigint → product (PROTECT), name varchar(150), quantity integer.

Именованные ограничения — product_component_quantity_positive.

### product_tariff

Версия почасовой ставки с периодом действия. Модель ProductTariff в apps/catalog/models.py.

id bigint PK, product_id bigint → product (PROTECT), hourly_rate numeric(12, 2), valid_from timestamp with time zone, valid_to timestamp with time zone ?, created_at timestamp with time zone.

Именованные ограничения — product_tariff_rate_positive_finite, product_tariff_valid_period, product_tariff_no_overlap.

### pickup_point

Пункт выдачи с адресом и координатами. Модель PickupPoint в apps/pickup_points/models.py.

id bigint PK, name varchar(150), address text, latitude numeric(9, 6), longitude numeric(9, 6), status varchar(30), created_at timestamp with time zone, updated_at timestamp with time zone.

### pickup_point_working_hours

Часы работы ПВ по дням недели. Модель PickupPointWorkingHours в apps/pickup_points/models.py.

id bigint PK, pickup_point_id bigint → pickup_point (PROTECT), weekday smallint, opens_at time, closes_at time.

Именованные ограничения — pickup_point_weekday_unique, pickup_point_weekday_valid.

### product_item

Физический экземпляр, статус и ПВ. Модель ProductItem в apps/inventory/models.py.

id bigint PK, product_id bigint → product (PROTECT), pickup_point_id bigint ? → pickup_point (PROTECT), inventory_code varchar(100) UNIQUE, status varchar(20), status_reason text ?, status_changed_at timestamp with time zone, created_at timestamp with time zone, updated_at timestamp with time zone.

Именованные ограничения — product_item_status_valid.

### product_item_location_history

История периодов размещения экземпляра. Модель ProductItemLocationHistory в apps/inventory/models.py.

id bigint PK, product_item_id bigint → product_item (PROTECT), pickup_point_id bigint → pickup_point (PROTECT), valid_from timestamp with time zone, valid_to timestamp with time zone ?.

Именованные ограничения — product_item_location_valid_period, product_item_location_no_overlap.

### reservation

Бронь клиента: срок, ПВ и исходный/текущий экземпляр. Модель Reservation в apps/reservations/models.py.

id uuid PK, customer_account_id uuid → account (PROTECT), pickup_point_id bigint → pickup_point (PROTECT), initial_product_item_id bigint → product_item (PROTECT), assigned_product_item_id bigint ? → product_item (PROTECT), status varchar(30), completion_reason varchar(50) ?, created_at timestamp with time zone, expires_at timestamp with time zone, cancelled_at timestamp with time zone ?, completed_at timestamp with time zone ?.

Именованные ограничения — reservation_status_valid, reservation_expiry_after_creation, reservation_state_dates_valid.

### reservation_item_assignment

Назначения экземпляров, в том числе замены. Модель ReservationItemAssignment в apps/reservations/models.py.

id bigint PK, reservation_id uuid → reservation (PROTECT), product_item_id bigint → product_item (PROTECT), assigned_by_employee_id bigint ? → employee (PROTECT), sequence_no integer, reason varchar(30) ?, assigned_at timestamp with time zone, released_at timestamp with time zone ?.

Именованные ограничения — assignment_reservation_sequence_unique, assignment_sequence_positive, assignment_release_not_before_assign, reservation_one_open_assignment, product_item_one_open_assignment.

### rental

Фактическая выдача/возврат, сохранённый тариф и итог. Модель Rental в apps/rentals/models.py.

id uuid PK, reservation_id uuid UNIQUE → reservation (PROTECT), product_item_id bigint → product_item (PROTECT), tariff_id bigint → product_tariff (PROTECT), payment_method_id uuid → payment_method (PROTECT), hourly_rate_applied numeric(12, 2), started_by_employee_id bigint → employee (PROTECT), ended_by_employee_id bigint ? → employee (PROTECT), status varchar(20), started_at timestamp with time zone, ended_at timestamp with time zone ?, final_amount numeric(12, 2) ?.

Именованные ограничения — rental_status_valid, rental_state_dates_valid, rental_rate_positive_finite, rental_final_amount_finite_nonnegative, rental_one_active_item.

### inspection

Осмотр перед выдачей или при возврате. Модель Inspection в apps/rentals/models.py.

id bigint PK, product_item_id bigint → product_item (PROTECT), employee_id bigint → employee (PROTECT), inspection_type varchar(20), reservation_id uuid ? → reservation (PROTECT), rental_id uuid ? → rental (PROTECT), condition_ok boolean, completeness_ok boolean, comment text ?, customer_confirmed_at timestamp with time zone ?, inspected_at timestamp with time zone.

Именованные ограничения — inspection_type_valid, inspection_parent_pair_valid, inspection_one_return_per_rental.

### inspection_problem

Повреждение или недостающая часть. Модель InspectionProblem в apps/rentals/models.py.

id bigint PK, inspection_id bigint → inspection (PROTECT), problem_type varchar(30), description text, product_component_id bigint ? → product_component (PROTECT), missing_quantity integer ?.

Именованные ограничения — inspection_problem_type_valid, inspection_problem_component_quantity_valid.

### payment_method

Учебный идентификатор средства, подтверждение и default. Модель PaymentMethod в apps/payments/models.py.

id uuid PK, customer_account_id uuid → account (PROTECT), external_id varchar(255), brand varchar(50) ?, last4 varchar(4) ?, expires_month smallint ?, expires_year smallint ?, is_default boolean, status varchar(20), verification_status varchar(20), created_at timestamp with time zone, deactivated_at timestamp with time zone ?.

Именованные ограничения — payment_method_status_valid, payment_method_verification_valid, payment_method_deactivation_valid, payment_method_default_usable, payment_method_one_default, payment_method_last4_valid, payment_method_month_valid, payment_method_year_valid, payment_method_expiry_pair_valid.

### payment

Попытка оплаты, состояние, сумма и ключ повтора. Модель Payment в apps/payments/models.py.

id uuid PK, rental_id uuid → rental (PROTECT), payment_method_id uuid → payment_method (PROTECT), external_id varchar(255) ?, idempotency_key varchar(255) UNIQUE ?, amount numeric(12, 2), status varchar(20), failure_code varchar(100) ?, failure_message text ?, created_at timestamp with time zone, resolved_at timestamp with time zone ?.

Именованные ограничения — payment_status_valid, payment_state_dates_valid, payment_amount_positive_finite, payment_one_pending_per_rental, payment_one_succeeded_per_rental.

### debt

Один долг по аренде с суммой и состоянием погашения. Модель Debt в apps/payments/models.py.

id uuid PK, rental_id uuid UNIQUE → rental (PROTECT), amount numeric(12, 2), status varchar(20), created_at timestamp with time zone, settled_at timestamp with time zone ?.

Именованные ограничения — debt_status_valid, debt_state_dates_valid, debt_amount_positive_finite.

### notification

Событие для клиента с отметкой прочтения. Модель Notification в apps/notifications/models.py.

id uuid PK, account_id uuid → account (CASCADE), notification_type varchar(32), title varchar(150), message text, event_key varchar(160), related_object_type varchar(32) ?, related_object_id varchar(64) ?, created_at timestamp with time zone, read_at timestamp with time zone ?.

Именованные ограничения — notif_account_event_uniq.

## API и проверка перед защитой

Полные поля и статусы перечислены в [API.md](API.md). Прочитайте и выполните цепочку:

1. GET /api/auth/csrf/ → POST /api/auth/register/ → POST /api/auth/login/. Регистрация требует пароль и его подтверждение. Вход открывает сессию. GET /api/auth/me/ показывает актуальную сессию.
2. GET /api/categories/, /api/products/?search=..., /api/products/{id}/, /api/pickup-points/{id}/ и /api/products/{id}/availability/. Соотнесите карточку с экземплярами.
3. Создайте средство через POST /api/payment-methods/ с пустым объектом, сделайте его основным. Передайте в POST /api/reservations/ товар, ПВ и UUID запроса. Проверьте свои брони и отмену.
4. Сотрудник открывает список своего ПВ, сохраняет осмотр назначения и подтверждает выдачу. Отдельно покажите повреждение и замену. Повтор выдачи возвращает ту же аренду.
5. Верните экземпляр. Повреждённый становится unavailable. В карточке аренды покажите ставку, итог и результат оплаты. Для отказа sandbox покажите долг, блокировку новой брони и полное погашение.
6. Покажите список уведомлений, отметьте одно прочитанным. Выйдите, убедитесь, что приватные страницы закрыты.

## Что могут спросить

| Вопрос | Что объяснить в коде |
|---|---|
| Почему Product и ProductItem разделены? | Название, характеристики и тариф относятся к типу товара. Остаток, код и история ПВ принадлежат конкретному экземпляру. |
| Почему Reservation и Rental разные? | Бронь даёт 60 минут на получение. Аренда начинается после проверки осмотра и закрепляет ставку, экземпляр и способ оплаты. |
| Как защититься от двойной брони? | Сервис блокирует свободную строку, создаёт назначение в одной транзакции. SQL-ограничение защищает открытое назначение. |
| Как не выдать просроченную бронь? | Выдача заново сравнивает срок после получения блокировок. Ближайшая фоновая проверка освобождает экземпляр. |
| Зачем Decimal? | Стоимость зависит от фактического времени и исторической ставки. Decimal хранит десятичные значения, итог округляется до копеек. |
| Зачем on_commit? | После успешной фиксации возврата Django запускает initial_payment. Сбой симулятора оставит завершённую аренду. Откат возврата отменит вызов. |
| Что делать при потерянном ответе? | Проверить историю через GET. В пределах вкладки повтор использует прежний UUID. Сервер проверяет владельца и ключ. Pending уже существует как запись. Фоновое восстановление работает только при отсутствии попытки. |
| Что происходит при отказе оплаты? | Сервис сохраняет failed и открывает один долг. Бронь и выдача проверяют долг. Погашение переводит его в paid. |
| Чем serializer отличается от модели? | Модель задаёт данные и связи, serializer описывает то, что API принимает или показывает. Токен платёжного средства в ответе не нужен. |
| Как работают сессия и CSRF? | Сервер сверяет пароль по хешу и связывает сессию с аккаунтом. CSRF проверяет токен для записи из браузера. |
| Почему чужой ПВ получает отказ? | Django берёт актуального Employee и ПВ из сохранённых записей, фильтрует данные и заново проверяет права в сервисе. |
| Как React получает данные? | useEffect запускает чтение, useState хранит ответ и состояние экрана. Команды выполняются обработчиками кнопок. |
| Что проверяют оставшиеся тесты? | Основные API, реальные записи, конфликтные и конкурентные сценарии, роль, ПВ и финансовую историю. Playwright проверяет интерфейс и формат запросов. |
| Где весь проект? | Полная разработка в develop. Этап 3 выделен из release/defense-lite от 907427d. Описание прежних возможностей есть в отчётах этапов 1 и 2. |

Общий порядок учёбы: запустите проект, найдите маршруты и модели брони, проследите вызовы от карточки товара до оплаты, прочитайте тесты и выполните успешный и отказной сценарии. Затем выберите любую строку и объясните, какой результат изменится без неё и какой тест это заметит.

## Карта HTTP-маршрутов

Префикс — `/api/`. В таблице id соответствует типу ключа записи. DRF поддерживает OPTIONS и HEAD для чтения, у категорий и API root есть варианты с суффиксом формата. [API этапа 3](API.md#этап-3) описывает актуальные отличия от архива.

| Маршрут и метод | Вход → итог и доступ | Где искать |
|---|---|---|
| GET / | Корневые ссылки DRF. Публичный. | catalog/urls.py, DefaultRouter |
| GET auth/csrf/, auth/me/ | Без тела → cookie CSRF или состояние сессии. | accounts/auth_api.py, CsrfView/MeView |
| POST auth/register/, auth/login/ | Телефон и пароль, при регистрации подтверждение пароля → данные клиента или сессия. CSRF, лимит частоты, регистрация локальная. | RegisterView/LoginView, Account |
| POST auth/logout/ | CSRF → 204, сессия закрыта. | LogoutView |
| GET categories/, categories/{id}/ | Категории или одна категория. Публичный. | catalog/views.py, ProductCategoryViewSet |
| GET products/ | search, category → список. Публичный, неверная категория даёт 400. | ProductListAPIView, Product |
| GET products/{id}/ | Карточка, параметры, комплект, тариф. Публичный. | ProductDetailAPIView |
| GET pickup-points/, pickup-points/{id}/ | ПВ с расписанием. Публичный. | PickupPointViewSet |
| GET products/{id}/availability/ | Остатки по ПВ. Публичный. | inventory/views.py, ProductItem |
| GET/POST reservations/ | Свой список или product_id, pickup_point_id, request_id → новая/повторная бронь. Клиент. | reservations/views.py → create_reservation |
| POST reservations/{id}/cancel/ | Своя бронь → 204 при отмене, 409 при истечении или повторе. Клиент. | cancel_reservation |
| GET employee/reservations/ | Брони сотрудника по своему ПВ. | EmployeeReservationListAPIView |
| GET/POST employee/reservations/{id}/inspections/ | Статусы и список осмотров или результат осмотра с номером назначения. Сотрудник ПВ. | PreIssueInspectionView → record_pre_issue |
| POST employee/reservations/{id}/replace/ | Проблемы, причина и вариант замены/отказа → обновлённое назначение или закрытая бронь. Сотрудник ПВ. | InspectionReplacementView → replace_after_inspection |
| POST employee/reservations/{id}/issue/ | expected_assignment_id → созданная или уже существующая аренда. Сотрудник ПВ. | RentalStartView → start_rental |
| GET employee/rentals/, employee/rentals/{id}/ | Список и карточка возврата в ПВ сотрудника. | rentals/views.py, EmployeeRentalListView/EmployeeRentalDetailView |
| POST employee/rentals/{id}/return/ | Булевы результаты, комментарий и проблемы → завершение, итог, осмотр. Сотрудник ПВ. | RentalReturnView → complete_return |
| GET rentals/, rentals/{id}/ | Своя история, оплаты и долг. Клиент. | rentals/customer_reads.py, CustomerRentalViewSet |
| GET/POST payment-methods/ | Свои средства или пустой объект → новое учебное средство. Создание только в sandbox. | PaymentMethodViewSet → manage_payment_method |
| POST payment-methods/{id}/default/, payment-methods/{id}/deactivate/ | Пустой объект → изменение собственного средства. Конфликт с обязательством даёт 409. | manage_payment_method |
| GET debts/, debts/{id}/ | Свои долги. Чужая запись даёт 404. | DebtViewSet |
| POST debts/{id}/settle/ | idempotency_key → полное погашение, 202 при pending, без суммы в запросе. | settle_debt → _pay → _result |
| GET notifications/, notifications/unread-count/ | Свои уведомления или число непрочитанных. | NotificationViewSet |
| POST notifications/{id}/read/ | Идентификатор своего события → отметка прочтения. | NotificationViewSet, Notification |

## Маршрут изучения этапа 3

Сначала разберите дерево сверху вниз. Затем пройдите таблицы ниже по порядку. Откройте рядом код вызова, модель из раздела «База данных» и тест. Для каждого перехода проговорите вход, изменяемые строки, возможный отказ и то, что останется после отката.

```text
compose.yaml                          PostgreSQL, порт и volume
backend/
  .env.example  requirements.txt      параметры и зависимости
  manage.py  config/                  команды, settings, urls, asgi, wsgi
  apps/
    periods.py  test_support.py       ограничения времени и тестовые данные
    accounts/                         вход, роли и административный доступ
    catalog/  pickup_points/          описание товара и места выдачи
    inventory/  reservations/         конкретные вещи, движение и резерв
    rentals/  payments/               передача вещи и расчёты
    notifications/                    события клиента
frontend/
  index.html  package.json            точка загрузки и команды npm
  src/
    main.tsx  App.tsx  style.css      запуск, маршруты и общие стили
    shared/                           api/client.ts и useLoad.ts
    features/
      auth/  catalog/  product/       вход и публичные страницы
      reservations/  employee/        клиентская бронь и рабочее место
      rentals/  payment-methods/      аренды, долг и способы оплаты
      notifications/                  уведомления
  e2e/                                браузерные сценарии с подменой HTTP
```

### 1. Запуск, вход и доступ

`config/settings.py` читает окружение, задаёт соединение PostgreSQL, часовой пояс, приложения, пользовательскую модель и параметры сессий. `config/urls.py` соединяет Admin и списки `urlpatterns` приложений. ASGI и WSGI предоставляют серверу объект приложения. `run_local_demo.Command` и `LocalServer.server_bind` проверяют фактическое локальное подключение. Разрешение демонстрации дополнительно проверяет `demo_available`. Закрытый режим регистрации можно показать без изменения аккаунтов.

| Где | Переход от входа к результату |
|---|---|
| accounts/validators.py, models.py, managers.py | normalize_phone убирает разделители и проверяет международный формат. validate_status требует непустого значения. AccountManager.create_user вызывает set_password и full_clean, затем save. create_superuser задаёт административные флаги. Account использует телефон как USERNAME_FIELD. Employee связывает служебный аккаунт с ПВ. |
| accounts/auth_api.py | CsrfView выдаёт cookie. AuthAPIView.initial применяет CSRF даже к анонимной записи, finalize_response запрещает кэширование. Credentials проверяет телефон и поля, Registration добавляет подтверждение и правила пароля. demo_available проверяет локальный режим, limit считает обращения за окно. RegisterView создаёт клиента. LoginView через ModelBackend сверяет хеш и активность. MeView и public_user отдают безопасные данные. LogoutView закрывает сессию. |
| accounts/permissions.py | IsClientOwner проверяет роль. ClientOwnedQuerysetMixin фильтрует по owner_lookup владельца ещё до get_object. employee_for находит профиль действующего сотрудника. CanPerformPhysicalOperation проверяет Django permissions, EmployeePickupPointQuerysetMixin ограничивает выборку его ПВ. require_physical_access повторяет проверку внутри сервисов. Чужой объект не попадает в выборку даже при известном UUID. |
| accounts/admin.py | SuperuserOnly закрывает страницы изменения, добавления и просмотра для обычных staff, запрещает удаление. AccountAdmin использует CreateAccount и EditAccount. Телефон и роль фиксируются при создании. EmployeeAdmin принимает только свободную служебную запись и не меняет привязку. Groups даёт суперпользователю настройку прав. |

### 2. Подготовка товара и остатка

| Где | Что происходит |
|---|---|
| periods.py | period_constraints возвращает CHECK и EXCLUDE для товара и истории ПВ. PostgreSQL сравнивает полуоткрытые интервалы. Периоды 10–11 и 11–12 совместимы, а 10–12 и 11–13 пересекаются. Вторая запись будет отвергнута. |
| catalog/models.py, validators.py | ProductAttributeValue.clean преобразует пустой текст в NULL, проверяет категорию и одно заполненное значение. Ноль и false считаются значениями. Валидаторы проверяют статус и ставку. ProductTariff.clean проверяет границы и запрещает закрытие задним числом. Историческая ставка также записана в Rental. |
| catalog/admin.py | CatalogAdmin.fixed задаёт неизменяемые поля. CategoryAdmin, ProductAdmin, DefinitionAdmin, AttributeAdmin и ValueAdmin управляют описанием. ComponentAdmin ограничивает выбор товара и редактирование до первого экземпляра. TariffAdmin разрешает закрыть только открытый период. Следующая ставка создаётся отдельной строкой с той же границы. |
| inventory/models.py, validators.py | ProductItem содержит код, статус и текущий ПВ, validate_inventory_code проверяет код. ProductItemLocationHistory хранит каждое место и границы периода. Перемещение в пустой ПВ через set_location(item, None) закрывает прежний период. |
| inventory/services.py | create_item проверяет новый статус и вызывает full_clean. set_location блокирует вещь, current_location сравнивает открытый период и ПВ. Занятую вещь переместить нельзя. Сервис закрывает старый интервал, добавляет новый и обновляет ПВ в одной транзакции. |
| catalog, pickup_points, inventory | Публичные views из карты HTTP получают фильтр или id. ProductListSerializer даёт краткие поля, ProductDetailSerializer через вложенные сериализаторы и get_tariff добавляет значения, состав и ставку. PickupPointSerializer включает часы. ProductAvailabilityAPIView группирует доступные экземпляры по ПВ. Проверка при записи обязательна даже после положительного ответа. |

### 3. От брони до возврата

1. `CreateReservationSerializer` разбирает товар, ПВ и UUID. `ReservationViewSet.create` вызывает `create_reservation`. Под блокировкой клиент получает прежний результат для того же запроса. Для новой операции проверяются цель, открытый долг и основное активное подтверждённое средство. `available_items` исключает занятые назначения и активные аренды. Создаются Reservation и ReservationItemAssignment, `_set_item_status` меняет статус, `ReservationSerializer` возвращает ответ.
2. `cancel_reservation` и `expire_reservation` передают причину в `_close_reservation`. Сервис повторно проверяет состояние, время и открытое назначение, освобождает вещь и закрывает интервал. `expire_reservations.Command` ищет кандидатов. `is_reservation_active` учитывает 60 минут при самой выдаче. Для списка сотрудника действует фильтр ПВ.
3. В `rentals/views.py` метод `EmployeeOperation.post` выбирает входной сериализатор, затем вызывает `execute` нужного обработчика. В `serializers.py` StrictInput отклоняет лишние поля. InspectionObservationSerializer принимает флаги, комментарий и список ProblemInputSerializer. InspectionInputSerializer добавляет назначение, ReplacementInputSerializer — решение о замене или отказе, RentalStartInputSerializer требует номер назначения. ReturnInspectionInputSerializer сохраняет типы JSON для строгой проверки двух флагов сервисом. Ответы строят InspectionSerializer с InspectionProblemSerializer, RentalSerializer, RentalReturnSerializer и EmployeeRentalSummarySerializer.
4. В `rentals/services.py` функция `_booking` блокирует бронь и проверяет сотрудника, ПВ и номер последнего назначения. `_active_item` блокирует вещь, сверяет размещение, статус и срок. `_existing_inspection` ищет осмотр. `_observation` вызывает `_normalize_observation` и `_validate_missing_components` для проверки флагов, описания, принадлежности компонента и суммарного недостающего количества. `_text` и `_positive_id` проверяют простые значения. `_insert_observation` и `_save_observation` записывают осмотр и проблемы.
5. `record_pre_issue` фиксирует предвыдачный осмотр. При проблеме `replace_after_inspection` выводит старую вещь из доступных и завершает назначение. При замене выбирается экземпляр того же товара в том же ПВ, новый осмотр обязателен. Отказ клиента завершает бронь. История прежних назначений остаётся.
6. В `issuance.py` функция `start_rental` сначала блокирует клиента, затем проверяет бронь и назначение. При повторе прежнего сотрудника для того же назначения возвращается имеющаяся аренда. При новой выдаче обязательны положительный осмотр, отсутствие долга, подходящее средство и действующий тариф. После блокировок срок проверяется снова. Ставка копируется в Rental, назначение закрывается, вещь получает rented. Числового итога ещё нет.
7. В `returns.py` функция `complete_return` через `_validate_active_return` сверяет место и состояние. Новый осмотр, проблемы, результат `returned_item_status` и завершение сохраняются вместе. `_replay` проверяет повтор, `return_result` формирует единый ответ. Повреждённый предмет недоступен. `on_commit` запускает оплату после успешного завершения транзакции.
8. `pricing.py` приводит даты к UTC. `calculate_rental_cost` умножает ставку Decimal на целое число микросекунд и делит на 3 600 000 000. Применяются минимум 1 ₽, HALF_UP до копеек и проверка NUMERIC(12,2). Например, 30 минут по 10,01 ₽ дают 5,005 ₽ и итог 5,01 ₽.

### 4. Деньги, история и уведомления

| Точка входа | Последовательность и результат |
|---|---|
| payments/views.py, serializers.py | PaymentMethodViewSet._write проверяет пустое тело. PaymentMethodSerializer возвращает разрешённые поля. DebtViewSet читает свои долги. DebtSerializer.get_payment_status находит последнюю попытку. DebtSettlementSerializer принимает ключ. Ответ содержит данные долга и попытки по DebtSerializer и SettlementPaymentSerializer. |
| payments/services.py | manage_payment_method блокирует клиента, добавляет средство через _new_test_method, меняет основное или отключает допустимое. Открытый долг и незавершённое обязательство ограничивают отключение. lock_default_payment_method проверяет владельца, подтверждение и активность. Команда create_test_payment_method принимает UUID клиента в DEBUG и сохраняет прежний default, если он есть. |
| payments/models.py | PaymentMethod, Payment и Debt — обычные модели. В запрос создания средства передаётся пустой объект. Случайное учебное значение external_id остаётся на сервере. Частичные UNIQUE ограничивают основной способ, pending и успешную оплату, связь OneToOne даёт один долг на аренду. |
| initial_payment → _pay | Для возврата используется ключ `rental:<uuid>:initial`. Под блокировкой аккаунта и аренды выбираются сохранённая сумма и средство. Если попытка уже есть, повтор начальной оплаты возвращает её. При погашении проверяются владелец, долг, ключ и предыдущий результат. |
| _result, resolve_pending | PAYMENT_TEST_SCENARIO задаёт локальный исход. Попытка, долг и сообщения записываются в общей транзакции. Отказ открывает долг один раз. Успех закрывает имеющийся долг целиком. Pending сохраняется без окончательного решения. Сервер автоматически завершает его по сохранённому времени. |
| process_initial_payments.Command, settle_debt | Команда подбирает завершённые аренды с положительной ценой без Payment. settle_debt ищет долг по владельцу и передаёт в _pay ключ клиента. При обрыве исходный ключ сохраняется до получения ответа. |
| rentals/customer_reads.py, payments/views.py | CustomerRentalViewSet использует FinancialHistory. Его dispatch открывает транзакцию, get_queryset блокирует аккаунт и ограничивает выборку владельцем. CustomerRentalSerializer.get_payments упорядочивает попытки, DebtSerializer добавляет долг. Блокировка общая с записью, поэтому несколько запросов дают согласованное финансовое состояние. |
| notifications/services.py, views.py | create_notification получает владельца, тип, объект, событие и сообщение. Заголовок берётся из Notification.Type, get_or_create использует уникальную пару account и event_key. NotificationSerializer показывает is_read. NotificationViewSet.unread_count считает непрочитанные. mark_read сохраняет время только первого прочтения. События — подтверждение и истечение брони, выдача, возврат, успех и отказ оплаты, появление долга. |

### 5. От состояния React до HTTP

`main.tsx` загружает React. В `App.tsx` Routes выбирает страницу, AuthLayout оформляет вход. При смене клиента очищаются карты операций. Счётчик обновляется при переходе и событии notifications-updated. Общие и локальные CSS задают внешний вид, сетку, формы и состояния кнопок.

| Модуль внутри src | Вход, действие и результат |
|---|---|
| shared/api/client.ts, shared/useLoad.ts | api читает cookie через csrf, получает токен при необходимости, отправляет JSON, различает 204 и ошибки ApiError. useLoad возвращает данные, loading, error и refresh. Повторное чтение до завершения использует тот же Promise. При смене объекта нужен новый key. |
| features/auth | AuthProvider проверяет me и хранит состояние сессии в React. useAuth даёт доступ к login, logout и refresh. CustomerAccess охраняет клиентские экраны. LoginPage.submit читает FormData и выбирает регистрацию, вход или выход. Решение о доступе принимает сервер. |
| catalog, product | CatalogPage.submit и reset меняют поиск и категорию. api.ts читает списки, карточку и наличие. useReferences готовит соответствия id → товар и ПВ. ProductCard открывает ProductPage. ProductContent показывает тариф через formatDecimal, изображение через ProductImage и доступный ПВ. NotFound показывает отсутствие товара. |
| reservations | types.ts задаёт поля и подписи. api.ts создаёт бронь, сверяет UUID и цель, читает список и отменяет выбранную запись. CreationForm.submit хранит UUID по аккаунту, товару и ПВ. CreateReservation ограничивает доступ. ReservationCountdown считает ориентировочный остаток по часам устройства. MyReservationsPage.cancel запрашивает повторное нажатие, затем обновляет список. |
| employee | EmployeePage выбирает ReservationList и ReservationRoute либо возврат. ReservationIssue.load читает историю. perform передаёт осмотр, замену, отказ или выдачу через api.ts. Там же пути, имена статусов, отображение времени, разбор ошибок и типы ответа. Идентификатор назначения защищает от устаревшего экрана. |
| employee/ReturnInspectionForm.tsx, RentalReturnPage.tsx | addProblem и updateProblem меняют список замечаний, prepare строит предварительный просмотр. RentalList и RentalRoute выбирают аренду. RentalReturn.confirm отправляет осмотр через submitReturn. При обрыве сначала getRentalForReturn, SavedReturn показывает уже принятый результат. |
| rentals | MyRentalsPage получает аренды вместе с долгами. RentalCard и Duration показывают время, ставку и итог. PaymentState отображает исход. DebtCard.pay создаёт уникальный ключ при подтверждении, повторяет его после обрыва и перечитывает историю. При pending кнопка оплаты недоступна. types.ts описывает данные. |
| payment-methods, notifications | PaymentMethodsPage.change отправляет команду добавления, выбора или отключения. NotificationsPage.read отмечает событие через api.ts и инициирует обновление счётчика. getNotifications и getUnreadCount обслуживают список и меню. |

### 6. Проверка понимания

В `test_support.py` функции api и race готовят клиента и параллельные соединения, Shop создаёт данные, PhysicalFlow проводит выдачу и возврат. В `e2e/customer-fixture.ts` mockCustomer подменяет сессию. Ниже 48 тестов Django и 7 сценариев Playwright, сгруппированных по области.

| tests.py или e2e | Что должно сработать в каждом тесте |
|---|---|
| accounts · 6 | 1. Регистрация, вход, смена CSRF и выход. 2. Отказ без токена, с чужим Origin и при подделке роли. 3. Неподтверждённый телефон и локальный режим. 4. Запрет GET и POST управления для staff. 5. Создание сотрудника и отказ в привязке клиента. 6. Лимит входа. |
| catalog · 5 | 1. Категория, поиск и ошибочный фильтр. 2. Поля и тариф. 3. Расписание и остаток после переноса. 4. Права, запись, нулевое значение, запрет правки комплекта и смена тарифа через Admin. 5. Пересечение тарифов и повтор кода отклоняет БД. |
| reservations · 7 | 1. Повтор UUID и освобождение при отмене. 2. Вторая бронь и пустой ПВ. 3. Истечение с сохранением истории. 4. Неистёкшая бронь и недоступная вещь сохраняются. 5. Границы клиента и ПВ. 6. Требуется средство оплаты. 7. Два клиента конкурируют за одну вещь. |
| rentals · 12 | 1. Две замены. 2. Отказ. 3. Ошибка осмотра без частичной записи. 4. Выдача в правильном ПВ. 5. Просрочка. 6. Повреждение и историческая ставка. 7. Превышение количества и допустимая недостача. 8. Возврат в чужой ПВ. 9. HTTP-цикл и повторы. 10. Конкурентный возврат. 11. Цикл с реальной сессией и CSRF. 12. Доли часа в Decimal. |
| payments · 15 | 1. Отказ, один долг, запрет служебного ключа, погашение и новая бронь. 2. Долг после брони блокирует выдачу. 3. Гонка погашения. 4. Pending, задержка, автоматические исходы и откат при сбое. 5. Сбой локальной записи с откатом оплаты. 6. Восстановление без callback. 7. Откат возврата исключает callback. 8–9. Обязательства защищают средство. 10. Смена default и отключение без токенов. 11. Запрет реквизитов и чужого владельца. 12. Закрытый режим. 13. Конкурентный выбор default. |
| notifications · 2 | 1. Одно событие брони и прочтение владельцем. 2. Повторное событие не удваивает число строк. |
| inventory · 1 | Superuser создаёт ПВ, расписание и вещь с историей. POST на изменение статуса и доступ staff отклоняются. |
| e2e · 7 | reservations-create проверяет создание, employee — замену и выдачу, employee-return — пропавший ответ возврата, rentals — повтор ключа, payment-methods — средства и уведомления. Два дополнительных сценария проверяют остановку обновлений оплаты и актуализацию просроченной брони. |

**Почему нельзя автоматически повторить pending?** В учебной БД уже есть незавершённая попытка. Повтор создал бы вторую запись той же операции. Сервер завершает ту же запись, а страница сама перечитывает историю.

**Зачем проверять долг при выдаче, если бронь уже есть?** С момента брони могли вернуться другие вещи и появиться задолженность. Решение принимается по свежим записям.

**Что переживёт перезагрузку вкладки?** В БД останутся бронь, назначение, осмотры и платежи. Карты операций в памяти React исчезнут. Сначала перечитайте историю и состояние долга. Повтор запроса с прежним ключом и попытка с новым ключом имеют разный смысл.

**Как доказать, что проверка работала с сервером?** В репозитории Playwright подменяет HTTP. При отдельном показе запустите Django и Vite, выполните цикл в двух профилях и перечитайте состояние после обновления страницы. Сверьте идентификаторы и число оплат в истории.

### Автоматическая обработка

`run_local_demo.py` запускает один `Thread` после открытия локального сокета сервером. В режиме autoreload цикл работает в процессе, который обслуживает запросы. Поток сразу выполняет один проход, затем `Event.wait(15)` ждёт до следующего. `Event` даёт сигнал остановки и прерывает ожидание. Соединения с БД принадлежат потоку, закрываются при завершении и проверяются перед операциями.

1. `expire_reservations` находит активные брони с истёкшим `expires_at`. `expire_reservation` повторно проверяет срок под блокировкой, закрывает назначение и освобождает исправную вещь. Уведомление пишется один раз. Выдача проверяет границу 60 минут независимо от фонового прохода.
2. `process_initial_payments` вызывает `initial_payment` для завершённых аренд с положительным итогом без любой попытки. Первичный вызов сразу после возврата по-прежнему выполняется через `on_commit`.
3. `resolve_due_payments` сравнивает `Payment.created_at` со временем сервера за вычетом `PAYMENT_PENDING_DELAY_SECONDS`. По умолчанию задержка 30 секунд. `resolve_pending` под блокировкой переводит ту же запись в исход `PAYMENT_PENDING_RESULT`. По умолчанию это `succeeded`. Для отложенного отказа установите `failed` и перезапустите Django. Платёж, долг и уведомления записываются вместе.

Пока сервер остановлен, записи сохраняются в PostgreSQL. Первый проход после запуска подбирает просроченные операции. При работающем сервере стандартный срок оплаты составляет примерно 30–45 секунд. «Мои аренды» проверяют ожидающий статус раз в 5 секунд и останавливают таймер после финального результата, при уходе со страницы и во время отправки погашения. «Мои бронирования» проверяют список в момент ближайшего срока по часам устройства, при необходимости ещё несколько раз. Ручное обновление страниц доступно в любой момент.

### Три практических вопроса

1. **Что защищает историю после удаления переопределений save?** Клиент не передаёт цену или владельца. Сотрудник действует через операции своего ПВ. Admin запрещает изменение закрытых тарифов, старых привязок и состава после первой вещи. БД проверяет уникальность, периоды, ссылки и допустимые состояния. Прямые записи разработчика через ORM требуют понимания этих правил.
2. **Где проходят границы отката?** Бронь и назначение записываются вместе. Возврат включает осмотр, состояние вещи и итог. Платёж с долгом и событием — следующая транзакция. Если она прервана, возврат уже зафиксирован. Это можно показать на тесте test_local_failure_keeps_return_and_rolls_back_partial_payment.
3. **Как повторить показ без ожидания часа?** Для демонстрации границы 60 минут откройте test_expiry_command_releases_item_and_keeps_history и test_expired_reservation_cannot_be_issued. В них время подменено только на время теста. В обычной БД дождитесь срока при работающем локальном сервере. С момента дедлайна выдача уже запрещена, даже если фоновый проход ещё не начался.
