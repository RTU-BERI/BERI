# AC-P2 — отчёт реализации и готовности к review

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

03.12.2026. Свежий изолированный клон `RTU-BERI/BERI`, без использования других
локальных копий. Рабочая ветка `feature/ac-extensions-payments`, целевая
`academic/rental-contracts`. Изменения не закоммичены и не опубликованы.
Полный технический контракт и демонстрация — [ac-p2.md](ac-p2.md).

## 1. Бизнес-результат

Реализованы первоначальная тестовая предоплата до выдачи и оплачиваемые продления
договора на исходный срок по исходной стоимости. Система сохраняет успешные,
отклонённые и ожидающие попытки, возвращает прежний результат при повторе запроса
и не выполняет повторный charge при неизвестном результате. Срок и оплаченный
итог изменяются через P1 после подтверждённого success. Это учебный sandbox;
реальный банк не подключён. DONE и merge не заявлены.

## 2. Выполнение задач

| ID | Задача | Что реализовано | Подтверждение | Статус |
|---|---|---|---|---|
| AC-201 | Модели | Переиспользованы foundation RentalExtension/ContractPayment; новая точная CHECK длительности, сохранены partial UNIQUE/PROTECT/history guards | P2 schema/consistency tests; чистая и upgrade-схемы прошли | Реализовано и проверено; готово к review без merge |
| AC-202 | Первоначальная оплата | Default/active/confirmed метод, Debt guard, reserve → charge → P1 confirmation/rejection | P2 service/API tests и реальный сценарий P1 прошли | Реализовано и проверено; готово к review без merge |
| AC-203 | Продление | P1 quote, stale guard, pinned метод, несколько последовательных периодов, late success | P2 service tests и реальная выдача/возврат P1 прошли | Реализовано и проверено; готово к review без merge |
| AC-204 | Идемпотентность и восстановление | Creator-only charge вне atomic, replay, pending hold, terminal guard, trusted recovery/CLI | PostgreSQL concurrency и fault-injection tests прошли | Реализовано и проверено; готово к review без merge |
| AC-205 | API и тесты | Пять операций, safe DTO, session/CSRF/owner checks, история и документация | 84/84 P2, 488/488 затронутых тестов; полный suite в §5 | Реализовано и проверено; готово к review без merge |

## 3. Техническая реализация

| Файл/группа | Назначение |
|---|---|
| `backend/apps/contract_payments/models.py` | Сохранён общий каркас; clean и CHECK точной длительности |
| `migrations/0002_exact_extension_duration.py` | Версионируемая CHECK, зависимости от P2 initial и P1 history migration; initial не переписана |
| `services.py` | Пять owner-scoped сервисов, доверенная финализация, валидаторы, проверки связей и synthetic result |
| `serializers.py`, `views.py`, `urls.py` | Строгие входы, пять HTTP операций, DTO, безопасные ошибки и no-store |
| `management/commands/resolve_contract_payment.py` и package-файлы | Ограниченное разрешение существующего pending без charge |
| `test_services.py`, `test_concurrency.py`, `test_api.py`, `test_commands.py`, `test_models.py` | Поведение, rollback/recovery, PostgreSQL races, API/CLI/SQL boundaries |
| `backend/apps/contracts/tests.py` | Только актуализация временных foundation expectations новых маршрутов/миграции |
| `backend/apps/payments/test_financial_models.py` | Ожидаемые 38 миграций вместо 37 и явная проверка наличия P2 0002 |
| `backend/apps/rentals/test_models.py` | Ожидаемые 38 миграций вместо 37; бизнес-тесты и legacy constraints не изменены |
| `README.md`, `docs/API.md`, `docs/Specification.md` | Запуск, публичный контракт и запись версии P2; изменения общих документов для review интегратором |
| `docs/ac-p2.md`, `docs/ac-p2-report.md` | Руководство/контракты и этот отчёт |

Модели и финансовые legacy constraints не дублируются и не меняются. P2 зависит
только от публичной договорной логики P1 и переиспользованных исходных payments
моделей/адаптера. Нет вызовов PDF, Telegram или внешних интеграций.

Оба mutation-этапа получают advisory lock `42612026,1` первым SQL lock, затем
исходные row locks через `lock_contract_for_payment`, затем финансовые строки.
Внешний charge выполняется между двумя commit, без DB locks. Pay/extend
отклоняются внутри внешнего `atomic()` или при выключенном autocommit. Transition
P1 и terminal-факты P2 сохраняются атомарно. Подробности и интерфейсы — в руководстве.

## 4. Пользовательские сценарии

| Сценарий | Сохранённый результат |
|---|---|
| Initial success | Payment succeeded, договор paid, исходный итог оплачен и метод закреплён |
| Initial failed | Payment failed; при живой брони awaiting_payment, после expiry P1 отменяет договор и освобождает исправный экземпляр |
| Initial pending/timeout | Payment pending, договор payment_pending; экземпляр удерживается, выдача и отмена запрещены |
| Extension success | Payment/Extension succeeded; P1 добавляет исходный период от сохранённого старого срока и сумму один раз |
| Extension failed | Оба failed, резерв снят; срок и накопленный итог прежние |
| Extension pending | Оба pending, договор active; срок прежний, новый платёж и возврат блокируются |
| Повтор того же запроса | Сохранённая операция без charge; исторический success доступен и после последующих периодов/возврата |
| Позднее разрешение pending | Доверенный результат применяется к исходной операции, не создавая платёж/продление и не списывая повторно |
| Ошибка БД после adapter success | Финализация полностью откатывается, исходный pending сохраняется; recovery работает по прежнему UUID |

Новый UUID при pending запрещён. После окончательного failed возможна новая
попытка при действующих бизнес-условиях и новом явном подтверждении. История
платежей и продлений позволяет UI/Telegram восстановить состояние после refresh.

## 5. Результаты тестов

Проверки ниже выполнены в этом клоне на отдельной учебной PostgreSQL **17.11**.
Исторические результаты PR #27 не выдаются за результаты этой работы.
Команды test/check/migrate запускались из `backend`, через `../.venv/Scripts/python.exe manage.py`.
Для финальных test runners между Python и manage.py добавлялся `-X faulthandler`.

| Группа | Фактически выполненная команда после указанного префикса | Количество/результат |
|---|---|---|
| P2 | `test apps.contract_payments --noinput` | **84/84 OK**, 58.877 s |
| Затронутые исходные приложения/P1 | `test apps.payments apps.contracts apps.reservations apps.rentals --noinput -v 2` | **488/488 OK**, 111.700 s: payments 192, contracts 42, reservations 71, rentals 183 |
| Полный Backend suite | `test --noinput -v 2` | **1111/1111 OK**, 251.541 s |
| Django checks | `check` | 0 issues |
| Миграционный граф/соответствие моделей | `makemigrations --check --dry-run` | No changes detected |
| Чистая PostgreSQL | `migrate --noinput` в `beri_academic` | Все 38 миграций применены успешно |
| Legacy-схема PR #27 → учебная | Отдельный MigrationExecutor-прогон в `beri_ac_p2_upgrade` | **OK**, 30 → 38 миграций; исходная synthetic ProductCategory сохранена, P2 таблицы и точная CHECK присутствуют |
| Зависимости | `../.venv/Scripts/python.exe -m pip check` | OK, конфликтов зависимостей нет |
| Реальная конфигурация транзакций | Проверка Django connection settings | `ATOMIC_REQUESTS=False`; pay/extend дополнительно проверяют autocommit/outer atomic |
| Статическая проверка | Из корня: `git diff --check`; `py_compile` тестовых файлов | Прошли |

Upgrade проверялся в отдельной БД того же изолированного контейнера. Исходные
миграционные листья получены из `git ls-tree` для точного SHA
`35be058f6991b7d850876e9226eecc531a4ce14e`; на схеме PR #27 отсутствовали academic
таблицы. После вставки synthetic legacy ProductCategory выполнен переход на
актуальный граф и проверена сохранность записи. Dump пользовательской БД не нужен.

БД — настоящая PostgreSQL 17.11, `beri_academic`/`test_beri_academic`, отдельный
Compose project `beri-academic-p2`, порт 55433 и собственный volume. Пользовательские
БД/volumes не удалялись. SQLite не использовалась для доказательства locks.

Набор P2 содержит 8 foundation schema tests, 38 service/recovery/integration tests, 9 tests
конкурентных операций, 14 HTTP tests, 8 CLI tests и 7 дополнительных DB boundaries.
Mocks используются только в тестах для faults, счётчика charge и управляемой
ошибки записи. P1 transitions в платёжных тестах настоящие. Два сценария проходят
реальные creation → payment → inspection → issue → extension → return, включая
блокировку возврата при pending и запрет повторной legacy-оплаты.

Первый P2 прогон выявил некорректную форму DRF ValidationError при неизвестных
полях и одну ошибку тестового stale-объекта; исправлены форма ошибки и refresh
fixture. Первый affected-прогон имел два падения только из-за прежнего ожидаемого
числа миграций 37 после добавления P2 0002. Ожидания актуализированы до 38 с явной
проверкой новой миграции. Финальные повторные группы выше проходят без skip
или скрытого исключения этих тестов.

## 6. Контракты для коллег

- **P1:** сохранить утверждённые locking/read/terms/transition сервисы; review
  миграции и обновлений общих документов. Выдача, expiry, возврат, guards метода
  и запрет legacy-оплаты договорной Rental остаются ответственностью P1.
- **P3:** читать succeeded Payment и связанные Extension; UUID, сумма, resolved_at,
  старый/новый срок и applied_at сохранены. Генерировать документы отдельно от
  финансовой транзакции, повторяемо по `type:payment_uuid`.
- **P4:** пять owner-scoped сервисов P2, прежние key/expected date для callback,
  pending-история для восстановления; не оборачивать pay/extend во внешний atomic.
- **P6:** пять endpoints/DTO из [руководства](ac-p2.md#http-api), session/CSRF,
  обработка 200/202/400/403/404/409/503. По HTTP 200 проверять финансовый status.
- **Демо:** `create_test_payment_method CUSTOMER_UUID`; серверные DEBUG/test и
  `PAYMENT_TEST_SCENARIO`, клиент не управляет результатом.
- **Pending:** только `record_contract_payment_result` или ограниченная
  `resolve_contract_payment` с matching `--synthetic-evidence` и явным
  `--confirm-synthetic-result`. Это synthetic-аттестация, не доказательство банка.

## 7. Code Review и Security Review

Orchestrator/Backend Developer — основной агент; Architect/DBA/Code Reviewer/Security Engineer —
отдельный агент ревью; QA, API/CLI tests и Documentation Engineer — отдельные агентные роли.

### Code Review

Независимая роль Architect/Database выполнила исходный read-only review интерфейсов,
constraint coverage, lock order и foundation guards. Роль QA подготовила тесты.
Отдельный агент Code/Security/Database Reviewer проверил итоговый код и повторно
проверил внесённые исправления; новых замечаний при повторном review не найдено.

Выявленные и учтённые проблемы: foundation CHECK разрешала неточную длительность
при `proposed > old` — добавлена точная CHECK; вложенный atomic не гарантировал
commit перед charge — введён autocommit guard; пользовательские поля могут
подменять финансовые решения — входы закрыты строгим whitelist. Первые HTTP
проверки выявили некорректный DRF error shape при лишних полях — исправлено,
повторный P2 прогон проходит.

Итоговый review выявил два дефекта в проверке `PaymentResult`: нехешируемый
`status` мог вызвать необработанное исключение, а success/pending с
противоречащим `failure_message` не отвергался. Добавлены проверка типа status
до membership-проверки и согласованность failure-полей. Негативные проверки
расширены; отдельный сценарий противоречащего ответа подтверждает сохранение
pending без нового charge. Исправления подтверждены 84/84 P2 и повторным review.

### Security Review

Проверены ownership и активная роль, session/CSRF, строгие входы/DTO,
отсутствие публичного finalizer, guards sandbox/CLI и защита от повторного charge.
Review включал lock order и атомарность P1/P2; реальные PostgreSQL tests прошли.

Оставшиеся границы: SQL/базовый ORM остаются доверенными административными
инструментами; CLI не подтверждает внешний банк; production-интеграции нет.
Конкурентный тест попытки публичного изменения закреплённого метода доказывает
закрытый writer boundary, а не полноценную гонку поддержанного сервиса деактивации
или нового Admin writer. При появлении таких writers P1 нужны отдельные проверки.

## 8. Документация

Для этой реализации подготовлены `docs/ac-p2.md` и этот отчёт; общие
`README.md`, `docs/API.md`, `docs/Specification.md` актуализированы в том же diff.
Версия Specification для P2 — **1.3.3**, от фактической 1.3.2, дата 03.12.2026.
Записи P1/P5/foundation и исторических пулов сохранены. Фактические результаты
всех обязательных Backend прогонов и миграций зафиксированы выше.

## 9. Git

| Параметр | Значение |
|---|---|
| Исходная база задания | `35be058f6991b7d850876e9226eecc531a4ce14e` |
| Фактическая учебная база | `dd47ed9e02920da68db4f72a782e3a8b7fc1a71a` |
| Текущий HEAD до согласования commit | `dd47ed9e02920da68db4f72a782e3a8b7fc1a71a` |
| Рабочая ветка | `feature/ac-extensions-payments` |
| PR base/compare | `academic/rental-contracts` / `feature/ac-extensions-payments` |
| Происхождение | Исходный SHA является предком учебной базы; foundation/P1 уже merged |
| Commit/push/PR/merge | Не выполнены |

Перечень существенных изменённых файлов приведён в §3. Проверены `git status`,
`git diff --stat`, `git diff --check`, полный tracked diff и все 13 untracked-файлов.
Полный summary: **22 файла, +2518 / −15**, включая 13 новых файлов.
Обычный `git diff --stat` учитывает только 9 tracked-файлов (+426/−15).
Отдельная whitespace-проверка новых файлов и reverse-check полного review patch прошли.
Staging, commit, push и создание PR не выполнялись.

Предлагаемый выборочный staging после review конкретного diff:

```powershell
git add -- backend/apps/contract_payments/models.py backend/apps/contract_payments/services.py backend/apps/contract_payments/urls.py backend/apps/contract_payments/serializers.py backend/apps/contract_payments/views.py backend/apps/contract_payments/migrations/0002_exact_extension_duration.py backend/apps/contract_payments/management/__init__.py backend/apps/contract_payments/management/commands/__init__.py backend/apps/contract_payments/management/commands/resolve_contract_payment.py backend/apps/contract_payments/test_services.py backend/apps/contract_payments/test_concurrency.py backend/apps/contract_payments/test_api.py backend/apps/contract_payments/test_commands.py backend/apps/contract_payments/test_models.py backend/apps/contracts/tests.py backend/apps/payments/test_financial_models.py backend/apps/rentals/test_models.py README.md docs/API.md docs/Specification.md docs/ac-p2.md docs/ac-p2-report.md
```

Это предложение, staging не выполнен. Сообщение для явного согласования:

```text
feat(contract-payments): реализовать оплату и продление договоров аренды
```

Только после отдельно согласованного commit пользователь самостоятельно запускает:

```powershell
git push -u origin feature/ac-extensions-payments
```

Будущий заголовок PR: `AC-P2: Продление договоров и тестовые платежи`.
Автоматически создавать/объединять PR или выполнять push запрещено.

## 10. Готовность к интеграции

**Реализовано в коде:** модели/миграция, initial/extension, replay и pending,
trusted finalizer/CLI, API/DTO/ownership/CSRF, документация и тесты.

**Подтверждено:** P2 84/84, затронутые приложения/P1 488/488, независимый повторный
review, чистая схема и upgrade PR #27 с сохранением legacy-записи, Django checks,
отсутствие незаписанных model changes и конфликтов зависимостей. Реальные P1
creation/issue/return сценарии прошли; они не подменены mocks. Полный suite:
**1111/1111 OK**. Все проверки проведены до commit на указанной фактической базе.

**Ожидает общего объединения:** review интегратором P1; совместный прогон после
merge; подключение документов P3, Telegram P4 и UI P6. Публичные сервисы P1
доступны в фактической базе, блокера отсутствия P1 нет.

**Реальные ограничения/расхождения:** локальный sandbox не предоставляет независимого
durable provider evidence и automatic recovery. CLI требует explicit synthetic
аттестацию и matching ID, но не доказывает внешнюю оплату. Это явно передаётся
интегратору; production security/payment readiness не заявляется. Новые поддержанные
Admin/payment-method writers потребуют дополнительных интеграционных races.

AC-201–AC-205 реализованы, проверены целевым, затронутым и полным Backend наборами,
подготовлены к review без merge. Реального блокера разработки P2 нет; требуется
review конкретного diff/сообщения перед разрешённым commit и последующее общее объединение.
Полный DONE возможен только после проверенного merge.
