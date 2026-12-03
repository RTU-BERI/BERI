# AC-P3 — PDF и приватное хранение

Версия модуля и документации: 1.0, 03.12.2026. Реализация для учебной ветки,
не юридическая подпись, ЭДО или фискализация. Merge/приёмка ещё не выполнены.
Общий контракт: `docs/academic-contracts.md`, утверждённый §4 плана 1.1.

## Источники и границы

P3 читает сохранённые `RentalContract`, `ContractPayment`, `RentalExtension`.
P1/P2 не импортируют P3. HTTP/charge, изменение сроков/цен/платежей и запросы
DaData при генерации отсутствуют. Все суммы берутся как Decimal из сохранённых
полей; даты в БД/DTO UTC, в PDF Europe/Moscow (UTC+03:00).

| Тип | Событие | Исторические данные |
|---|---|---|
| contract | succeeded initial payment | исходные planned_start_at/planned_end_at, original_duration_days, hourly_rate_applied, initial_amount и три snapshot договора |
| initial_receipt | то же | purpose, amount, currency, resolved_at и UUID платежа |
| extension_agreement | succeeded payment + succeeded/applied extension | old_end_at/proposed_end_at/duration_days/amount/applied_at конкретного продления, исходные snapshots сторон/товара |
| extension_receipt | то же | платёж и UUID конкретного продления |

`pending`/`failed` не порождают документы. Успешный initial дополнительно
проверяется по `initial_paid_operation_ref`. Связи contract/payment/extension и
суммы проверяются до рендеринга. Рабочие фиктивные финансовые ответы не добавлены.

## Модель и запись

Используется существующая `RentalDocument`, таблица `rental_document`:
UUID id; PROTECT contract, nullable PROTECT extension/payment; type;
UNIQUE event_key=`type:payment_uuid`, UNIQUE number=`DOC-`+UUID.hex;
UNIQUE storage_path; sha256 (64 lowercase hex); created_at (aware UTC).
Все четыре генерируемых типа имеют payment; только extension-типы имеют extension.
Исходная миграция не изменена, дополнительных миграций нет. Сохраняются штатные
ограничения модели и запрет публичных ORM save/update/delete/bulk writers.
Только закрытый writer генератора после валидации выполняет base Model.save INSERT.
SQL FK/UNIQUE/CHECK защищают схему; межтабличную согласованность проверяет сервис.

Команда работает в autocommit. На каждое событие берётся session advisory lock
PostgreSQL `pg_try_advisory_lock(42612027, signed_sha256_prefix(event_key))`.
Он независим от финансового lock P1. Коллизия префикса только откладывает работу
до следующего запуска. При занятом lock событие пропускается (`busy`); никакой
финансовый row lock не держится при PDF/IO. На выходе lock освобождается, при
смерти процесса его освобождает PostgreSQL. Нужна прямая PostgreSQL-сессия;
transaction-pooling PgBouncer для этого worker не поддерживается.

UUID документа детерминирован через UUID5 с фиксированным namespace и event_key.
Это даёт постоянные номер/путь при повторе после crash. ReportLab invariant-mode
исключает меняющиеся метаданные PDF. Готовые исторические PDF не перерисовываются
при обычном повторе и не зависят от текущего тарифа, организации, настроек
арендодателя, имени товара или current_end_at.

## Настройка хранения и шрифта

`AC_PRIVATE_DOCUMENT_ROOT` уже предусмотрен каркасом. Задайте абсолютный путь
в **учебном** backend/.env вне checkout, MEDIA_ROOT, STATIC_ROOT и web-server aliases.
На Linux: создайте каталог владельцем backend/worker с `chmod 700`; файлы temp
создаются с mode 600. Не публикуйте каталог через nginx, static/media или CDN.
На Windows ограничьте NTFS ACL каталога пользователем, запускающим backend/worker,
и администраторами; Python mode=700 не устанавливает Windows ACL. Веб-процессу и
worker нужны чтение, создание, rename/link и удаление собственных временных файлов.
Внешним пользователям запись не предоставлять. Требуется локальная ФС с hard links
и атомарной заменой; FAT, некоторые сетевые/объектные хранилища не поддерживаются.
Совместное использование разных root несколькими worker недопустимо.

ReportLab 5.1.3 уже зафиксирован в общем requirements; новая production-зависимость
не требуется. Для Linux рекомендуется `fonts-dejavu-core` (DejaVu Sans), либо
установленный Liberation Sans. Порядок поиска: DejaVu Sans, Liberation Sans,
системный Windows Arial, системный macOS Arial. Можно явно задать абсолютный путь
TTF в переменной **AC_DOCUMENT_FONT** или Django setting с тем же именем.
Существующий django-environ загружает backend/.env в окружение, поэтому параметр
работает и в локальном `.env`. Общий патч предлагает явный setting и пример этой
переменной для интегратора. Пример PowerShell:

```powershell
$env:AC_DOCUMENT_FONT='C:\Windows\Fonts\arial.ttf'
python manage.py generate_contract_documents
```

Для Linux: `AC_DOCUMENT_FONT=/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf`.
Используется установленный лицензированный шрифт, шрифты в Git не копируются.
Проверяется наличие кириллицы/Ё/№. При отсутствии подходящего шрифта команда
возвращает ошибку, а не выпускает PDF с нечитаемыми символами. Сохраните версию
ReportLab, Python и **тот же бинарный файл шрифта** для побайтового восстановления.
Сами PDF имеют встроенный subset шрифта и читаются независимо от последующих
изменений системного шрифта. Рендеринг A4, автоматические переносы и пагинация,
экранирование пользовательского текста; секреты адаптера/карточные данные не выводятся.

## Генерация и восстановление

Из backend собственной учебной копии с настроенным окружением:

```bash
python manage.py generate_contract_documents
python manage.py generate_contract_documents --payment-id <payment_uuid>
python manage.py generate_contract_documents --payment-id <payment_uuid> --repair-files
```

Счётчики: created — новые строки, existing — уже готовые/восстановленные,
busy — события другого worker, errors — ошибки. Ошибки изолированы по документам,
другие типы/платежи обрабатываются дальше; в конце при errors exit code=1.
В журнал попадают только UUID операции, тип и безопасный код. Получение источника
при генерации скрыто от стандартного Django SQL-debug log через существующий
`private_queries`; сторонние DB logs необходимо настраивать отдельно.

Запись: mkstemp в private root → полная сборка PDF → проверка сигнатуры/EOF/размера
(до 16 MiB) → SHA-256 → fsync → атомарная публикация link+unlink на той же ФС,
без перезаписи существующего имени → отдельная SQL-транзакция вставки готовой строки.
Временные файлы собственного вызова удаляются в finally. До публикации/SQL готовый
файл нельзя получить через API. При ошибке SQL/неизвестном commit полный собственный
orphan сохраняется: повтор под тем же event lock принимает его **только** при точном
совпадении ожидаемого хэша. Это безопаснее удаления файла после неизвестного commit.
Чужие файлы, старые PDF и чужие temp не обходятся/не очищаются общим sweep.
Оставшиеся после аварийного завершения temp можно удалить администратору после
остановки worker и подтверждения владения; возраст файла сам по себе не доказывает,
что его не использует другой процесс. Бэкап БД и приватных PDF нужен совместно.

Существующий отсутствующий/повреждённый файл даёт `file_unavailable`, обычная команда
не меняет историческую строку. Явный `--repair-files` рендерит по старым фактам/номеру
и заменяет файл **только если** SHA-256 равен сохранённому. Смена шрифта, рендерера
или фактов даёт `repair_checksum_mismatch`: восстановите оригинал из резервной копии
либо прежнее окружение. Нельзя исправлять checksum/номер/строку ради обхода проверки.
Ошибки никогда не вызывают charge и не меняют срок или статус договора/платежа.

Linux cron (абсолютные пути заменить своими):

```cron
* * * * * cd /absolute/academic/backend && /absolute/venv/bin/python manage.py generate_contract_documents >> /private/log/documents.log 2>&1
```

Windows Task Scheduler: запуск каждые 1 минуту от служебного пользователя,
программа — полный путь к Python своего venv, аргументы — `manage.py generate_contract_documents`,
Start in — абсолютный backend. Пересечение запусков безопасно; следующий запуск
подберёт busy/пропущенные события. Celery/Redis и новые службы не нужны.

## HTTP для P6

`GET /api/contracts/{uuid}/documents/` — только активный customer-владелец.
Сортировка `-created_at,id`, без пагинации. Пример (UUID/даты вымышленные):

```json
{
  "documents": [{
    "id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "type": "contract",
    "number": "DOC-aaaaaaaaaaaa4aaa8aaaaaaaaaaaaaaa",
    "created_at": "2026-12-02T10:00:01Z",
    "payment_id": "11111111-1111-4111-8111-111111111111",
    "extension_id": null,
    "download_url": "/api/documents/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/download/"
  }],
  "pending_types": ["initial_receipt"]
}
```

`pending_types` — уникальные типы, для которых существует подтверждённая успешная
операция и ещё нет готовой строки RentalDocument. Если отсутствует хотя бы один
документ такого типа для нескольких продлений, тип присутствует один раз.
Нет успешных операций → `[]`. Pending/failed оплата не считается ожидаемым PDF.
Показывайте «Документы готовятся», обновляйте список через 30–60 секунд или кнопкой,
не повторяйте оплату. Это eventual-consistency API, а не атомарный финансовый snapshot.
Ранее зарегистрированный повреждённый PDF остаётся в списке: pending_types описывает
генерацию, а `503 file_unavailable` при скачивании — восстановление хранения.

`GET /api/documents/{uuid}/download/`: `application/pdf`, attachment с безопасным
DOC-номером, `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`.
Проверяется актуальный customer/владелец, затем форма имени, обычный файл, размер,
PDF-сигнатуры, SHA-256. Поток отдаётся из того же проверенного дескриптора.
Чужой/отсутствующий UUID → 404; anonymous/employee/inactive → 403. Нет публичной
авторизации Telegram, path/MEDIA URL/секретов в DTO. Ошибки `{code,detail}`:
permission_denied (403), not_found (404), file_unavailable/upstream_unavailable (503),
method_not_allowed (405). Все ответы приватные, кеширование отключено.

## Python для P4

```python
from apps.documents.services import list_contract_documents, get_document_for_download, DocumentError

payload = list_contract_documents(customer_id=customer_uuid, contract_id=contract_uuid)
document_dto, binary_stream = get_document_for_download(customer_id=customer_uuid, document_id=document_uuid)
try:
    # P4 отправляет binary_stream в подтверждённый личный чат владельца.
    pass
finally:
    binary_stream.close()
```

Оба метода keyword-only, повторяют проверку активной роли и владельца; внутренний
сервис не доверяет HTTP/bot только потому, что ему передали customer_id. P4 отвечает
за service-token, действующую TelegramBinding и разрешение ID из этой привязки.
P3 возвращает JSON-compatible DTO и открытый проверенный бинарный поток, не путь.
Внутренние Telegram routes и отправка не реализованы за P4. Frontend не изменён.

## Проверки

Установите тестовую зависимость (не production):

```bash
python -m pip install -r apps/documents/requirements-test.txt
python manage.py test apps.documents --noinput
python manage.py test apps.documents.integration_checks.p2_flow --noinput
```

Вторая команда тестов — явный gate после реализации P2: не скрывает отсутствие P2
через skip/mocks. Файл `p2_flow.py` намеренно не входит в обычное foundation discovery.
Первая группа использует синтетические сохранённые факты P2 и настоящие переходы P1;
вторая — настоящие P1/P2 и штатный test adapter, выдачу, продления, replay, session API.
Только disposable PostgreSQL, SQLite не используется. При желании экспортировать
четыре PDF из интеграционного сценария задайте переменную процесса AC_P3_DEMO_OUTPUT
абсолютным путём вне Git перед явным запуском p2_flow. Все данные тестовые.
Полный Backend suite и результаты прогонов: `docs/ac-p3-report.md`.
