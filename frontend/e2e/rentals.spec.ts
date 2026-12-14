import {expect, test} from '@playwright/test';
import type {Page} from '@playwright/test';
import {mockCustomer} from './customer-fixture';

const debt = {id: '20ac1849-631e-468f-8f9e-74a5423aa001', rental_id: '30ac1849-631e-468f-8f9e-74a5423aa001',
  amount: '125.50', status: 'open', created_at: '2026-12-01T08:00:00Z', settled_at: null, payment_status: 'failed'};
const debtId = debt.id;
const payment = {id: '40ac1849-631e-468f-8f9e-74a5423aa001', amount: debt.amount, status: 'failed',
  created_at: '2026-12-01T08:10:00Z', resolved_at: '2026-12-01T08:10:01Z'};


const card = (page: Page) => page.getByRole('article', {name: `Долг ${debtId}`, exact: true});
const confirm = async (page: Page, repeat = false) => {
  await card(page).getByRole('button', {name: repeat ? 'Повторить запрос погашения' : 'Погасить полностью', exact: true}).click();
  await card(page).getByRole('button', {name: 'Подтвердить полное погашение', exact: true}).click();
};

test('lost response: reconcile first, same key across navigation; new key only after definitive failed', async ({page}) => {
  await mockCustomer(page);
  const rental = {id: debt.rental_id, product_id: 1, pickup_point_id: 1, status: 'completed',
    started_at: '2026-12-01T07:00:00Z', ended_at: debt.created_at, final_amount: debt.amount,
    hourly_rate_applied: '125.50', payments: [payment], debt};
  await page.route('**/api/rentals/', route => route.fulfill({json: [rental]}));
  const keys: string[] = [];
  await page.route(`**/api/debts/${debtId}/settle/`, route => {
    keys.push(route.request().postDataJSON().idempotency_key);
    return keys.length === 1 ? route.abort() : route.fulfill({json: {debt, payment}});
  });
  await page.goto('/my-rentals'); await confirm(page);
  await expect(card(page)).toContainText('Исход предыдущего запроса неизвестен.');
  await page.getByRole('navigation', {name: 'Основная навигация'}).getByRole('link', {name: 'Каталог', exact: true}).click();
  await page.getByRole('navigation', {name: 'Основная навигация'}).getByRole('link', {name: 'Мои аренды', exact: true}).click();
  await confirm(page, true);
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toBeVisible();
  await confirm(page);
  await expect(card(page).getByRole('button', {name: 'Погасить полностью', exact: true})).toBeVisible();
  expect(keys).toHaveLength(3); expect(keys[1]).toBe(keys[0]); expect(keys[2]).not.toBe(keys[0]);
});
