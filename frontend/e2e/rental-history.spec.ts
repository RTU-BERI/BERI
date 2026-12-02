import {expect, test} from '@playwright/test';
import {customer} from './reservations-fixtures';
import {debt, mockDebts, rental, settlement} from './rentals-fixtures';
import type {Rental} from '../src/features/rentals/types';

const completed = (overrides: Partial<Rental> = {}) => rental({status: 'completed', started_at: '2026-12-01T08:00:00Z',
  ended_at: '2026-12-01T09:30:00Z', final_amount: '188.25', ...overrides});

test('active and completed own rentals: product/PV, historical rate, backend sum and payment history', async ({page}) => {
  await mockDebts(page);
  const active = rental();
  const history = completed({id: '30ac1849-631e-468f-8f9e-74a5423aa002', payments: [
    {...settlement(debt(), 'failed').payment, created_at: '2026-12-01T09:31:00Z', resolved_at: '2026-12-01T09:31:01Z'},
    {...settlement(debt(), 'succeeded').payment, id: '40ac1849-631e-468f-8f9e-74a5423aa002', created_at: '2026-12-01T09:32:00Z', resolved_at: '2026-12-01T09:32:01Z'},
  ]});
  await page.route('**/api/rentals/', route => route.fulfill({json: [history, active]}));
  await page.goto('/my-rentals');
  const current = page.getByRole('article', {name: `Аренда ${active.id}`, exact: true});
  const saved = page.getByRole('article', {name: `Аренда ${history.id}`, exact: true});
  await expect(page.getByRole('region', {name: 'Активные аренды', exact: true})).toContainText('Активна');
  await expect(page.getByRole('region', {name: 'История аренд', exact: true})).toContainText('Завершена');
  await expect(current).toContainText('Учебная дрель');
  await expect(current).toContainText('125,50 ₽/час');
  await expect(current).toContainText('Будет определена после возврата');
  await expect(saved).toContainText('188,25 ₽');
  await expect(saved).toContainText('0 д 1 ч 30 мин 0 с');
  await expect(saved).toContainText('Тестовая оплата подтверждена сервером.');
  const summary = saved.locator('summary'); await summary.focus(); await page.keyboard.press('Enter');
  await expect(saved.locator('details')).toHaveAttribute('open', '');
  await expect(saved.locator('li')).toHaveCount(2);
  await expect(saved.locator('li').first()).toContainText('Отклонена');
  await expect(saved).toContainText('Долг: Не зарегистрирован');
  await page.screenshot({path: 'test-results/rental-history-desktop.png', fullPage: true});
});

test('zero final amount and missing completed amount are distinct, precision is preserved', async ({page}) => {
  await mockDebts(page);
  await page.route('**/api/rentals/', route => route.fulfill({json: [completed({final_amount: null}),
    completed({id: '30ac1849-631e-468f-8f9e-74a5423aa002', final_amount: '0.00'}),
    completed({id: '30ac1849-631e-468f-8f9e-74a5423aa003', final_amount: '9999999999.99', hourly_rate_applied: '9999999999.99'})]}));
  await page.goto('/my-rentals');
  await expect(page.getByText('Итоговая стоимость недоступна', {exact: true})).toBeVisible();
  await expect(page.getByText('0,00 ₽', {exact: true})).toBeVisible();
  await expect(page.getByText('9\u00a0999\u00a0999\u00a0999,99 ₽', {exact: true})).toBeVisible();
  await expect(page.getByText('9\u00a0999\u00a0999\u00a0999,99 ₽/час', {exact: true})).toBeVisible();
});

test('missing product and PV references do not hide own rentals', async ({page}) => {
  await mockDebts(page);
  await page.route('**/api/products/*', route => route.abort());
  await page.route('**/api/pickup-points/', route => route.abort());
  await page.route('**/api/rentals/', route => route.fulfill({json: [rental({product_id: 999, pickup_point_id: 888})]}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('link', {name: 'Товар № 999', exact: true})).toHaveAttribute('href', '/products/999');
  await expect(page.getByText('Пункт выдачи № 888', {exact: true})).toBeVisible();
  await expect(page.getByText('Нет изображения', {exact: true})).toBeVisible();
});

test('rentals loading, retry and real empty state remain independent of debt errors', async ({page}) => {
  await mockDebts(page);
  let release!: () => void; const delayed = new Promise<void>(resolve => {release = resolve;});
  await page.route('**/api/rentals/', async route => {await delayed; await route.fulfill({status: 500, json: {detail: 'private error'}});});
  await page.goto('/my-rentals'); await expect(page.getByText('Загрузка аренд…')).toBeVisible(); release();
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить аренды');
  await page.route('**/api/rentals/', route => route.fulfill({json: []}));
  await page.getByRole('button', {name: 'Обновить аренды', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'У вас пока нет аренд'})).toBeVisible();
});

for (const [label, rows] of [
  ['duplicate IDs', [rental(), rental()]],
  ['numeric price', [rental({hourly_rate_applied: 125 as never})]],
  ['unknown status', [rental({status: 'reserved' as never})]],
  ['invalid completed end', [completed({ended_at: null})]],
  ['foreign debt association', [completed({debt: debt({rental_id: '30ac1849-631e-468f-8f9e-74a5423aa099'})})]],
  ['unknown payment', [completed({payments: [{...settlement(debt(), 'failed').payment, status: 'declined' as never}]})]],
] as const) test(`reject rental contract: ${label}`, async ({page}) => {
  await mockDebts(page);
  await page.route('**/api/rentals/', route => route.fulfill({json: rows}));
  await page.goto('/my-rentals');
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить аренды');
  await expect(page.locator('.rental-card')).toHaveCount(0);
});

test('pending without debt and failed completed rental retain separate states', async ({page}) => {
  await mockDebts(page, [debt()]);
  const failed = completed({debt: debt(), payments: [settlement(debt(), 'failed').payment]});
  const pending = completed({id: '30ac1849-631e-468f-8f9e-74a5423aa002', payments: [settlement(debt(), 'pending').payment]});
  await page.route('**/api/rentals/', route => route.fulfill({json: [failed, pending]}));
  await page.goto('/my-rentals');
  const saved = page.getByRole('article', {name: `Аренда ${failed.id}`, exact: true});
  await expect(saved).toContainText('Статус аренды: Завершена');
  await expect(saved).toContainText('Тестовая оплата отклонена');
  await expect(saved).toContainText('Долг: Открыт');
  await expect(page.getByRole('article', {name: `Аренда ${pending.id}`, exact: true})).toContainText('Ожидается результат');
  await saved.getByRole('link', {name: 'Перейти к долгу'}).click();
  await expect(page).toHaveURL(new RegExp(`#debt-${debt().id}$`));
});

test('settlement refreshes rental payment history and debt state from server', async ({page}) => {
  const debts = [debt()]; await mockDebts(page, debts);
  let saved = completed({debt: debts[0], payments: [settlement(debts[0], 'failed').payment]});
  await page.route('**/api/rentals/', route => route.fulfill({json: [saved]}));
  await page.route(`**/api/debts/${debt().id}/settle/`, route => {
    debts[0] = debt({status: 'paid', payment_status: 'succeeded', settled_at: '2026-12-01T09:40:00Z'});
    saved = {...saved, debt: debts[0], payments: [settlement(debts[0], 'succeeded').payment]};
    return route.fulfill({json: settlement(debts[0], 'succeeded')});
  });
  await page.goto('/my-rentals');
  const payment = page.getByRole('article', {name: `Долг ${debt().id}`, exact: true});
  await payment.getByRole('button', {name: 'Погасить полностью', exact: true}).click();
  await payment.getByRole('button', {name: 'Подтвердить полное погашение'}).click();
  const history = page.getByRole('article', {name: `Аренда ${saved.id}`, exact: true});
  await expect(history).toContainText('Долг: Погашен');
  await expect(history).toContainText('Тестовая оплата подтверждена сервером.');
});

test('late rentals after account change cannot restore previous customer data', async ({page}) => {
  await mockDebts(page);
  let release!: () => void; const delayed = new Promise<void>(resolve => {release = resolve;});
  let reads = 0;
  await page.route('**/api/rentals/', async route => {
    if (++reads === 1) {await delayed; await route.fulfill({json: [rental()]});}
    else await route.fulfill({json: []});
  });
  await page.goto('/my-rentals'); await expect(page.getByText('Загрузка аренд…')).toBeVisible();
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: {...customer, id: 'new-account'}}}));
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await expect(page.getByRole('heading', {name: 'У вас пока нет аренд'})).toBeVisible(); release();
  await expect(page.locator('.rental-card')).toHaveCount(0);
});
