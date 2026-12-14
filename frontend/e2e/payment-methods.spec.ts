import {expect, test} from '@playwright/test';
import {mockCustomer} from './customer-fixture';

const id = '20ac1849-631e-468f-8f9e-74a5423aa001';
const method = {id, brand: null, last4: null, is_default: false, status: 'active', verification_status: 'confirmed'};

test('list, create, default and deactivate use existing CSRF client without card data', async ({page}) => {
  await mockCustomer(page);
  let rows: typeof method[] = [];
  const writes: string[] = [];
  await page.route('**/api/payment-methods/**', async route => {
    const request = route.request();
    if (request.method() === 'GET') return route.fulfill({json: rows});
    expect(request.headers()['x-csrftoken']).toBeTruthy();
    expect(request.postDataJSON()).toEqual({});
    writes.push(request.url());
    if (request.url().endsWith('/default/')) rows = [{...method, is_default: true}];
    else if (request.url().endsWith('/deactivate/')) rows = [{...method, status: 'inactive'}];
    else rows = [method];
    await route.fulfill({status: writes.length === 1 ? 201 : 200, json: rows[0]});
  });
  await page.goto('/payment-methods');
  await expect(page.getByText('Способы оплаты пока не подключены.')).toBeVisible();
  await page.getByRole('button', {name: 'Добавить тестовое средство'}).click();
  await page.getByRole('button', {name: 'Сделать основным'}).click();
  await expect(page.getByText(/Основное/)).toBeVisible();
  await page.getByRole('button', {name: 'Отключить', exact: true}).click();
  await expect(page.getByText(/Отключено/)).toBeVisible();
  expect(writes).toHaveLength(3);
  await expect(page.locator('input')).toHaveCount(0);
  const notification = {id, title: 'Аренда завершена', message: 'Возврат сохранён.',
    created_at: '2026-12-01T08:00:00Z', is_read: false};
  await page.route('**/api/notifications/', route => route.fulfill({json: [notification]}));
  await page.route(`**/api/notifications/${id}/read/`, route => route.fulfill({json: {...notification, is_read: true}}));
  await page.getByRole('link', {name: 'Уведомления'}).click();
  await expect(page.getByText('Непрочитано: 1')).toBeVisible();
  await page.getByRole('button', {name: 'Отметить прочитанным'}).click();
  await expect(page.getByText('Непрочитано: 0')).toBeVisible();
});
