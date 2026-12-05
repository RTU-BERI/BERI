# AC-FINAL — фактические результаты проверок

> **Продолжение 05.12.2026:** AC-DEMO-READINESS основан на объединённом PR №35.
> Ниже сохранён исторический аудит 04.12.2026. Новые проверки и итог live Telegram
> приведены в [отчёте готовности](ac-demo-readiness-report.md) и [матрице demo](ac-demo-coverage.md).
> Исторические24PASS/6PARTIAL и14PASS/2PARTIAL не заменяются обещанием нового результата.


Дата: **04.12.2026**. HEAD и повторно fetched `origin/academic/rental-contracts`:
`db352183e654a8428b7c8ef30c5e9f3ca4048696` (PR №34). Ветка изменений:
`feature/ac-final-integration`. Commit/staging/push/PR/merge не выполнялись.

## Среда и границы

Mac, Python3.13.16, Django5.2.18, DRF3.18.3, PostgreSQL17.11, Node22.23.4,
ReportLab5.1.3, pypdf7.2.0, aiogram3.34.0; ReactRouter7.18.7.
Существующий Python venv переиспользован. Зависимости тестов установлены из существующих
`bot/requirements.txt` и `documents/requirements-test.txt`; новых runtime зависимостей нет.

Собственный Docker project `beri-ac-final`, container `beri-ac-final-db-1`,
volume `beri-ac-final_academic_postgres_data`,127.0.0.1:55434,userberi_final.
Основная `beri`, прежние volumes и чужие контейнеры не изменялись.
Основная собственная runtime DB — `beri_academic`, disposable Backend DB —
`test_beri_academic`; отдельный upgrade DB — `beri_final_upgrade`.
Legacy live fixtures — новые собственные `beri_s2p6_ac_final_run2`,
`beri_s3p5_ac_final_run2`, `beri_s3p6_ac_final_run2` на том же изолированном PG.

Внешний test settings импортирует действующий config.settings и меняет NAME только
для allowlist своих DB, после assert loopback/55434/beri_final. Исходные settings и
защиты fixture builders не изменены. Fixtures/private credentials хранятся вне Git,
mode600; PDF root вне checkout,700. System clock не изменялся.

## Новые завершённые прогоны

| Проверка | Фактический результат | Внешний лог в work/ac-final |
|---|---|---|
| Django check | PASS,0 issues | check-final.log |
| makemigrations --check --dry-run | PASS, No changes detected | drift-final.log |
| migrate --plan | PASS, No planned migration operations | migration-plan-final.log |
| Чистая PostgreSQL | PASS,38 миграций | migrate-clean.log |
| Upgrade исходной БЕРИ | PASS,30→38, sentinel сохранён, прежние колонки/constraints/indexes идентичны | upgrade.log, upgrade-result.json |
| Полный Backend после runtime исправлений | **1162/1162 PASS**,205.441s | backend-final.log |
| Полный bot unittest | **14/14 PASS**,0.034s | bot-final.log |
| pip check | PASS, No broken requirements found | pip-check-final.log |
| Python vulnerability metadata |34 установленных distributions,0 affected,0 unverified; official PyPI per-version JSON | python-audit.json, python-audit-summary.log |
| TypeScript + production build | PASS, tsc --noEmit + Vite | build-final.log |
| npm audit |0 vulnerabilities после минимального patch Router7.18.7 | npm-audit-final.json |
| Полный Playwright после F7 |**208 PASS /17 SKIP**,2.5min,225 discovered | playwright-final-complete.log |
| Live employee |**5/5 PASS**,10.5s | employee-live.log |
| Live return |**7/7 PASS**,11.0s, один hybrid lost response | return-live.log |
| Live rentals/debt |**3/3 PASS**,7.4s | rentals-live.log |
| Live contract + reservation |**2/2 PASS**,13.6s | academic-live.log |
| Реальный DaData service |10 адресных подсказок +10 результатов ЮЛ; без mock | dadata-live.json, dadata-live-refresh.log |
| Реальный ЦБ |USD/EUR saved2026-12-04 | cbr-live.log |
| Реальный DaData browser |ФЛ и ЮЛ созданы через UI, реальный выбор адреса/организации, FX показаны | dadata-browser-results.json, dadata-browser.log |
| Real contract DB facts |completed,2 successful payments,600RUB,4 PDF,itemavailable,0legacy Payment/Debt | demo-facts.json, demo-facts.log |
| PDF visual/content/hash |4 типа отрендерены и просмотрены; кириллица/суммы/даты/disclaimer читаются; SHA совпадает | pdf-previews/, demo-facts.json |
| git diff --check / secrets / protected hashes |PASS;53 защищённых файла идентичны базе;427 потенциально публикуемых файлов проверено | publication-verification.json |

Это **отдельные текущие прогоны**, не сумма исторических результатов и не один
прогон225/225. Полный suite сохраняет17 опциональных SKIP; все эти17 затем выполнены
с корректными fixtures в пяти отдельных live-группах. Backend1158 baseline не
прибавлялся к1162; новый suite содержит прежние1158 и4 regression-теста.

Большинство Frontend suite проверяет UI с контролируемыми/подменёнными API-ответами;
он сам по себе не доказывает внешние интеграции. В общем прогоне реальные регистрация,
валидация телефона, каталог и карточка работают с Django/PostgreSQL. Отдельные17 используют
реальный Backend/PG/test adapter; в одном return-тесте route.fetch реально коммитит POST,
а route.abort намеренно теряет ответ. Два браузерных DaData оформления вообще не
используют page.route. Платёжный адаптер остаётся тестовым во всех сценариях.

## Негативные сценарии и контроль состояния

Все перечисленные Backend тесты фактически вошли в1162 и проверяют сохранённые
объекты/счётчики/снимки, rollback и отсутствие лишних операций; это автоматика на
disposable PG, а не заявления о реальном внешнем отказе поставщика.

| Сценарии задания | Доказательство |
|---|---|
| Неоплаченная отмена/expiry; pending/paid hold; late success | contracts/test_lifecycle.py: pending_expiry_is_a_hold_and_late_failure_releases, late_success_needs_attention_and_keeps_the_open_assignment, http_owner_csrf_server_fields_and_cancel_replay, paid_issue_after_reservation_ttl_then_extension_and_return |
| Initial failed/pending, timeout/malformed/unknown | contract_payments/test_services.py: initial и timeout_unknown_and_malformed_charge_results_stay_pending_without_recharge |
| Extension failed/pending/late success/expired | тот же файл: failed_extension_keeps_deadline_and_new_attempt_preserves_failed_history, pending_extension_retains_active_and_late_success_applies_saved_period_once, expired_active_and_total_overflow_are_rejected |
| Double submit/одновременные charge/finalizers | contract_payments/test_concurrency.py: simultaneous_initial_same_key_dispatches_once, simultaneous_extension_different_keys_same_deadline_has_one_pending, simultaneous_finalizers_apply_extension_and_total_exactly_once |
| Return при pending и без повторной оплаты | test_services.py: pending_extension_blocks_real_return_then_trusted_resolution_allows_it, create_pay_issue_extend_replay_return_legacy_payment_blocked; реальный contract live |
| Повреждение/замена/нет замены | contracts/test_lifecycle.py; новые test_final_integration.py;5 live employee |
| Исходный PDF неизменен после extension | documents/test_documents.py; contracts-live.spec.ts сравнивает SHA до/после |
| Чужой contract/document, ownership, CSRF | test_lifecycle.py; documents/test_documents.py; P2/P4API tests;17live включая foreign404/403 |
| Link-token replay/expiry/concurrency | telegram_integration/test_services.py::LinkTests |
| Повтор callback/notification, неизвестная доставка | ActionTests/NotificationTests, bot/test_bot.py; настоящая Telegram-доставка не проверена |
| DaData unavailable/rate limit/invalidpayload | integrations/test_integrations.py; e2e/contracts.spec.ts — контролируемые ошибки, не реальный outage |
| ЦБ unavailable/stale/empty cache/incomplete pair | test_stale_fallback_and_cooldown_limit, test_no_cache_returns_503, test_incomplete_upstream_pair_not_partially_saved |
| Ошибка PDF/частичная запись/повтор | documents/test_documents.py: orphan/recovery/concurrency/content/API tests |
| Потеря ответа после success | P2 DB-failure/recovery/replay tests; hybrid real return commit+lostresponse; Frontend exact UUID retries |

## Неуспешные попытки и исправление стенда

Они не скрыты и не объявлены успешными тестами:

1. Первый общий E2E:203PASS/5FAIL/17SKIP — запуск до готовности Django/seed;
   отдельный параллельный targetrun затронул общий Playwright artifacts и дал ENOENT.
   Следующие прогоны выполнялись последовательно, с готовым Backend и данными.
2. Второй общий:207PASS/1FAIL/17SKIP — обнаружена гонка known pending ID теста.
   F7 добавляет ожидание сохранённого paymentId; assertions не ослаблены.
   Третий полный208PASS/17SKIP — итоговый результат.
3. Первый contract live:1PASS/1FAIL — демонстрационному employee не хватало view_rental.
   Роль получила ровно эту permission в собственной fixture DB. Повтор2/2PASS;
   в исходниках permissions не ослаблялись. Прерванный первый договор сохранён,
   данные не удалялись и не использовались как результат завершённого повторного цикла.
4. Первый внешний DaData browser harness использовал слишком строгий exact label
   для вложенного select; поправлен только локальный locator, повтор прошёл.
5. Legacy employee fixtures подготовлены до длительных пауз и реально просрочились:
  409 подтверждает TTL, а не регрессию. Старые данные не переписывались; созданы новые
   пустые собственные БД с новым suffix, штатные builders и немедленный прогон5/7/3PASS.

## Непроверенное

**Новый live Telegram: NOT VERIFIED по выбору владельца.** Не запускались настоящий
polling/getUpdates, личная привязка/уведомление, явное Telegram подтверждение и sendDocument
на текущем объединённом состоянии. Код/бот/реальный HTTP-интеграционный тест прошли;
прямой extension API не выдаётся за Telegram. Исторический live03.12.2026 сохранён
в P4 отчёте, но не является новым результатом AC-FINAL.

Проверка внешних advisory — снимок на дату аудита, не гарантия отсутствия будущих
уязвимостей. Secrets scan проверяет соответствие локальным фактическим секретам и
private-key markers, состав потенциальной публикации и ручной diff; не обещает
обнаружение неизвестного секрета произвольного формата.

## Изменённые файлы

- `README.md`
- `backend/apps/contracts/test_final_integration.py`
- `backend/apps/rentals/customer_reads.py`
- `backend/apps/rentals/services.py`
- `backend/apps/rentals/test_customer_reads.py`
- `backend/apps/reservations/serializers.py`
- `backend/apps/reservations/views.py`
- `docs/API.md`
- `docs/Specification.md`
- `docs/ac-demo-guide.md`
- `docs/ac-final-audit.md`
- `docs/ac-final-test-report.md`
- `docs/ac-foundation-report.md`
- `docs/ac-p1-report.md`
- `docs/ac-p2-report.md`
- `docs/ac-p3-report.md`
- `docs/ac-p4-report.md`
- `docs/ac-p5-report.md`
- `docs/ac-p6-report.md`
- `docs/academic-setup.md`
- `frontend/e2e/contracts.spec.ts`
- `frontend/e2e/final-integration.spec.ts`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/src/features/contracts/PartyForm.tsx`
- `frontend/src/features/employee/ReservationIssue.tsx`
- `frontend/src/features/employee/api.ts`
- `frontend/src/features/rentals/RentalCard.tsx`
- `frontend/src/features/rentals/api.ts`
- `frontend/src/features/rentals/types.ts`
- `frontend/src/features/reservations/ReservationCard.tsx`
- `frontend/src/features/reservations/api.ts`
- `frontend/src/features/reservations/types.ts`

Runtime Backend: только nullable contract_id/select_related и узкое paid-no-stock условие.
Старый Rental whitelist дополнен одним полем;4новых Backend tests и6E2E regressions.
Frontend: linked history, TTL/TZ/help и patch Router. Документация: PATCH1.3.5,
актуальный merged статус, сохранённая история и эти три итоговых документа.
Все модели/менеджеры/валидаторы/миграции идентичны исходной базе по SHA256.
Локальные `.env`, manifests, PDF, node_modules/dist/test-results в Git не попадают.

Предлагаемые commit/PR и оставшиеся ограничения — [аудит](ac-final-audit.md).
Публикация, commit и merge в этой задаче не выполнялись.

## Состояние при передаче

Собственные Django/Vite/live test servers и контейнер beri-ac-final-db-1 остановлены.
Данные, все собственные volumes, документы и private fixtures сохранены; чужие процессы
не останавливались. Следующая сессия может повторно запустить то же окружение.
Fetch подтвердил прежний HEAD удалённой учебной базы; ветка не публиковалась.
Ни один существующий Backend test method не удалён (AST сверка с HEAD).
Все новые локальные Markdown-ссылки и ссылки README/docs разрешаются в существующие файлы.
