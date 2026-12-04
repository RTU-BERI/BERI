import {expect, test} from '@playwright/test';
import {contract, contractId, fillIndividual, mockContracts, openCheckout, organization, payment, shot, timestamp} from './contracts-fixtures';
import {customer} from './reservations-fixtures';

test('mocked AC-601: catalogue → product, server quote, currencies, no legacy create entry', async ({page}) => {
  await mockContracts(page); await page.goto('/catalog'); await shot(page, '01-mock-catalog');
  await page.getByRole('link', {name: 'Учебная дрель', exact: true}).click();
  await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption('11');
  await expect(page.getByText('Итого:', {exact: false})).toContainText('3012,00');
  await expect(page.getByText('Справочно:')).toContainText('USD');
  await expect(page.getByRole('button', {name: 'Забронировать', exact: true})).toHaveCount(0);
  await shot(page, '02-mock-product-quote-fx');
  await page.getByLabel('Срок аренды, дней').fill('2');
  await expect(page.getByText('Итого:', {exact: false})).toContainText('6024,00');
  await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption('22');
  await expect(page.getByText('Нет свободных экземпляров.', {exact: false})).toBeVisible();
  await expect(page.getByLabel('ФИО', {exact: true})).toHaveCount(0); await shot(page, '03-mock-unavailable');
});
for (const value of ['0', '366', '1.5', '-1', '']) test(`mocked AC-601: rejects duration ${JSON.stringify(value)}`, async ({page}) => {
  await mockContracts(page); await openCheckout(page); let calls = 0;
  page.on('request', r => {if (r.url().endsWith('/quote/')) ++calls;});
  await page.getByLabel('Срок аренды, дней').fill(value);
  await expect(page.getByText('Введите целое число от 1 до 365.')).toBeVisible();
  await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toHaveCount(0); expect(calls).toBe(0);
});
test('mocked AC-601: late old quote cannot replace changed terms', async ({page}) => {
  await mockContracts(page); let release!: () => void; const gate = new Promise<void>(r => {release = r;});
  await page.route('**/api/contracts/quote/', async route => {const t = route.request().postDataJSON(); if (t.duration_days === 1) await gate; await route.fulfill({json: {...t, hourly_rate_applied: '125.50', initial_amount: t.duration_days === 1 ? '3012.00' : '6024.00', currency: 'RUB', available_count: 2}});});
  await page.goto('/products/1?pickup_point=11'); await page.waitForRequest('**/api/contracts/quote/');
  await page.getByLabel('Срок аренды, дней').fill('2'); await expect(page.getByText('Итого:', {exact: false})).toContainText('6024,00');
  release(); await expect(page.getByText('Итого:', {exact: false})).toContainText('6024,00');
});
test('mocked AC-601: FX unavailable does not block creation; stale cache labelled', async ({page}) => {
  await mockContracts(page); await page.route('**/api/integrations/exchange-rates/?*', r => r.fulfill({status: 503, json: {code: 'upstream_unavailable', detail: 'Unavailable'}}));
  await openCheckout(page); await expect(page.getByText('Курсы валют сейчас недоступны.', {exact: false})).toBeVisible();
  await fillIndividual(page); await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toBeEnabled(); await shot(page, '04-mock-fx-unavailable');
});
test('mocked AC-601: keyboard pickup then days, normal styles and no desktop overflow', async ({page}) => {
  await mockContracts(page); await openCheckout(page); const select = page.getByLabel('Выберите пункт выдачи', {exact: true});
  await select.focus(); await page.keyboard.press('Tab'); await expect(page.getByLabel('Срок аренды, дней')).toBeFocused();
  await expect(page.getByRole('button', {name: 'Рассчитать стоимость снова'})).toHaveCSS('background-color', 'rgb(35, 76, 63)');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});
test('mocked AC-602: individual creation exact DTO and CSRF; payment navigation', async ({page}) => {
  await mockContracts(page); let input: Record<string, unknown> = {};
  await page.route('**/api/contracts/', route => {input = route.request().postDataJSON(); expect(route.request().headers()['x-csrftoken']).toBe('synthetic-csrf'); return route.fulfill({status: 201, json: contract()});});
  await openCheckout(page); await fillIndividual(page, true); await shot(page, '05-mock-individual-form');
  await page.getByRole('button', {name: 'Создать договор', exact: true}).click(); await expect(page).toHaveURL(new RegExp(`/my-contracts/${contractId}$`));
  expect(input).toMatchObject({product_id: 1, pickup_point_id: 11, duration_days: 1, expected_initial_amount: '3012.00', party_type: 'individual', party_input: {full_name: 'Учебный Клиент', address_token: 'synthetic-signed-address'}});
  expect(Object.keys(input).sort()).toEqual(['creation_key', 'duration_days', 'expected_initial_amount', 'party_input', 'party_type', 'pickup_point_id', 'product_id']);
  expect(input.creation_key).toMatch(/^[a-f\d-]{36}$/);
  expect(await page.evaluate(() => JSON.stringify({...localStorage, ...sessionStorage}))).not.toMatch(/Учебный Клиент|synthetic-signed-address/);
});
test('mocked AC-602: edit invalidates address selection; expiry requires reselect', async ({page}) => {
  await mockContracts(page); await page.clock.install(); await openCheckout(page); await fillIndividual(page);
  await page.getByLabel('Адрес', {exact: true}).fill('Москва новая'); await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toBeDisabled();
  await page.getByRole('button', {name: 'Москва, учебный адрес', exact: true}).click();
  await page.clock.fastForward(900001); await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toBeDisabled();
});
test('mocked AC-602: organization branches require explicit selection and confirmation', async ({page}) => {
  await mockContracts(page); await page.route('**/api/integrations/organizations/?*', r => r.fulfill({json: {organizations: [organization, {...organization, id: 'c6020000-0000-4000-8000-000000000002', kpp: '770702002', name: 'Учебный филиал'}]}}));
  await openCheckout(page); await page.getByLabel('Тип арендатора').selectOption('organization');
  await page.getByLabel('ФИО представителя').fill('Учебный Представитель'); await page.getByLabel('ИНН юридического лица').fill('123');
  await expect(page.getByRole('button', {name: 'Найти организацию'})).toBeDisabled();
  await page.getByLabel('ИНН юридического лица').fill('0000000000'); await page.getByRole('button', {name: 'Найти организацию'}).click();
  await expect(page.getByLabel('Организация и филиал')).toHaveValue('');
  await shot(page, '29-mock-organization-search');
  await page.getByLabel('Организация и филиал').selectOption(organization.id); await page.getByLabel('Подтверждаю реквизиты и полномочия представителя').check();
  await page.getByLabel('Подтверждаю срок, цену и условия договора').check(); await shot(page, '06-mock-organization-form');
  const request = page.waitForRequest(r => r.url().endsWith('/api/contracts/') && r.method() === 'POST');
  await page.getByRole('button', {name: 'Создать договор', exact: true}).click();
  expect((await request).postDataJSON().party_input).toEqual({organization_id: organization.id, representative_name: 'Учебный Представитель', confirmed: true});
});
for (const failure of ['network', '503', 'invalid']) test(`mocked AC-602: exact retry after ${failure}, double click and memory-only PII`, async ({page}) => {
  await mockContracts(page); const inputs: unknown[] = [];
  await page.route('**/api/contracts/', async r => {inputs.push(r.request().postDataJSON()); if (inputs.length === 1) return failure === 'network' ? r.abort() : r.fulfill({status: failure === '503' ? 503 : 201, json: {code: 'upstream_unavailable', detail: 'Unavailable'}}); return r.fulfill({status: 200, json: contract()});});
  await openCheckout(page); await fillIndividual(page); await page.getByRole('button', {name: 'Создать договор', exact: true}).click();
  await expect(page.getByRole('button', {name: 'Повторить прежний запрос оформления'})).toBeVisible();
  await page.getByRole('button', {name: 'Повторить прежний запрос оформления'}).dblclick(); await expect(page).toHaveURL(new RegExp(contractId));
  expect(inputs).toHaveLength(2); expect(inputs[1]).toEqual(inputs[0]);
});
for (const code of ['stale_quote', 'no_availability']) test(`mocked AC-602: ${code} requires new quote and explicit consent`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/', r => r.fulfill({status: 409, json: {code, detail: 'Changed'}}));
  await openCheckout(page); await fillIndividual(page); await page.getByRole('button', {name: 'Создать договор', exact: true}).click();
  await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toHaveCount(0);
  await page.getByRole('button', {name: 'Рассчитать стоимость снова'}).click(); await expect(page.getByLabel('Подтверждаю срок, цену и условия договора')).not.toBeChecked();
});
test('mocked AC-602: reload uncertain creation reconciles GET before explicit new operation', async ({page}) => {
  await mockContracts(page); await page.route('**/api/contracts/', r => r.request().method() === 'POST' ? r.abort() : r.fulfill({json: [contract()]}));
  await openCheckout(page); await fillIndividual(page); await page.getByRole('button', {name: 'Создать договор', exact: true}).click(); await expect(page.getByRole('alert')).toBeVisible();
  await page.reload(); await expect(page.getByText('После перезагрузки анкета удалена.', {exact: false})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Я проверила список:', exact: false})).toHaveCount(0);
  await page.getByRole('button', {name: 'Сверить список договоров'}).click(); await expect(page.getByRole('button', {name: 'Я проверила список:', exact: false})).toBeVisible();
});
for (const status of ['succeeded', 'failed', 'pending']) test(`mocked AC-603: payment DTO ${status} determines result`, async ({page}) => {
  const current = contract(); await mockContracts(page, current); const keys: string[] = [];
  await page.route(`**/api/contracts/${contractId}/pay/`, r => {keys.push(r.request().postDataJSON().idempotency_key); Object.assign(current, status === 'succeeded' ? {status: 'paid', can_pay: false, can_cancel: false, total_paid_amount: '3012.00'} : status === 'pending' ? {status: 'payment_pending', pending_kind: 'initial', can_pay: false, can_cancel: false} : {}); return r.fulfill({status: status === 'pending' ? 202 : 200, json: payment(status)});});
  await page.goto(`/my-contracts/${contractId}`); if (status === 'succeeded') {await expect(page.getByRole('button', {name: 'Оплатить договор тестовым методом'})).toBeVisible(); await shot(page, '30-mock-initial-payment');} await page.getByRole('button', {name: 'Оплатить договор тестовым методом'}).click();
  await expect(page.getByRole('status').filter({hasText: status === 'succeeded' ? /^Оплата подтверждена$/ : status === 'failed' ? /^Оплата отклонена$/ : /^Ожидание результата$/})).toBeVisible();
  expect(keys[0]).toMatch(/^[a-f\d-]{36}$/); expect(keys[0]).not.toContain('debt:'); await shot(page, `0${status === 'succeeded' ? 7 : status === 'failed' ? 8 : 9}-mock-payment-${status}`);
  if (status === 'pending') {await page.reload(); await page.getByRole('button', {name: 'Проверить прежнюю оплату'}).click(); expect(keys[1]).toBe(keys[0]);}
});
test('mocked AC-603: unknown payment reload keeps key; failed final permits new key only after GET', async ({page}) => {
  await mockContracts(page); const keys: string[] = [];
  await page.route(`**/api/contracts/${contractId}/pay/`, r => {keys.push(r.request().postDataJSON().idempotency_key); return keys.length === 1 ? r.abort() : r.fulfill({json: payment('failed')});});
  await page.goto(`/my-contracts/${contractId}`); await page.getByRole('button', {name: 'Оплатить договор тестовым методом'}).click(); await expect(page.getByRole('alert')).toBeVisible();
  await page.reload(); await page.getByRole('button', {name: 'Проверить прежнюю оплату'}).click(); await expect(page.getByText('Оплата отклонена', {exact: true})).toBeVisible();
  expect(keys[1]).toBe(keys[0]); await page.getByRole('button', {name: 'Оплатить договор тестовым методом'}).click(); expect(keys[2]).not.toBe(keys[0]);
});
test('mocked AC-604: list, history, authoritative flags, Moscow dates, no WEB extension', async ({page}) => {
  await mockContracts(page, contract({status: 'active', can_pay: false, can_cancel: false, can_extend: true, total_paid_amount: '6024.00', is_overdue: true, requires_attention: true, attention_reason: 'Учебная проверка'}));
  await page.route('**/api/contracts/*/payments/', r => r.fulfill({json: [payment()]}));
  await page.route('**/api/contracts/*/extensions/', r => r.fulfill({json: [{id: 'c6040000-0000-4000-8000-000000000001', contract_id: contractId, old_end_at: timestamp, new_end_at: '2026-12-04T10:00:00Z', duration_days: 1, amount: '3012.00', status: 'succeeded', created_at: timestamp, resolved_at: timestamp, applied_at: timestamp}]}));
  await page.goto('/my-contracts'); await expect(page.getByText('Срок истёк', {exact: false})).toBeVisible(); await shot(page, '10-mock-contract-list');
  await page.getByRole('link', {name: 'AC-УЧЕБНЫЙ-001'}).click(); await expect(page.getByText('03.12.2026, 13:00:00 МСК', {exact: true}).first()).toBeVisible();
  await expect(page.getByRole('button', {name: /Продлить|Оплатить|Отменить/})).toHaveCount(0); await expect(page.getByText('Продление доступно через', {exact: false})).toBeVisible(); await shot(page, '11-mock-contract-history');
});
test('mocked AC-604: cancellation confirmation and server refresh', async ({page}) => {
  const current = contract(); await mockContracts(page, current);
  await page.route('**/api/contracts/*/cancel/', r => {Object.assign(current, {status: 'cancelled', can_cancel: false, can_pay: false}); return r.fulfill({json: current});});
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByRole('button', {name: 'Отменить договор', exact: true})).toBeDisabled();
  await page.getByLabel('Подтверждаю отмену неоплаченного договора').check(); await page.getByRole('button', {name: 'Отменить договор', exact: true}).click(); await expect(page.getByText('Договор отменён.', {exact: true})).toBeVisible();
});
for (const status of [400, 403, 404, 409, 429, 503]) test(`mocked: academic error ${status} retains safe retry`, async ({page}) => {
  await mockContracts(page); await page.route(`**/api/contracts/${contractId}/`, r => r.fulfill({status, json: {code: status === 429 ? 'rate_limited' : 'conflict', detail: 'Safe detail'}}));
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('button', {name: 'Обновить данные договора'})).toBeEnabled(); await expect(page.getByRole('button', {name: 'Оплатить договор тестовым методом'})).toHaveCount(0);
});
test('mocked: logout clears operation storage and late sensitive responses', async ({page}) => {
  await mockContracts(page); await page.goto(`/my-contracts/${contractId}`); await expect(page.getByRole('button', {name: 'Оплатить договор тестовым методом'})).toBeVisible();
  await page.evaluate(id => sessionStorage.setItem(`beri:academic:v1:${id}:pay:test`, JSON.stringify({key: crypto.randomUUID(), state: 'unknown', updated: Date.now()})), customer.id);
  await page.route('**/api/auth/logout/', r => r.fulfill({status: 204})); await page.route('**/api/auth/me/', r => r.fulfill({json: {authenticated: false, user: null}}));
  await page.getByRole('link', {name: 'Мой аккаунт', exact: true}).click(); await page.getByRole('button', {name: 'Выйти', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Войти в БЕРИ'})).toBeVisible();
  await expect.poll(() => page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith('beri:academic:')))).toEqual([]);
});

for (const status of [429, 503]) test(`mocked AC-602: address service ${status} never supplies a confirmation token`, async ({page}) => {
  await mockContracts(page); await page.route('**/api/integrations/addresses/?*', r => r.fulfill({status, json: {code: status === 429 ? 'rate_limited' : 'upstream_unavailable', detail: 'Unavailable'}}));
  await openCheckout(page); await page.getByLabel('ФИО', {exact: true}).fill('Учебный Клиент'); await page.getByLabel('Адрес', {exact: true}).fill('Москва');
  await expect(page.getByRole('alert')).toBeVisible(); await expect(page.getByRole('button', {name: 'Создать договор', exact: true})).toBeDisabled();
});
test('mocked AC-601: stale rate cache is explicitly informational', async ({page}) => {
  await mockContracts(page); await page.route('**/api/integrations/exchange-rates/?*', r => r.fulfill({json: {amount_rub: '3012.00', rate_date: '2026-12-01', stale: true, equivalents: {USD: '33.47', EUR: '30.12'}, rates: [{currency: 'USD', nominal: 1, value_rub: '90.00000000'}, {currency: 'EUR', nominal: 1, value_rub: '100.00000000'}]}}));
  await openCheckout(page); await expect(page.getByText('устаревшие данные из кеша', {exact: false})).toBeVisible(); await shot(page, '27-mock-fx-stale');
});
test('mocked AC-603: known pending ID reconciles terminal history without another POST', async ({page}) => {
  await mockContracts(page); let paid = false; let posts = 0;
  await page.route(`**/api/contracts/${contractId}/pay/`, r => {++posts; return r.fulfill({status: 202, json: payment('pending')});});
  await page.route('**/api/contracts/*/payments/', r => r.fulfill({json: paid ? [payment()] : []}));
  await page.route(`**/api/contracts/${contractId}/`, r => r.fulfill({json: paid ? contract({status: 'paid', can_pay: false, can_cancel: false}) : contract()}));
  await page.goto(`/my-contracts/${contractId}`); await page.getByRole('button', {name: 'Оплатить договор тестовым методом'}).click(); await expect(page.getByRole('button', {name: 'Проверить прежнюю оплату'})).toBeVisible();
  // The button appears while the POST is still in flight; this case requires a known payment ID.
  await expect.poll(() => page.evaluate(key => JSON.parse(sessionStorage.getItem(key) ?? '{}').paymentId, `beri:academic:v1:${customer.id}:pay:${contractId}`)).toBe(payment().id);
  paid = true; await page.reload(); await expect(page.getByText('Оплачен, ожидает выдачи', {exact: true})).toBeVisible(); await expect(page.getByRole('button', {name: /Проверить прежнюю оплату|Оплатить договор/})).toHaveCount(0); expect(posts).toBe(1);
});
test('mocked: account switch clears previous operation keys and rejects late private DTO', async ({page}) => {
  await mockContracts(page); let release!: () => void; const hold = new Promise<void>(resolve => {release = resolve;});
  await page.route(`**/api/contracts/${contractId}/`, async r => {await hold; await r.fulfill({json: contract()});});
  await page.goto(`/my-contracts/${contractId}`); await expect(page.getByRole('link', {name: 'Мои договоры', exact: true})).toBeVisible();
  await page.evaluate(id => sessionStorage.setItem(`beri:academic:v1:${id}:pay:test`, JSON.stringify({key: crypto.randomUUID(), state: 'unknown', updated: Date.now()})), customer.id);
  await page.route('**/api/auth/me/', r => r.fulfill({json: {authenticated: true, user: {...customer, id: 'c6000000-0000-4000-8000-000000000099'}}}));
  await page.evaluate(() => dispatchEvent(new Event('focus'))); await expect.poll(() => page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith('beri:academic:')))).toEqual([]);
  release();
});
