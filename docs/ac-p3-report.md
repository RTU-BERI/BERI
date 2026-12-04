# AC-P3 — отчёт реализации и проверки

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

03.12.2026, версия отчёта 1.0. Статус: локальная реализация и проверки выполнены;
объединение с academic/rental-contracts и совместная приёмка НЕ выполнены, не DONE.
Коммит, staging, push, создание/слияние PR не выполнялись.

## 1. Исходное состояние

Папка чата не содержала репозитория. Создан отдельный клон `work/BERI` указанного
https://github.com/RTU-BERI/BERI.git. Никакие прежние рабочие копии не переключались.
Исходная проверенная база 35be058f6991b7d850876e9226eecc531a4ce14e входит в историю.
После fetch учебная ветка — dd47ed9e02920da68db4f72a782e3a8b7fc1a71a (merge PR30),
с объединёнными AC-FOUNDATION (PR28), P5 (PR29), P1 (PR30).
От неё создана feature/ac-documents, удалённой одноимённой ветки нет.

Каркас уже содержал RentalDocument/rental_document, PROTECT, UNIQUE/CHECK,
initial migration, AppConfig, подключённый пустой URLconf, закрытые ORM writers,
AC_PRIVATE_DOCUMENT_ROOT и ReportLab==5.1.3. Модель/initial migration не дублировались.
P1 реально реализован. В учебной ветке P2 services пока NotImplementedError;
его реализация находится в origin/feature/ac-extensions-payments:
fa1acbab72221c4506a2e7ecb26860dc51834461, не является предком учебной HEAD.

Изучены утверждённый план 1.1, текущие модели/миграции/сервисы/тесты, README,
Specification/API/academic-contracts/academic-setup, Django settings, Compose и
requirements. Текст плана рассматривался как требования; его предложение создать
промпт не заменяло прямое задание пользователя реализовать только AC-P3.

## 2. Реализация и пользовательский сценарий

После сохранённой успешной initial оплаты worker выпускает договор и подтверждение
тестовой оплаты. После каждого успешного применённого продления — соглашение и
подтверждение оплаты продления. Список/скачивание доступны активному владельцу.
Если worker ещё не успел, клиент получает pending_types и может обновить список.
Список/скачивание не повторяют оплату и не меняют аренду. Pending/failed платежи
PDF не создают. Предыдущие PDF остаются неизменными при новых продлениях.

| Задача | Реализовано | Проверка | Статус интеграции |
|---|---|---|---|
| AC-301 | существующая модель сохранена; private UUID storage, SHA-256, атомарная публикация, event lock | PostgreSQL, уникальность, сбои IO/SQL, повторы/конкуренция | локально проверено; merge ожидается |
| AC-302 | ReportLab договор ФЛ/ЮЛ из исторических snapshots и исходных дат/сумм | текст/кириллица/A4/длинные поля; визуальная проверка; P1/P2 sandbox | локально проверено; merge ожидается |
| AC-303 | соглашение по конкретному succeeded/applied extension | две истории продления, старые/новые даты; визуальная проверка | совместимо с P2 fa1acba во временной копии |
| AC-304 | initial_receipt/extension_receipt с сохранённой суммой и UUID | succeeded/pending/failed, даты/RUB, отметка не кассовый чек | реальный test adapter в интеграционных тестах |
| AC-305 | два Session GET, owner services P4, команда, идемпотентность/восстановление | 24 целевых, 27 с интеграцией, полный suite 1056 | P4/P6 контракт передан документацией, внешняя приёмка впереди |

## 3. Техническое устройство

Документ связан с конкретным сохранённым платежом и, при продлении, extension.
Проверяются тип, purpose/status/RUB/Decimal, исходная paid-operation-ref, суммы и
межтабличные связи. Денежных расчётов по актуальному тарифу нет. Время в JSON UTC Z;
в PDF Europe/Moscow UTC+03:00. Инвентарный код не фиксируется как реквизит договора.
Арендодатель, арендатор, товар/ПВ берутся только из сохранённых снимков.

Генерация вызывается отдельно от финансовой транзакции. Session advisory lock
(42612027 + signed 32-bit SHA prefix события) сериализует одинаковое событие;
DB UNIQUE остаётся последним барьером. Коллизия lock только откладывает событие.
UUID5(event_key) даёт устойчивые ID/DOC-номер/имя, ReportLab invariant-mode —
устойчивые байты при прежнем рендерере/шрифте. Готовые PDF не перерисовываются.

Временный файл записывается в приватном root, fsync, atomic link+unlink без
перезаписи конечного имени; SQL INSERT только после готового файла. Это атомарная
публикация на локальной ФС, не распределённая транзакция БД+ФС. Полный собственный
orphan после неизвестного SQL commit принимается повтором только при совпадении
ожидаемого SHA; удалять его сразу опасно. Собственный temp очищается в finally;
чужие операции/файлы не очищаются sweep. При download проверяются имя, обычный файл,
лимит 16 MiB, PDF header/EOF, SHA; отдаётся тот же проверенный дескриптор.

Обычная команда не переписывает повреждённую историю. --repair-files восстанавливает
только байты с прежним хэшем, сохраняя строку/номер/дату. При смене источника,
рендерера или шрифта — repair_checksum_mismatch и восстановление из резервной копии.
Нет физического path в DTO, публичного MEDIA URL, Celery/Redis, финансовых writers,
бота, Frontend, DaData/ЦБ или обратных зависимостей P1/P2.

## 4. Созданные и изменённые файлы

Все пути ниже относительно checkout; вне перечисленного исходники не менялись.

| Файл | Назначение |
|---|---|
| backend/apps/documents/errors.py | безопасные коды DocumentError |
| backend/apps/documents/events.py | expected types, ключ и валидация бизнес-фактов |
| backend/apps/documents/pdf.py | четыре A4-шаблона, кириллический TTF, даты/RUB, переносы |
| backend/apps/documents/storage.py | private path guard, temp/fsync/публикация, проверенный stream |
| backend/apps/documents/generation.py | advisory lock, стабильные identity/hash, INSERT/recovery |
| backend/apps/documents/services.py (изменён) | owner-scoped list и download для P4/HTTP |
| backend/apps/documents/views.py | Session API, безопасные ошибки/заголовки |
| backend/apps/documents/urls.py (изменён) | два утверждённых маршрута |
| backend/apps/documents/management/__init__.py | пакет Django-команд |
| backend/apps/documents/management/commands/__init__.py | пакет команд |
| backend/apps/documents/management/commands/generate_contract_documents.py | повторяемая генерация с изоляцией ошибок событий |
| backend/apps/documents/test_documents.py | 21 новый PostgreSQL/PDF/API/recovery тест; вместе с тремя исходными — 24 |
| backend/apps/documents/requirements-test.txt | pypdf==7.2.0 только для тестов содержимого/страниц |
| backend/apps/documents/integration_checks/__init__.py | пакет явных интеграционных проверок |
| backend/apps/documents/integration_checks/p2_flow.py | 3 проверки настоящих P1/P2/test adapter/выдачи/продления/API |
| backend/apps/documents/README.md | API/P4/P6, storage/font/scheduler/recovery, тесты |
| docs/ac-p3-report.md | данный отчёт |

Модель, старые миграции, финансовые сервисы и код коллег не изменены.
PDF, .env, пароли, PostgreSQL runtime/data, venv и временная P2-копия вне этого diff.

## 5. Фактические команды и результаты

Рабочий Python 3.13.16, Django 5.2.18, DRF 3.18.3, ReportLab 5.1.3,
psycopg 3.3.6. Тестовый PDF reader pypdf 7.2.0, рендеринг Poppler pdftoppm.
Применялся установленный системный Arial, шрифт в Git не копировался.
PostgreSQL 17.12 portable, отдельный cluster work/pgdata-network,
только 127.0.0.1:55440. Учётные данные случайные, в локальном .env вне Git.
SQL-проверка: ('beri_academic', 'beri_academic', 'UTC'). Основная БД не подключалась.

| Проверка / фактически выполненная команда | Результат |
|---|---|
| git clone --no-checkout; git fetch origin; log/branch/merge-base/status | отдельный клон, ветка от dd47ed9, база 35be058 в истории, foundation объединён |
| git switch -c feature/ac-documents origin/academic/rental-contracts | выполнено, исходные main/develop/academic не изменены |
| python -m venv; pip install -r backend/requirements.txt; pip install pypdf | совместимые фиксированные зависимости установлены на Python 3.13 |
| initdb и pg_ctl для отдельного кластера, CREATE DATABASE beri_academic | отдельная PostgreSQL 17.12, SCRAM и loopback |
| python manage.py migrate --noinput | все 37 миграций успешно на пустой изолированной БД |
| python manage.py check | no issues, 0 silenced |
| python manage.py makemigrations --check --dry-run | No changes detected, без предупреждений после настройки доступной БД |
| python manage.py migrate --plan | No planned migration operations |
| python manage.py test apps.documents --noinput | 24/24 PASS, 35.771 s после исправления стабильности; финальный повтор текущего diff 24/24 PASS, 35.907 s |
| python manage.py test apps.accounts apps.catalog apps.pickup_points apps.inventory apps.reservations apps.payments apps.rentals apps.integrations apps.contracts apps.contract_payments apps.documents apps.telegram_integration --noinput --verbosity 1 | 1056/1056 PASS, 372.727 s, без skipped/выключенных проверок |
| git worktree add --detach ../verify-p2 origin/feature/ac-extensions-payments; копирование только текущего P3 во временную копию | проверка P2 fa1acba, без merge/cherry-pick/commit в feature P3 |
| python manage.py test apps.documents.integration_checks.p2_flow --settings=config.p3_verification_settings --noinput | 3/3 PASS, 8.154 s |
| python manage.py test apps.documents apps.documents.integration_checks.p2_flow --settings=config.p3_verification_settings --noinput | усиленный повтор: 27/27 PASS, 49.158 s, отдельная test_beri_academic_p2 |
| pdftoppm -png (все страницы четырёх типов и длинного ЮЛ) + pypdf | визуальная проверка кириллицы, полей, переносов и A4 выполнена |
| git diff --check; git apply --check ac-p3-shared-files.patch | PASS; общий патч только проверен, не применён |

Временный p3_verification_settings.py только выбирает отдельное имя test DB для
независимого одновременного запуска проверок, не меняет engine/хеширование/проверки.
В обычной feature его нет. SQLite не использовался.

Первый целевой прогон: 24 теста, 1 FAIL и 2 ERROR — нестабильный служебный PDF ID.
Причина исправлена: invariant=1 должен передаваться SimpleDocTemplate, поскольку
BaseDocTemplate переопределяет аргумент canvasmaker. Повторные 24 и 27 прошли.
Первая попытка git clone не прошла DNS в сетевой песочнице, повтор с разрешённым
доступом успешен. Первый PostgreSQL внутри sandbox слушал порт, но не принимал
клиентские соединения: вместо обхода проверки запущен отдельный доступный кластер
вне сетевой sandbox. Предыдущий частичный вывод makemigrations с warning о сети
не считался чистым результатом; команда повторена успешно на доступной PostgreSQL.
Ранее существовавших упавших Backend-тестов в успешном полном прогоне не обнаружено.
Логи 403/404/409/429/DisallowedHost внутри suite — ожидаемые отрицательные проверки,
итог unittest OK. Ни одна проверка не отключалась ради зелёного результата.

## 6. Демонстрация и степень достоверности

Файл integration_checks/p2_flow.py использует управляемое aware время, настоящие
сервисы создания P1, оплаты P2, штатный TestPaymentAdapter, осмотр/выдачу и
продления P1/P2. Системные часы не менялись. Настоящей банковской оплаты нет.
Договор 02.12.2026 10:00 UTC, 30 дней, 5.00/час, 3600.00 RUB, окончание
01.01.2027 10:00 UTC. Успех → 2 документа. Выдача → active. Продление →
31.01.2027 10:00 UTC, total_paid=7200.00, ещё 2 документа. Повтор исторических
ключей не вызвал charge; повтор генерации не добавил строки. Второе продление
дало отдельную пару, все старые байты сохранены. Сбой storage после успешного
продления не изменил payment/total_paid; повтор генерации не вызвал charge.

Четыре sandbox-*.pdf экспортированы именно этим тестом из временной P2-копии,
скачивались через настоящий Django session API в тестовом клиенте PostgreSQL.
Это интеграционные тесты настоящих внутренних сервисов на синтетических данных,
а не production-оплата и не утверждение о live браузерной/P4/P6 приёмке.
Дополнительные contract/receipt/agreement samples — чистые тестовые DTO;
contract_organization_long.pdf проверяет очень длинные поля ЮЛ и 4 страницы.
Основные 4 типа — A4 по 1 странице. Все финальные sandbox PDF проверены визуально.

## 7. Code Review и Security Review

Проверки последовательно выполнены одним исполнителем в ролях Orchestrator,
Architect, Backend Developer, Database Architect/Administrator, Code Reviewer,
Security Engineer, Documentation Engineer. Независимое review не заявляется.

Проверены границы зависимостей, неизменность модели/миграций коллег, autocommit и
освобождение event lock, безопасный DTO, актуальные роли/owner scope, коды ошибок,
отсутствие charge/изменения договоров, UUID path whitelist, symlink guard,
проверка того же файлового дескриптора, SHA/обработка partial/corrupt, temp cleanup,
точное восстановление orphan/неизменность истории, ReportLab XML escaping,
отсутствие секретов/карточных данных в PDF/API/журнале команды. Роль staff/superuser
не даёт обхода владельца. Отдельная публичная Telegram-аутентификация не добавлялась.

Исправлены найденная нестабильность PDF metadata, изоляция неожиданных исключений
рендерера по документу, нормализация UUID ключа события, плотность обычного PDF и
группировка завершающей учебной отметки. Соответствующие проверки повторены.
Новых production-зависимостей нет; pypdf относится только к тестам.
Windows ACL и развёртывание на общей машине требуют проверки интегратором;
root должен быть закрыт для посторонней записи. Проверка не является внешним pentest.

## 8. Передача и документация

P1: модель повторно не создана, состояние не меняется, обратных импортов нет.
P2: схемы/сохранённые факты совместимы, реальные сервисы fa1acba проверены отдельно;
нужно объединение его PR в учебную основу и финальная общая приёмка.
P4: два owner-scoped Python-сервиса и закрываемый binary stream; Binding/service
token/private chat проверяет P4. P6: два точных GET, Document DTO и pending_types.
API, JSON, политика 403/404/503, retry, команда/cron/Task Scheduler, root/font и
recovery подробно описаны в backend/apps/documents/README.md.

Согласование общих файлов ещё не выполнено: подготовлен отдельный применимый
патч для docs/Specification.md, docs/API.md, README.md, settings.py и .env.example.
Согласно заданию передать его интегратору P1; в docs/academic-contracts.md есть
организационная запись о координаторе P5 — это нужно разрешить командой, не меняя
утверждённую архитектуру. Без согласования общие файлы автоматически не изменялись.
Спецификация в текущей базе остаётся 1.3.2; патч предлагает 1.3.3 от этой базы.
Если P2/другой PR уже повысит версию, интегратор повышает от новой версии, сохраняя
все записи коллег. Документация модуля и отчёт P3 версии 1.0 готовы.

## 9. Ограничения и точные блокеры

- Учебная HEAD dd47ed9 содержит модели P2, но pay_contract/extend_contract и другие
  P2 services — заглушки. Владелец AC-P2 должен объединить проверенную реализацию
  fa1acba (или следующую проверенную версию) в academic/rental-contracts. P3 не
  подменяет эти заглушки и не переносит финансовый lifecycle в свой diff.
- Общие файлы/версия спецификации ожидают согласованного применения отдельного
  патча. Автоматический поиск TTF и AC_DOCUMENT_FONT из окружения/локального `.env`
  уже работают; патч добавляет явное объявление setting и пример настройки.
- P4/P6 внешние handlers/браузерный UI не подключались и этим пулом не менялись;
  нужен совместный flow на общей учебной сборке. Нет настоящей Telegram-отправки.
- Восстановление по хэшу требует тех же snapshots/ReportLab/font. При несовпадении
  нужен оригинальный бэкап, а не исправление исторической checksum.
- Private local filesystem, backup/ACL и периодический запуск должны быть настроены
  на демонстрационной машине. Docker не установлен в текущей среде: Compose-подъём
  не проверен, вместо него реально использован PostgreSQL 17.12 portable.
- Независимое review, GitHub CI, commit/push/PR/merge и demo 05.12 ещё не выполнены.

## 10. Git и будущий PR

Ветка: feature/ac-documents. Base/HEAD: dd47ed9e02920da68db4f72a782e3a8b7fc1a71a.
HEAD не изменился: коммитов нет. Исходная база 35be058... — подтверждённый предок.
Последний fetch подтвердил ту же учебную HEAD; origin/feature/ac-documents отсутствует.
Git status, полный список новых/изменённых файлов, фактический git diff --stat,
сводка с учётом untracked и выборочный staging включены в outputs/git-review.txt.
Обычный git diff --stat не считает untracked — они перечислены отдельно, не скрыты.

Рекомендуемое сообщение после отдельного согласования конкретного diff:
`feat(documents): implement rental PDF generation and secure storage`.
Заголовок PR: `AC-P3 — Формирование PDF-документов и приватное хранение`.
Base исключительно academic/rental-contracts, compare feature/ac-documents.
Описание PR подготовлено отдельно. Команду push пользователь получит после
согласования и выполнения конкретного коммита; push/PR/merge агент не выполняет.
