# БЕРИ — руководство для защиты

БЕРИ выдаёт товары напрокат через пункты выдачи. Клиент выбирает товар и ПВ, бронирует экземпляр и приходит за ним. Сотрудник своего ПВ осматривает, выдаёт и принимает экземпляр. Администратор ведёт каталог в Django Admin. После возврата система рассчитывает стоимость и запускает учебную оплату. Если она отклонена, клиент может погасить долг целиком.

Все шесть участников проходят этот маршрут целиком.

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

В Django Admin создайте категорию, товар, действующий тариф и комплектацию. Действующий тариф имеет начало в прошлом и пустой конец. В manage.py shell на учебной БД создайте ПВ и остаток, если их ещё нет:

```python
from apps.catalog.models import Product
from apps.pickup_points.models import PickupPoint, PickupPointWorkingHours
from apps.inventory.services import create_item

product = Product.objects.get(name="Учебная дрель")  # имя из Admin
point = PickupPoint.objects.create(
    name="Учебный ПВ", address="Учебный адрес", latitude="55.75",
    longitude="37.61", status="demo",
)
PickupPointWorkingHours.objects.create(
    pickup_point=point, weekday=1, opens_at="09:00", closes_at="21:00",
)
for code in ("DEMO-01", "DEMO-02"):
    create_item(product=product, pickup_point=point, inventory_code=code, status="available")
```

Для сотрудника создайте Account с account_type=employee и его Employee в этом ПВ через Admin. Список Django permissions для осмотра, замены, выдачи и возврата можно получить в shell:

```python
from apps.rentals.services import INSPECT_PERMISSIONS, REPLACE_PERMISSIONS
from apps.rentals.issuance import ISSUE_PERMISSIONS
from apps.rentals.returns import RETURN_PERMISSIONS

permissions = set(INSPECT_PERMISSIONS + REPLACE_PERMISSIONS + ISSUE_PERMISSIONS + RETURN_PERMISSIONS)
permissions.update(("accounts.view_employee", "rentals.view_rental", "rentals.view_inspection"))
print(sorted(permissions))
```

Клиент регистрируется с отдельным демонстрационным номером и добавляет основное тестовое средство в «Способах оплаты». Два экземпляра позволяют показать замену после обнаружения проблемы. Для ролей удобно использовать отдельные профили браузера.

## Карта кода

Пути в таблице относятся к backend/apps/ и frontend/src/.

| Где открыть | Что объяснить |
|---|---|
| accounts/auth_api.py, backends.py, managers.py | RegisterView создаёт клиента через create_user. LoginView сверяет пароль через AccountBackend и открывает сессию. MeView читает свежий аккаунт, LogoutView завершает сессию. AuthAPIView проверяет CSRF и переводит исключения в JSON. |
| accounts/access.py, permissions.py, admin.py, admin_access.py, forms.py | Актуальность Account, владелец, Employee и его ПВ. Admin отдельно защищает смену чувствительных полей. |
| catalog/models.py, views.py, serializers.py, admin.py | Каталог и карточка читают Product, характеристики, комплект и действующий тариф. CatalogAdmin защищает записи. Менеджеры и валидаторы ограничивают опасные записи и сохраняют историю. |
| pickup_points/, inventory/ | ПВ, расписание и наличие. create_item создаёт физический экземпляр, set_location меняет ПВ вместе с историей. |
| reservations/services.py, views.py | create_reservation проверяет аккаунт, деньги, ПВ и остаток, назначает экземпляр на 60 минут. cancel_reservation и expire_reservation используют общий путь закрытия. Журнал назначений сохраняется. |
| rentals/services.py, issuance.py, views.py | record_pre_issue пишет осмотр. replace_after_inspection закрывает проблемное назначение, выбирает замену или оформляет отказ. start_rental фиксирует время, тариф и способ оплаты. |
| rentals/returns.py, pricing.py, customer_reads.py | complete_return фиксирует осмотр, итог и состояние экземпляра. calculate_rental_cost использует историческую ставку и фактическое время. customer_rentals читает аренду, платежи и долг согласованно. |
| payments/services.py, adapters.py, privacy.py, views.py | initial_payment вызывает прежний платёжный сервис после коммита. create_payment_attempt резервирует попытку, адаптер запускается вне транзакции, record_payment_result сохраняет результат. manage_payment_method меняет default и отключает безопасное средство, settle_debt платит всю сумму. private_queries подавляет SQL-debug для чувствительных полей. |
| notifications/ | create_notification сохраняет событие по ключу. Клиент читает свои записи, отмечает прочитанными и видит счётчик. |
| main.tsx, App.tsx, shared/api/client.ts | Точка входа React, маршруты и меню. Общий fetch добавляет session cookies и CSRF, нормализует ошибки. |
| features/auth/, catalog/, product/ | Провайдер сессии и формы, поиск, фильтр, карточка с ценой и выбором ПВ. |
| features/reservations/, employee/ | Подтверждение, отмена и срок брони. Осмотр, замена, выдача, возврат сотрудником. |
| features/rentals/, payment-methods/, notifications/ | Состояние аренды, стоимость, долг, средства оплаты и уведомления. Ключ погашения повторяется при неизвестном результате. |

В приложении models.py задаёт поля и ограничения. migrations/ хранит их историю, urls.py содержит маршруты, serializers.py описывает HTTP-поля, tests.py проверяет сценарии. __init__.py обозначает Python-пакет, apps.py регистрирует приложение. package-lock.json фиксирует дерево npm, requirements.txt фиксирует Python-пакеты, tsconfig.json задаёт проверку типов, vite.config.ts задаёт dev-сервер и proxy, playwright.config.ts задаёт браузерный прогон. .gitignore исключает секреты, окружения и сборку.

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

1. GET /api/auth/csrf/ → POST /api/auth/register/ → POST /api/auth/login/. Пароль нужен только для входа. GET /api/auth/me/ показывает актуальную сессию.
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
| Как не выдать просроченную бронь? | Выдача заново сравнивает срок после получения блокировок. Команда истечения освобождает экземпляр. |
| Зачем Decimal? | Стоимость зависит от фактического времени и исторической ставки. Decimal хранит десятичные значения, итог округляется до копеек. |
| Зачем on_commit? | Физический возврат сохранён к моменту запуска оплаты. Ошибка адаптера не отменяет возврат. |
| Как пережить неизвестный результат? | До отправки создаётся pending. Повтор с тем же ключом не отправляет списание заново. Команда восстановления работает при отсутствии записи Payment. |
| Что происходит при отказе оплаты? | Сервис сохраняет failed и открывает один долг. Бронь и выдача проверяют долг. Погашение переводит его в paid. |
| Чем serializer отличается от модели? | Модель задаёт данные и связи, serializer описывает то, что API принимает или показывает. Токен платёжного средства в ответе не нужен. |
| Как работают сессия и CSRF? | Сервер сверяет пароль по хешу и связывает сессию с аккаунтом. CSRF проверяет токен для записи из браузера. |
| Почему чужой ПВ получает отказ? | Django берёт актуального Employee и ПВ из сохранённых записей, фильтрует данные и заново проверяет права в сервисе. |
| Как React получает данные? | useEffect запускает чтение, useState хранит ответ и состояние экрана. Команды выполняются обработчиками кнопок. |
| Что проверяют оставшиеся тесты? | Основные API, реальные записи, конфликтные и конкурентные сценарии, роль, ПВ и финансовую историю. Playwright проверяет интерфейс и формат запросов. |
| Где полная разработка? | В develop и в истории Git. Учебная ветка основана на 0b528c9. Данные для показа хранятся в отдельной локальной базе. |

Общий порядок учёбы: запустите проект, найдите маршруты и модели брони, проследите вызовы от карточки товара до оплаты, прочитайте тесты и выполните успешный и отказной сценарии. Затем выберите любую строку и объясните, какой результат изменится без неё и какой тест это заметит.

## Карта HTTP-маршрутов

Префикс у всех строк — /api/. В таблице id означает тип идентификатора из API. DRF также отвечает на HEAD/OPTIONS, а маршрутизатор категорий поддерживает варианты с суффиксом формата. Эталон для точных полей и ошибок — [API](API.md) и [Auth](auth.md).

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
| POST reservations/{id}/cancel/ | Своя бронь → отмена или состояние после истечения. Клиент. | cancel_reservation |
| GET employee/reservations/ | Брони сотрудника по своему ПВ. | EmployeeReservationListAPIView |
| GET/POST employee/reservations/{id}/inspections/ | Статусы и список осмотров или результат осмотра с номером назначения. Сотрудник ПВ. | PreIssueInspectionView → record_pre_issue |
| POST employee/reservations/{id}/replace/ | Проблемы, причина и вариант замены/отказа → обновлённое назначение или закрытая бронь. Сотрудник ПВ. | InspectionReplacementView → replace_after_inspection |
| POST employee/reservations/{id}/issue/ | expected_assignment_id → созданная или уже существующая аренда. Сотрудник ПВ. | RentalStartView → start_rental |
| GET employee/rentals/, employee/rentals/{id}/ | Список и карточка возврата в ПВ сотрудника. | rentals/views.py, EmployeeRentalListView/DetailView |
| POST employee/rentals/{id}/return/ | Булевы результаты, комментарий и проблемы → завершение, итог, осмотр. Сотрудник ПВ. | RentalReturnView → complete_return |
| GET rentals/, rentals/{id}/ | Своя история, оплаты и долг. Клиент. | CustomerRentalViewSet и customer_rentals |
| GET/POST payment-methods/ | Свои средства или пустой объект → новое учебное средство. Создание только в sandbox. | PaymentMethodViewSet → manage_payment_method |
| POST payment-methods/{id}/default/, payment-methods/{id}/deactivate/ | Пустой объект → изменение собственного средства. Конфликт с обязательством даёт 409. | manage_payment_method |
| GET debts/, debts/{id}/ | Свои долги. Чужая запись даёт 404. | DebtViewSet |
| POST debts/{id}/settle/ | idempotency_key → полное погашение, 202 при pending, без суммы в запросе. | settle_debt → create_payment_attempt |
| GET notifications/, notifications/unread-count/ | Свои уведомления или число непрочитанных. | NotificationViewSet |
| POST notifications/{id}/read/ | Идентификатор своего события → отметка прочтения. | NotificationViewSet, Notification |

## Как читать компактные тесты

В backend/apps/test_support.py общая синтетическая подготовка клиента, сотрудника, ПВ, товара, экземпляра и тарифа. Контекст платежей переключает sandbox-сценарий. Конкурентные тесты используют отдельные соединения и синхронизированный старт. Читайте каждый тест по схеме «данные → операция → результат».

| Группа | Что сначала готовится и чем завершается тест |
|---|---|
| accounts/tests.py | Реальные cookies и CSRF для регистрации/входа/выхода. Отдельно пропущенный CSRF, чужой origin, подделанная роль, отключённый локальный режим, обычный staff и закрытое управление группами. |
| catalog/tests.py | Категория, товар, тариф, комплект, ПВ и остаток. Проверяются поиск и ошибочный фильтр, карточка, расписание, перенос остатка, Admin и SQL-отказ при пересечении тарифов или повторном коде. |
| reservations/tests.py | Запрос брони с UUID и пригодным основным средством. Проверяются повтор/отмена, занятый или пустой ПВ, истечение, свой клиент/ПВ, отсутствие средства и гонка за единственный экземпляр. |
| rentals/tests.py | Бронь, инспектор и два или три экземпляра. Проверяются последовательные замены, отказ от замены, откат осмотра, чужой ПВ и просроченная выдача. Отдельно повреждённый возврат, историческая ставка, фактические часы, параллельный возврат и HTTP-цикл с настоящей сессией. |
| payments/tests.py | Завершённая аренда и sandbox. Проверяются failed и один долг, pending, таймаут, повтор, восстановление после коммита, откат, гонка погашения. Для средств — default, отключение после исполнения обязательства, запрет при активной аренде/долге, чужой владелец, закрытый production и конкурентный default. |
| notifications/tests.py | Созданное событие должно появиться один раз и читаться только владельцем. Отметка прочтения меняет счётчик, повтор события не создаёт строку. |
| frontend/e2e/ | Подменённые HTTP-ответы дают пять небольших сценариев. Каталог и бронь, осмотр/замена/выдача, потерянный ответ возврата, повтор долга с прежним ключом, способы оплаты и уведомления. Действия браузера и отправленные поля видны в самих тестах. |
