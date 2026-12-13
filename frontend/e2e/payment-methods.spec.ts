import {expect, test} from '@playwright/test';
import {mockReservations} from './reservations-fixtures';

const id = '20ac1849-631e-468f-8f9e-74a5423aa001';
test.beforeEach(async ({page}) => {
  await page.route('**/api/notifications/**', route => route.fulfill({json: {unread_count: 0}}));
});

const method = {id, brand: null, last4: null, is_default: false, status: 'active', verification_status: 'confirmed'};

test('list, create, default and deactivate use existing CSRF client without card data', async ({page}) => {
  await mockReservations(page);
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
});

test('loading, failed fetch and retry', async ({page}) => {
  await mockReservations(page);
  await page.route('**/api/payment-methods/', route => route.fulfill({status: 500, json: {detail: 'private-provider-error'}}));
  await page.goto('/payment-methods');
  await expect(page.getByRole('alert')).toHaveText('Не удалось загрузить способы оплаты.');
  await expect(page.locator('body')).not.toContainText('private-provider-error');
  await page.route('**/api/payment-methods/', route => route.fulfill({json: []}));
  await page.getByRole('button', {name: 'Обновить список'}).click();
  await expect(page.getByText('Способы оплаты пока не подключены.')).toBeVisible();
});

for (const status of [403, 409]) {
  test(`mutation ${status} preserves list and displays safe error`, async ({page}) => {
    await mockReservations(page);
    await page.route('**/api/payment-methods/**', route => route.fulfill(route.request().method() === 'GET'
      ? {json: [method]} : {status, json: {detail: 'Операция недоступна.'}}));
    await page.goto('/payment-methods');
    await page.getByRole('button', {name: 'Отключить', exact: true}).click();
    await expect(page.getByRole('alert')).toHaveText('Операция недоступна.');
    await expect(page.getByRole('article')).toHaveCount(1);
  });
}

for (const options of [{anonymous: true}, {employee: true}]) {
  test(`unauthorized page does not query methods ${JSON.stringify(options)}`, async ({page}) => {
    await mockReservations(page, [], options);
    let calls = 0;
    await page.route('**/api/payment-methods/**', route => {calls++; return route.fulfill({json: []});});
    await page.goto('/payment-methods');
    await expect(page.getByText(options.employee ? 'Раздел доступен только клиентам.' : /Для управления средствами/)).toBeVisible();
    await expect(page.getByRole('button', {name: 'Добавить тестовое средство'})).toHaveCount(0);
    expect(calls).toBe(0);
  });
}
