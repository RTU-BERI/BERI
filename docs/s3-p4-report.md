# БЕРИ — S3-P4: задолженность и полное погашение

Дата:01.12.2026. Задача BERI-303-C.
Ветка:`feature/s3-p4-debt-settlement`; base develop
`04f3695b4836315a861d319270e1820b27bbc9f6`, merged PR21–25.
Реализация локальная: commit/push/PR/merge не выполнялись.

## Для бизнеса

После окончательного failed платежа за completed Rental создаётся один open Debt
на всю сохранённую final_amount. Повтор отказа сохраняет прежний долг; pending
или неизвестный результат не считаются отказом. Первичная успешная оплата без
долга не создаёт фиктивный долг. Нулевая итоговая сумма не даёт положительную попытку/долг.

Погашение инициирует только активный Customer-владелец. Клиент не задаёт сумму:
используется вся сумма Rental, совпадающая с Debt. При успехе Payment и open→paid
с settled_at фиксируются одной транзакцией. При отказе/неопределённости долг открыт.
Старый failed replay после последующего успеха никогда не открывает paid заново.
Дата первоначального долга и settled_at успешного погашения при повторе неизменны.

Проверка open Debt в существующем start_rental переиспользована без изменений и
дублирования. После paid новая выдача допускается при выполнении остальных
условий. Долг не мешает возврату/закрытию уже активной аренды и не меняет
Account.is_active/status/роль. Возврат, расчёт, Frontend и банк не реализовывались заново.

## Узкая интеграция S3-P3

Сохранены существующие create_payment_attempt(rental_id,idempotency_key), helpers,
модели и прежний sandbox-адаптер. Новый optional owner/debt context используется
только новым settle_debt. Механизм оплаты не продублирован.

Одобренные пользователем изменения внутри services.py:

1. Customer lock общий с issuance, затем Rental(self only), Payment и Debt. Joined
   Reservation/PaymentMethod не блокируются SELECT FOR UPDATE вместе с Rental.
2. Только creator новой pending-строки вызывает adapter. Тот же ключ возвращает
   сохранённую попытку, включая pending, без factory/charge; другой ключ до
   финального результата отклоняется. Ключ глобально уникален по существующей схеме.
3. Адаптер вызывается между короткими собственными atomic-блоками. Затем
   результат и долг фиксируются вместе; сбой фиксации откатывает оба, оставляя
   попытку pending для доверенного восстановления, без нового charge.
4. Добавлен record_payment_result(payment_id, PaymentResult) — доверенная
   внутренняя операция позднего результата. Она не списывает, не опрашивает банк
   и не доступна по HTTP. Сохранённый provider operation ID должен совпасть.
   Тот же terminal result возвращается без изменений; противоречивый результат
   не переписывает терминальное состояние.
5. Чувствительные запросы ключа/записи Payment используют прежний private_queries,
   чтобы не включать provider identifiers/отказ/ключ в Django SQL-debug.

**Контракт caller-autocommit:** вызывающий код не должен оборачивать
create_payment_attempt/settle_debt в свою длительную atomic-транзакцию. Текущий
Debt API это соблюдает; новые TransactionTestCase/in-flight tests проверяют
connection.in_atomic_block=False на adapter. Runtime-guard чужого outer atomic
не добавлялся, старые TestCase/Mock контракты не переписывались. record_payment_result
выполняет только БД-операции и может участвовать в доверенной транзакции.

Неизвестный pending после смерти worker/таймаута не отправляется повторно и
не становится failed по времени. Для него предусмотрен доверенный поздний
результат; реальная проверка подписи/аутентичности webhook, provider polling,
auto-retry/reconciliation/scheduler вне объёма. Клиент не может прислать succeeded.
Деактивация аккаунта во время adapter не должна потерять уже фактический исход:
финальная запись доверенного результата не инициирует новую клиентскую оплату.

## API S3-P6

| Метод | URL | Операция |
|---|---|---|
| GET | /api/debts/ | Свои open/paid долги |
| GET | /api/debts/{uuid}/ | Свой долг и последний payment_status |
| POST | /api/debts/{uuid}/settle/ | Полное погашение, только idempotency_key |

Точный JSON, статусы и повторы — [API](API.md#s3-p4-debts-and-full-settlement-beri-303-c).
Для чужого UUID —404, анонимного/неактивного/не-Customer —403. Staff/superuser
не обходят владение. Session/CSRF и существующие Account helpers сохранены.
Тело amount (даже правильное), status, payment_method_id, provider result и
другие поля отклоняются400. Нет публичного маршрута изменения Payment/Debt/результата.

POST возвращает200 для окончательной попытки (включая failed),202 для pending.
В ответе только whitelisted Debt и Payment без provider IDs, токенов, ключей,
текста отказа или телефона клиента. Payment и Debt после операции перечитываются
одним SQL snapshot: late finalization не даёт stale pending beside paid Debt.
Ошибки409/503 общие и не отражают внутренний текст адаптера.

У paid Debt повтор с новым свободным ключом возвращает имеющийся succeeded
платёж без новой попытки и без занятия ключа; чужой уже использованный ключ
отклоняется. Для historical failed-key replay сохраняется именно история той
попытки, при этом Debt остаётся paid, latest payment_status=succeeded.

Используется только сохранённая Rental.payment_method: перед новым списанием
она должна быть active/confirmed и принадлежать владельцу. Выбор другой карты
и банковская проверка не добавлялись. Конфигурация прежняя: disabled по умолчанию,
test только при DEBUG=True, сценарий определяется сервером, не JSON пользователя.
Начальная попытка после возврата запускается прежним доверенным S3-P3 service;
новый автоматический платёж из сервиса возврата не вставлялся.

Исторические failed записи без Debt не backfill-ятся GET и не менялись в основной
БД. Доверенный повтор обработки терминального Payment может создать недостающий
Debt. Массовый backfill/новая команда в этот пул не включены.

## Фактические проверки

С прямого разрешения пользователя — собственная PostgreSQL17 в tmpfs, отдельные
loopback порт/БД/credentials; основная beri и старые volumes не использовались.
Существующие Python/зависимости переиспользованы, установки/обновления не было.

| Проверка | Результат |
|---|---|
| Django check | PASS,0 issues |
| makemigrations --check --dry-run | PASS,No changes detected |
| Чистое применение текущих миграций | PASS; новых миграций нет |
| migrate --plan после применения | No planned migration operations |
| Полный Backend | **892/892**,93.911с,OK;845 прежних+47 новых,0 errors/failures/skips |
| Целевой набор + прежние tests S3-P3 | **57/57**,15.251с,OK |
| Новые tests отдельно | **47/47**,13.646с,OK |
| Дополнительные concurrency повторы | **8/8 ×3 =24/24**,3.572/3.595/3.825с |
| Сохранность91 прежнего защищённого файла | PASS: модели/миграции/менеджеры/валидаторы/адаптер/выдача/возврат/расчёт/старые tests прежние |

Тесты покрывают: failed/pending/succeeded/unknown, суммы/дубли/повторы/даты,
поздний исход/противоречивый terminal result/rollback, CSRF/чужой долг/подделку
полей/актуальную роль, реальный переход debt gate после успешной оплаты и
возврат уже активной Rental при прежнем долге. SQL-debug privacy также проверена.

Новые races на отдельных PostgreSQL connections: один adapter для одинакового
ключа, повтор pending во время продолжающегося первого charge, второй ключ во
время charge, два failed/final success результата, противоречивые результаты,
поздний успех против нового запроса и погашение против issuance. Event barriers
и ограниченные ожидания доказывают in-flight поведение; потоки join до конца
теста, постоянных фоновых задач нет. Моки используются для управления моментом
adapter reply; основные service/API tests используют настоящий локальный
TestPaymentAdapter без банковской сети. Session-CSRF тест создаёт сессию через
force_login, не выдаётся за отдельную проверку пароля/реального браузера.

Первый целевой55-test run имел1 ошибку ожидания в новом тесте: аргумент helper
status поглотил поле-подделку status вместо отправки его в JSON. Исправлен только
этот тестовый вызов, whitelist не ослаблялся. Затем добавлены проверки snapshot
и SQL-debug, выполнены окончательные57/892/47 и24 повторных concurrency.

Frontend/build/browser E2E, нагрузка и penetration test не выполнялись: Frontend
не менялся, настоящего банка нет. Прежние отчёты о чужих сбоях не являются
результатом этого запуска;892/892 — именно новый фактический успешный прогон,
не заявление об исправлении других пулов.

## Независимые review

С явного разрешения пользователя два отдельных read-only агента проверили код,
источники и raw evidence. Code Reviewer не обнаружил actionable runtime/lock-order/
atomicity/replay дефектов; Security Reviewer не обнаружил новых actionable security
findings. Autocommit caller boundary и неизвестный pending остаются явно записанными
контрактами/ограничениями, не скрытым обещанием provider reconciliation.
Reviewers не меняли файлы, не запускали БД/серверы/suites, результаты сверяли по
логам. Техническое независимое review не равно production или GitHub approval.
Окончательная read-only сверка Code Reviewer: документация PASS, новых замечаний
нет, все70 локальных Markdown-ссылок существуют. Полные suites reviewers не запускали.

## Как проверить

Только на своей изолированной PostgreSQL:

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py test apps.payments.test_debts apps.payments.test_debt_concurrency --noinput
python manage.py test --noinput
```

Для ручной проверки в собственной тестовой БД нужен завершённый Rental с final_amount
и собственной active/confirmed PaymentMethod. Через прежний S3-P3 вызвать
create_payment_attempt(rental_id=...,idempotency_key=...) при DEBUG=True,
PAYMENT_ADAPTER=test,PAYMENT_TEST_SCENARIO=failed — появится open Debt.
Клиентом войти обычной сессией, GET debts и POST settle с CSRF и новым ключом.
При серверном сценарии succeeded будет paid; failed/pending оставляют open.
Изменение сценария на succeeded и повтор pending-ключа **не делает новую оплату**.
Чтобы проверить поздний исход, только доверенный тестовый код вызывает
record_payment_result с PaymentResult и тем же provider operation ID; публичного
клиентского обхода этой границы нет. Другим клиентом UUID должен давать404.

## Передача

Затронуты только payments services/views/serializers/urls/два новых test-файла,
один include config/urls и README/API/Specification/этот отчёт. Схема, модели,
миграции, adapters, issuance/returns/pricing и Frontend прежние.
Specification1.2.12→1.2.13 PATCH, исторические даты/результаты сохранены.

Предлагаемый commit: `feat(payments): add debt tracking and full settlement`.
Предлагаемый PR: **S3-P4: задолженность и полное погашение**, branch→develop.
Staging пуст; commit/push/PR/merge не выполнять без отдельного согласования.
