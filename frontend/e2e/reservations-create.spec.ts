import {expect, test} from '@playwright/test';
import {mockCustomer} from './customer-fixture';

test('mocked: create uses shared pickup, session/CSRF, server deadline and refreshes real availability', async ({page}) => {
  await mockCustomer(page);
  const expires = new Date(Date.now() + 12 * 60000).toISOString();
  let stockRequests = 0;
  page.on('request', request => {if (request.url().endsWith('/availability/')) ++stockRequests;});
  let payload: Record<string, unknown> = {};
  await page.route('**/api/reservations/', async route => {
    payload = route.request().postDataJSON();
    expect(route.request().headers()['x-csrftoken']).toBe('synthetic-csrf');
    await route.fulfill({status: 201, headers: {Date: new Date().toUTCString()}, json: {id: payload.request_id, product_id: 1, pickup_point_id: 11,
      assigned_product_item_id: 101, status: 'active', created_at: new Date().toISOString(), expires_at: expires,
      cancelled_at: null, completed_at: null}});
  });
  await page.goto('/catalog');
  await expect(page.getByRole('heading', {name: 'Каталог товаров'})).toBeVisible();
  await page.getByRole('link', {name: /Учебная дрель/}).click();
  await expect(page.getByRole('heading', {name: 'Характеристики'})).toBeVisible();
  await page.getByLabel('Выберите пункт выдачи', {exact: true}).selectOption('11');
  await page.getByRole('button', {name: 'Забронировать', exact: true}).click();
  const before = stockRequests;
  await expect(page.locator('select')).toHaveCount(1);
  await expect(page.locator('.reservation-confirmation')).toContainText('125,50 ₽/час');
  await expect(page.locator('.reservation-confirmation')).toContainText('не продолжительность аренды');
  await page.getByRole('button', {name: 'Подтвердить бронирование'}).click();
  await expect(page.getByRole('heading', {name: 'Товар забронирован'})).toBeVisible();
  expect(payload).toMatchObject({product_id: 1, pickup_point_id: 11});
  expect(Object.keys(payload).sort()).toEqual(['pickup_point_id', 'product_id', 'request_id']);
  expect(payload.request_id).toMatch(/^[\da-f-]{36}$/);
  await expect(page.locator('.reservation-result time[datetime]')).toHaveAttribute('datetime', expires);
  await expect(page.locator('.reservation-countdown')).toContainText(/Осталось: 1[12]:/);
  expect(stockRequests).toBeGreaterThan(before);
  await expect(page.locator('.reservation-result').getByRole('link', {name: 'Мои бронирования'})).toHaveAttribute('href', '/my-reservations');
  expect(await page.evaluate(() => [localStorage.length, sessionStorage.length])).toEqual([0, 0]);
});

test('refreshes booking at its deadline and retries while the server still reports active', async ({page}) => {
  await mockCustomer(page);
  await page.clock.install();
  const expiry = await page.evaluate(() => new Date(Date.now() + 3000).toISOString());
  let reads = 0;
  await page.route('**/api/reservations/', route => route.fulfill({json: [{
    id: 'booked', product_id: 1, pickup_point_id: 11, status: ++reads < 3 ? 'active' : 'expired', expires_at: expiry,
  }]}));
  await page.goto('/my-reservations');
  await expect(page.getByText('Статус: Активно')).toBeVisible();
  await page.clock.runFor(3100);
  await expect.poll(() => reads).toBe(2);
  await page.clock.runFor(5000);
  await expect(page.getByText('Статус: Истекло')).toBeVisible();
  await page.clock.runFor(10000);
  expect(reads).toBe(3);
});
