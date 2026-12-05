# AC-P4 — Telegram-бот БЕРИ

## Единый запуск и блокировка polling (05.12.2026)

`./start_demo.sh` из корня учебной копии запускает Backend/Web, polling и scheduler,
PDF/expiry/ежедневный FX. `./stop_demo.sh` завершает только собственный запуск.
Прямой `python -m bot` остаётся доступен, но сам держит общий kernel-lock по SHA256
token; второй локальный poller с тем же token отказывает без getUpdates. Scheduler
этот polling-lock не захватывает. Файл lock нельзя удалять вручную для обхода проверки.

Один token не следует запускать одновременно на другом компьютере: локальная kernel-lock
не координирует удалённые узлы. На Mac/Linux используется flock, Windows — msvcrt;
новая Windows runtime-проверка на Mac не заявляется.

Bot/scheduler получают только три bot-настройки, без DB/Django/DaData credentials.
GetMe проверяет username до старта; готовность polling выводится только после захвата
lock и проверки Telegram. Missing token не блокирует Web, но не считается рабочим ботом.
Фактический live результат текущей интеграции — [отчёт](../docs/ac-demo-readiness-report.md).
Ниже сохранена историческая инструкция P4.


Версия 1.0 от 03.12.2026. Python 3.13, aiogram 3.34.0, httpx 0.29.0,
tzdata 2026.5 (в том числе Europe/Moscow на Windows). Эти версии реально установлены
и проверены на Python 3.13.16. ReportLab и Django в процессе бота не нужны.

Бот работает через long polling в отдельном процессе. PostgreSQL, файлы PDF,
платёжный адаптер и Django ORM ему недоступны: только scoped HTTP API Backend.
Получение/возврат в исходном ПВ, оплата только тестовая. Бот не рассчитывает цену,
не изменяет срок, не регистрирует отдельные аккаунты и не списывает без согласия.

## Создание бота: инструкция для первого запуска

1. В Telegram откройте официальный [@BotFather](https://t.me/BotFather).
2. Отправьте `/newbot`, задайте отображаемое имя, например «БЕРИ учебный бот».
3. Задайте свободный username, оканчивающийся на bot. Это имя используется в ссылке.
4. BotFather покажет секретный токен. Скопируйте его **только** в локальный bot/.env
   как TELEGRAM_BOT_TOKEN. Не присылайте токен в чат, GitHub, screenshot или лог.
5. Username без @ задайте как AC_BOT_USERNAME в локальном backend/.env учебной копии.
6. Создайте независимый service token: локально `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
   Одно и то же значение AC_BOT_SERVICE_TOKEN сохраните в bot/.env и backend/.env.
   Он не равен Telegram token и не передаётся Frontend. В подготовленной локальной
   рабочей копии AC-P4 этот общий секрет уже сгенерирован, менять его не требуется.
7. AC_BACKEND_URL в bot/.env укажите равным адресу своего Backend. Для local demo
   http://127.0.0.1:8000; для сетевого доступа только HTTPS.

Если `.env` уже существует, редактируйте только нужные строки, не заменяйте файл
шаблоном. `.env.example` содержит пустые значения и не является секретом.
Токены и .env исключены из Git общим .gitignore. Backend не должен получать
TELEGRAM_BOT_TOKEN — он нужен только процессам бота и scheduler.

## Установка и запуск

Команды выполняются из корня своей **учебной** копии, не основного БЕРИ.
На Windows PowerShell:

```powershell
python -m venv bot/.venv
bot/.venv/Scripts/python -m pip install -r bot/requirements.txt
if (!(Test-Path bot/.env)) { Copy-Item bot/.env.example bot/.env }
```

На Linux/macOS вместо Scripts/python используйте bot/.venv/bin/python.
AC_BACKEND_URL разрешает только HTTP loopback либо HTTPS, запрещает встроенные
username/password, query, fragment и чужой URL path. TLS verification включена,
redirect не отслеживается, proxy из окружения не используется для Backend.

Backend должен быть запущен с собственной учебной `.env`, БД beri_academic и
PostgreSQL 17 на отдельном порту/volume. Стандартная инструкция —
[academic-setup.md](../docs/academic-setup.md). В текущей проверке использован
portable PostgreSQL 17.12 на 127.0.0.1:55440; Docker Compose не поднимался.
Не запускайте второй сервер на занятый порт и не используйте базу основного проекта.

Из отдельного терминала Backend:

```powershell
cd backend
python manage.py check
python manage.py migrate
python manage.py runserver 127.0.0.1:8000 --noreload
```

Из другого терминала, снова из корня checkout:

```powershell
bot/.venv/Scripts/python -X utf8 -m bot
```

Один bot token допускает только один getUpdates/polling процесс. Не запускайте
два polling экземпляра одновременно. Scheduler ниже не выполняет getUpdates и
работает отдельным процессом. Ctrl+C завершает процесс и закрывает HTTP-сессии.
Меню/команды: «Мои договоры» (/contracts), «Продлить аренду», «Мои документы»
(/documents), «Помощь» (/help), /start для привязки/инструкции.
Сообщения и callback обрабатываются только в private chat с user_id=chat_id;
групповые и channel Updates не получают договоров/PDF и не вызывают Backend.

## Привязка

Сначала войдите на сайт существующим customer. P6 использует Session+CSRF API:

- POST /api/telegram/link-token/ с {} выдаёт link/expires_at.
- GET /api/telegram/binding/ выдаёт linked/telegram_user_id/linked_at.
- POST /api/telegram/unlink/ с {} отзывает связь, токены и право использовать старые actions.

Откройте одноразовую ссылку и нажмите Start. Не копируйте ссылку посторонним.
TTL10m, только hash в БД, single use; новый токен отменяет прежний неиспользованный.
Уже связанную пару нельзя автоматически заменить: сначала явная отвязка на сайте.
При отсутствии P6 UI тестировать эти POST можно тем же существующим session API с
CSRF; отдельная публичная Telegram авторизация не добавлялась.

## Уведомления: отдельный worker

Запуск один раз для демонстрации:

```powershell
bot/.venv/Scripts/python -X utf8 -m bot --scheduler --once
```

Постоянный цикл с опросом каждые 60 секунд:

```powershell
bot/.venv/Scripts/python -X utf8 -m bot --scheduler
```

Backend атомарно claim-ит sending задачи в окне 0<остаток<=10*24h для active
контракта, активного customer/binding, без requires_attention. Отправка вне БД.
Подтверждённый sent не дублируется; failed с доказанным отказом можно повторить
не раньше 60s, максимум три попытки. Timeout/network/5xx → unknown, не отправлять
повторно автоматически. Sending без ACK5m → unknown. Повторяется только ACK,
не sendMessage. Exactly-once внешней доставки не гарантируется. Если worker
останавливался, он подбирает события внутри ещё действующего окна при следующем запуске.

Linux supervisor/systemd либо Windows Task Scheduler может поддерживать процесс.
Альтернатива — cron каждую минуту с --scheduler --once. Пересечение claim безопасно,
но один постоянный worker проще. Никакие Celery/Redis/новые серверы не требуются.
Не запускайте бессрочный scheduler каждую минуту вместо --once — это размножает процессы.

## Продление, платежи и PDF

Бот получает quote с Backend и показывает старый срок, исходное число дней,
продолжительность продления, новую дату и стоимость. Callback подтверждения
ext:<32 hex UUID> содержит только opaque action, не account/сумму/токены.
Отказ не вызывает платёж. Все проверки/расчёт/резерв/charge и изменение срока — P2/P1.

- succeeded: показать подтверждённый текущий срок, запросить документы конкретного
  payment_id, отправить соглашение и receipt как sendDocument.
- failed: сообщить об отказе и неизменности срока по операции; новая попытка только
  через новый quote и явное подтверждение.
- pending/потерянный ответ: не считать оплату успехом и не создавать новый ключ;
  проверять payments либо повторить прежний action. Backend хранит payment_key
  даже после истечения TTL уже принятого action.

Все даты показаны Europe/Moscow UTC+03:00; суммы RUB и два знака Decimal.
Договор/receipt initial и все исторические extension PDF доступны в «Мои документы».
Бот скачивает только через закрытый documents/download POST, не публичный URL/path.
При pending_types сразу сообщает «Документы формируются», предлагает кнопку и
делает максимум два повторных чтения с паузами по 30 секунд. Отправляются документы
конкретного подтверждённого платежа. Ошибка PDF не повторяет оплату: кнопка получения
PDF остаётся доступной. Автоматическая exactly-once отправка самих PDF не заявляется;
пользователь может явно запросить готовый документ снова.

Backend timeout10s; JSON<=2MiB, PDF<=16MiB, Content-Type/header/EOF проверяются.
Никакие токены, сырые Updates, HTTP headers/URLs, provider exceptions или traceback
не форматируются в логи бота. Безопасный formatter оставляет только коды событий.
Ошибки доступа/недоступности сообщаются по-русски, без выдуманного результата.

## Автоматизированные проверки и demo

Из корня с отдельным bot venv:

```powershell
bot/.venv/Scripts/python -m unittest bot.test_bot -v
bot/.venv/Scripts/python -m pip check
```

Backend/HTTP integration test Python требует также bot requirements; см.
[telegram_integration/README.md](../backend/apps/telegram_integration/README.md).
В Windows sandbox может требоваться разрешение loopback-сокетов даже unittest
asyncio, не заменяйте проверки SQLite/синхронными fake-success ради обхода среды.

Автоматический реальный HTTP demo: backend manage.py test
apps.telegram_integration.test_integration. Он создаёт только синтетические данные
в disposable test DB и использует настоящие P1/P2/P3/TestPaymentAdapter. 02.12.2026
10:00 UTC, 30 дней, 5 RUB/час, initial3600 RUB; 22.12 вход в окно10d, уведомление,
явное подтверждение → 31.01.2027, total7200 RUB, четыре настоящих PDF. Replay
не списывает снова. Внешняя Telegram отправка в этом тесте заменена адаптером.

Для live demo используйте реально созданный учебный аккаунт и договор через
сервисы/интерфейсы команды: initial success, осмотр/выдача, личная привязка. Для
окна уведомления можно выбрать короткий действующий договор. Не меняйте системные
часы и не копируйте synthetic test SQL в рабочую БД. Проверить меню, quote/cancel,
confirm, pending/failed по серверному test adapter, получение PDF, повтор callback
и повтор scheduler. Настоящий token нужен локально; без него live Telegram не
проверен и это прямо отмечается в отчёте. GetMe/пустой polling сам по себе не доказывает
полный финансовый сценарий. Ключи DaData/Telegram и real payment никогда не выдумываются.

Ссылки на первичные контракты библиотек: [aiogram polling](https://docs.aiogram.dev/en/v3.34.0/dispatcher/long_polling.html),
[aiogram errors](https://docs.aiogram.dev/en/v3.34.0/dispatcher/errors.html),
[Telegram Bot API](https://core.telegram.org/bots/api).

Фактический live roundtrip03.12.2026 успешно выполнен с настоящим Telegram:
привязка, одно уведомление, условия, подтверждение576 RUB, продление2 дня до
07.12.2026 13:39 МСК и два PDF. Пользователь открыл документы и проверил содержание.
На отдельной удаляемой тестовой БД сохранены1 успешный extension payment и4 PDF;
worker вызван дважды без повторного sent. Полный suite:1158 Backend +14 bot tests.
Секреты/ссылка в отчёт не включены. Подробности и границы — docs/ac-p4-report.md.
