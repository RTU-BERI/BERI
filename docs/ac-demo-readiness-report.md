# AC-DEMO-READINESS — фактическая готовность к защите

Дата: **05.12.2026**. Исходный и текущий HEAD:
`c1b81fb1111554d9467a41153a1b88797eccffc7` — merge PR №35.
Ветка `feature/ac-demo-readiness` от актуальной `origin/academic/rental-contracts`;
непубликуемые изменения остаются в рабочем дереве. Main/develop и чужие ветки не менялись.

## Итог на текущем этапе

**Полную готовность пока не объявляем: новый настоящий live Telegram не выполнен.**
Токен сохранён только в игнорируемом bot/.env. getMe подтвердил BERI_academic_demo_bot;
polling и scheduler работают. Пользователь проверяет Start/confirm/PDF самостоятельно,
результат полного сценария пока не подтверждён. Автоматика, getMe и вызов
Backend extension API не заменяют этот критерий. Даты до/после Telegram-продления,
однократная оплата и доставка PDF будут подтверждены только после реального сценария.

Остальная самостоятельная подготовка реализована и проверяется фактическими прогонами:
единый запуск/остановка, демонстрационные данные, read-only Admin истории, локальные
изображения, безопасность и документация. Windows runtime отдельно не заявляется.

## Реализовано

- Четыре оболочки start/stop для macOS/Linux и PowerShell, общий stdlib supervisor.
- Переиспользование существующего venv/node_modules/.env/project/volume/PDF.
- Проверка loopback, PG17, фактической DB/user и Compose/volume/port до миграций.
- Фоновые существующие команды: PDF и expiry раз в60секунд, scheduler бота раз в60,
  обновление ЦБ ежедневно. Нет Celery/Redis/нового финансового механизма.
- Приватный authenticated control socket; сохранённые PID не используются как kill-target.
  Завершаются только собственные Popen; `stop-incomplete` не выдаётся за успех.
- Общий kernel-lock в настоящем bot entrypoint покрывает и прямой `python -m bot`.
  Bot/scheduler и Frontend не наследуют DB/Django/DaData секреты.
- Идемпотентный `seed_demo`: короткие catalog-транзакции, session advisory lock,
  стабильные ключи, safe collision refusal, без password reset и большой финансовой atomic.
- Финансовые и физические состояния создаются существующими сервисами. Нет прямых
  SQL-вставок фиктивных оплат/договоров/Telegram связей и обхода ORM guards.
- 23 новых read-only Admin просмотра истории для активного staff-superuser; обычный
  staff, подделанный POST/actions/add/change/delete не получают права записи.
  Прежний Account/Employee/Groups/catalog Admin сохранён.
- 30 оригинальных локальных SVG CC0. Это иллюстрации, **не фотографии** реальных
  экземпляров; они соответствуют товарам и не требуют внешней загрузки.

## Данные и сохранность

Существующая учебная PostgreSQL17.11:127.0.0.1:55434, DB`beri_academic`, user`beri_final`,
project`beri-ac-final`, container`beri-ac-final-db-1`, volume
`beri-ac-final_academic_postgres_data`. Основная `beri`/старые volumes не затрагивались.

До наполнения создан защищённый pg_dump и SHA-снимок старых строк. Сразу после первого
seed все **345 прежних записей** сохранены с теми же значениями; ничего не удалено
и не сброшено. Последующие обычные входы, обновление P5 cache и обработка TTL могут
закономерно менять свои текущие записи; это не имитация истории и не восстановление
прошедших состояний. Initial migrations и канонические модели не переписывались.

Первый seed добавил следующий набор; целевые количества не ограничивают общий объём БД:

| Объект demo-набора | Фактически |
|---|---:|
| categories | 6 |
| products | 30 |
| images | 30 |
| items | 100 |
| points | 5 |
| customers | 10 |
| employees | 10 |
| administrators | 1 |
| contracts | 26 |
| rentals_completed | 10 |
| payments | 29 |
| extensions | 7 |
| documents | 50 |

Первое распределение договоров: **3 awaiting_payment /1 payment_pending /3 paid /
7 active /10 completed /2 cancelled**. Временные статусы меняются естественно; текущую
картину выводит `seed_demo --check`. Общая БД также содержит прежние записи AC-FINAL,
поэтому выбранные26сценариев нельзя выдавать за все договоры/платежи системы.

Повторный seed на той же наполненной БД: `created={}`, `created_db_counts={}`,
все целевые количества совпали; генератор вернул `created=0 existing=58 busy=0 errors=0`
(50новых и8прежних PDF). Пароли, платежи, длительности и SHA документов не сбрасывались.

Тарифы различаются по типу товара. Для ноутбука создана новая текущая версия +10%,
старая закрыта обычным save по правилам неизменяемости. Стоимость уже созданного
договора остаётся прежней. Комплектации подготовлены до первых осмотров.
Экземпляры имеют разные реальные состояния и открытые периоды размещения; созданы
сценарии наличия в нескольких ПВ, последнего свободного и полностью unavailable товара.

Последняя проверка перезапуска: 41 таблица, 1285 строк; бизнес-записи не изменились.
Штатно обновилась только exchange_rate, количество строк в ней прежнее.
Все 58 PDF прошли проверку SHA, структуры и извлечения текста, все четыре типа представлены.
Повторный запуск без дублей, stop, повторный stop и restart прошли.

На этом Mac системный Python не проходит HTTPS Telegram. Проверенный запуск из корня
worktree: `../beri-ac-foundation/.venv/bin/python scripts/demo/runtime.py start --no-browser`.
TLS-проверка сохранена. Остановка: `./stop_demo.sh`. Windows runtime не проверялся.

## Основные аккаунты и сценарии

Приватный файл учётных данных, вне checkout, без публикации паролей:

`/Users/timur/Documents/Codex/2026-10-19/codex-backend-backend-django-docker-https/work/ac-final/demo-private/credentials.json`

- `customer-1`: основная история и договоры `await-pay`, `await-cancel`, `await-failed`,
  `paid-ready`, `paid-attention`, `paid-replacement`, активные/продлённые/завершённые/отменённые.
- `employee-1`: тот же учебный ПВ «Центр», необходимые физические permissions, без staff/admin.
- `administrator`: отдельный активный superuser со staff для Django Admin.
- `customer-2` и `employee-3`: разграничение владельцев и другого ПВ; остальные аккаунты
  обеспечивают дополнительную историю. Pending-сценарии вынесены из основного показа.

Телефоны вымышленные; доверенное `phone_verified_at` demo-набора — подготовленная
учебная фикстура, **не результат настоящей SMS**. Существующие пользовательские
пароли не менялись. Если приватный файл утрачен, команда не сбрасывает пароль молча.

`telegram-live` и `telegram-reserve` — разные active аренды основного клиента на1и2суток.
Пока они не продлевались/не возвращались в автоматике основной demo-БД. Read-only
browser test проверяет готовность резерва, но не расходует его.

Scheduler законно уведомляет все подходящие договоры аккаунта. Если резерв уже получил
sent для текущего срока, явный `--refresh-scenarios` готовит новую резервную генерацию
обычными create/pay/inspect/issue, сохраняя старые Rental/Payment/PDF/Notification.
Для подготовки свежего резерва polling/scheduler должны быть остановлены; после подготовки
оставить компоненты остановленными до защиты. Старый notice не сбрасывается, даты и
системные часы не меняются. Нужен свободный экземпляр; старую active аренду нельзя
автоматически освободить. Фактическое создание нового резерва после Telegram пока не выполнялось.

## Фактические проверки

| Проверка | Результат / граница |
|---|---|
| Новый полный Backend | **1186/1186 PASS**,356.843s, `backend-verified.log` |
| Seed target |Последний seed + Admin: **24/24 PASS**,117.802s, `quick-backend.log` |
| Admin target |33/33 PASS7.385s:10новых +23прежних schema tests |
| Launcher + bot |**47/47 PASS**,0.649s: runtime22 + private paths8 + bot17, `quick-scripts.log` |
| Полный Frontend на свежей disposable PG |**211 PASS /17 SKIP**,2.1min;228discovered, `isolated-full-browser.log` |
| Опциональные17 отдельно |5employee +7return +3rentals +2contract/reservation, всеPASS в отдельных текущих прогонах |
| Разделение mock/live |Один return-тест hybrid: настоящий POST, затем намеренная потеря ответа. API extension не Telegram |
| Новый live demo UI |30изображений действительно загружены;6категорий, кабинет/4PDF/ownership, Admin и чужой ПВ проверены |
| TypeScript / production build |PASS; SVG включены в public assets |
| Django check / drift / migrate plan |0issues, No changes detected, No planned migration operations |
| pip check / npm audit |No broken requirements; npm0vulnerabilities |
| Python advisory metadata |34distributions checked через officialPyPI; affected=[]/unverified=[] |
| Новый реальный P5 |DaData:10адресов+10ЮЛ; ЦБ дата05.12.2026, stale=False, USD/EUR эквиваленты |
| Mac start/stop lifecycle |Первый--seed, duplicate безновыхPID, stop/repeat, занятыйпорт, холодныйstart/stop, restart —PASS |
| Windows |Оболочки/код оценены статически. Windows runtime/ACL/CTRL_BREAK не выдаются за выполненный запуск |
| Telegram live |getMe/polling/scheduler PASS; пользовательский Start/confirm/PDF **NOT VERIFIED** |

Backend-тесты работали только в disposable `test_beri_academic` на своём PG17.
Финансовые browser-регрессии запускались в новых отдельных test DB того же кластера,
без использования teacher reserve и без удаления основной наполненной demo-БД.
Для optional live builders сохранены их проверки префикса/пустоты/изоляции. Отдельный
contract profile явно проверяет отсутствие Telegram-конфигурации; он не является
средой нового настоящего бота. Fixtures и их credentials находятся только локально.

Результаты разных запусков не суммировались в один прогон228/228. Общий228suite
сохраняет17conditionalSKIP; все эти17 затем реально выполнены отдельно с нужными fixtures.
Исторические1162/208/14 не используются как результаты новой подготовки.

## Найденные проблемы и исправления при разработке

- Повторный seed обращался к несуществующему Reservation.product_id: исправлено на исходный item.
- Двухдневный срок договора ошибочно маскировал истёкшую60mбронь при refresh: проверка разделена.
- Уточнены collision checks тарифов/платежей, чистый JSON stdout, owner/symlink и свежая PM/account readiness.
- При неуспешном stop нельзя публиковать stopped/снимать lock: добавлен подтверждённый cleanup/stop-incomplete.
- Общая polling-lock перенесена из одного launcher в настоящий bot entrypoint; прямой запуск тоже защищён.
- Убраны backend secrets из окружения bot/frontend, неизвестные HTTP paths редактируются.
- На Mac TIME_WAIT давал ложный «порт занят»: POSIX probe использует REUSEADDR+listen,
  настоящий listener по-прежнему блокирует запуск; Windows использует EXCLUSIVEADDRUSE.
- Новая browser-фикстура входа первоначально отправляла лишние account поля; исправлена
  до phone/password. Условия Backend не ослаблены.
- Mock-фикстура явно задаёт CSRF и Telegram binding, чтобы случайный настоящий cookie
  не влиял на ожидаемый synthetic header. Исходный header assertion сохранён;20повторовPASS.
- Повторные real registration runs закономерно достигли штатного rate limit. Финальный
  suite выполнялся на свежем изолированном сервере/DB, лимиты не отключались и cache
  основной среды вручную не очищался.
- Первые проверки lifecycle имели неверные предположения о владении уже остановленной
  PostgreSQL и TIME_WAIT в тестовом socket. Harness исправлен, полный цикл повторён.

Старые тестовые имена/ID сохранены. Единственное прежнее schema assertion о полном
отсутствии academic Admin заменено на проверку защищённого read-only Admin;
SQL/FK/PROTECT assertions остались.

## Code Review и Security Review

Отдельные read-only reviewers проверили seed/business contracts и launcher/bot/security,
после исправлений повторили просмотр. Они не меняли Git/БД в review и не выдавали
просмотр родительских логов за свои запуски. Подтверждённых незакрытых BLOCKER/MAJOR
в проверенном Mac-поведении не найдено. Схема, snapshots, financial guards, permissions
и существующие валидаторы сохранены. Windows-проверки имеют отдельную границу доказательств.

## Запуск и демонстрация

- Сайт: http://localhost:5173/catalog
- Admin: http://localhost:8000/admin/
- Бот: https://t.me/BERI_academic_demo_bot
- Обычный запуск: `./start_demo.sh`
- Запуск с безопасным наполнением: `./start_demo.sh --seed`
- Статус: `./start_demo.sh --status`
- Остановка: `./stop_demo.sh`

Полный сценарий преподавателю — [ac-demo-guide.md](ac-demo-guide.md).
[Матрица](ac-demo-coverage.md) содержит все30задач и16решений с ролью/объектом/
интерфейсом/предусловиями/действиями/ожидаемым результатом/доказательством/статусом.
До реального Telegram сохраняются24PASS/6PARTIAL и14PASS/2PARTIAL, не30/30 и16/16.

## Git и передача

Specification повышена **1.3.5 →1.4.0 MINOR**: добавлены самостоятельные обратно
совместимые возможности запуска/наполнения и просмотра, без изменения публичных REST API.
Поэтому API.md не меняется ради формального обновления даты. Main/develop не затронуты.

Предлагаемый commit: `feat(academic): prepare demo environment and readiness checks`.
Предлагаемый PR: **AC-DEMO-READINESS: единый запуск и подготовка учебной аренды к защите**.
Base`academic/rental-contracts`, compare`feature/ac-demo-readiness`.
Описание: единый owned launch/stop, безопасный seed,30локальныхизображений,readonlyAdmin,
новые тесты и документация1.4.0. Фактический liveTelegram указывается только послеего
выполнения. Commit/push/PR/merge не выполнялись; необходимо отдельное согласование.

Изменённые файлы (75):

- `.gitignore`
- `README.md`
- `backend/.env.example`
- `backend/apps/contract_payments/admin.py`
- `backend/apps/contracts/admin.py`
- `backend/apps/contracts/demo_data.py`
- `backend/apps/contracts/demo_seed.py`
- `backend/apps/contracts/management/__init__.py`
- `backend/apps/contracts/management/commands/__init__.py`
- `backend/apps/contracts/management/commands/seed_demo.py`
- `backend/apps/contracts/test_demo_admin.py`
- `backend/apps/contracts/test_demo_seed.py`
- `backend/apps/contracts/tests.py`
- `backend/apps/demo_admin.py`
- `backend/apps/demo_private.py`
- `backend/apps/documents/admin.py`
- `backend/apps/integrations/admin.py`
- `backend/apps/inventory/admin.py`
- `backend/apps/payments/admin.py`
- `backend/apps/pickup_points/admin.py`
- `backend/apps/rentals/admin.py`
- `backend/apps/reservations/admin.py`
- `backend/apps/telegram_integration/admin.py`
- `backend/config/settings.py`
- `bot/README.md`
- `bot/__main__.py`
- `bot/polling_lock.py`
- `bot/test_bot.py`
- `docs/Specification.md`
- `docs/ac-demo-coverage.md`
- `docs/ac-demo-guide.md`
- `docs/ac-demo-readiness-report.md`
- `docs/ac-final-audit.md`
- `docs/ac-final-test-report.md`
- `docs/academic-setup.md`
- `frontend/e2e/demo-readiness-live.spec.ts`
- `frontend/e2e/reservations-fixtures.ts`
- `frontend/public/demo-products/README.md`
- `frontend/public/demo-products/action-camera.svg`
- `frontend/public/demo-products/backpack.svg`
- `frontend/public/demo-products/bicycle.svg`
- `frontend/public/demo-products/camera.svg`
- `frontend/public/demo-products/camping-furniture.svg`
- `frontend/public/demo-products/camping-stove.svg`
- `frontend/public/demo-products/coffee-machine.svg`
- `frontend/public/demo-products/console.svg`
- `frontend/public/demo-products/drill.svg`
- `frontend/public/demo-products/jigsaw.svg`
- `frontend/public/demo-products/laptop.svg`
- `frontend/public/demo-products/laser-level.svg`
- `frontend/public/demo-products/lens.svg`
- `frontend/public/demo-products/monitor.svg`
- `frontend/public/demo-products/pressure-washer.svg`
- `frontend/public/demo-products/projector.svg`
- `frontend/public/demo-products/robot-vacuum.svg`
- `frontend/public/demo-products/rotary-hammer.svg`
- `frontend/public/demo-products/scooter.svg`
- `frontend/public/demo-products/screwdriver.svg`
- `frontend/public/demo-products/skis.svg`
- `frontend/public/demo-products/sleeping-bag.svg`
- `frontend/public/demo-products/snowboard.svg`
- `frontend/public/demo-products/sports-kit.svg`
- `frontend/public/demo-products/steam-cleaner.svg`
- `frontend/public/demo-products/tablet.svg`
- `frontend/public/demo-products/tent.svg`
- `frontend/public/demo-products/tripod.svg`
- `frontend/public/demo-products/vacuum.svg`
- `frontend/public/demo-products/video-camera.svg`
- `scripts/demo/runtime.py`
- `scripts/demo/test_private_paths.py`
- `scripts/demo/test_runtime.py`
- `start_demo.ps1`
- `start_demo.sh`
- `stop_demo.ps1`
- `stop_demo.sh`
