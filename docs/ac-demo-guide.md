# AC-FINAL — единый запуск и сценарий защиты

Дата: 04.12.2026. Только учебная ветка `academic/rental-contracts` с исправлениями
`feature/ac-final-integration`; main/develop и основная БД не используются.
[Аудит](ac-final-audit.md), [фактические проверки](ac-final-test-report.md).

## Подготовка существующей копии

Проверить `git status --short --branch`, Python3.13, Docker и свободные порты.
Переиспользовать установленный venv и frontend/node_modules; новые окружения нужны
только при первом запуске. Не заменять существующие `.env` шаблоном.
В корне учебной копии при первой установке:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m pip install -r bot/requirements.txt
cd frontend
npm ci
cd ..
```

Локальный backend/.env: сильный DJANGO_SECRET_KEY, DEBUG=True для test adapter,
`DB_NAME=beri_academic`, loopback host, собственные DB_USER/DB_PASSWORD/DB_PORT,
`PAYMENT_ADAPTER=test`, `PAYMENT_TEST_SCENARIO=succeeded`.
Для HTTP demo `DJANGO_COOKIE_SECURE=False`, `BERI_DEMO_REGISTRATION_ENABLED=True`.
`DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1` без testserver/0.0.0.0/wildcard в demo.
Настоящие ключи не присылать в чат и не коммитить.

- `DADATA_API_KEY` — в backend/.env. Нужен для адресов и поиска российских ЮЛ по ИНН.
- `AC_LESSOR_NAME`, `AC_LESSOR_ADDRESS`, `AC_LESSOR_INN` — явно учебный арендодатель;
  сохраняется snapshot. Не выдавать демонстрационные реквизиты за реального контрагента.
- `AC_PRIVATE_DOCUMENT_ROOT` — абсолютная приватная директория **вне** checkout,
  права700; файлы не публиковать через MEDIA/static и не добавлять в Git.
- `AC_BOT_USERNAME` — username настоящего бота без @ только в backend/.env.
- Независимый `AC_BOT_SERVICE_TOKEN` — одинаковый в backend/.env и bot/.env.
- `TELEGRAM_BOT_TOKEN` — только bot/.env, не Backend/Frontend.
- `AC_BACKEND_URL=http://127.0.0.1:8000` для локального бота; по сети только HTTPS.

На этом Mac уже подготовлены собственные конфигурации в worktree `work/beri-ac-final`.
Python переиспользован из `work/beri-ac-foundation/.venv`; повторная установка не нужна.
Секретные manifests и PDF лежат в соседней `work/ac-final`, не в Git.

## Компоненты в отдельных терминалах

Из корня **своей** учебной копии, подставив путь действующего Python:

```bash
# Собственный project/volume/порт. Сначала проверить конфигурацию и свободный порт.
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-ac-final up -d --wait
cd backend
/path/to/venv/bin/python manage.py check
/path/to/venv/bin/python manage.py migrate --plan
# migrate допустим только на проверенной учебной DB, никогда на основной beri.
/path/to/venv/bin/python manage.py migrate
/path/to/venv/bin/python manage.py refresh_exchange_rates
/path/to/venv/bin/python manage.py run_local_demo 127.0.0.1:8000 --noreload
```

В другом терминале из frontend:

```bash
npm run dev -- --host 127.0.0.1
```

Открыть **http://localhost:5173**. Vite проксирует /api на Django8000, cookies/CSRF
сохраняют один origin. Не подменять localhost на чужой IP для auth-demo.
На аудиторском Mac отдельный PG17.11:127.0.0.1:55434, userberi_final,
containerberi-ac-final-db-1, volumeberi-ac-final_academic_postgres_data.
Существующие основные volumes не подключались.

Из корня checkout в отдельных терминалах:

```bash
/path/to/venv/bin/python -m bot
/path/to/venv/bin/python -m bot --scheduler
```

Один long-polling процесс на token. Scheduler не выполняет getUpdates.
Однократная проверка планировщика:

```bash
/path/to/venv/bin/python -m bot --scheduler --once
```

PDF generator запускается отдельно из backend, после успешной оплаты и периодически:

```bash
/path/to/venv/bin/python manage.py generate_contract_documents
# Для demo запустить снова после продления; при постоянной работе — каждую минуту.
# ЦБ обновлять отдельно, например один раз в день:
/path/to/venv/bin/python manage.py refresh_exchange_rates
```

Не выполнять внешние вызовы из финансовой atomic-транзакции, не использовать
самодельный SQL для оплаты/выдачи. Pending разрешать только доверенно с существующей
`resolve_contract_payment --help` и корректным synthetic evidence; команда не списывает
деньги и не является банковским webhook. Не переводить pending в succeeded наугад.

## Демонстрационные данные

Созданы только синтетические клиент, второй клиент, сотрудник одного ПВ, учебный товар
«AC-P6 · Учебная дрель», ставка12.50 RUB/час, комплект «Учебный кейс», два ПВ
(с запасом и без),15экземпляров. Default test method создаётся существующей DEBUG-командой
`create_test_payment_method CUSTOMER_UUID`; это не подтверждение настоящей карты.
Пароли/UUID находятся в приватном manifest у оператора, в документацию/Git не включены.

Демонстрационный положительный цикл использует реальные сервисы/HTTP и test adapter,
а не SQL, имитирующий результат. Негативные временные fixtures в автотестах отделены
от демонстрации: системные часы не меняются. Собственные legacy live DB уже содержат
фикстуры; не запускать их builders повторно и не очищать существующие записи.

## Последовательность защиты

1. Показать отдельную учебную ветку и схему32модели; объяснить связь Contract,
   Reservation, физической Rental, ContractPayment, Extension и PDF snapshots.
2. Зарегистрировать новый синтетический номер, войти, показать session/CSRF и выход.
   Реальная SMS не реализована; не заявлять подтверждение личности.
3. В каталоге найти товар, открыть карточку, выбрать ПВ. Показать отсутствие stock
   в другом ПВ и серверный расчёт 1дня:12.50×24=300RUB, справочные USD/EUR/дату курса.
4. Оформить ФЛ с реальными DaData адресными подсказками. Отдельно выбрать ЮЛ по
   публичному ИНН, явно выбрать филиал и подтвердить реквизиты/полномочия.
   DaData не подтверждает полномочия представителя.
5. Создать договор, показать immutable snapshots, booking и awaiting_payment.
   Оплатить test методом; убедиться paid, один payment, два PDF.
6. Скачать договор и учебный документ оплаты. Показать кириллицу, номер/срок/сумму,
   отметку об учебном образце; документы доступны только владельцу.
7. Сотрудник своего ПВ фиксирует положительный осмотр и физическую выдачу;
   создаётся Rental, Contract→active. Заказ другого ПВ сотруднику недоступен.
8. Для **полной** защиты настроить настоящий Telegram. Войти клиентом на сайт,
   выпустить link-token, открыть ссылку, нажать Start. Повтор токена не связывает вновь.
9. Использовать короткий1–2дневный active договор: он сразу в окне10дней.
   Запустить scheduler, получить одно уведомление, запросить quote, явно подтвердить
   в Telegram. Не менять часы, не заменять callback прямым Backend API.
10. После успеха: новый срок = старый конец + исходные сутки, total_paid увеличен
    один раз; повтор callback не списывает снова. Generator создаёт ещё2PDF;
    получить их в Telegram, показать неизменность исходного PDF и историю на сайте.
11. Сотрудник оформляет фактический возврат с осмотром. Договор completed,
    Rental.final_amount=total_paid_amount; исправный item available. Старой оплаты
    после возврата нет, аккаунт не блокируется.
12. Показать безопасный отказ чужому клиенту на договор/PDF, replay ключей,
    pending без нового charge, состояние ручного разбора оплаченного повреждения.

**В AC-FINAL шаги8–10 через настоящий Telegram не выполнены по решению владельца.**
Автоматические бот/HTTP-тесты и отдельный прямой extension API подтверждают программную
интеграцию, но не заменяют эту демонстрацию. До неё нельзя объявлять весь сценарий
полностью принятым. Исторический live P4 сохраняется как отдельный старый результат.

## Остановка без потери данных

Ctrl+C в своих процессах Django/Vite/bot/scheduler. Для этого изолированного проекта:

```bash
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-ac-final stop
```

Не выполнять down -v, flush, reset, очистку БД или удаление private PDF.
Остановка не удаляет пользователей, договоры и документы. Повторный запуск поднимает
тот же собственный volume; не запускать процесс на занятом порту и не останавливать чужой.
