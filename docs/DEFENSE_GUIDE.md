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
| payments/services.py, adapters.py, privacy.py, views.py | initial_payment вызывает create_payment_attempt после коммита. create_payment_attempt резервирует попытку, адаптер запускается вне транзакции, record_payment_result сохраняет результат. manage_payment_method меняет default и отключает безопасное средство, settle_debt платит всю сумму. private_queries подавляет SQL-debug для чувствительных полей. |
| notifications/ | create_notification сохраняет событие по ключу. Клиент читает свои записи, отмечает прочитанными и видит счётчик. |
| main.tsx, App.tsx, shared/api/client.ts | Точка входа React, маршруты и меню. Общий fetch добавляет session cookies и CSRF, нормализует ошибки. |
| features/auth/, catalog/, product/ | Провайдер сессии и формы, поиск, фильтр, карточка с ценой и выбором ПВ. |
| features/reservations/, employee/ | Подтверждение, отмена и срок брони. Осмотр, замена, выдача, возврат сотрудником. |
| features/rentals/, payment-methods/, notifications/ | Состояние аренды, стоимость, долг, средства оплаты и уведомления. Ключ погашения повторяется при неизвестном результате. |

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
| POST reservations/{id}/cancel/ | Своя бронь → 204 при отмене, 409 при истечении или повторе. Клиент. | cancel_reservation |
| GET employee/reservations/ | Брони сотрудника по своему ПВ. | EmployeeReservationListAPIView |
| GET/POST employee/reservations/{id}/inspections/ | Статусы и список осмотров или результат осмотра с номером назначения. Сотрудник ПВ. | PreIssueInspectionView → record_pre_issue |
| POST employee/reservations/{id}/replace/ | Проблемы, причина и вариант замены/отказа → обновлённое назначение или закрытая бронь. Сотрудник ПВ. | InspectionReplacementView → replace_after_inspection |
| POST employee/reservations/{id}/issue/ | expected_assignment_id → созданная или уже существующая аренда. Сотрудник ПВ. | RentalStartView → start_rental |
| GET employee/rentals/, employee/rentals/{id}/ | Список и карточка возврата в ПВ сотрудника. | rentals/views.py, EmployeeRentalListView/EmployeeRentalDetailView |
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

## Маршрут изучения этапа 2

Сначала разберите дерево сверху вниз. Затем пройдите таблицы ниже по порядку. Откройте рядом код вызова, модель из раздела «База данных» и тест. Для каждого перехода проговорите вход, изменяемые строки, возможный отказ и то, что останется после отката.

```text
compose.yaml                          PostgreSQL, порт и volume
backend/
  .env.example  requirements.txt      параметры и зависимости
  manage.py  config/                  команды, settings, urls, asgi, wsgi
  apps/
    model_writes.py  test_support.py  общие проверки и подготовка тестов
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
| accounts/validators.py, models.py, managers.py | normalize_phone приводит телефон к общей форме, validate_phone и validate_status отклоняют неверное значение. Account проверяет идентичность при сохранении. AccountManager создаёт пользователя с хешем или суперпользователя, ищет по телефону. EmployeeManager связывает подходящий аккаунт сотрудника с ПВ. |
| accounts/auth_api.py, backends.py | CsrfView выдаёт cookie. AuthAPIView проверяет CSRF и формирует ошибки. StrictString, Credentials и Registration разбирают строки, телефон и подтверждение. rate_limit ограничивает обращения. RegisterView создаёт клиента. AccountBackend.authenticate проверяет пароль и активность, get_user читает сессию. public_user исключает секреты. MeView возвращает состояние после LoginView и LogoutView. |
| accounts/access.py, permissions.py | get_active_account и get_employee читают сохранённую роль и ПВ. has_permissions и require_physical_access проверяют назначенные права и место. IsClient и HasDjangoPermissions проверяют запрос. _lookup проверяет путь по связям модели. ClientOwnedQuerysetMixin и EmployeePickupPointQuerysetMixin фильтруют список до поиска объекта. IsClientOwner и CanPerformPhysicalOperation защищают доступ к записи. |
| accounts/forms.py, admin.py, admin_access.py | AccountCreationForm и AccountChangeForm обрабатывают данные аккаунта, EmployeeForm проверяет привязку. AccountAdmin, EmployeeAdmin и TrustedGroupAdmin используют TrustedAdminMixin. get_urls оборачивает запись, _related_account_ids находит затронутые аккаунты. trusted_admin_transaction блокирует их вместе с инициатором в порядке UUID и повторно проверяет права. save_model и save_related охватывают объект и связи с группами. Отдельный путь смены пароля также проверяет доступ. |

### 2. Подготовка товара и остатка

| Где | Что происходит |
|---|---|
| model_writes.py | _save_options разбирает параметры save, _stored_instance находит исходную строку, _full_clean_using запускает проверки на выбранной БД. ValidatedQuerySet закрывает update и массовую запись через reject_write. HistoryQuerySet запрещает также delete, ServiceRecord закрывает прямые save/delete. Внутренний сервис отвечает за валидацию до вызова базового сохранения. |
| model_writes.py, catalog/models.py | validate_times и validate_period проверяют время, period_constraints создаёт CHECK и EXCLUDE. Для одного товара тарифы 10–11 и 11–12 допустимы, поскольку правая граница исключена. CatalogRecord блокирует исходную строку, _reject_omitted_changes выявляет скрытые изменения при update_fields. ProductTariff сохраняет попадание начала старой аренды в период. |
| catalog/admin.py, validators.py | CatalogAdmin обрабатывает запрет удаления и ошибку записи. ProductAdmin и ProductCategoryAdmin ведут карточку и категорию. AttributeDefinitionAdmin и CategoryAttributeAdmin определяют доступные свойства. ProductAttributeValueAdmin с ProductAttributeValueForm принимает одно значение подходящего типа. ProductComponentAdmin и ProductTariffAdmin ограничивают изменение истории. Валидаторы проверяют статус и положительную ставку. |
| catalog/models.py | ProductAttributeValue._parents связывает товар с характеристикой категории. ProductComponent._locked_source блокирует затронутые товары, _check_uninspected исключает изменение состава после осмотра. Так у старого замечания остаётся исходный смысл. |
| inventory/validators.py, models.py, services.py | validate_inventory_code проверяет код. create_item записывает вещь и место. set_location блокирует вещь, _location_state сверяет текущий ПВ с историей. Предыдущий интервал закрывается, _insert_location_history добавляет новый, _write_current_location меняет ПВ. clear_location передаёт пустой ПВ. Любой сбой отменяет всю операцию. |
| catalog, pickup_points, inventory | Публичные views из карты HTTP получают фильтр или id. ProductListSerializer даёт краткие поля, ProductDetailSerializer через вложенные сериализаторы и get_tariff добавляет значения, состав и ставку. PickupPointSerializer включает часы. ProductAvailabilityAPIView группирует доступные экземпляры по ПВ. Проверка при записи обязательна даже после положительного ответа. |

### 3. От брони до возврата

1. `CreateReservationSerializer` разбирает товар, ПВ и UUID. `ReservationViewSet.create` вызывает `create_reservation`. Под блокировкой клиент получает прежний результат для того же запроса. Для новой операции проверяются цель, открытый долг и основное активное подтверждённое средство. `available_items` исключает занятые назначения и активные аренды. Создаются Reservation и ReservationItemAssignment, `_set_item_status` меняет статус, `ReservationSerializer` возвращает ответ.
2. `cancel_reservation` и `expire_reservation` передают причину в `_close_reservation`. Сервис повторно проверяет состояние, время и открытое назначение, освобождает вещь и закрывает интервал. `expire_reservations.Command` ищет кандидатов. `is_reservation_active` учитывает 60 минут при самой выдаче. Для списка сотрудника действует фильтр ПВ.
3. В `rentals/views.py` метод `EmployeeOperation.post` выбирает входной сериализатор, затем вызывает `execute` нужного обработчика. В `serializers.py` StrictInput отклоняет лишние поля. InspectionObservationSerializer принимает флаги, комментарий и список ProblemInputSerializer. InspectionInputSerializer добавляет назначение, ReplacementInputSerializer — решение о замене или отказе, RentalStartInputSerializer требует номер назначения. ReturnInspectionInputSerializer сохраняет типы JSON для строгой проверки двух флагов сервисом. Ответы строят InspectionSerializer с InspectionProblemSerializer, RentalSerializer, RentalReturnSerializer и EmployeeRentalSummarySerializer.
4. В `rentals/services.py` контекст `rental_transaction` обеспечивает откат. `_lock_employee` и `_locked_booking` проверяют исполнителя, ПВ, срок и ожидаемое назначение. `_normalize_observation` и `_validate_missing_components` проверяют флаги, текст, идентификаторы и состав. `_existing_inspection`, `_save_observation` и `_insert_observation` отвечают за повтор и запись осмотра с проблемами.
5. `record_pre_issue` фиксирует предвыдачный осмотр. При проблеме `replace_after_inspection` выводит старую вещь из доступных и завершает назначение. При замене выбирается экземпляр того же товара в том же ПВ, новый осмотр обязателен. Отказ клиента завершает бронь. История прежних назначений остаётся.
6. В `issuance.py` функция `start_rental` проверяет готовность, долг, средство и тариф. Сохраняются время, ставка и платёжное средство. `_replayed_rental` сверяет полномочия и назначение перед возвратом ранее созданной аренды. Пока аренда активна, числового итога нет.
7. В `returns.py` функция `complete_return` через `_validate_active_return` сверяет место и состояние. Новый осмотр, проблемы, результат `returned_item_status` и завершение сохраняются вместе. `_replay` проверяет повтор, `return_result` формирует единый ответ. Повреждённый предмет недоступен. `on_commit` запускает оплату после успешного завершения транзакции.
8. `pricing.py` приводит даты к UTC. `calculate_rental_cost` умножает ставку Decimal на целое число микросекунд и делит на 3 600 000 000. Применяются минимум 1 ₽, HALF_UP до копеек и проверка NUMERIC(12,2). Например, 30 минут по 10,01 ₽ дают 5,005 ₽ и итог 5,01 ₽.

### 4. Деньги, история и уведомления

| Точка входа | Последовательность и результат |
|---|---|
| payments/views.py, serializers.py | PaymentMethodViewSet._write проверяет пустое тело. PaymentMethodSerializer возвращает разрешённые поля. DebtViewSet с latest_payment_status читает свои долги. DebtSettlementSerializer принимает ключ. Ответ содержит данные долга и попытки по DebtSerializer и SettlementPaymentSerializer. |
| payments/services.py | manage_payment_method блокирует клиента, добавляет средство через _new_test_method, меняет основное или отключает допустимое. Открытый долг и незавершённое обязательство ограничивают отключение. lock_default_payment_method проверяет владельца, подтверждение и активность. Команда create_test_payment_method принимает UUID клиента в DEBUG и сохраняет прежний default, если он есть. |
| payments/models.py, privacy.py | FinancialRecord объединяет проверки PaymentMethod, Payment и Debt. private_queries временно ограничивает отладочный вывод SQL на соединении. safe_full_clean сохраняет проверку модели и исключает чувствительные значения из ошибок. В браузере реквизитов нет. |
| initial_payment → create_payment_attempt | Из id аренды получается ключ `rental:<uuid>:initial`. _lock_rental блокирует клиента и аренду. История проверяется под блокировкой, _check_replay отвергает чужую операцию. Только создатель pending после фиксации записи вызывает адаптер. |
| payments/adapters.py → record_payment_result | valid_key проверяет ключ, get_payment_adapter выбирает тестовый режим. TestPaymentAdapter.charge получает UUID, Decimal и ключ, возвращает PaymentResult. Во второй транзакции проверяются статус и внешний идентификатор. _sync_debt связывает результат с полной суммой. Успех завершает расчёт, отказ открывает один долг, pending оставляет исход неизвестным. |
| process_initial_payments.Command, settle_debt | Команда находит завершённые аренды с положительным итогом без Payment. Клиент для погашения передаёт свой долг и собственный ключ. Повтор неизвестной операции использует прежний ключ. Принудительно менять статус в БД опасно. При pending повторного автоматического списания нет. |
| rentals/customer_reads.py | customer_rentals через Subquery и JSONBAgg собирает долг и платежи одним SQL-запросом. CustomerRentalViewSet фильтрует владельца, CustomerRentalSerializer отдаёт историю. При конкурентном погашении у одной аренды платежи и долг читаются из одного снимка БД. |
| notifications/services.py, views.py | create_notification использует пару account и event_key. Источники событий — подтверждение и истечение брони, выдача, возврат, результат оплаты и появление долга. NotificationSerializer ограничивает поля. NotificationViewSet считает непрочитанные и меняет read_at только при первом прочтении. |

### 5. От состояния React до HTTP

Путь начинается в `main.tsx`. В `App.tsx` маршруты выбирают компонент, AuthLayout оформляет вход и регистрацию. При смене пользователя очищаются операции брони и долга. Счётчик перечитывается при фокусе и событии notifications-updated. В CSS отдельных разделов задаются расположение карточек, формы, доступные состояния кнопок и адаптация к ширине.

| Модуль внутри src | Вход, действие и результат |
|---|---|
| shared/api/client.ts, shared/useLoad.ts | api передаёт cookies и JSON, ensureCsrf получает токен для записи. record, uuid, date и fieldErrors разбирают данные и ошибки. useLoad принимает чтение и описание ошибки, возвращает данные, loading, error и refresh. Один активный запрос на экземпляр компонента. При смене объекта нужен новый key. |
| features/auth | AuthProvider и useAuth связывают сессию с интерфейсом. CustomerAccess пропускает клиента к четырём маршрутам. LoginPage.submit читает FormData, выбирает регистрацию или вход, FormFeedback показывает ошибки. Выход закрывает сессию. Права повторно проверяет сервер. |
| catalog, product | CatalogPage.submit и reset меняют поиск и категорию. api.ts читает списки, карточку и наличие. useReferences готовит соответствия id → товар и ПВ. ProductCard открывает ProductPage. ProductContent показывает тариф через formatDecimal, изображение через ProductImage и доступный ПВ. NotFound показывает отсутствие товара. |
| reservations | types.ts описывает ответ и названия состояний. api.ts проверяет поля через parseReservation, clockFrom и clockNow привязывают таймер к серверному времени. CreateReservation и CreationForm подтверждают действие. operations.ts хранит запрос по аккаунту. beginOperation выделяет UUID, sendOperation повторно использует обещание или результат. refreshResult уточняет исход. MyReservationsPage выводит ReservationCard с cancel и ReservationCountdown. |
| employee | EmployeePage выбирает ReservationList и ReservationRoute либо возврат. ReservationIssue.load читает историю. perform передаёт осмотр, замену, отказ или выдачу через api.ts. Там же пути, имена статусов, отображение времени, разбор ошибок и проверка результата. Идентификатор назначения защищает от устаревшего экрана. |
| employee/ReturnInspectionForm.tsx, RentalReturnPage.tsx | addProblem и updateProblem меняют список замечаний, prepare строит предварительный просмотр. RentalList и RentalRoute выбирают аренду. RentalReturn.confirm отправляет осмотр через submitReturn. При обрыве сначала getRentalForReturn, SavedReturn показывает уже принятый результат. |
| rentals | MyRentalsPage получает аренды и долги отдельно. RentalCard и Duration показывают время и ставку, PaymentState выводит результат. types.ts и api.ts задают форму данных и проверяют долг. DebtCard.checkIdentity сверяет клиента, act проверяет состояние либо вызывает settleDebt. operations.ts хранит исход по аккаунту и долгу. При unknown beginDebtOperation повторяет ключ, finishDebtOperation меняет только текущую попытку. |
| payment-methods, notifications | PaymentMethodsPage.change отправляет команду добавления, выбора или отключения. NotificationsPage.read отмечает событие через api.ts и инициирует обновление счётчика. getNotifications и getUnreadCount обслуживают список и меню. |

### 6. Проверка понимания

В `test_support.py` функции api и race готовят запросы и параллельные соединения, Shop создаёт начальные данные, PhysicalFlow проводит выдачу и возврат. В `e2e/customer-fixture.ts` mockCustomer подменяет сессию. Сопоставьте каждую проверку с группами выше. Порядок пунктов внутри строки совпадает с порядком методов в файле.

| tests.py или e2e | Что должно сработать в каждом тесте |
|---|---|
| accounts · 4 | 1. Регистрация, вход, смена CSRF, выход. 2. Пропуск токена, чужой Origin и подделка роли отклонены. 3. Проверки неподтверждённого телефона и локального bind. 4. Одних прав staff мало для управления группами. |
| catalog · 5 | 1. Категория, поиск и ошибочный фильтр. 2. Поля и тариф. 3. Расписание и остаток после переноса. 4. Права и запись через Admin. 5. Пересечение тарифов и повтор кода отклоняет БД. |
| reservations · 6 | 1. Повтор UUID и освобождение при отмене. 2. Вторая бронь и пустой ПВ. 3. Истечение с сохранением истории. 4. Границы клиента и ПВ. 5. Требуется средство оплаты. 6. Два клиента конкурируют за одну вещь. |
| rentals · 11 | 1. Две замены сохраняют историю. 2. Отказ блокирует повреждённую вещь. 3. Плохой ввод откатывает осмотр. 4. Выдача только уполномоченным сотрудником нужного ПВ. 5. Истечение запрещает выдачу. 6. Повреждение и сохранённая ставка. 7. Чужой ПВ не принимает. 8. HTTP до своей истории. 9. Два возврата дают один осмотр и оплату. 10. Цикл с реальной сессией и CSRF. 11. Доли часа в Decimal. |
| payments · 12 | 1. Отказ, долг, запрет служебного ключа, погашение и новая бронь. 2. Гонка погашения. 3. Pending без повторной отправки. 4. Неизвестный исход после фиксации возврата. 5. Восстановление без callback. 6. Откат отменяет callback. 7–8. Неоплаченная аренда и долг защищают средство. 9. Смена default и отключение без токенов. 10. Отказ в приёме реквизитов и подделке владельца. 11. Закрытый режим. 12. Конкурентный выбор default. |
| notifications · 2 | 1. Одно событие брони и прочтение владельцем. 2. Повторное событие не удваивает число строк. |
| e2e · 5 | reservations-create проверяет создание, employee — замену и выдачу, employee-return — пропавший ответ возврата, rentals — повтор ключа, payment-methods — средства и уведомления. |

**Почему нельзя повторять pending через минуту?** Первая попытка могла пройти. Система знает о записи, но ещё не получила окончательного результата. Нужна сверка. Команда восстановления обрабатывает отсутствие попытки.

**Зачем проверять долг при выдаче, если бронь уже есть?** С момента брони могли вернуться другие вещи и появиться задолженность. Решение принимается по свежим записям.

**Что переживёт перезагрузку вкладки?** В БД останутся бронь, назначение, осмотры и платежи. Карты операций в памяти React исчезнут. Сначала перечитайте историю и состояние долга. Повтор запроса с прежним ключом и попытка с новым ключом имеют разный смысл.

**Как доказать, что проверка работала с сервером?** В репозитории Playwright подменяет HTTP. При отдельном показе запустите Django и Vite, выполните цикл в двух профилях и перечитайте состояние после обновления страницы. Сверьте идентификаторы и число оплат в истории.
