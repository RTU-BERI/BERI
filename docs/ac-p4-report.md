# AC-P4 — Telegram-бот, уведомления и продление аренды

## Итоговый статус AC-FINAL — 04.12.2026

PR [28](https://github.com/RTU-BERI/BERI/pull/28)–[34](https://github.com/RTU-BERI/BERI/pull/34)
объединены в `academic/rental-contracts`. Проверенная база итоговой интеграции:
`db352183e654a8428b7c8ef30c5e9f3ca4048696`; исправления — `feature/ac-final-integration`.
Исторические утверждения ниже о подготовке/отсутствии merge описывают время соответствующего пула,
а не текущее состояние. Основные `main`/`develop` не изменялись.

Актуальные доказательства и ограничения: [аудит](ac-final-audit.md),
[проверки](ac-final-test-report.md), [единый запуск и демонстрация](ac-demo-guide.md).
Новый live Telegram по решению владельца не выполнялся: исторический live P4 не заменяет
проверку текущей объединённой системы. Полная итоговая приёмка пока не заявлена.

Отчёт версии 1.1, 03.12.2026. Снимок перед публикацией. Локальные проверки и live
Telegram завершены успешно; пользователь подтвердил содержимое обоих полученных PDF.
Статус не DONE до проверенного merge и обязательной командной приёмки.
Последним сообщением пользователь явно разрешил staging, commit, push, PR и merge
feature/ac-telegram в academic/rental-contracts при выполнении обязательных проверок.
main/develop не изменяются. Финальный статус публикации фиксируется отдельно в outputs/ac-p4.

## 1. До начала работы

Использован существующий клон RTU-BERI/BERI; проверены remote/HEAD/status и fetch.
Чистая feature/ac-documents не переключалась: создан отдельный worktree
work/BERI-ac-p4, ветка feature/ac-telegram от origin/academic/rental-contracts,
base 5dbca65cc0bfeab0ae2534000d0e55ac83dbf3c2 (merge PR31). В истории присутствуют
исходная база 35be058f6991b7d850876e9226eecc531a4ce14e, объединённый AC-FOUNDATION,
P1/P5, P2 fa1acba и P3 squash 6cb2fd4. P1/P2/P3 уже доступны в общей ветке.

В каркасе имелись четыре Telegram-модели/initial migration, пустые services/urls,
пустой bot package, .env.example и зафиксированные aiogram/httpx. Запускаемого бота,
привязки, внутреннего API, уведомлений и продления через Telegram не было.
Изучены пользовательское задание из приложения, утверждённый план 1.1, §4/§8,
README/Specification/API/academic-contracts, реальные сервисы P1/P2/P3, модели,
миграции, тесты, Django settings и конфигурация изолированного окружения.

## 2. Что реализовано

| Задача | Результат | Проверено | Граница готовности |
|---|---|---|---|
| AC-401 | отдельный aiogram polling, русский UI, bounded HTTP client, конфигурация/логирование/закрытие sessions | 14 bot tests, CLI, Python3.13/pip check | настоящие getMe/getUpdates и private UI подтверждены live |
| AC-402 | одноразовая hash-only привязка, browser Session+CSRF API, revoke/unlink, scoped Bearer auth и owner checks | PostgreSQL, гонки consume, негативные API/CSRF/TTL/role/rate checks | P6 UI не изменялся |
| AC-403 | claim/result ledger, окно10дней, separate scheduler60s, retries<=3 и unknown policy | boundary/short/expired/attention, concurrent claim, sent replay, retry60s/TTL5m | настоящее уведомление получено; два claim не создали дубль |
| AC-404 | quote → explicit confirmation, TelegramAction/payment_key, настоящие P1/P2, replay после TTL, pending/failed | реальные оплаты, конкуренция, late success, lost HTTP response | только учебный test adapter, не банковская оплата |
| AC-405 | owner-scoped P3 bridge, PDF attachment/sendDocument, bounded polling и кнопка повторного получения | настоящий HTTP/P3 PDF, чужой доступ/unlink, fake Telegram transport | два sendDocument подтверждены Telegram; PDF открыты пользователем |

Не реализованы чужие пулы: нет новых договоров/платёжной системы/PDF-генератора,
React, DaData/ЦБ или альтернативной авторизации. Финансовые модели/сервисы/бизнес-
правила P1/P2 и код P3 не изменены. Четыре общие модели и initial migration не дублированы.

## 3. Сценарий клиента

Клиент входит на сайт, получает одноразовую Telegram-ссылку и нажимает Start в
личном чате бота. Бот показывает меню договоров, продления, документов и помощи.
Backend выбирает account по действующей binding, клиент не передаёт account_id.
В окне последних десяти суток активного договора worker предлагает продление.
Клиент получает серверные условия и отдельно подтверждает тестовую оплату.
Success показывает подтверждённый срок и отправляет документы этой операции.
Pending предлагает проверку состояния, failed — новое предложение с новым
подтверждением. Ошибка/задержка PDF не повторяет оплату. Unlink на сайте прекращает
новые запросы от старой связи; ранее принятый запрос P2 разрешается штатно.
В группы/каналы договоры, документы и личные сведения не отправляются.

## 4. Архитектура и безопасность

Сайт → существующая Session+CSRF → browser Telegram endpoints. Telegram Update →
aiogram private-only Controller → HTTPS/loopback HTTP + service Bearer → P4 Backend
→ опубликованные owner-scoped P1/P2/P3. Бот не импортирует Django/PostgreSQL/P1/P2/P3
и не открывает private storage; это отдельно проверено AST-проверкой imports.

Link — secrets.token_urlsafe(32), 43 base64url символа, БД только SHA-256, TTL10m,
single use. Новая выдача отзывает прежний unused token. Crypto/unique/row locks и
первый P1 academic advisory lock защищают consume и одновременные writers.
Действующие связи уникальны по account и Telegram ID. Личный chat_id=user_id>0.
Любая повторная привязка — только после явного unlink. Токен ссылки является
одноразовым секретом: его нельзя пересылать постороннему Telegram-пользователю.

Bearer secret сравнивается constant-time, проверяется на каждом internal запросе.
Использование только в специализированных views не даёт browser/employee API прав.
HTTP принят только от фактического loopback REMOTE_ADDR, иначе нужен HTTPS.
Текущий активный customer/binding/owner проверяется сервером. В Contract DTO для
бота отсутствуют party/lessor snapshots, телефоны, адреса и финансовые refs.
Body строго валидируется; arbitrary account_id/role/amount/payment status запрещены.
Rate budgets локальные: issue5/60s, consume10/600s, user30/60s; не production-distributed.

Action хранит server quote/expected_end/amount и UUID payment_key. Callback имеет
вид ext:<action_uuid.hex>, 36 ASCII байт. Commit accepted предшествует P2 в autocommit;
row locks/финансовая транзакция не держатся во время сети/charge. Повтор accepted
после TTL использует тот же key. Accepted до unlink запрос уже принят и может
завершиться; новый запрос после unlink binding validation не проходит.

Ledger UNIQUE(contract,deadline,type), атомарный claim pending/failed→sending;
sent/unknown не сбрасываются. Failed с доказанным Telegram отказом можно retry после
60s, <=3 попытки. Network/timeout/5xx → unknown, stuck sending5m → unknown.
Внешняя exactly-once доставка не обещается. Result ACK повторяется только один раз,
с паузой1s, не сам sendMessage. У контракта result нет attempt ID: старые failed ACK
нельзя переигрывать после следующей claim-попытки. Worker не хранит такую очередь,
ограничивает ACK retries интервалом короче60s. Это ограничение demo-протокола.
После claim нельзя атомарно отозвать уже ушедшее Telegram сообщение при unlink;
финансовый callback в любом случае заново проверяет binding и owner.

P3 сам проверяет owner и SHA, FileResponse закрывает verified stream. HTTP-клиент
не следует публичному download_url/redirect, не использует env proxy, ограничивает
JSON2MiB/PDF16MiB и timeout10s. Raw updates, URL/headers, secrets и traceback не
форматируются в bot log: только явный whitelist безопасных кодов событий.

## 5. Файлы

Пути относительно отдельного checkout AC-P4:

| Файл | Назначение |
|---|---|
| backend/apps/telegram_integration/domain.py | token/link/unlink, private identity, active binding, rate budgets, trusted own-history writers |
| backend/apps/telegram_integration/authentication.py | узкий Bearer principal, constant-time/transport guard |
| backend/apps/telegram_integration/services.py | P1 safe contract DTO, P2 quote/action/extend/payments, P3 list/download |
| backend/apps/telegram_integration/notifications.py | due selection, atomic claim, retries, stale sending, safe result transitions |
| backend/apps/telegram_integration/serializers.py | строгие входные DTO/UUID/int/empty body |
| backend/apps/telegram_integration/views.py | Session/internal API, 403/401 split, safe errors/no-store/stream |
| backend/apps/telegram_integration/urls.py | три browser и девять internal маршрутов |
| backend/apps/telegram_integration/test_services.py | 24 новых PostgreSQL/API/concurrency теста |
| backend/apps/telegram_integration/test_integration.py | 2 настоящих HTTP/P1/P2/P3 теста и инъекция потери ответа |
| backend/apps/telegram_integration/README.md | схема/сервисы/DTO/состояния/права/ограничения и P6 |
| backend/apps/contracts/tests.py | только устаревшие ожидания отсутствия теперь реализованных P4 routes убраны; бизнес-проверки P1 не менялись, роли/CSRF проверены новыми P4 tests |
| bot/__main__.py | фактические polling/scheduler CLI, bounded concurrency, graceful cleanup |
| bot/config.py | local bot .env/env loader, проверка URL/раздельных credentials, secret-free repr |
| bot/backend.py | защищённый HTTP-only client, safe errors, limits, без auto payment retry |
| bot/ui.py | русский private UI, opaque callback, explicit consent, payment statuses и PDF |
| bot/scheduler.py | separate60s worker, Telegram result classification, bounded ACK |
| bot/privacy.py | whitelist log formatter без сырых Updates/errors/keys |
| bot/test_bot.py | 14 handler/client/scheduler/privacy tests без настоящего Telegram |
| bot/requirements.txt | существующие aiogram/httpx + необходимый Windows tzdata |
| bot/.env.example | пустые параметры и пояснения, без реальных секретов |
| bot/README.md | BotFather, запуск, scheduler, demo и границы проверок |
| docs/ac-p4-report.md | данный отчёт |

## 6. API и передача P6

Browser (active customer, Session/CSRF, POST {}):

- POST /api/telegram/link-token/ → {link,expires_at}.
- GET /api/telegram/binding/ → {linked,telegram_user_id,linked_at}; false/null/null без связи.
- POST /api/telegram/unlink/ → false/null/null.

Internal POST prefix /api/internal/telegram/: link/consume/, contracts/,
extension-quote/, extend/, payments/, documents/, documents/download/,
notifications/claim/, notifications/{uuid}/result/. User calls содержат
telegram_user_id/chat_id и нужный contract_id/action_id/document_id/token;
claim/result — только служебные поля. Подробные payload/ответы/ошибки — module README.
Document/Payment/ExtensionQuote DTO переиспользуют реальные P2/P3 serializers.
Форматы UTC Z, RUB decimal string, ошибки {code,detail}, owner scope/404 и 401/403
разделены. P6 должен использовать существующий session fetch/CSRF и не логировать
одноразовую ссылку, показать статус/явную отвязку. React не менялся.

## 7. Фактические проверки

Python3.13.16, Django5.2.18, DRF3.18.3, PostgreSQL17.12. Изолированная БД
beri_academic, свой portable cluster, 127.0.0.1:55440; SQL-проверка имени/user/UTC
дала ('beri_academic','beri_academic','UTC'). Main database БЕРИ не подключалась.

| Команда/проверка | Результат |
|---|---|
| fetch, status/remote/log/ancestry, worktree add -b feature/ac-telegram | чистый отдельный worktree от5dbca65, 35be058 предок, foundation/P1/P2/P3 объединены |
| pip install -r bot/requirements.txt на Python3.13 | aiogram3.34.0/httpx0.29.0/tzdata2026.5 установлены; pip check PASS |
| python -m unittest bot.test_bot -v | финальный 14/14 PASS, 0.122s |
| manage.py test apps.telegram_integration --noinput | 34/34 PASS, 46.033s до дополнительного SQL privacy теста; итоговые 35 P4 tests вошли в полный suite |
| manage.py test apps.telegram_integration.test_integration | настоящий HTTP: 2/2 PASS; затем финальный34 включает потерю ответа после реального commit |
| полный Backend suite всех12 apps по academic-setup | итоговый 1158/1158 PASS, 535.147s, без skip/отключения проверок |
| migrate на изолированной учебной БД | новая уже объединённая миграция P2 применена; на новой test DB все38 успешно; новых миграций P4 нет |
| manage.py check | no issues, 0 silenced |
| makemigrations --check --dry-run | No changes detected |
| migrate --plan | No planned migration operations |
| bot --help, compileall, AST imports | PASS; bot не импортирует Django/PostgreSQL/P1/P2/P3 |
| форматирование16 новых/изменённых P4 Python files | AST до/после проверен: семантика не изменилась; чужие файлы не форматировались |
| git diff --check; shared-docs patch apply --check --whitespace=error-all | PASS |

Итоговый полный suite1158 выполнен после усиления loss-response проверки,
whitelist bot logger, защиты SQL debug от Telegram ID и замены локальных секретов.
В нём35 P4 tests (9 исходных schema,24 сервисных/API и2 HTTP integration).
Дополнительно14 bot unit tests прошли после изменения formatter. После итогового
полного suite изменены только документы и файлы отчётов.

Не скрыты ранние ошибки: первый Backend32 дал1FAIL (anonymous401 вместо403), исправлен
Session/internal split; бот14 сначала дал2FAIL/2ERROR из-за отсутствовавшего tzdata
на Windows, зависимость добавлена; первые2 HTTP tests упали из-за конфликта helper
client() с атрибутом Django TestCase, helper переименован. Повторы выше прошли.
В sandbox Windows asyncio нуждался в loopback-сокетах; процесс остановлен, тесты
запущены с разрешённым доступом, без изменения тестируемой логики. Ранее существующих
неустранённых Backend failures полный suite не выявил. Ожидаемые403/404/409 логи
в отрицательных тестах не являются упавшими тестами.

## 8. Реальная интеграция и mocks

LiveServerTestCase поднимает настоящий loopback HTTP. Использованы настоящие
создание P1, initial test payment P2, осмотр/выдача, Telegram link/action API,
P2 extension, P3 generate_contract_documents и настоящие PDF. 02.12.2026 10:00UTC,
30дней, 5RUB/час, initial3600; 22.12 окно10d → уведомление; confirmed extension
до31.01.2027, total7200 и4 документа. После первого реального extend ответ
намеренно потерян клиентским transport: повтор той же кнопки и после TTL не вызвал
второй charge. PDF получили через закрытый HTTP и fake Telegram sender; чужой
пользователь получил404, после unlink403. После изменения deadline появилось новое
уведомление. Системные часы не менялись, реквизиты/accounts синтетические.

Mocks: Telegram API sendMessage/sendDocument, UI Update carriers, сетевой отказ
на стороне клиента и sleep30s. Это не фальшивый P2 success: бизнес-сервисы и
сохранение PostgreSQL/PDF настоящие, штатный TestPaymentAdapter — учебный.
Настоящая банковская оплата не заявляется.

03.12.2026 выполнен также настоящий интерактивный Telegram roundtrip. GetMe
подтвердил username beri_academic_rental_bot и отсутствие webhook. Отдельная
одноразовая test_beri_academic_p4_live, настоящие HTTP/P1/P2/P3, настоящий polling,
Start/привязка, уведомление, просмотр условий и явное подтверждение пользователем.
Короткий вымышленный договор2 дня,12 RUB/час: initial576 RUB, extension576 RUB,
total1152 RUB; новая дата07.12.2026 10:39:11 UTC (13:39 МСК). На серверном снимке
перед очисткой: ровно1 успешный extension payment, ровно1 sent reminder (worker
вызван дважды),4 готовых PDF. Telegram подтвердил2 sendDocument с ID этих PDF.
Пользователь подтвердил получение, открытие и совпадение сумм/сроков/идентификаторов.
Документы не выдаются за результат реальной банковской оплаты.

Тестовый harness завершился штатно: temporary DB/PDF и файл одноразовой ссылки
удалены, число accounts/contracts исходной beri_academic сохранилось. Поэтому
последующая повторная SQL-проверка именно удалённой live DB невозможна; результаты
зафиксированы ДО её удаления в live-roundtrip-result.json. Ссылка не перевыпускалась:
тест уже завершён. Ни ссылка, ни token, ни Telegram user/chat ID не включены в отчёт.

## 9. Review

Роли Orchestrator → Architect → Backend Developer → Database Architect/Administrator
→ Code Reviewer → Security Engineer → Documentation Engineer выполнены последовательно
одним исполнителем. Независимое командное review не заявляется.
Проверены зависимости, auth/CSRF/owner, model/SQL guards, shared lock order,
atomic accept вне charge, конкурентность, повтор ключа, revoke, unknown/ACK,
ограничения HTTP/PDF, логи и секреты, отсутствие новых финансовых writers.
Исправлены401/403, Windows timezone и тестовый helper, разделена ошибка PDF после
подтверждённой оплаты, усилен logger whitelist и cleanup ошибочного startup; запрос binding_for защищён private_queries от записи Telegram ID в SQL debug, добавлен regression test.
Ограничения in-flight unlink/claim, trusted service boundary, local rate cache
и отсутствие attempt ID в result документированы без обещания exactly-once.

## 10. Настройка, запуск и проверка

Пошаговая инструкция начинающему: bot/README.md, включая официальный @BotFather,
/newbot, username, локальный bot/.env TELEGRAM_BOT_TOKEN, backend/.env AC_BOT_USERNAME,
отдельный общий AC_BOT_SERVICE_TOKEN и AC_BACKEND_URL. Подготовленные локальные .env
игнорируются Git, секрет service одинаков с обеих сторон.
Bot token доступен только боту, не Django/Frontend. Файлы не надо перезаписывать
шаблоном. Значения секретов в этот отчёт/коммит не включены.

Из корня checkout: bot venv + pip install -r bot/requirements.txt; Backend в отдельном
терминале manage.py runserver 127.0.0.1:8000 --noreload. Бот:
python -X utf8 -m bot. Worker: python -X utf8 -m bot --scheduler (либо --once).
Отдельно P3 command generate_contract_documents каждую минуту. Polling — только
один процесс на token, scheduler не выполняет getUpdates. Ctrl+C закрывает sessions.
Для live demo — настоящий учебный аккаунт/договор, initial success+выдача, link,
short contract в окне10d, quote/cancel/confirm/PDF/replay/worker retry; не изменять
часы и не копировать synthetic SQL в рабочую БД. FrontendP6 UI подключается коллегой.

## 11. Документация, ограничения и Git-передача

Собственные bot/README и module README обновлены до1.0. Общая спецификация базы
1.3.3; подготовлен отдельный shared-documentation.patch для Specification1.3.4,
API и корневого README. По условию пользователя требуется согласование интегратора
P1; патч автоматически не применён, сохраняет все записи P2/P1/P5. При более новой
общей версии повысить от неё, не откатывать документацию. Backend env.example уже
содержит нужные параметры, production Backend dependencies не требуют изменений.

По явному запросу пользователя после случайного раскрытия на скриншоте
перевыпущены DJANGO_SECRET_KEY, DB_PASSWORD и AC_BOT_SERVICE_TOKEN. Обновлены
три локальных Backend .env, bot/.env и bootstrap password file; PostgreSQL ALTER
ROLE выполнен без удаления данных. Новый пароль проверен реальным подключением;
service secret синхронен, новый Telegram token сохранён. Старых клиентских сессий
с прежней DB аутентификацией не осталось. Безопасный статус — secret-rotation-status.json.
Ротация и содержимое локальных .env не входят в Git diff.

Оставшиеся действия: согласование общих docs с P1; внешний review/совместная
приёмка P6; публикация и merge только после выполненных условий. Docker Compose не поднимался,
но настоящая PostgreSQL17 использована. Распределённый rate limit и exactly-once
Telegram не являются возможностями demo. Требуется закрытый filesystem ACL .env/PDF,
HTTPS вне loopback и резервное копирование БД/private документов по инструкции P3.

Рабочая ветка feature/ac-telegram. Base и HEAD на момент подготовки отчёта:
5dbca65cc0bfeab0ae2534000d0e55ac83dbf3c2. Полный diff/status/stat, список staging
и сведения о последующем разрешённом коммите будут сохранены в outputs/ac-p4.
Рекомендуемый commit: feat(telegram): implement account linking, rental reminders and contract extensions.
Push разрешён последним сообщением пользователя; команда: git push -u origin feature/ac-telegram.
Будущий PR: «AC-P4 — Telegram-бот, уведомления и продление аренды», base исключительно
academic/rental-contracts, compare feature/ac-telegram. До появления удалённой ветки
PR и merge невозможны; ссылки и итоговый merge SHA не выдумываются. После push
проверяются branch protection/rules, reviews, CI и конфликты; разрешение на merge
не заменяет обязательные проверки. Результат публикации/merge — отдельный JSON/отчёт.
