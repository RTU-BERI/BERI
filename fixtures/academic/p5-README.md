# AC-P5 — синтетические transport fixtures

Только mocked UI/contract tests P6: p5-organizations.json, p5-exchange-rates.json,
p5-upstream-error.json. Реквизиты/курсы вымышлены, не runtime seed/fallback и не
результат DaData. Address tokens следует получать от тестового Django signing;
реальные токены/адреса/секреты в fixtures не добавляются.
Точные DTO и P1 helpers — [API](../../docs/API.md#ac-p5-integrations).
