# БЕРИ — учебная версия для защиты

Клиент находит товар, бронирует свободный экземпляр в пункте выдачи и получает его после осмотра. Сотрудник оформляет выдачу и возврат в своём ПВ. Приложение рассчитывает итоговую стоимость, выполняет учебную оплату и показывает историю. Администратор ведёт каталог через Django Admin.

Ветка `release/defense-lite` упрощает реализацию из `develop`. Начните с [руководства для защиты](docs/DEFENSE_GUIDE.md), затем откройте [контракты API](docs/API.md) и отчёты [этапа 2](docs/DEFENSE_REFACTOR_REPORT_STAGE2.md) и [этапа 1](docs/DEFENSE_REFACTOR_REPORT.md). Версия описания для защиты — 1.5.0.

## Запуск на отдельной локальной БД

Нужны Python 3.13, Node.js 22.12+, npm и Docker Compose. Из корня репозитория:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

Если локального `backend/.env` ещё нет, скопируйте `backend/.env.example`. В новом файле укажите отдельные `DB_NAME=beri_defense`, `DB_USER=beri_defense`, свободный `DB_PORT=55436`, а также случайные `DJANGO_SECRET_KEY` и `DB_PASSWORD`. Для каждого секрета можно отдельно выполнить `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(40))'`. Не копируйте настройки существующей БД. Для демонстрации по локальному HTTP установите `DJANGO_DEBUG=True`, `DJANGO_COOKIE_SECURE=False`, `BERI_DEMO_REGISTRATION_ENABLED=True`, `PAYMENT_ADAPTER=test`. Оставьте `DB_HOST=127.0.0.1` и локальные `DJANGO_ALLOWED_HOSTS`.

```bash
docker compose --env-file backend/.env -p beri-defense up -d --wait db
cd backend
../.venv/bin/python manage.py migrate
../.venv/bin/python manage.py createsuperuser
../.venv/bin/python manage.py run_local_demo 127.0.0.1:8000 --noreload
```

В `createsuperuser` укажите демонстрационный телефон в международной форме, `account_type=customer` и непустой `status=demo`. Административные права задают `is_staff` и `is_superuser`. Во втором терминале из корня:

```bash
npm --prefix frontend run dev
```

Приложение — [каталог](http://localhost:5173/catalog), [вход](http://localhost:5173/login), [Django Admin](http://localhost:8000/admin/). Для остановки нажмите Ctrl+C в терминалах Django и Vite, затем из корня выполните `docker compose --env-file backend/.env -p beri-defense stop db`. PostgreSQL сохраняет данные в volume проекта `beri-defense`.

## Демонстрация и проверки

- Создайте учебные ПВ, остатки, тариф и сотрудника по [руководству](docs/DEFENSE_GUIDE.md#подготовка-данных). Каталог доступен без входа.
- Зарегистрируйтесь, войдите, создайте учебное средство в «Способах оплаты» и сделайте его основным. Затем оформите бронь, осмотр, выдачу и возврат. Клиент видит оплату в «Моих арендах».
- В локальной конфигурации `PAYMENT_TEST_SCENARIO=failed` демонстрирует долг после возврата. После переключения адаптера на `succeeded` клиент может погасить его целиком. Перезапускайте Django после правки настроек.
- При `PAYMENT_TEST_SCENARIO=pending` результат неизвестен. Проверьте историю. Повторная отправка через команду восстановления исключена. Автоматического завершения такой попытки в демонстрации нет. Для следующего показа используйте другую учебную аренду.
- Проверки Playwright из репозитория используют подменённые ответы. Для проверки связи с БД пройдите [цикл в браузере](docs/DEFENSE_GUIDE.md#api-и-проверка-перед-защитой) с отдельными профилями клиента и сотрудника.
- Из `backend/`: `../.venv/bin/python manage.py expire_reservations` освобождает истёкшие брони, `../.venv/bin/python manage.py process_initial_payments` подхватывает завершённые аренды, для которых платёж ещё не создан.
- Из `backend/`: `../.venv/bin/python manage.py test --noinput` на отдельной локальной PostgreSQL. Из корня: `npm --prefix frontend run build`. Для браузерных проверок при работающем Vite: `npm --prefix frontend run test:e2e`.

Демонстрационная регистрация не подтверждает владение номером по SMS. Оплата синтетическая, банковские реквизиты не вводятся. Методы регистрации и создания тестового средства проверяют локальный режим. Проект предназначен для локальной защиты.
