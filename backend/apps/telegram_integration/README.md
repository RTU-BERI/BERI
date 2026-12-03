# AC-P4 — Telegram Backend

Версия 1.0, 03.12.2026. Только учебная ветка academic/rental-contracts.
Модуль связывает Telegram с существующим customer, выдаёт ограниченные данные
P1/P2/P3 и ведёт ledger уведомлений. Бот не обращается к PostgreSQL напрямую.
Текущий статус проверок/merge — в docs/ac-p4-report.md, не в исторических отчётах.

## Контракты и модели

Четыре существующие модели/таблицы каркаса сохранены без initial migrations:

| Модель | Назначение и существенные поля |
|---|---|
| TelegramBinding / telegram_binding | account PROTECT, положительные telegram_user_id=chat_id, created_at/revoked_at; partial UNIQUE действующей связи с каждой стороны |
| TelegramLinkToken / telegram_link_token | account PROTECT, уникальный SHA-256 token_hash, created_at/expires_at/used_at/revoked_at; raw token не хранится |
| TelegramAction / telegram_action | binding/contract PROTECT, expected_current_end_at, Decimal amount, уникальный payment_key, TTL, quoted/accepted, used_at |
| RentalNotification / rental_notification | contract/binding PROTECT, deadline_at/type/status, created/attempted/sent times, message ID, безопасный error_code, attempts<=3; UNIQUE(contract,deadline_at,type) |

Исторические ORM save/update/delete/bulk writers закрыты каркасом. Только приватные
сервисы P4 валидируют и записывают собственные записи через base Model.save.
Дополнительные модели/поля/миграции не вводятся, финансовые модели не изменяются.
Все даты aware UTC; API Z; бот отображает Europe/Moscow UTC+03:00. Суммы — строки
Decimal с двумя знаками и RUB; бот не рассчитывает цену или новый срок.

Mutation P4 первой берёт утверждённый academic_mutation_lock внутри atomic.
Этот же lock используют P1/P2, поэтому claim/token/action сериализованы с учебными
writers. Сетевой charge и Telegram IO выполняются вне этих транзакций/row locks.
P1/P2/P3 не импортируют P4; P4 вызывает опубликованные сервисы поставщиков.

## Привязка

Вошедший customer получает 32 случайных байта в base64url без padding (43 символа).
В БД только SHA-256, TTL 10 минут. Новая выдача отзывает все прежние неиспользованные
токены. Consume под lock проверяет created<=now<expires, single use, account/role,
private identity и обе уникальности. Конфликт не поглощает чужой токен и не делает
перепривязку. Токен нельзя пересылать: владение непросроченной ссылкой позволяет
привязаться к её account, это одноразовый секрет, не удостоверение личности Telegram.

Unlink отзывает действующую связь и неиспользованные токены. Старые actions не
дают доступа через отозванную binding. Каждый последующий пользовательский запрос
повторно разрешает действующую связь/активный customer и ownership.
Уже принятый до unlink запрос может завершиться в P2: граница согласия — commit
status=accepted. Это не отмена/возврат уже принятой финансовой операции. Никакой
долгий P4 lock не держится при charge. После unlink новые API запросы отклоняются.

## Браузерные API для P6

SessionAuthentication, только активный customer, CSRF на POST, private/no-store.
Payload строго {}, произвольный account_id/role запрещены.

| Метод / маршрут | Результат |
|---|---|
| POST /api/telegram/link-token/ | {link:"https://t.me/<AC_BOT_USERNAME>?start=<opaque>",expires_at:"<UTC Z>"} |
| GET /api/telegram/binding/ | {linked:true,telegram_user_id:123,linked_at:"<UTC Z>"} |
| POST /api/telegram/unlink/ | {linked:false,telegram_user_id:null,linked_at:null} |

Без связи binding DTO также linked=false/null/null. Если уже привязан — link-token
409 conflict; необходимо явное unlink. Настройки username нет — 503, не фиктивная
ссылка. Роль employee/anonymous/inactive — 403. Выдача ссылки 5/60 секунд на account.
P6 показывает статус/отвязку и получает ссылку без сохранения/логирования raw token.
Новый React UI в AC-P4 не добавляется.

## Служебные API

Префикс /api/internal/telegram/, только POST JSON. Header Authorization: Bearer
<AC_BOT_SERVICE_TOKEN>. Сравнение constant-time, отсутствие/неверное значение 401.
Секрет минимум 43 ASCII символа, генерировать криптографически; не Telegram bot token.
Auth используется только на этих views и не даёт browser/employee API прав.
Нужен HTTPS; HTTP принимается только от фактического loopback REMOTE_ADDR.
Forwarded заголовки сами по себе не доказывают локальный источник.

Пользовательские payload включают целые telegram_user_id и chat_id из настоящего
private Update; оба положительные и равны. Backend выводит account из binding,
не принимает account_id. Доверенный bot service отвечает за подлинность Update;
владелец украденного service token входит в доверенную границу, поэтому его нельзя
передавать браузеру/другим приложениям. Только worker получает scoped scheduler API.

| Суффикс | Дополнительные поля | Ответ |
|---|---|---|
| link/consume/ | token | {linked:true}; единственное пользовательское исключение без старой binding |
| contracts/ | — | массив безопасных Contract DTO; нет party/lessor snapshots, телефона, адресов и финансовых refs |
| extension-quote/ | contract_id | ExtensionQuote DTO + action_id,expires_at |
| extend/ | action_id | реальный Payment DTO P2, 202 pending / 200 succeeded или failed/replay |
| payments/ | contract_id | массив Payment DTO P2 |
| documents/ | contract_id | DocumentList DTO P3 {documents:[],pending_types:[]} |
| documents/download/ | document_id | проверенный PDF attachment, application/pdf, private/no-store |
| notifications/claim/ | только {limit:20}, 1..100, без пользовательской identity | {notifications:[{id,telegram_user_id,chat_id,contract_id,deadline_at,number,product_name}]} |
| notifications/{uuid}/result/ | только {status,telegram_message_id?,error_code?}, без пользовательской identity | {status} |

Все UUID канонические, даты UTC Z, nullable явно null. Document DTO остаётся P3:
{id,type,number,created_at,payment_id,extension_id,download_url}; storage_path отсутствует.
Бот не следует download_url: скачивает document_id через специализированный POST.
P3 повторно проверяет владельца и SHA, возвращённый stream закрывает FileResponse.

Ошибки {code,detail}, безопасные описания: 400 invalid_input; 401 unauthorized;
403 permission_denied; 404 not_found для чужих/несуществующих объектов;
409 conflict/invalid_state/stale_quote/payment_pending/idempotency_conflict;
429 rate_limited; 503 upstream_unavailable/file_unavailable. Не выдаются provider
errors, token, физические пути, traceback или сведения о чужих аккаунтах.

Лимиты sliding-window через cache + локальный thread lock: consume 10/600s на
telegram_user_id, issue 5/60s на account, пользовательские вызовы 30/60s на binding.
Claim/result не расходуют пользовательский бюджет. Это single-process demo limiter,
не распределённая гарантия для production; база защищает бизнесовые гонки отдельно.

## Продление и потеря ответа

Quote вызывает P2.quote_extension и сохраняет TelegramAction (TTL10m). Callback
ext:<action_uuid.hex> имеет 36 ASCII байт и не содержит суммы/PII. Только явное
подтверждение вызывает extend. Новый quoted action проверяет TTL, binding/owner,
текущие условия P2; accepted фиксируется до вызова P2 в autocommit. Резерв/оплата/
изменение срока/исторический replay полностью принадлежат настоящему P2.

При потере ответа кнопка повторяет ТОТ ЖЕ action/payment_key, даже после TTL
accepted action. Нет нового ключа/повторного charge. Quoted после expiry запрещён.
Pending не считается успехом: бот предлагает read payments. Failed не меняет
период, новую попытку допускает только новый quote и явное подтверждение.
Отправка PDF ошиблась — повторяется получение документов, а не оплата.

## Уведомления и гарантии доставки

Due: active, без requires_attention, активный customer с действующей binding,
0<current_end_at-now<=10*24h. Включены ровно 10 дней и короткий договор. Если
worker пропустил вход в окно — ближайший claim подберёт уведомление внутри окна.
Новая current_end_at после продления — новый event. Старые sent/unknown не удаляются.

Claim повторно читает права/срок/binding и атомарно делает pending/failed→sending,
сохраняет attempted_at и увеличивает attempts. Два worker не получают одну sending
задачу. Повторный claim не сбрасывает sent/unknown. При новой binding неподтверждённая
pending/failed запись может адресоваться текущей binding того же владельца, без
сброса счётчика; подтверждённая sent не переотправляется после перепривязки.

После сетевого вызова бот возвращает sent с положительным message ID либо failed
только для подтверждённого Telegram 400/401/403/404/429 отказа. Safe codes:
bad_request, unauthorized, forbidden, not_found, rate_limited. Failed повторяется
не раньше 60s после attempted_at, максимум три попытки всего. Timeout/network/5xx
→ unknown (network_unknown/server_unknown); непредвиденная ошибка → unexpected_error.
Sending без ответа 5 минут → unknown/send_timeout. Unknown никогда не ретраится
автоматически. Точный повтор текущего terminal result не меняет timestamp/history;
противоречащий terminal результат — 409.

Worker повторяет только acknowledgement максимум один раз с паузой 1s, не сам
sendMessage. При потере обоих ACK задача станет unknown по TTL. Service result
доверен worker; контракт result не содержит attempt ID, поэтому нельзя переигрывать
старые failed ACK после выдачи следующей попытки. Бот ограничивает свои ACK retries
интервалом существенно короче 60s и не хранит очередь старых ACK между циклами.
Это ограничение утверждённого demo-протокола, не exactly-once внешней доставки.
Unlink/смена срока после claim не могут отозвать уже переданное Telegram сообщение;
повторная проверка гарантируется на границе claim, дальнейший финансовый callback
в любом случае заново проверяет binding/owner/актуальные условия.

## Проверки и запуск

Backend в собственной PostgreSQL 17: общие инструкции docs/academic-setup.md.
Чтобы выполнить тесты реального HTTP-клиента, тестовому Python нужны обе группы
зависимостей (production Django не импортирует aiogram):

```bash
python -m pip install -r backend/requirements.txt -r bot/requirements.txt -r backend/apps/documents/requirements-test.txt
cd backend
python manage.py test apps.telegram_integration --noinput
python manage.py check
python manage.py makemigrations --check --dry-run
```

test_services — persisted synthetic histories + настоящие сервисы P2; test_integration
— настоящий HTTP live server, настоящие P1/P2/P3, реальный test adapter и настоящий
PDF. Заменена только Telegram отправка; это не live Telegram. Полный suite и
ошибки/исправления перечислены в docs/ac-p4-report.md. Live требует BotFather token.
Бот, scheduler, инструкция начинающему и live demo: bot/README.md.

## Фактический live-тест 03.12.2026

На отдельной одноразовой PostgreSQL DB с вымышленными реквизитами проверены
настоящие Telegram polling/привязка/уведомление/явное подтверждение/P2 test adapter/
P3 PDF/sendDocument. На2 дня:576 RUB за период,1152 RUB суммарно,1 успешная оплата
продления,1 sent уведомление при двух claim,4 PDF в БД,2 отправлены в Telegram.
Пользователь открыл оба PDF и подтвердил их содержание. Test DB и одноразовая
ссылка удалены, исходные данные сохранены. Автотесты не заменяют эту live-проверку;
полный результат и ограничения см. docs/ac-p4-report.md. Запросы binding скрывают
Telegram ID от Django SQL debug с помощью существующего private_queries.
