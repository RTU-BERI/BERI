import {expect, test} from '@playwright/test';
import type {Page} from '@playwright/test';

// Моки проверяют поведение страницы; настоящая интеграция — в отдельном live-spec.
const rentalId = 'e861eb44-346a-4f35-b0ca-5a1dca6a5f8a';
const detailPath = `/employee/rentals/${rentalId}`;
const summary = {id: rentalId, product_item_id: 17, product_name: 'Учебная дрель', pickup_point_id: 3,
  status: 'active', started_at: '2026-11-29T08:00:00Z'};
const components = [{id: 101, name: 'Кейс', quantity: 1}, {id: 102, name: 'Кабель', quantity: 2}];
const employee = {id: 'employee-fixture', account_type: 'employee', phone: 'synthetic', phone_verified: false};
const healthy = {condition_ok: true, completeness_ok: true, comment: null, problems: []};

async function mockReturn(page: Page) {
  const state = {status: 'active', result: null as Record<string, unknown> | null};
  await page.route('**/api/auth/me/', route => route.fulfill({json: {authenticated: true, user: employee}}));
  await page.route('**/api/auth/csrf/', route => route.fulfill({json: {detail: 'csrf_ready'}}));
  await page.route('**/api/employee/rentals/**', route => {
    return route.fulfill({json: {...summary, status: state.status, components, return_result: state.result,
      ended_at: state.result?.ended_at ?? null, final_amount: state.result?.final_amount ?? null}});
  });
  return state;
}

async function healthyReview(page: Page) {
  await page.getByRole('radio', {name: 'Исправно', exact: true}).check();
  await page.getByRole('radio', {name: 'Полный комплект', exact: true}).check();
  await page.getByRole('button', {name: 'Проверить введённое'}).click();
  await expect(page.getByRole('heading', {name: 'Проверьте данные перед возвратом'})).toBeVisible();
}

test('mocked return: lost response is not success until a GET confirms completed state', async ({page}) => {
  const state = await mockReturn(page);
  let postCount = 0;
  await page.route('**/return/', route => {
    postCount++;
    state.status = 'completed';
    state.result = {id: rentalId, product_item_id: 17, status: 'completed', ended_at: '2026-11-29T08:37:30Z',
      final_amount: '78.44', item_status: 'available', inspection: {...healthy, id: 55, inspected_at: '2026-11-29T08:37:30Z'}};
    return route.abort();
  });
  await page.goto(detailPath);
  await healthyReview(page);
  await page.getByRole('button', {name: 'Подтвердить возврат', exact: true}).click();
  await expect(page.getByRole('alert')).toContainText('Результат возврата пока неизвестен');
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toHaveCount(0);
  await expect(page.getByRole('button', {name: 'Подтвердить возврат', exact: true})).toBeDisabled();
  await page.getByRole('button', {name: 'Обновить данные'}).click();
  await expect(page.getByRole('heading', {name: 'Возврат оформлен'})).toBeVisible();
  expect(postCount).toBe(1);
});
