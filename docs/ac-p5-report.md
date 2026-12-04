# AC-P5 — DaData и курсы ЦБ РФ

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

AC-P5 live DaData был подтверждён при публикации PR №29. В AC-FINAL выполнены новые реальные запросы адресов и ЮЛ, а также обновление USD/EUR ЦБ. Старую оговорку об отсутствии live ниже сохраняем как историческую.

Дата: **02.12.2026**, Europe/Moscow. Статус: **реализовано и подготовлено для review;
live DaData остаётся неподтверждённой без API key**. Это не merge/окончательная
приёмка всех учебных пулов. Commit/staging/push/PR/merge не выполнялись.

## 1. База и объём

Репозиторий RTU-BERI/BERI. Рабочая ветка **feature/ac-integrations**, отдельный worktree
`/Users/timur/Documents/Codex/2026-10-19/codex-backend-backend-django-docker-https/work/beri-ac-integrations`.
База и HEAD до commit: **5bbd6edf888d6e2f16830de19766b6835fb31c18** — merge PR28
AC-FOUNDATION в origin/academic/rental-contracts. Fetch до и после реализации
подтвердил ту же учебную базу. Feature создана непосредственно от неё.
Основные main/develop и исходные ветки коллег не переключались/не менялись.

Прочитаны задание AC-P5, утверждённый академический контракт/план1.1, Specification,
API/README/setup/foundation report, модели/guards/factories/settings/urls/fixtures.
Изменения ограничены P5 и необходимой документацией/settings. Отдельно пользователь
разрешил удалить ровно один organizations route из проверки отсутствующих будущих API
в contracts/tests.py::test_new_routes_unavailable. Имя теста и остальные проверки сохранены.

## 2. Результат по задачам

| Задача | Реализовано | Подтверждение |
|---|---|---|
| AC-501 | Stdlib HTTPS DaData client, fixed endpoints,5s socket timeout,1MiB cap, no redirects/retry, safe errors, combined account budget | HTTP/client/auth/rate/privacy tests; live DaData без ключа не заявляется |
| AC-502 |10цифр ИНН ЮЛ, варианты филиалов, validation, unique upsert, immutable independent snapshot service | Real PostgreSQL duplicate/concurrent/stale-write tests, DTO/404 tests |
| AC-503 | query3–200, максимум10 адресов, normalized value/nullable FIAS, Django signing900s, offline verify | Tamper/expiry/salt/payload/Unicode/size tests |
| AC-504 | Официальный XML ЦБ, date/nominal/Decimal, запрет DTD/entities, atomic pair, management command | Parser/rollback/PG concurrency и **live ЦБ PASS** |
| AC-505 | Session customer GET, Decimal HALF_UP, complete same-date cache/fallback/stale, bounded refresh | Formula/amount/cache/API/PG snapshot tests, реальный сохранённый DTO |

Для бизнеса P6 получает проверенные сервером реквизиты/адресные подсказки и
справочный валютный эквивалент. P1 получает независимый сохранённый snapshot и
проверенный подписанный адрес без HTTP внутри своей транзакции. ФИО/телефон
представителя, договоры и деньги P5 не создаёт/не изменяет. Оплата остаётся в RUB.
DaData не удостоверяет личность клиента/полномочия представителя.

## 3. Устройство по файлам

- clients.py — только фиксированные DaData/ЦБ HTTPS URLs, стандартный urllib,
  response cap/timeout, запрет redirects, JSON/XML parsing и safe failures.
- services.py — поиск/нормализация, budget, signing/verify, P1 snapshot, cache,
  refresh orchestration и Decimal DTO. Нет импортов бизнес-кода P1–P4.
- persistence.py — два узких частных writers Organization/ExchangeRate.
- serializers.py — whitelist Organization DTO, без сырого ответа/ключа.
- views.py/urls.py — ровно три GET, SessionAuthentication/IsClient, safe errors,
  no-store, validation query parameters; пользовательский URL не принимается.
- errors.py — IntegrationError с code/detail/status; provider text не передаётся.
- privacy.py — переиспользование существующего generic private_queries из
  payments.privacy без импорта платёжного workflow; локальная redaction query logs.
- management/commands/refresh_exchange_rates.py — явное обновление ЦБ.
- test_integrations.py/test_concurrency.py —62 новых проверки поверх6 прежних
  schema tests integrations; реальные SQL/locks, провайдеры в automated tests mocked.
- settings.py — только ограниченный django.server access-log filter для P5.
- README/API/Specification/setup/report и4 новых синтетических P5 fixtures/docs.

## 4. PostgreSQL и конкуренция

Использованы исходные Organization/ExchangeRate, модели/миграции/общий
AcademicRecord/HistoryManager не изменялись. Новых зависимостей и миграций нет.

После полного разбора provider response private writers вызывают full_clean
без preflight unique/constraint queries (конфликты upsert допустимы), затем
parameterized SQL ON CONFLICT под исходными DB CHECK/UNIQUE. Имена таблиц/полей
фиксированы кодом, произвольной массовой записи из API нет. Organization batch
валидируется целиком до atomic; updates не меняют UUID и не перезаписывают запись
более старым fetched_at. Порядок branch writes детерминирован (inn,kpp).
Snapshots договоров не трогаются: get_organization_snapshot возвращает новый dict.

Курсы: обе валюты и дата проверяются до записи, один короткий atomic сохраняет
USD/EUR. История иных дат сохраняется. Публичные save/update/bulk/delete/reverse
writers остаются закрыты. Тестовая ошибка второй записи откатывает первую.
GET выбирает последнюю полную пару одной даты **одним SQL statement**, поэтому
читатель не видит промежуточное обновление одной валюты. Реальный concurrent-test
подтвердил old pair до commit и new pair после commit.

Refresh использует nonblocking **session** advisory lock(42612026,5) в autocommit,
не финансовый transaction lock(42612026,1). Он освобождается в finally; network
вне transaction.atomic. Повторный одновременный refresh не делает второй HTTP.
API automatic refresh имеет локальный cache.add cooldown60s; после успешного
refresh перечитывает свежий cache. Ручная management command может явно обновить
его вне cooldown. На нескольких workers cooldown process-local, но один in-flight
ограничен общей PostgreSQL session lock. Это demo-архитектура без Redis/Celery.

## 5. API и внутренние контракты

Точные JSON/examples/errors — [API](API.md#ac-p5-integrations).

| Метод | Путь | Query |
|---|---|---|
| GET | /api/integrations/organizations/ | inn,10 ASCII-цифр |
| GET | /api/integrations/addresses/ | query,3–200 после trim |
| GET | /api/integrations/exchange-rates/ | amount опционален,0…9999999999.99, не float |

Активный customer из актуальной БД, штатная SessionAuthentication. Anonymous,
employee, inactive и stale session role →403, staff/superuser не обходят customer.
Все три ответа private/no-store. Неизвестные и повторённые query params →400.
Новых unsafe операций/CSRF bypass/auth backends нет, GET штатно не требует CSRF.

Organizations: все валидные branch-варианты в {organizations:[…]}, [] при отсутствии;
нет автоматического выбора первого. ИП/чужой INN отфильтровываются. Отсутствующие
обязательные реквизиты не выдумываются: испорченный matching-only ответ →503.
В mixed-valid ответе валидные варианты сохраняются, плохие пропускаются. Один ключ
с противоречивыми provider-вариантами →503. КПП может содержать буквы, max9, пустой
при отсутствии; новый неутверждённый numeric-only CHECK не вводился.

P1:

```python
from apps.integrations.services import get_organization_snapshot, verify_address_token
from apps.integrations.errors import IntegrationError

organization = get_organization_snapshot(organization_id)
# organization_id, inn, kpp, ogrn, name, legal_address, fetched_at(UTC string)
address = verify_address_token(token)
# value, fias_id(canonical UUID string or None)
```

Оба сервиса без HTTP, допустимы внутри atomic P1. Source='dadata' наружного DTO
не подменяет identity; P1 добавляет representative_name/phone и свою authorization.
Invalid UUID/token/expiry/payload →IntegrationError invalid_input400;
несуществующая сохранённая организация →not_found404. Хранить независимый snapshot,
не mutable FK-реквизиты вместо него. P5 не создаёт договор.

Адресный signing salt **beri.academic.address.v1**, TTL900s, только payload
{value,fias_id}. Максимум token32768 обеспечивает round-trip адреса до1000Unicode
символов с JSON escaping; lone surrogates отвергаются. Подпись не шифрует адрес;
не помещать токены в analytics/logs и не считать их подтверждением проживания.

## 6. Ошибки, лимиты и fallback

{code,detail}, только безопасный текст: invalid_input400,permission_denied403,
rate_limited429,upstream_unavailable503. Отсутствующий ключ, upstream401/403/429/5xx,
таймаут, плохой JSON/XML не раскрывают body/headers/ключ/traceback. DatabaseError
на HTTP boundary тоже становится503; writers не притворяются успешными.

DaData:30 реальных попыток/фиксированную UTC-минуту/account, общий budget party/address.
Неудачные upstream attempts учитываются; invalid input/нет ключа —не расходуют.
LocMemCache add/incr атомарны в одном процессе. Между workers лимит не общий,
после restart/eviction сбрасывается, граница минут допускает burst. Это не
production distributed anti-abuse гарантия. Бесконечных retry нет.

Transport: HTTPS с обычной TLS verification,5s **socket IO timeout**,≤1MiB body;
не обещается отдельный hard wall-clock deadline. URLallowlist/redirect-denial
исключают пользовательский SSRF/утечку Authorization на redirect. XML parser
callback отвергает DTD/internal/external entity, включаяUTF16.

Fallback: GET читает БД; cache старше36h по min(fetched_at) может обновиться.
При сбое последняя полная пара одной даты остаётся доступна со stale=true;
при отсутствии пары503. USD одной даты не склеивается с EUR другой. При amount
нет значения →amount_rub/equivalents=null. RUB×nominal/value_rub с локальным Decimal
precision50 и HALF_UP до2знаков. Курсы выводятся с8знаками; никакого hardcoded fallback.

Privacy: DaData writes/readback не записываются Django SQL-debug посредством
прежнего private_queries; сетевые sensitive locals помечены для production error reports.
При DEBUG=True это не гарантия сокрытия неожиданной debug-страницы; ожидаемые
provider/DB ошибки преобразуются в безопасную503. django.server filter
редактирует query strings P5 даже при encoded prefix. Это не настройка reverse
proxy/сторонних HTTP/DB логов: их владелец должен применить такую же политику.

## 7. Фактические проверки02.12.2026

| Проверка | Текущий результат |
|---|---|
| Отдельные integrations | **68/68 PASS**,11.058s (6 прежних+62 новых) |
| Полный Backend, все12приложений | **1016/1016 PASS**,116.725s;954 прежних+62 новых, без skip |
| Django system check | PASS,0issues |
| makemigrations --check --dry-run | PASS,No changes detected |
| migrate --plan | PASS,No planned migration operations |
| PostgreSQL |17.11, собственная beri_academic:55433; тесты в disposable test_beri_academic |
| Реальная конкуренция |6/6 PG tests: upsert/старый ответ/пара/reader atomicity/refresh exclusion/unlock |
| Live ЦБ management command | **PASS**,реальные USD/EUR от02.12.2026 сохранены одной парой |
| Live ЦБ чтение/Decimal DTO | **PASS**,данные читаются из настоящей учебной PostgreSQL |
| Live DaData | **НЕ ВЫПОЛНЕНО**,DADATA_API_KEY пуст; mocked проверки не выдаются за live |
| pip check прежнего окружения | PASS,новых пакетов не добавлено |
| Frontend build/E2E | В P5 не запускались,Frontend/dependencies не менялись |
| git diff --check | PASS |

Реальный DTO ЦБ: USD **83.04150000**,EUR **90.46540000**,nominal1,
rate_date2026-12-02,fetched_at2026-12-02T13:10:15.154818Z.
Для3600.00RUB:USD43.35,EUR39.79,stale=false. Это датированный smoke-result,
не зашитые значения реализации/fixtures. Никаких credentials для ЦБ нет.

Automated tests полностью mocked по HTTP: timeout/status/JSON/bodies, XML bad/DTD/
encoding, branches/inputs/updates/role/rate/keys, signature tamper/TTL/shape/Unicode,
nominal/Decimal/HALF_UP/amount/cache/history/rollback/command, guards/privacy.
Persistence/сессии/constraints/конкуренция проверялись настоящей PostgreSQL.

Первые target58/58 иfull1016/1016 до последних privacy-boundary тестов являются
промежуточными; окончательные результаты выше относятся к финальному коду.
Предыдущие954 и foundationFrontend140/1/16 не используются как новый прогон P5.
Известные foundation UI-flake и2npmhigh не исправлялись в этом Backend-пуле.

## 8. Независимый Code Review/Security Review

Два отдельных read-only агента фактически проверили code/security и concurrency;
не меняли файлы/Git/БД, не запускали собственные HTTP/тесты. Это независимое
статическое чтение, не human approval и не автоматический merge.

Устранены замечания:
- SQL-debug мог сохранять DaData-поля: existing scoped private_queries, тестDEBUG=True.
- Request headers с Token могли остаться в debug locals: sensitive_variables() на
  весь HTTP helper, ожидаемые исключения санитаризуются без raw provider chaining.
- Длинный Unicode адрес мог дать token>8192: cap32768 +1000astral round-trip;
  непарные суррогаты не доходят до JSON renderer.
- Encoded URL prefix мог обходить access-log redaction: classification по decoded
  path и3отрицательных encoded cases; malformed authority не ломает logging filter
и также получает redaction query.

Никакие замечания не исправлялись ослаблением модели/guards/auth/тестовых assertions.
Финальная независимая перепроверка закрыла все замечания каркаса P5; новых
actionable findings нет. Учтены отсутствие live DaData и process-local limits;
полная внешняя интеграция не объявляется принятой без ключа.
Локальные Markdown-ссылки:113 проверены, missing0 (не проверка внешних URL/всех anchors).

## 9. Окружение и сохранность

Переиспользованы AC-FOUNDATION .venv и existing backend/.env (в P5 ignored symlink,
не копия/перезапись), Compose project beri-academic, volume
beri-academic_academic_postgres_data, порт127.0.0.1:55433,DB beri_academic.
Перед тестами проверены current_database/current_user/version. В основной beri,
её контейнер/volume не обращались. Пользовательские данные не удалялись;
единственная runtime запись P5 — реальная пара ЦБ. Другие данные academic сохранены.

Миграций36/моделей31 как в каркасе, ни одна не переписана. Из337 base tracked
файлов329 побайтно неизменны,63 защищённых model/migration/manager/validator/service/
adapter/issuance/return/pricing файлов идентичны. Сохранены IDs во всех60 прежних
test-файлах; изменён только один отдельно разрешённый маршрутный expectation.
Frontend, зависимости, чужие бизнес-пулы не менялись. Staging пуст, ключи/локальные
.env/venv/DB dumps/build/trace в potential commit не попали.

После проверки учебный PostgreSQL остановлен с сохранением volume и реальных курсов.
Новых фоновых задач/планировщиков/внешних программ не оставлено.

## 10. Настройка и ручная проверка

[Пошаговый setup](academic-setup.md#ac-p5): получить API key в своём личном кабинете
DaData, добавить DADATA_API_KEY в существующий локальный backend/.env, не в чат/Git;
перезапустить Django. На этом Mac target файла находится в work/beri-ac-foundation/backend/.env.
Не менять остальные секреты/DB settings, не копировать основной .env.
После этого выполнить live lookup публичного ЮЛ/общего адреса через session API.
Без ключа остальные пулы и ЦБ запускаются; DaData endpoint даёт503.

На своём учебном окружении:

```bash
docker compose -f compose.academic.yaml --env-file backend/.env -p beri-academic up -d --wait
cd backend
python manage.py check
python manage.py refresh_exchange_rates
```

Ежедневный cron-пример описан в setup, автоматически не устанавливался. Проверить
имя БД перед запуском. Same-origin GET-примеры для вошедшего customer и точные
ошибки/JSON — [API](API.md#ac-p5-integrations), P5 fixtures только синтетические.

## 11. Git-передача и ограничения

Specification **1.3.1** (PATCH от фактической1.3.0), история коллег сохранена.
PR только **feature/ac-integrations → academic/rental-contracts**.
Предлагаемый commit: `feat(academic): integrate DaData and CBR exchange rates`.
Commit после согласования, push/PR/merge без отдельного разрешения не выполнять.
Рекомендуемое описание PR: пять задачP5, точные3GET/helper contracts, safe HTTP/
SQL/token/cache/privacy,1016full/68target/liveCBR, отсутствие liveDaData, безschemachange.

Для интеграции P1/P6 готовы код и стабильные контракты. До live-приёмки DaData
нужно настроить ключ и отдельно подтвердить provider response/доступность/квоты;
это явная оставшаяся оговорка. Других новых бизнес-решений P5 не вводит.

## 12. Точный состав для review/staging

Никакой git add не выполнялся. Список включает исходные изменения и новые файлы,
без локальных секретов/окружений/результатов тестов:

```text
README.md
backend/apps/contracts/tests.py
backend/apps/integrations/clients.py
backend/apps/integrations/errors.py
backend/apps/integrations/management/__init__.py
backend/apps/integrations/management/commands/__init__.py
backend/apps/integrations/management/commands/refresh_exchange_rates.py
backend/apps/integrations/persistence.py
backend/apps/integrations/privacy.py
backend/apps/integrations/serializers.py
backend/apps/integrations/services.py
backend/apps/integrations/test_concurrency.py
backend/apps/integrations/test_integrations.py
backend/apps/integrations/urls.py
backend/apps/integrations/views.py
backend/config/settings.py
docs/API.md
docs/Specification.md
docs/ac-p5-report.md
docs/academic-setup.md
fixtures/academic/p5-README.md
fixtures/academic/p5-exchange-rates.json
fixtures/academic/p5-organizations.json
fixtures/academic/p5-upstream-error.json
```

Всего24 файлов: 8 изменённых tracked и16 новых untracked.
